"""Backtests on past candles. Signals are made at the close of a candle and filled at the NEXT candle's open.

Costs and slippage are included. Results are split: older part (used to pick settings) and newer part (out of sample).
Past results are not a forecast of future results.
"""
import numpy as np
import pandas as pd

from . import candlestick_analysis as ca
from . import prediction_engine as pe
from . import risk_management as rm
from . import technical_analysis as ta

STRATEGIES = {
    "ma_cross": "Moving average crossover (EMA 9 / EMA 20)", "rsi": "RSI 30/70 reversal", "macd": "MACD signal-line cross",
    "bollinger": "Bollinger band reversal", "breakout": "20-candle breakout", "candles": "Candlestick patterns with trend filter",
    "combined": "Combined: trend + momentum + next-candle model (walk-forward)",
}


def signals(f, name, intraday=True):
    """+1 buy, -1 sell, 0 nothing, decided at each candle's close using data up to that candle."""
    c = f["Close"]
    if name == "ma_cross":
        fast, slow = ta.ema(c, 9), ta.ema(c, 20)
        return np.sign(fast - slow).diff().fillna(0).clip(-1, 1)
    if name == "rsi":
        r = ta.rsi(c)
        return pd.Series(np.where((r.shift() < 30) & (r >= 30), 1, np.where((r.shift() > 70) & (r <= 70), -1, 0)), index=f.index)
    if name == "macd":
        m, s_, _ = ta.macd(c)
        return np.sign(m - s_).diff().fillna(0).clip(-1, 1)
    if name == "bollinger":
        up, mid, low = ta.bollinger(c)
        return pd.Series(np.where((c.shift() < low.shift()) & (c > low), 1, np.where((c.shift() > up.shift()) & (c < up), -1, 0)), index=f.index)
    if name == "breakout":
        hi, lo = f["High"].rolling(20).max().shift(), f["Low"].rolling(20).min().shift()
        return pd.Series(np.where(c > hi, 1, np.where(c < lo, -1, 0)), index=f.index)
    if name == "candles":
        a, e50 = ta.atr(f), ta.ema(c, 50)
        out = np.zeros(len(f))
        for i in range(60, len(f)):
            bias = sum(ca.BIAS[p] for p in ca.patterns_at(f, i, a.iloc[i]))
            if bias > 0 and c.iloc[i] > e50.iloc[i]:
                out[i] = 1
            elif bias < 0 and c.iloc[i] < e50.iloc[i]:
                out[i] = -1
        return pd.Series(out, index=f.index)
    if name == "combined":
        return _combined(f, intraday)
    raise ValueError(f"Unknown strategy {name}")


def _combined(f, intraday, blocks=5):
    """Walk-forward: the model for each block is trained only on candles before it."""
    X, a = pe.features(f, intraday)
    y = pe.labels(f, a)
    data = pd.concat([X, y.rename("y")], axis=1).dropna()
    out = pd.Series(0.0, index=f.index)
    edges = np.linspace(int(len(data) * 0.4), len(data), blocks + 1).astype(int)
    e20, e50 = ta.ema(f["Close"], 20), ta.ema(f["Close"], 50)
    m, s_, _ = ta.macd(f["Close"])
    for k in range(blocks):
        train = data.iloc[:edges[k] - 1]
        test = data.iloc[edges[k]:edges[k + 1]]
        if len(set(train["y"])) < 2 or not len(test):
            continue
        model = pe._models()["Logistic regression"]().fit(train.drop(columns="y").to_numpy(), train["y"].to_numpy().astype(int))
        p = pe._full_proba(model, test.drop(columns="y").to_numpy())
        up = (p[:, 2] > 0.55) & (e20.loc[test.index] > e50.loc[test.index]).to_numpy() & (m.loc[test.index] > s_.loc[test.index]).to_numpy()
        down = (p[:, 0] > 0.55) & (e20.loc[test.index] < e50.loc[test.index]).to_numpy() & (m.loc[test.index] < s_.loc[test.index]).to_numpy()
        out.loc[test.index] = np.where(up, 1, np.where(down, -1, 0))
    return out


def run(f, name, intraday=True, stop_atr=1.5, target_rr=2.0, allow_short=True, slippage_pct=None):
    sig = signals(f, name, intraday)
    a = ta.atr(f)
    slip = (rm.load()["slippage_pct"] if slippage_pct is None else slippage_pct) / 100
    o, h, l, c = (f[k].to_numpy() for k in ("Open", "High", "Low", "Close"))
    trades, pos = [], None
    capital = 100000.0
    for i in range(1, len(f)):
        if pos:
            stop_hit = l[i] <= pos["stop"] if pos["side"] > 0 else h[i] >= pos["stop"]
            target_hit = h[i] >= pos["target"] if pos["side"] > 0 else l[i] <= pos["target"]
            opposite = sig.iloc[i - 1] == -pos["side"]
            exit_price = None
            if stop_hit:                            # stop first when both are touched in one candle: the cautious assumption
                gapped = o[i] < pos["stop"] if pos["side"] > 0 else o[i] > pos["stop"]
                exit_price, why = (o[i] if gapped else pos["stop"]), "stop"
            elif target_hit:
                exit_price, why = pos["target"], "target"
            elif opposite:
                exit_price, why = o[i], "opposite signal"
            if exit_price is not None:
                fill = exit_price * (1 - slip * pos["side"])
                qty = pos["qty"]
                cost = rm.charges(pos["entry"], qty, "buy" if pos["side"] > 0 else "sell", intraday) + rm.charges(fill, qty, "sell" if pos["side"] > 0 else "buy", intraday)
                pnl = (fill - pos["entry"]) * qty * pos["side"] - cost
                trades.append({"entry_time": pos["time"], "exit_time": f.index[i], "side": pos["side"], "entry": pos["entry"], "exit": fill,
                               "pnl": pnl, "return_pct": pnl / (pos["entry"] * qty) * 100, "risk": pos["risk"] * qty, "why": why})
                pos = None
        if pos is None and sig.iloc[i - 1] != 0 and np.isfinite(a.iloc[i - 1]) and (sig.iloc[i - 1] > 0 or allow_short):
            side = int(sig.iloc[i - 1])
            entry = o[i] * (1 + slip * side)                # filled at this candle's open: the signal was known at the previous close
            risk = stop_atr * a.iloc[i - 1]
            qty = max(int(capital * 0.01 // risk), 1)
            qty = min(qty, max(int(capital * 0.6 // entry), 1))
            pos = {"side": side, "entry": entry, "stop": entry - side * risk, "target": entry + side * risk * target_rr, "qty": qty, "time": f.index[i], "risk": risk}
    return _summary(trades, f, name)


def _summary(trades, f, name):
    def stats(ts):
        if not ts:
            return {"trades": 0}
        pnl = np.array([t["pnl"] for t in ts])
        equity = 100000 + np.cumsum(pnl)
        peak = np.maximum.accumulate(np.r_[100000, equity])[1:]
        wins, losses = pnl[pnl > 0], pnl[pnl <= 0]
        return {"trades": len(ts), "wins": int(len(wins)), "losses": int(len(losses)), "win_rate": round(len(wins) / len(ts) * 100, 1),
                "net_pnl": round(float(pnl.sum()), 2), "max_drawdown_pct": round(float(((peak - equity) / peak).max() * 100), 2),
                "profit_factor": round(float(wins.sum() / -losses.sum()), 2) if losses.sum() < 0 else None,
                "avg_return_pct": round(float(np.mean([t["return_pct"] for t in ts])), 3),
                "avg_reward_risk": round(float(np.mean([t["pnl"] / t["risk"] for t in ts if t["risk"]])), 2)}
    split = f.index[int(len(f) * 0.7)]
    return {"strategy": STRATEGIES[name], "period": [str(f.index[0]), str(f.index[-1])], "out_of_sample_from": str(split),
            "all": stats(trades), "in_sample": stats([t for t in trades if t["entry_time"] < split]), "out_of_sample": stats([t for t in trades if t["entry_time"] >= split]),
            "assumptions": "Entry at the next candle's open; stop 1.5 ATR; target 2 x risk; 1% risk per trade on ₹1,00,000; slippage and estimated charges included; "
                           "stop counted first when stop and target are touched in the same candle.",
            "warning": "Backtest results describe the past. They do not predict future results."}
