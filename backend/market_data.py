"""Market data providers. Every number carries its source, its time and whether it is live, delayed or end of day.

Yahoo Finance (package yfinance): free, no account, unofficial and possibly delayed. The default.
Upstox (free API with an Upstox account): official broker data. Needs UPSTOX_ACCESS_TOKEN in .env, which expires every day.
Nothing is invented: when a provider fails, the result says so.
"""
import gzip
import io
import json
import os
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from . import market_calendar as cal

DATA = Path(__file__).resolve().parent.parent / "sera_market_data"

# timeframe: (Yahoo interval, Yahoo period, minutes per candle, resample rule or None)
TIMEFRAMES = {
    "1m": ("1m", "7d", 1, None), "3m": ("1m", "7d", 3, "3min"), "5m": ("5m", "60d", 5, None), "15m": ("15m", "60d", 15, None),
    "30m": ("30m", "60d", 30, None), "1h": ("60m", "730d", 60, None), "4h": ("60m", "730d", 240, "4h"), "1d": ("1d", "10y", 1440, None), "1w": ("1wk", "max", 10080, None),
}
NAMES = {"1m": "1 minute", "3m": "3 minutes", "5m": "5 minutes", "15m": "15 minutes", "30m": "30 minutes", "1h": "1 hour", "4h": "4 hours", "1d": "daily", "1w": "weekly"}


class DataUnavailable(Exception):
    pass


class Candles:
    """OHLCV table (index: time of the candle start, Asia/Kolkata) and where it came from."""
    def __init__(self, frame, source, timeframe, quality, notes=()):
        self.frame, self.source, self.timeframe, self.quality, self.notes = frame, source, timeframe, quality, list(notes)

    @property
    def last_time(self):
        return self.frame.index[-1] if len(self.frame) else None


def _resample(frame, rule, intraday):
    if rule == "4h" and intraday:                   # NSE: 9:15-13:15 and 13:15-15:30
        frame = frame.copy()
        group = frame.index.normalize() + pd.to_timedelta(np.where(frame.index.hour * 60 + frame.index.minute < 13 * 60 + 15, 9 * 60 + 15, 13 * 60 + 15), unit="min")
        out = frame.groupby(group).agg({"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"})
    else:
        out = frame.resample(rule, origin="start_day", offset="15min" if rule.endswith("min") else None).agg({"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"})
    return out.dropna(subset=["Open", "Close"])


def finished(frame, timeframe, at=None):
    """Drop the last candle when its time is not over yet: a forming candle must never be treated as complete."""
    if not len(frame) or timeframe in ("1d", "1w"):
        if len(frame) and timeframe == "1d":
            at = (at or cal.now())
            last = frame.index[-1]
            if last.date() == at.date() and at.time() < cal.CLOSE and cal.is_trading_day(at.date()):
                return frame.iloc[:-1]
        return frame
    minutes = TIMEFRAMES[timeframe][2]
    at = at or cal.now()
    end = frame.index[-1] + timedelta(minutes=minutes)
    if timeframe == "4h" and frame.index[-1].hour == 13:
        end = frame.index[-1].replace(hour=15, minute=30)
    return frame.iloc[:-1] if end > at.astimezone(frame.index.tz) else frame


def quality_label(candles_time, timeframe, provider_live, kind, at=None):
    """live / delayed / end of day, judged from the data itself and the market session."""
    at = at or cal.now()
    if candles_time is None:
        return "unavailable"
    if kind == "forex":
        age = (at - candles_time.to_pydatetime()).total_seconds() / 60
        return "delayed" if age < 60 * 24 else "end of day"
    state = cal.session(at)
    if not state["open"]:
        return "end of day (market closed)"
    if timeframe in ("1d", "1w"):
        return "delayed" if not provider_live else "live (today's candle still forming)"
    minutes = TIMEFRAMES[timeframe][2]
    age = (at - candles_time.to_pydatetime()).total_seconds() / 60 - minutes
    if provider_live and age <= max(2, minutes):
        return "live"
    return "delayed"


class YahooProvider:
    name = "Yahoo Finance (unofficial, may be delayed)"
    live = False

    def __init__(self):
        import yfinance  # noqa: F401  (fails early when the package is missing)

    def candles(self, instrument, timeframe):
        import yfinance as yf
        interval, period, _, rule = TIMEFRAMES[timeframe]
        frame = yf.Ticker(instrument.symbol).history(period=period, interval=interval, auto_adjust=False, actions=False)
        if frame is None or frame.empty:
            raise DataUnavailable(f"Yahoo Finance returned no data for {instrument.symbol}.")
        frame = frame[["Open", "High", "Low", "Close", "Volume"]].astype(float)
        if frame.index.tz is None:
            frame.index = frame.index.tz_localize("UTC")
        frame.index = frame.index.tz_convert("Asia/Kolkata")
        frame = frame[~frame.index.duplicated(keep="last")].sort_index()
        frame = frame[(frame["High"] >= frame["Low"]) & (frame["Close"] > 0)]
        if rule:
            frame = _resample(frame, rule, True)
        return frame

    def info(self, instrument):
        import yfinance as yf
        try:
            return yf.Ticker(instrument.symbol).info or {}
        except Exception:
            return {}

    def news(self, instrument):
        import yfinance as yf
        out = []
        try:
            for item in (yf.Ticker(instrument.symbol).news or [])[:8]:
                content = item.get("content", item)
                title = content.get("title")
                when = content.get("pubDate") or content.get("providerPublishTime")
                if isinstance(when, (int, float)):
                    when = datetime.fromtimestamp(when, cal.IST).isoformat()
                publisher = (content.get("provider") or {}).get("displayName") if isinstance(content.get("provider"), dict) else content.get("publisher")
                link = ((content.get("canonicalUrl") or {}).get("url") if isinstance(content.get("canonicalUrl"), dict) else content.get("link"))
                if title:
                    out.append({"title": title, "publisher": publisher or "unknown", "published": when or "unknown", "link": link or ""})
        except Exception as error:
            print("[Market] News unavailable:", repr(error)[:120])
        return out

    def search(self, text):
        import yfinance as yf
        try:
            quotes = yf.Search(text, max_results=8).quotes
        except Exception:
            return []
        out = []
        for q in quotes:
            exchange = {"NSI": "NSE", "BSE": "BSE", "BOM": "BSE"}.get(q.get("exchange"), q.get("exchange"))
            if q.get("quoteType") == "EQUITY":
                out.append((q.get("symbol"), q.get("longname") or q.get("shortname") or q.get("symbol"), exchange))
        return out


class UpstoxProvider:
    """Official Upstox API v3. Historical and intraday candles; needs a daily access token."""
    name = "Upstox API"
    live = True
    UNITS = {"1m": ("minutes", 1), "3m": ("minutes", 3), "5m": ("minutes", 5), "15m": ("minutes", 15), "30m": ("minutes", 30), "1h": ("hours", 1), "4h": ("hours", 4), "1d": ("days", 1), "1w": ("weeks", 1)}

    def __init__(self, token):
        import requests
        self.token, self.http, self._keys = token, requests.Session(), None

    def _get(self, url):
        answer = self.http.get(url, headers={"Accept": "application/json", "Authorization": f"Bearer {self.token}"}, timeout=15)
        if answer.status_code == 401:
            raise DataUnavailable("The Upstox access token has expired. Create a new one and put it in .env as UPSTOX_ACCESS_TOKEN.")
        answer.raise_for_status()
        return answer.json()

    def key(self, instrument):
        if instrument.upstox_key:
            return instrument.upstox_key
        if instrument.kind != "stock":
            raise DataUnavailable("Upstox has no forex rates here.")
        if self._keys is None:
            cache = DATA / "upstox_instruments.json"
            if not cache.is_file() or time.time() - cache.stat().st_mtime > 86400:
                import requests
                raw = requests.get("https://assets.upstox.com/market-quote/instruments/exchange/complete.json.gz", timeout=60).content
                rows = json.loads(gzip.decompress(raw))
                keep = {f"{r['segment']}:{r['trading_symbol']}": r["instrument_key"] for r in rows if r.get("segment") in ("NSE_EQ", "BSE_EQ") and r.get("instrument_type") in ("EQ", "BE", None)}
                DATA.mkdir(exist_ok=True)
                cache.write_text(json.dumps(keep))
            self._keys = json.loads(cache.read_text())
        segment = "BSE_EQ" if instrument.exchange == "BSE" else "NSE_EQ"
        found = self._keys.get(f"{segment}:{instrument.short}")
        if not found:
            raise DataUnavailable(f"{instrument.short} is not in the Upstox instrument list.")
        return found

    def candles(self, instrument, timeframe):
        import urllib.parse
        unit, interval = self.UNITS[timeframe]
        key = urllib.parse.quote(self.key(instrument), safe="")
        today = cal.now().date()
        span = {"minutes": 28 if interval <= 15 else 88, "hours": 88, "days": 3650, "weeks": 3650 * 2}[unit]
        rows = []
        if unit in ("minutes", "hours"):                # two blocks: more history for training
            for back in (0, span + 1):
                end = today - timedelta(days=back)
                rows += self._get(f"https://api.upstox.com/v3/historical-candle/{key}/{unit}/{interval}/{end}/{end - timedelta(days=span)}")["data"]["candles"]
            if cal.session()["open"]:
                rows += self._get(f"https://api.upstox.com/v3/historical-candle/intraday/{key}/{unit}/{interval}")["data"]["candles"]
        else:
            rows = self._get(f"https://api.upstox.com/v3/historical-candle/{key}/{unit}/{interval}/{today}/{today - timedelta(days=span)}")["data"]["candles"]
        if not rows:
            raise DataUnavailable("Upstox returned no candles.")
        frame = pd.DataFrame([r[:6] for r in rows], columns=["Time", "Open", "High", "Low", "Close", "Volume"])
        frame.index = pd.to_datetime(frame.pop("Time")).dt.tz_convert("Asia/Kolkata")
        frame = frame[~frame.index.duplicated(keep="last")].sort_index().astype(float)
        return frame

    info = news = search = lambda self, *a: [] if a else {}


class MarketData:
    """Providers in order, a short cache, and the labels."""
    def __init__(self, providers=None):
        self.providers = providers if providers is not None else self._default()
        self._cache, self._lock = {}, threading.Lock()

    @staticmethod
    def _default():
        out = []
        token = os.environ.get("UPSTOX_ACCESS_TOKEN", "").strip()
        if token:
            try:
                out.append(UpstoxProvider(token))
            except Exception as error:
                print("[Market] Upstox not available:", repr(error)[:100])
        try:
            out.append(YahooProvider())
        except ImportError:
            print("[Market] Yahoo Finance is not installed: python -m pip install yfinance")
        return out

    def candles(self, instrument, timeframe, fresh=False):
        if timeframe not in TIMEFRAMES:
            raise DataUnavailable(f"Timeframe {timeframe} is not supported.")
        cache_key = (instrument.symbol, timeframe)
        with self._lock:
            hit = self._cache.get(cache_key)
        if hit and not fresh and time.time() - hit[0] < (30 if TIMEFRAMES[timeframe][2] < 1440 else 300):
            return hit[1]
        problems = []
        for provider in self.providers:
            if instrument.kind == "forex" and isinstance(provider, UpstoxProvider):
                continue
            try:
                frame = provider.candles(instrument, timeframe)
            except DataUnavailable as error:
                problems.append(str(error))
                continue
            except Exception as error:
                problems.append(f"{provider.name}: {type(error).__name__}: {str(error)[:120]}")
                continue
            if frame is None or len(frame) < 30:
                problems.append(f"{provider.name}: only {0 if frame is None else len(frame)} candles")
                continue
            done = finished(frame, timeframe)
            notes = []
            if len(done) < len(frame):
                notes.append("The newest candle is still forming, so it is left out of the analysis.")
            result = Candles(done, provider.name, timeframe, quality_label(frame.index[-1], timeframe, provider.live, instrument.kind), notes)
            result.forming = frame.iloc[len(done):]
            with self._lock:
                self._cache[cache_key] = (time.time(), result)
            return result
        raise DataUnavailable("No market data: " + ("; ".join(problems) if problems else "no data provider is installed (python -m pip install yfinance)."))

    def quote(self, instrument):
        """Latest price and day statistics, made only from real candles."""
        daily = self.candles(instrument, "1d")
        frame = daily.frame
        intraday = None
        if instrument.kind != "forex":
            try:
                intraday = self.candles(instrument, "5m")
            except DataUnavailable:
                pass
        last_day = frame.iloc[-1]
        prev_close = float(frame["Close"].iloc[-2]) if len(frame) > 1 else None
        q = {"name": instrument.name, "symbol": instrument.short, "exchange": instrument.exchange, "kind": instrument.kind,
             "source": daily.source, "quality": daily.quality, "notes": list(instrument.notes)}
        today = None
        if intraday is not None and len(intraday.frame):
            whole = pd.concat([intraday.frame, getattr(intraday, "forming", intraday.frame.iloc[:0])])
            day = whole[whole.index.date == whole.index[-1].date()]
            if len(day) and (frame.index[-1].date() < day.index[-1].date() or True):
                today = day
        if today is not None and today.index[-1].date() > frame.index[-1].date():
            prev_close = float(frame["Close"].iloc[-1])
        if today is not None and len(today):
            last = float(today["Close"].iloc[-1])
            q.update(open=float(today["Open"].iloc[0]), high=float(today["High"].max()), low=float(today["Low"].min()), volume=float(today["Volume"].sum()),
                     price=last, updated=today.index[-1].isoformat(), quality=intraday.quality)
            vol = today["Volume"]
            if vol.sum() > 0:
                typical = (today["High"] + today["Low"] + today["Close"]) / 3
                q["vwap"] = float((typical * vol).sum() / vol.sum())
            if today.index[-1].date() == frame.index[-1].date() and len(frame) > 1:
                prev_close = float(frame["Close"].iloc[-2])
        else:
            q.update(open=float(last_day["Open"]), high=float(last_day["High"]), low=float(last_day["Low"]), volume=float(last_day["Volume"]),
                     price=float(last_day["Close"]), updated=frame.index[-1].isoformat())
        q["prev_close"] = prev_close
        if prev_close:
            q["change"] = q["price"] - prev_close
            q["change_pct"] = q["change"] / prev_close * 100
        if not q.get("volume"):
            q["volume"] = None                      # indices and forex: the provider gives no volume
        for provider in self.providers:
            if isinstance(provider, YahooProvider) and instrument.kind == "stock":
                info = provider.info(instrument)
                cap = info.get("marketCap")
                if cap:
                    q["market_cap"] = float(cap)
                if info.get("longName"):
                    q["name"] = info["longName"]
        q["session"] = cal.session()["message"]
        return q

    def search(self, text):
        for provider in self.providers:
            try:
                found = provider.search(text)
            except Exception:
                found = []
            if found:
                return found
        return []

    def provider(self, kind):
        return next((p for p in self.providers if isinstance(p, kind)), None)
