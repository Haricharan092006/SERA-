import yfinance as yf
import pandas as pd
from datetime import datetime

# SERA STOCK NAME AND SYMBOL RECOGNITION

STOCK_SYMBOLS = {
    # INDIAN STOCKS - NSE
    "RELIANCE": "RELIANCE.NS",
    "RELIANCE INDUSTRIES": "RELIANCE.NS",
    "TCS": "TCS.NS",
    "TATA CONSULTANCY SERVICES": "TCS.NS",
    "INFY": "INFY.NS",
    "INFOSYS": "INFY.NS",
    "HDFCBANK": "HDFCBANK.NS",
    "HDFC BANK": "HDFCBANK.NS",
    "ICICIBANK": "ICICIBANK.NS",
    "ICICI BANK": "ICICIBANK.NS",
    "SBIN": "SBIN.NS",
    "SBI": "SBIN.NS",
    "STATE BANK OF INDIA": "SBIN.NS",
    "ITC": "ITC.NS",
    "TATAMOTORS": "TATAMOTORS.NS",
    "TATA MOTORS": "TATAMOTORS.NS",
    "LT": "LT.NS",
    "LARSEN AND TOUBRO": "LT.NS",
    "BHARTIARTL": "BHARTIARTL.NS",
    "BHARTI AIRTEL": "BHARTIARTL.NS",
    "WIPRO": "WIPRO.NS",
    "AXISBANK": "AXISBANK.NS",
    "AXIS BANK": "AXISBANK.NS",
    "MARUTI": "MARUTI.NS",
    "MARUTI SUZUKI": "MARUTI.NS",
    "BAJFINANCE": "BAJFINANCE.NS",
    "BAJAJ FINANCE": "BAJFINANCE.NS",
    "TATASTEEL": "TATASTEEL.NS",
    "TATA STEEL": "TATASTEEL.NS",
    "HINDUNILVR": "HINDUNILVR.NS",
    "HINDUSTAN UNILEVER": "HINDUNILVR.NS",
    "SUNPHARMA": "SUNPHARMA.NS",
    "SUN PHARMA": "SUNPHARMA.NS",
    "ADANIENT": "ADANIENT.NS",
    "ADANI ENTERPRISES": "ADANIENT.NS",
    "KOTAKBANK": "KOTAKBANK.NS",
    "KOTAK BANK": "KOTAKBANK.NS",

    # US STOCKS
    "APPLE": "AAPL",
    "MICROSOFT": "MSFT",
    "TESLA": "TSLA",
    "GOOGLE": "GOOGL",
    "ALPHABET": "GOOGL",
    "AMAZON": "AMZN",
    "NVIDIA": "NVDA",
    "FACEBOOK": "META",
    "META": "META",
    "NETFLIX": "NFLX",
    "AMD": "AMD",
    "INTEL": "INTC",
    "COCA COLA": "KO",
    "COCACOLA": "KO",
    "WALMART": "WMT",
    "DISNEY": "DIS",
    "BERKSHIRE HATHAWAY": "BRK-B",
    "JPMORGAN": "JPM",
    "JPMORGAN CHASE": "JPM",
    "VISA": "V",
    "MASTERCARD": "MA",
    "ORACLE": "ORCL",
    "IBM": "IBM",
    "SALESFORCE": "CRM",
    "UBER": "UBER",
    "PALANTIR": "PLTR",

    # MARKET INDICES
    "NIFTY": "^NSEI",
    "NIFTY50": "^NSEI",
    "NIFTY 50": "^NSEI",
    "NIPPY": "^NSEI",
    "BANKNIFTY": "^NSEBANK",
    "BANK NIFTY": "^NSEBANK",
    "SENSEX": "^BSESN",
    "S&P500": "^GSPC",
    "S&P 500": "^GSPC",
    "SP500": "^GSPC",
    "NASDAQ": "^IXIC",
    "DOW JONES": "^DJI",
}


# =====================================================
# NORMALISE STOCK NAME
# =====================================================

def get_stock_symbol(name):

    original_name = str(name).strip().upper()

    # Remove common speech-command words
    for phrase in [
        "STOCK ANALYSIS OF ",
        "ANALYSE THE STOCK ",
        "ANALYZE THE STOCK ",
        "ANALYSE STOCK ",
        "ANALYZE STOCK ",
        "ANALYSE ",
        "ANALYZE ",
        "CHECK STOCK ",
        "STOCK "
    ]:
        if original_name.startswith(phrase):
            original_name = original_name[len(phrase):].strip()
            break

    # Check company name
    if original_name in STOCK_SYMBOLS:
        return STOCK_SYMBOLS[original_name]

    # Remove spaces for common ticker formats
    cleaned = original_name.replace(" ", "")

    if cleaned in STOCK_SYMBOLS:
        return STOCK_SYMBOLS[cleaned]

    # Preserve explicitly supplied Yahoo Finance symbols
    if cleaned.endswith(".NS") or cleaned.endswith(".BO"):
        return cleaned

    # If the user supplied a ticker not in our mapping,
    # try it directly (examples: AAPL, TSLA, NVDA).
    return cleaned


# =====================================================
# SERA STOCK ANALYSIS
# =====================================================

def analyze_stock(symbol, style="swing"):

    """
    Educational technical stock analysis.

    Supports:
    - Indian NSE and BSE stocks
    - US stocks
    - Major market indices
    - Intraday, swing and long-term analysis

    Does not execute trades or guarantee returns.
    """

    try:

        # ---------------------------------------------
        # 1. RECOGNISE STOCK
        # ---------------------------------------------

        original_name = str(symbol).strip()

        symbol = get_stock_symbol(original_name)

        style = str(style).lower().strip()

        style_aliases = {
            "intraday": "intraday",
            "day": "intraday",
            "swing": "swing",
            "short-term": "swing",
            "short term": "swing",
            "long-term": "long-term",
            "long term": "long-term",
            "investment": "long-term"
        }

        style = style_aliases.get(style, "swing")

        print("[Sera Stocks] Recognised symbol:", symbol)
        print("[Sera Stocks] Trading style:", style)

        # ---------------------------------------------
        # 2. SELECT HISTORICAL DATA PERIOD
        # ---------------------------------------------

        if style == "intraday":
            period = "5d"
            interval = "5m"

        elif style == "long-term":
            period = "5y"
            interval = "1wk"

        else:
            period = "1y"
            interval = "1d"

        # ---------------------------------------------
        # 3. DOWNLOAD MARKET DATA
        # ---------------------------------------------

        print("[Sera Stocks] Downloading market data...")

        stock = yf.Ticker(symbol)

        data = stock.history(
            period=period,
            interval=interval,
            auto_adjust=True,
            timeout=20
        )

        if data.empty:
            return (
                f"No market data was found for {symbol}. "
                "Please check the stock name or symbol."
            )

        data = data.dropna(subset=["Close"]).copy()

        minimum_data = 55 if style != "intraday" else 30

        if len(data) < minimum_data:
            return (
                f"Insufficient historical data for {symbol}. "
                "Please try again later or use another trading style."
            )

        # ---------------------------------------------
        # 4. CALCULATE TECHNICAL INDICATORS
        # ---------------------------------------------

        close = data["Close"]

        # Simple moving averages
        data["SMA20"] = close.rolling(20).mean()
        data["SMA50"] = close.rolling(50).mean()

        # RSI
        change = close.diff()

        gain = change.clip(lower=0)
        loss = -change.clip(upper=0)

        average_gain = gain.ewm(
            alpha=1 / 14,
            min_periods=14,
            adjust=False
        ).mean()

        average_loss = loss.ewm(
            alpha=1 / 14,
            min_periods=14,
            adjust=False
        ).mean()

        rs = average_gain / average_loss.replace(0, float("nan"))

        data["RSI"] = 100 - (100 / (1 + rs))

        # Handle periods with no losses or no gains
        data.loc[
            (average_loss == 0) & (average_gain > 0),
            "RSI"
        ] = 100

        data.loc[
            (average_gain == 0) & (average_loss > 0),
            "RSI"
        ] = 0

        # MACD
        ema12 = close.ewm(span=12, adjust=False).mean()
        ema26 = close.ewm(span=26, adjust=False).mean()

        data["MACD"] = ema12 - ema26

        data["MACD_SIGNAL"] = data["MACD"].ewm(
            span=9,
            adjust=False
        ).mean()

        # ATR
        previous_close = close.shift(1)

        true_range = pd.concat(
            [
                data["High"] - data["Low"],
                (data["High"] - previous_close).abs(),
                (data["Low"] - previous_close).abs()
            ],
            axis=1
        ).max(axis=1)

        data["ATR"] = true_range.rolling(14).mean()

        # Volume average
        data["VOLUME_AVG"] = data["Volume"].rolling(20).mean()

        # ---------------------------------------------
        # 5. GET LATEST VALUES
        # ---------------------------------------------

        latest = data.iloc[-1]

        required = [
            "SMA20",
            "SMA50",
            "RSI",
            "MACD",
            "MACD_SIGNAL",
            "ATR"
        ]

        if any(pd.isna(latest[item]) for item in required):
            return "Insufficient data to calculate all indicators."

        price = float(latest["Close"])
        sma20 = float(latest["SMA20"])
        sma50 = float(latest["SMA50"])
        rsi = float(latest["RSI"])
        macd = float(latest["MACD"])
        macd_signal = float(latest["MACD_SIGNAL"])
        atr = float(latest["ATR"])

        if atr <= 0 or price <= 0:
            return "Invalid market data. Analysis cancelled."

        # ---------------------------------------------
        # 6. DETERMINE CURRENCY
        # ---------------------------------------------

        is_indian = symbol.endswith((".NS", ".BO")) or symbol in [
            "^NSEI", "^NSEBANK", "^BSESN"
        ]

        currency = "₹" if is_indian else "$"

        # ---------------------------------------------
        # 7. ANALYSE MARKET TREND
        # ---------------------------------------------

        score = 0
        reasons = []

        if price > sma20:
            score += 1
            reasons.append("Price is above the 20-period average.")
        else:
            score -= 1
            reasons.append("Price is below the 20-period average.")

        if sma20 > sma50:
            score += 1
            reasons.append("Short-term trend is above long-term trend.")
        else:
            score -= 1
            reasons.append("Short-term trend is below long-term trend.")

        if macd > macd_signal:
            score += 1
            reasons.append("MACD momentum is positive.")
        else:
            score -= 1
            reasons.append("MACD momentum is negative.")

        if rsi > 55:
            score += 1
            reasons.append("RSI indicates positive momentum.")
        elif rsi < 45:
            score -= 1
            reasons.append("RSI indicates weak momentum.")
        else:
            reasons.append("RSI indicates neutral momentum.")

        volume = float(latest["Volume"])
        volume_avg = latest["VOLUME_AVG"]
      
        if pd.notna(volume_avg) and float(volume_avg) > 0:

            previous_price = float(data["Close"].iloc[-2])

            if volume > float(volume_avg) and price > previous_price:
                score += 1
                reasons.append("Volume supports the upward move.")

            elif volume > float(volume_avg) and price < previous_price:
                score -= 1
                reasons.append("Volume supports the downward move.")

        # ---------------------------------------------
        # 8. GENERATE ANALYSIS SIGNAL
        # ---------------------------------------------

        if score >= 3:
            signal = "POTENTIAL BUY"
            trend = "BULLISH"

        elif score <= -3:
            signal = "POTENTIAL SELL"
            trend = "BEARISH"

        else:
            signal = "WAIT"
            trend = "NEUTRAL / MIXED"

        # ---------------------------------------------
        # 9. CALCULATE ILLUSTRATIVE LEVELS
        # ---------------------------------------------

        if signal == "POTENTIAL BUY":

            stop_loss = price - (1.5 * atr)
            target1 = price + (1.5 * atr)
            target2 = price + (3 * atr)

        elif signal == "POTENTIAL SELL":

            stop_loss = price + (1.5 * atr)
            target1 = price - (1.5 * atr)
            target2 = price - (3 * atr)

        else:

            stop_loss = None
            target1 = None
            target2 = None

        # ---------------------------------------------
        # 10. PREPARE REPORT
        # ---------------------------------------------

        timestamp = data.index[-1].strftime("%Y-%m-%d %H:%M")

        report = f"""
SERA STOCK ANALYSIS
================================

Original request: {original_name}
Recognised symbol: {symbol}
Trading style: {style.upper()}

Latest available price: {currency}{price:.2f}
Latest data timestamp: {timestamp}

MARKET TREND: {trend}
SUGGESTED ACTION: {signal}

TECHNICAL INDICATORS
--------------------------------

RSI: {rsi:.2f}
SMA 20: {currency}{sma20:.2f}
SMA 50: {currency}{sma50:.2f}
MACD: {macd:.4f}
MACD Signal: {macd_signal:.4f}
ATR: {atr:.2f}

INDICATOR SCORE: {score} out of 5

ANALYSIS:
"""

        for reason in reasons:
            report += "\n- " + reason

        if stop_loss is not None:

            report += f"""

ILLUSTRATIVE LEVELS
--------------------------------

Potential entry reference: {currency}{price:.2f}
Stop-loss reference: {currency}{stop_loss:.2f}
First target reference: {currency}{target1:.2f}
Second target reference: {currency}{target2:.2f}
"""

        else:

            report += """

No entry recommendation.
Wait for a clearer market setup.
"""

        report += """

IMPORTANT
--------------------------------

This is educational technical analysis,
not a guaranteed prediction or personalised
financial recommendation.

The indicator score is not a probability
of success or a measure of prediction accuracy.

Prices may be delayed. Verify live market
prices before making any investment decision.

Sera does not execute trades.
================================
"""

        print(report)

        return report

    except Exception as error:

        print("[Sera Stock Error]:", repr(error))

        return (
            "Sorry, I could not complete the stock analysis. "
            "Please check your internet connection, market data "
            "availability and stock symbol."
        )
