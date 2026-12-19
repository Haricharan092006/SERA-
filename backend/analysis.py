"""One complete analysis: data, indicators, patterns, levels, structure, prediction and setup."""
import math
import threading

import pandas as pd

from . import DISCLAIMER
from . import candlestick_analysis as ca
from . import instruments as ins
from . import market_calendar as cal
from . import market_data as md
from . import news_analysis as na
from . import prediction_engine as pe
from . import technical_analysis as ta
from . import trading_signals as ts

_data = None
_data_lock = threading.Lock()


def data():
    global _data
    with _data_lock:
        if _data is None:
            _data = md.MarketData()
        return _data


def set_data(market_data):
    global _data
    _data = market_data


def resolve(text):
    return ins.resolve(text, search=data().search)


def _per_year(timeframe):
    minutes = md.TIMEFRAMES[timeframe][2]
    return 252 * 375 / minutes if minutes < 1440 else 252 if timeframe == "1d" else 52


def _num(x, digits=2):
    return None if x is None or (isinstance(x, float) and not math.isfinite(x)) else round(float(x), digits)


def analyse(instrument, timeframe="1d", predict=True, quote=True, report=print):
    d = data()
    candles = d.candles(instrument, timeframe)
    f = candles.frame
    intraday = md.TIMEFRAMES[timeframe][2] < 1440
    ind, has_volume = ta.all_indicators(f, intraday, _per_year(timeframe))
    atr = float(ind["atr"].iloc[-1])
    evidence = ta.describe(f, ind, has_volume)
    struct = ca.structure(f, atr)
    for line in struct["text"]:
        evidence.append(("structure", line, struct["score"] / max(len(struct["text"]), 1)))
    patterns = ca.recent_patterns(f, ind["atr"])
    for p in patterns:
        if p["candles_ago"] == 0 and p["bias"]:
            evidence.append(("pattern", f"{p['pattern']} on the last completed candle: {p['meaning']}", p["bias"] * 0.75))
    support, resistance = ca.levels(f, atr)
    trend_score = sum(s for g, _, s in evidence if g in ("trend", "structure"))
    trend = "bullish" if trend_score >= 2 else "bearish" if trend_score <= -2 else "sideways"
    last = f.iloc[-1]
    result = {
        "name": instrument.name, "symbol": instrument.short, "exchange": instrument.exchange, "kind": instrument.kind, "timeframe": timeframe,
        "timeframe_name": md.NAMES[timeframe], "source": candles.source, "quality": candles.quality, "notes": list(instrument.notes) + candles.notes,
        "price": float(last["Close"]), "atr": atr, "trend": trend, "evidence": evidence, "patterns": patterns, "structure": struct,
        "support": [(_num(a), b) for a, b in support], "resistance": [(_num(a), b) for a, b in resistance],
        "last_candle": {"time": f.index[-1].isoformat(), "open": float(last["Open"]), "high": float(last["High"]), "low": float(last["Low"]), "close": float(last["Close"]),
                        "volume": float(last["Volume"]) if has_volume else None, "direction": "bullish" if last["Close"] > last["Open"] else "bearish" if last["Close"] < last["Open"] else "flat"},
        "indicators": {k: _num(v) for k, v in ind.iloc[-1].items() if k not in ("obv", "ad")},
        "chart": _chart(f.iloc[-150:], ind.iloc[-150:]), "session": cal.session()["message"], "disclaimer": DISCLAIMER,
    }
    if quote:
        try:
            result["quote"] = d.quote(instrument)
        except md.DataUnavailable as error:
            result["quote"] = {"error": str(error)}
    if predict:
        try:
            saved = pe.get_model(instrument.symbol, f, intraday, timeframe, report=report)
            result["prediction"] = pe.predict(saved, f, intraday)
            result["prediction"]["timeframe"] = md.NAMES[timeframe]
        except ValueError as error:
            result["prediction"] = {"status": "unavailable", "message": f"No prediction: {error}"}
        except ImportError:
            result["prediction"] = {"status": "unavailable", "message": "No prediction: scikit-learn is not installed (python -m pip install scikit-learn)."}
    result["setup"] = ts.build(result)
    if instrument.kind == "forex":
        result["notes"].append(na.FOREX_EVENTS)
    return result


def _chart(f, ind):
    rows = []
    for t, r in f.iterrows():
        i = ind.loc[t]
        rows.append([t.isoformat(), round(r["Open"], 4), round(r["High"], 4), round(r["Low"], 4), round(r["Close"], 4), float(r["Volume"]),
                     _num(i.get("ema20"), 4), _num(i.get("ema50"), 4), _num(i.get("bb_up"), 4), _num(i.get("bb_low"), 4), _num(i.get("rsi"), 1)])
    return rows


def overview(report=print):
    """Indices, sectors and the NIFTY 50 list: gainers, losers, most active, breadth. Only real fetched numbers."""
    d = data()
    out = {"session": cal.session()["message"], "indices": [], "sectors": [], "errors": []}
    for name in ("nifty 50", "bank nifty", "sensex", "nifty next 50", "nifty midcap 100", "nifty smallcap 100", "india vix"):
        _add_daily(out["indices"], name, d, out["errors"])
    for name in ins.SECTORS:
        _add_daily(out["sectors"], name, d, out["errors"])
    stocks = _nifty50()
    rows = []
    try:
        import yfinance as yf
        frame = yf.download([s + ".NS" for s in stocks], period="5d", interval="1d", group_by="ticker", progress=False, auto_adjust=False, threads=True)
        for s in stocks:
            try:
                part = frame[s + ".NS"].dropna(subset=["Close"])
                if len(part) >= 2:
                    rows.append({"symbol": s, "price": float(part["Close"].iloc[-1]), "change_pct": float(part["Close"].iloc[-1] / part["Close"].iloc[-2] * 100 - 100),
                                 "volume": float(part["Volume"].iloc[-1]), "value_cr": float(part["Volume"].iloc[-1] * part["Close"].iloc[-1] / 1e7), "date": str(part.index[-1].date())})
            except (KeyError, IndexError):
                continue
    except Exception as error:
        out["errors"].append(f"Stock list: {type(error).__name__}: {str(error)[:100]}")
    if rows:
        rows.sort(key=lambda r: r["change_pct"], reverse=True)
        out["gainers"], out["losers"] = rows[:5], rows[::-1][:5]
        out["most_active"] = sorted(rows, key=lambda r: r["value_cr"], reverse=True)[:5]
        out["breadth"] = {"advancing": sum(r["change_pct"] > 0 for r in rows), "declining": sum(r["change_pct"] < 0 for r in rows), "of": len(rows),
                          "note": f"Among {len(rows)} of the {len(stocks)} stocks in SERA's NIFTY 50 list (sera_market/nifty50.txt). Daily closes from Yahoo Finance."}
    out["source"] = "Yahoo Finance (unofficial, may be delayed)"
    return out


def _add_daily(target, name, d, errors):
    symbol, label, key = ins.INDICES[name]
    inst = ins.Instrument(symbol, label, "NSE", "index", key)
    try:
        c = d.candles(inst, "1d")
        f = c.frame
        q = d.quote(inst) if name in ("nifty 50", "bank nifty", "sensex") else None
        price = q["price"] if q else float(f["Close"].iloc[-1])
        prev = q["prev_close"] if q else float(f["Close"].iloc[-2])
        target.append({"name": label, "price": round(price, 2), "change_pct": round(price / prev * 100 - 100, 2) if prev else None,
                       "updated": q["updated"] if q else f.index[-1].isoformat(), "quality": q["quality"] if q else c.quality})
    except md.DataUnavailable as error:
        errors.append(f"{label}: {str(error)[:120]}")


def _nifty50():
    from pathlib import Path
    path = Path(__file__).with_name("nifty50.txt")
    return [s.strip() for s in path.read_text().split() if s.strip() and not s.startswith("#")]


def strongest(report=print, count=5):
    """Stocks of the NIFTY 50 list with the strongest daily momentum: above EMA 20 and 50, RSI 55-75, positive MACD. Facts only, no advice."""
    import yfinance as yf
    stocks = _nifty50()
    frame = yf.download([s + ".NS" for s in stocks], period="1y", interval="1d", group_by="ticker", progress=False, auto_adjust=False, threads=True)
    found = []
    for s in stocks:
        try:
            f = frame[s + ".NS"].dropna(subset=["Close"])
        except KeyError:
            continue
        if len(f) < 60:
            continue
        c = f["Close"]
        e20, e50, r = ta.ema(c, 20).iloc[-1], ta.ema(c, 50).iloc[-1], ta.rsi(c).iloc[-1]
        m, sig, _ = ta.macd(c)
        if c.iloc[-1] > e20 > e50 and 55 <= r <= 75 and m.iloc[-1] > sig.iloc[-1]:
            found.append({"symbol": s, "price": round(float(c.iloc[-1]), 2), "rsi": round(float(r), 1), "change_20d_pct": round(float(c.iloc[-1] / c.iloc[-21] * 100 - 100), 2), "date": str(f.index[-1].date())})
    found.sort(key=lambda x: x["change_20d_pct"], reverse=True)
    return found[:count]
