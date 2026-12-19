"""Technical indicators. Every value at a candle uses only that candle and earlier ones."""
import numpy as np
import pandas as pd


def sma(s, n):
    return s.rolling(n, min_periods=n).mean()


def ema(s, n):
    return s.ewm(span=n, adjust=False, min_periods=n).mean()


def _wilder(s, n):
    return s.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def true_range(f):
    prev = f["Close"].shift()
    return pd.concat([f["High"] - f["Low"], (f["High"] - prev).abs(), (f["Low"] - prev).abs()], axis=1).max(axis=1)


def atr(f, n=14):
    return _wilder(true_range(f), n)


def rsi(close, n=14):
    change = close.diff()
    gain, loss = _wilder(change.clip(lower=0), n), _wilder(-change.clip(upper=0), n)
    rs = gain / loss.replace(0, np.nan)
    out = 100 - 100 / (1 + rs)
    return out.where(loss != 0, 100.0).where(gain.notna())


def macd(close, fast=12, slow=26, signal=9):
    line = ema(close, fast) - ema(close, slow)
    sig = line.ewm(span=signal, adjust=False, min_periods=signal).mean()
    return line, sig, line - sig


def stochastic(f, n=14, d=3):
    low, high = f["Low"].rolling(n).min(), f["High"].rolling(n).max()
    k = 100 * (f["Close"] - low) / (high - low).replace(0, np.nan)
    return k, k.rolling(d).mean()


def roc(close, n=12):
    return close.pct_change(n) * 100


def cci(f, n=20):
    tp = (f["High"] + f["Low"] + f["Close"]) / 3
    mean = tp.rolling(n).mean()
    dev = tp.rolling(n).apply(lambda x: np.mean(np.abs(x - x.mean())), raw=True)
    return (tp - mean) / (0.015 * dev.replace(0, np.nan))


def adx(f, n=14):
    up, down = f["High"].diff(), -f["Low"].diff()
    plus = pd.Series(np.where((up > down) & (up > 0), up, 0.0), index=f.index)
    minus = pd.Series(np.where((down > up) & (down > 0), down, 0.0), index=f.index)
    tr = _wilder(true_range(f), n)
    pdi, mdi = 100 * _wilder(plus, n) / tr, 100 * _wilder(minus, n) / tr
    dx = 100 * (pdi - mdi).abs() / (pdi + mdi).replace(0, np.nan)
    return _wilder(dx, n), pdi, mdi


def bollinger(close, n=20, k=2):
    mid, sd = sma(close, n), close.rolling(n).std(ddof=0)
    return mid + k * sd, mid, mid - k * sd


def keltner(f, n=20, k=2):
    mid = ema(f["Close"], n)
    width = atr(f, 10) * k
    return mid + width, mid, mid - width


def hist_volatility(close, n=20, per_year=252):
    return np.log(close).diff().rolling(n).std() * np.sqrt(per_year) * 100


def obv(f):
    return (np.sign(f["Close"].diff()).fillna(0) * f["Volume"]).cumsum()


def acc_dist(f):
    rng = (f["High"] - f["Low"]).replace(0, np.nan)
    mfm = ((f["Close"] - f["Low"]) - (f["High"] - f["Close"])) / rng
    return (mfm.fillna(0) * f["Volume"]).cumsum()


def vwap(f):
    """Volume-weighted average price, starting again every day."""
    tp = (f["High"] + f["Low"] + f["Close"]) / 3
    day = f.index.date
    pv = (tp * f["Volume"]).groupby(day).cumsum()
    vol = f["Volume"].groupby(day).cumsum()
    return pv / vol.replace(0, np.nan)


def all_indicators(f, intraday, per_year=252):
    c = f["Close"]
    out = pd.DataFrame(index=f.index)
    for n in (20, 50, 100, 200):
        out[f"sma{n}"] = sma(c, n)
    for n in (9, 20, 50):
        out[f"ema{n}"] = ema(c, n)
    out["adx"], out["plus_di"], out["minus_di"] = adx(f)
    out["rsi"] = rsi(c)
    out["macd"], out["macd_signal"], out["macd_hist"] = macd(c)
    out["stoch_k"], out["stoch_d"] = stochastic(f)
    out["roc"] = roc(c)
    out["cci"] = cci(f)
    out["bb_up"], out["bb_mid"], out["bb_low"] = bollinger(c)
    out["kc_up"], out["kc_mid"], out["kc_low"] = keltner(f)
    out["atr"] = atr(f)
    out["hv"] = hist_volatility(c, per_year=per_year)
    has_volume = f["Volume"].fillna(0).sum() > 0
    if has_volume:
        out["vol_ma"] = sma(f["Volume"], 20)
        out["rel_volume"] = f["Volume"] / out["vol_ma"].replace(0, np.nan)
        out["obv"] = obv(f)
        out["ad"] = acc_dist(f)
        if intraday:
            out["vwap"] = vwap(f)
    return out, has_volume


def describe(f, ind, has_volume):
    """Readable conditions of the last candle. Each item: (group, text, score -2..+2 toward bullish)."""
    last, c = ind.iloc[-1], f["Close"].iloc[-1]
    out = []

    def add(group, text, score):
        out.append((group, text, score))
    above = [n for n in ("ema9", "ema20", "ema50", "sma50", "sma200") if pd.notna(last.get(n)) and c > last[n]]
    below = [n for n in ("ema9", "ema20", "ema50", "sma50", "sma200") if pd.notna(last.get(n)) and c < last[n]]
    names = lambda xs: ", ".join(x.upper().replace("EMA", "EMA ").replace("SMA", "SMA ") for x in xs)
    if pd.notna(last.get("ema20")) and pd.notna(last.get("ema50")):
        if c > last["ema20"] > last["ema50"]:
            add("trend", f"Price is above EMA 20, and EMA 20 is above EMA 50 (rising alignment).", 2)
        elif c < last["ema20"] < last["ema50"]:
            add("trend", f"Price is below EMA 20, and EMA 20 is below EMA 50 (falling alignment).", -2)
        else:
            add("trend", f"Moving averages are mixed. Above: {names(above) or 'none'}. Below: {names(below) or 'none'}.", 0)
    if pd.notna(last.get("sma200")):
        add("trend", f"Price is {'above' if c > last['sma200'] else 'below'} SMA 200 ({last['sma200']:.2f}).", 1 if c > last["sma200"] else -1)
    if pd.notna(last.get("adx")):
        strength = "strong" if last["adx"] >= 25 else "weak" if last["adx"] < 20 else "moderate"
        side = "+DI leads (buyers)" if last["plus_di"] > last["minus_di"] else "-DI leads (sellers)"
        add("trend", f"ADX {last['adx']:.1f}: {strength} trend, {side}.", (1 if last["plus_di"] > last["minus_di"] else -1) * (1 if last["adx"] >= 20 else 0))
    if pd.notna(last.get("rsi")):
        r = last["rsi"]
        state = "overbought (above 70)" if r > 70 else "oversold (below 30)" if r < 30 else "positive momentum (above 50)" if r > 55 else "negative momentum (below 50)" if r < 45 else "neutral (near 50)"
        add("momentum", f"RSI {r:.1f}: {state}.", 1 if 55 < r <= 70 else -1 if 30 <= r < 45 else 0)
    if pd.notna(last.get("macd_hist")):
        prev = ind["macd_hist"].iloc[-2]
        rising = last["macd_hist"] > prev
        side = "above" if last["macd"] > last["macd_signal"] else "below"
        add("momentum", f"MACD is {side} its signal line; the histogram is {'rising' if rising else 'falling'}.", (1 if side == "above" else -1) + (0.5 if rising else -0.5))
    if pd.notna(last.get("stoch_k")):
        add("momentum", f"Stochastic %K {last['stoch_k']:.0f}" + (" (overbought)" if last["stoch_k"] > 80 else " (oversold)" if last["stoch_k"] < 20 else "") + ".", 0)
    if pd.notna(last.get("roc")):
        add("momentum", f"Rate of change (12): {last['roc']:+.2f}%.", 0.5 if last["roc"] > 0 else -0.5)
    if pd.notna(last.get("cci")):
        add("momentum", f"CCI {last['cci']:.0f}" + (" (strong upside)" if last["cci"] > 100 else " (strong downside)" if last["cci"] < -100 else "") + ".", 0)
    if pd.notna(last.get("bb_up")):
        width = (last["bb_up"] - last["bb_low"]) / last["bb_mid"] * 100
        place = "above the upper band" if c > last["bb_up"] else "below the lower band" if c < last["bb_low"] else "inside the bands"
        add("volatility", f"Bollinger Bands: price {place}; band width {width:.2f}%.", 0)
    if pd.notna(last.get("atr")):
        add("volatility", f"ATR (14): {last['atr']:.2f} ({last['atr'] / c * 100:.2f}% of price).", 0)
    if pd.notna(last.get("hv")):
        add("volatility", f"Historical volatility (20, yearly): {last['hv']:.1f}%.", 0)
    if pd.notna(last.get("kc_up")) and pd.notna(last.get("bb_up")):
        if last["bb_up"] < last["kc_up"] and last["bb_low"] > last["kc_low"]:
            add("volatility", "Bollinger Bands are inside the Keltner Channels: volatility is compressed (a squeeze).", 0)
    if has_volume and pd.notna(last.get("rel_volume")):
        rv = last["rel_volume"]
        direction = 1 if f["Close"].iloc[-1] > f["Open"].iloc[-1] else -1
        add("volume", f"Volume is {rv:.2f} times its 20-candle average" + (" (a volume spike)" if rv >= 2 else "") + ".", direction * (1 if rv >= 1.5 else 0))
        slope = ind["obv"].iloc[-1] - ind["obv"].iloc[-10] if len(ind) > 10 else 0
        add("volume", f"OBV is {'rising' if slope > 0 else 'falling'} over the last 10 candles.", 0.5 if slope > 0 else -0.5)
        if "vwap" in ind and pd.notna(last.get("vwap")):
            add("volume", f"Price is {'above' if c > last['vwap'] else 'below'} VWAP ({last['vwap']:.2f}).", 1 if c > last["vwap"] else -1)
    elif not has_volume:
        add("volume", "The provider gives no volume for this instrument, so volume indicators are not used.", 0)
    return out
