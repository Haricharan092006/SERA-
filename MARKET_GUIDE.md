# SERA Markets: Indian stock market and forex analysis

An independent module (`sera_market/`) added to SERA. Nothing else in SERA was rebuilt.
It analyses, predicts and paper-trades. **It cannot place real orders.**

> For information and education only. SERA is not a SEBI-registered investment adviser or
> research analyst. Predictions are probabilities from past data and can be wrong.

## 1. Install (once)

```powershell
cd "$HOME\Downloads\Sera_VSCode_Upgrade_4_Email"
python -m pip install yfinance pandas numpy scikit-learn
python test_market.py quick
```

Then start SERA as usual and click the **📈** button on the dashboard (or open `http://127.0.0.1:PORT/market`).

## 2. How it is built

| File | What it does |
|---|---|
| `market_calendar.py` | NSE hours (9:15 am – 3:30 pm IST), pre-open, weekends, 2026 NSE holidays |
| `instruments.py` | Names → symbols: indices, sectors, ~90 stocks, 7 forex pairs, unclear names (e.g. "tata") |
| `market_data.py` | Data providers, timeframes 1m–weekly, data quality label on every price |
| `technical_analysis.py` | SMA/EMA, VWAP, ADX, RSI, MACD, Stochastic, ROC, CCI, Bollinger, ATR, Keltner, HV, OBV, A/D, volume |
| `candlestick_analysis.py` | 14+ candle patterns, support/resistance, swings, breakouts, trendlines |
| `prediction_engine.py` | Next-candle model: bullish / neutral / bearish probabilities |
| `trading_signals.py` | Setups with entry, stop, targets, R:R, size, invalidation and confidence |
| `risk_management.py` | Risk limits, position size, charges, kill switch |
| `paper_trading.py` | Simulated account (SQLite) |
| `backtesting.py` | Strategy backtests with costs, in-sample and out-of-sample |
| `news_analysis.py` | Company facts and news from the provider, with source and date |
| `market_voice_commands.py` | Voice commands (4 languages through SERA's translator) |
| `market_dashboard.py`, `market.html` | The 📈 page and its local API (127.0.0.1 only) |

Changed SERA files: `sera_assistant.py` (market commands come first), `app.py` (adds the page),
`frontend/index.html` (📈 button), `sera_commands.py` (translation examples), `requirements.txt`, `build_installer.ps1`.

Your own data is stored in `sera_market_data\` (paper account, trained models, risk settings). It is never put in a zip.

## 3. Where the data comes from

| Provider | Setup | Label shown |
|---|---|---|
| Yahoo Finance (`yfinance`) | nothing | **delayed** (unofficial; NSE prices are usually about 15 minutes late) or **end of day** |
| Upstox (optional) | free Upstox account → developer app → put `UPSTOX_ACCESS_TOKEN=...` in `.env` (token expires every day) | **live** only when the newest candle is fresh |

If no provider answers, SERA says "No market data" and shows nothing. It never invents a price.
The Upstox provider is written from Upstox's documentation but **has not been tested** with a real token.

## 4. Voice commands

| English | Telugu | Kannada | Hindi |
|---|---|---|---|
| Sera, analyse Reliance | Sera, Reliance స్టాక్‌ను విశ్లేషించు | Sera, Reliance ಷೇರು ವಿಶ್ಲೇಷಿಸು | Sera, Reliance शेयर का विश्लेषण करो |
| Sera, show today's NIFTY trend | Sera, NIFTY ట్రెండ్ ఎలా ఉంది? | Sera, NIFTY ಟ್ರೆಂಡ್ ಹೇಗಿದೆ? | Sera, NIFTY का ट्रेंड कैसा है? |
| Sera, predict the next candle of Bank Nifty | Sera, తదుపరి క్యాండిల్ పెరుగుతుందా తగ్గుతుందా అంచనా వేయి | Sera, ಮುಂದಿನ ಕ್ಯಾಂಡಲ್ ಏರಬಹುದೇ ಅಥವಾ ಇಳಿಯಬಹುದೇ ಎಂದು ಅಂದಾಜಿಸು | Sera, अगली कैंडल ऊपर जाएगी या नीचे, इसका अनुमान लगाओ |

More English commands: "analyse TCS on the 5 minute timeframe", "is Infosys bullish or bearish",
"support and resistance for HDFC Bank", "analyse USD INR", "price of Reliance", "market overview",
"strongest stocks today", "compare TCS and Infosys", "backtest Reliance", "fundamentals of TCS",
"news about Reliance", "why is Reliance falling", "explain the setup", "paper buy 10 Reliance",
"paper trade this setup", "show my portfolio", "close my Reliance position", "kill switch on / off".

Every paper order is read back in full. It is placed only after you say "yes", and only if the order did not change while SERA was asking.

## 5. What the prediction means

* The model learns from past candles only (no future data), chooses between logistic regression,
  random forest, gradient boosting and a simple baseline by walk-forward validation, then is checked
  on the newest 20 % of candles it never saw.
* If it is **not better than the baseline on unseen data**, or the top probability is below 55 %, SERA says:
  **"Insufficient confidence. No clear trading direction."** This is the normal, honest result for most charts.
* The page shows the real test numbers: accuracy vs baseline, log loss, Brier score, ROC-AUC, F1, confusion matrix.

## 6. Paper trading and risk

Starting balance ₹1,00,000 (changeable). Default limits: 1 % risk per trade, 3 % daily loss, 3 open positions,
60 % exposure, R:R at least 1.5, 5 trades a day, market hours only, 10-minute duplicate block, kill switch.
Charges (brokerage, STT, exchange, SEBI, stamp, GST) and 0.05 % slippage are estimates. A stop can fill worse than
its price when the market gaps.

## 7. Forex rules (India)

Indian residents may trade currency only through RBI-authorised persons, RBI-authorised electronic platforms
or recognised exchanges (NSE/BSE currency derivatives, INR pairs and permitted cross pairs). SERA analyses
pairs like EUR/USD but does not recommend or connect to overseas forex/CFD platforms.

## 8. Not included in this version

* **Live broker trading** (Kite/Upstox orders) – deliberately left out until paper trading has been tested.
* Futures & options data (open interest, option chain), economic calendar, quarterly results, ROCE.
* Holiday list for 2027 (NSE has not published it; SERA says so).

## 9. Checking it on your laptop

```powershell
python test_market.py quick     # about 2 minutes
python test_market.py           # full test with real data and model training (5-15 minutes)
python test_market.py forward   # saves predictions; run again later to compare with the real next candles
```

Results go to `market_test_report.csv`. The test uses a separate paper account, so your own one is not touched.

## 10. Test results so far (in the development computer, without internet)

| Check | Result |
|---|---|
| Offline market tests (indicators, no look-ahead, prediction, risk, paper, backtest) | 12 / 12 passed |
| Earlier SERA tests after adding the module | 156 + 117 + 9 + 268 passed |
| Market page in a browser (chart, 17 price fields, confirm box, kill switch, 403 for other sites) | passed |
| Voice routing in 4 languages (translations stubbed) | 15 / 15 |
| **Real market data, real prediction accuracy** | **not yet tested – run `python test_market.py`** |

On random data the model correctly reports "no edge", and all backtested strategies lose money after costs.
