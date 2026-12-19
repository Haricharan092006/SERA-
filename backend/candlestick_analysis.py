"""Candlestick patterns, support and resistance, and market structure. A pattern is evidence, never a signal on its own."""
import numpy as np
import pandas as pd

EXPLAIN = {
    "Doji": "Open and close are almost equal: indecision.", "Hammer": "Long lower shadow after a fall: buyers pushed back.",
    "Inverted hammer": "Long upper shadow after a fall: buyers tried to push up.", "Shooting star": "Long upper shadow after a rise: sellers pushed back.",
    "Hanging man": "Hammer shape after a rise: selling pressure may be starting.", "Bullish engulfing": "A rising body fully covers the previous falling body.",
    "Bearish engulfing": "A falling body fully covers the previous rising body.", "Morning star": "Fall, small body, then a strong rise: possible bottom.",
    "Evening star": "Rise, small body, then a strong fall: possible top.", "Bullish marubozu": "A rising candle with almost no shadows: strong buying.",
    "Bearish marubozu": "A falling candle with almost no shadows: strong selling.", "Three white soldiers": "Three strong rising candles in a row.",
    "Three black crows": "Three strong falling candles in a row.", "Bullish harami": "A small rising body inside the previous falling body.",
    "Bearish harami": "A small falling body inside the previous rising body.", "Piercing pattern": "After a falling candle, a rise that closes above its middle.",
    "Dark cloud cover": "After a rising candle, a fall that closes below its middle.",
}
BIAS = {"Hammer": 1, "Inverted hammer": 1, "Bullish engulfing": 1, "Morning star": 1, "Bullish marubozu": 1, "Three white soldiers": 1, "Bullish harami": 1, "Piercing pattern": 1,
        "Shooting star": -1, "Hanging man": -1, "Bearish engulfing": -1, "Evening star": -1, "Bearish marubozu": -1, "Three black crows": -1, "Bearish harami": -1, "Dark cloud cover": -1, "Doji": 0}


def patterns_at(f, i, atr_value):
    """Patterns that end at candle i (uses candles i-2..i only)."""
    if i < 3 or not np.isfinite(atr_value) or atr_value <= 0:
        return []
    o, h, l, c = (f[k].to_numpy() for k in ("Open", "High", "Low", "Close"))
    body, rng = abs(c[i] - o[i]), h[i] - l[i]
    if rng <= 0:
        return []
    up, low = h[i] - max(o[i], c[i]), min(o[i], c[i]) - l[i]
    bull, bear = c[i] > o[i], c[i] < o[i]
    pb, pbull, pbear = abs(c[i - 1] - o[i - 1]), c[i - 1] > o[i - 1], c[i - 1] < o[i - 1]
    trend = c[i - 1] - c[max(0, i - 6)]
    fell, rose = trend < -0.5 * atr_value, trend > 0.5 * atr_value
    out = []
    if body <= 0.1 * rng:
        out.append("Doji")
    small = body <= 0.35 * rng and body > 0.02 * rng
    if small and low >= 2 * body and up <= 0.25 * rng:
        out.append("Hammer" if fell else "Hanging man" if rose else None)
    if small and up >= 2 * body and low <= 0.25 * rng:
        out.append("Inverted hammer" if fell else "Shooting star" if rose else None)
    if body >= 0.9 * rng and body >= 0.8 * atr_value:
        out.append("Bullish marubozu" if bull else "Bearish marubozu")
    if bull and pbear and c[i] >= o[i - 1] and o[i] <= c[i - 1] and body > pb:
        out.append("Bullish engulfing")
    if bear and pbull and c[i] <= o[i - 1] and o[i] >= c[i - 1] and body > pb:
        out.append("Bearish engulfing")
    if pb > 0.6 * atr_value and body < 0.5 * pb and max(o[i], c[i]) <= max(o[i - 1], c[i - 1]) and min(o[i], c[i]) >= min(o[i - 1], c[i - 1]):
        if pbear and bull:
            out.append("Bullish harami")
        if pbull and bear:
            out.append("Bearish harami")
    if pbear and bull and pb > 0.6 * atr_value and o[i] <= c[i - 1] and (o[i - 1] + c[i - 1]) / 2 < c[i] < o[i - 1]:
        out.append("Piercing pattern")
    if pbull and bear and pb > 0.6 * atr_value and o[i] >= c[i - 1] and o[i - 1] < c[i] < (o[i - 1] + c[i - 1]) / 2:
        out.append("Dark cloud cover")
    b2 = abs(c[i - 2] - o[i - 2])
    if c[i - 2] < o[i - 2] and b2 > 0.6 * atr_value and pb < 0.4 * b2 and bull and c[i] > (o[i - 2] + c[i - 2]) / 2:
        out.append("Morning star")
    if c[i - 2] > o[i - 2] and b2 > 0.6 * atr_value and pb < 0.4 * b2 and bear and c[i] < (o[i - 2] + c[i - 2]) / 2:
        out.append("Evening star")
    three = [(c[j] - o[j], h[j] - l[j]) for j in (i - 2, i - 1, i)]
    if all(b > 0.5 * r and b > 0.5 * atr_value for b, r in three) and c[i] > c[i - 1] > c[i - 2]:
        out.append("Three white soldiers")
    if all(-b > 0.5 * r and -b > 0.5 * atr_value for b, r in three) and c[i] < c[i - 1] < c[i - 2]:
        out.append("Three black crows")
    return [p for p in out if p]


def swings(f, width=3):
    """Swing highs and lows that are confirmed by `width` candles on each side."""
    h, l = f["High"].to_numpy(), f["Low"].to_numpy()
    highs, lows = [], []
    for i in range(width, len(f) - width):
        if h[i] == h[i - width:i + width + 1].max():
            highs.append((i, h[i]))
        if l[i] == l[i - width:i + width + 1].min():
            lows.append((i, l[i]))
    return highs, lows


def levels(f, atr_value, count=3):
    """Support and resistance: swing points that are close together are joined; strength = number of touches."""
    highs, lows = swings(f.iloc[-300:])
    points = sorted([p for _, p in highs + lows])
    zones = []
    for p in points:
        if zones and p - zones[-1][-1] <= 0.5 * atr_value:
            zones[-1].append(p)
        else:
            zones.append([p])
    price = f["Close"].iloc[-1]
    found = [(float(np.mean(z)), len(z)) for z in zones]
    support = sorted([z for z in found if z[0] < price], key=lambda z: price - z[0])[:count]
    resistance = sorted([z for z in found if z[0] > price], key=lambda z: z[0] - price)[:count]
    return support, resistance


def structure(f, atr_value):
    """Higher highs / lows, consolidation, breakout or breakdown, trendline slope."""
    highs, lows = swings(f.iloc[-200:])
    out = {"text": [], "trend": "sideways", "score": 0}
    if len(highs) >= 2 and len(lows) >= 2:
        hh, hl = highs[-1][1] > highs[-2][1], lows[-1][1] > lows[-2][1]
        lh, ll = highs[-1][1] < highs[-2][1], lows[-1][1] < lows[-2][1]
        if hh and hl:
            out.update(trend="uptrend", score=2)
            out["text"].append("Higher highs and higher lows: an uptrend structure.")
        elif lh and ll:
            out.update(trend="downtrend", score=-2)
            out["text"].append("Lower highs and lower lows: a downtrend structure.")
        else:
            out["text"].append(("Higher high" if hh else "Lower high") + " with " + ("higher low" if hl else "lower low") + ": mixed structure.")
    window = f.iloc[-20:]
    span = window["High"].max() - window["Low"].min()
    if span < 3 * atr_value:
        out["text"].append("Price is consolidating in a narrow range over the last 20 candles.")
        out["consolidation"] = True
    prior = f.iloc[-21:-1]
    c = f["Close"].iloc[-1]
    if len(prior) == 20:
        if c > prior["High"].max():
            out["text"].append(f"Breakout: the close is above the 20-candle high ({prior['High'].max():.2f}).")
            out["breakout"], out["score"] = "up", out["score"] + 1
        elif c < prior["Low"].min():
            out["text"].append(f"Breakdown: the close is below the 20-candle low ({prior['Low'].min():.2f}).")
            out["breakout"], out["score"] = "down", out["score"] - 1
    if len(lows) >= 2 and lows[-1][1] > lows[-2][1]:
        (i1, p1), (i2, p2) = lows[-2], lows[-1]
        out["trendline"] = f"Rising support trendline through {p1:.2f} and {p2:.2f}."
    elif len(highs) >= 2 and highs[-1][1] < highs[-2][1]:
        (i1, p1), (i2, p2) = highs[-2], highs[-1]
        out["trendline"] = f"Falling resistance trendline through {p1:.2f} and {p2:.2f}."
    if out.get("trendline"):
        out["text"].append(out["trendline"])
    return out


def recent_patterns(f, atr_series, look=3):
    out = []
    for i in range(len(f) - look, len(f)):
        for p in patterns_at(f, i, float(atr_series.iloc[i]) if pd.notna(atr_series.iloc[i]) else np.nan):
            out.append({"pattern": p, "candles_ago": len(f) - 1 - i, "time": f.index[i].isoformat(), "bias": BIAS[p], "meaning": EXPLAIN[p]})
    return out
