<p align="center">
  <img src="sera_logo_new.png" alt="SERA AI logo" width="140">
</p>

<h1 align="center">SERA AI</h1>
<p align="center"><b>An intelligent multilingual voice assistant for Windows, with computer automation, Gmail, WhatsApp and Indian stock market analysis</b></p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white" alt="Python 3.12">
  <img src="https://img.shields.io/badge/Platform-Windows%2011-0078D6?logo=windows&logoColor=white" alt="Windows 11">
  <img src="https://img.shields.io/badge/AI-Groq-F55036" alt="Groq">
  <img src="https://img.shields.io/badge/Languages-English%20%7C%20Telugu%20%7C%20Kannada%20%7C%20Hindi-8D68FF" alt="Four languages">
  <img src="https://img.shields.io/badge/Web-Flask-000000?logo=flask" alt="Flask">
</p>

---

## Table of contents
1. [About the project](#about-the-project)
2. [Highlights](#highlights)
3. [Features](#features)
4. [How SERA works](#how-sera-works)
5. [Technology stack](#technology-stack)
6. [Project structure](#project-structure)
7. [Installation](#installation)
8. [Configuration](#configuration)
9. [Running SERA](#running-sera)
10. [Voice command examples](#voice-command-examples)
11. [Testing and results](#testing-and-results)
12. [Security and privacy](#security-and-privacy)
13. [Public website (Render)](#public-website-render)
14. [Limitations and future work](#limitations-and-future-work)
15. [Team](#team)
16. [Disclaimer](#disclaimer)

---

## About the project

**SERA AI** is a voice assistant that runs as a desktop application on Windows. You talk to SERA in **English, Telugu, Kannada or Hindi**.
She understands what you want, performs the task on the computer and answers with a natural voice.

SERA combines:
- speech recognition,
- a large language model for understanding and conversation,
- safe, rule-based automation of Windows apps (Chrome, Calculator, WhatsApp Desktop),
- the official Gmail API,
- a stock market and forex analysis module with candlestick charts, technical indicators, a machine-learning next-candle prediction and paper trading.

A live dashboard shows what SERA hears, thinks and does. A public web version lets anyone chat with SERA and use the market page from a browser.

This is a mini project of the **Department of CSE (Data Science), SVIT, AY 2026-27**.

---

## Highlights

| | Highlight |
|---|---|
| 🗣️ | **Four Indian languages**: commands and answers in English, Telugu, Kannada and Hindi, including mixed sentences (e.g. Telugu with English app names) |
| 🎯 | **Accurate speech**: Groq Whisper (`whisper-large-v3-turbo`) speech-to-text, with natural Microsoft Edge neural voices for replies |
| 🖥️ | **Real desktop app**: its own window, an icon next to the clock, the shortcut **Ctrl + Alt + S**, optional start with Windows |
| 🧮 | **Safe automation**: the AI never runs code it invents; numbers, names and amounts are never silently changed, and uncertain commands are asked back |
| ✉️ | **Gmail by voice**: read, search, summarise, reply and write emails with AI, always with a read-back and confirmation before sending |
| 💬 | **WhatsApp Desktop by voice**: messages and calls, with recipient verification and confirmation |
| 📈 | **SERA Markets**: NIFTY, Bank Nifty, sectors, ~90 stocks and forex; 20+ indicators, 14+ candlestick patterns, an honest ML prediction and paper trading |
| 🔒 | **Privacy by design**: secrets only in `.env`, local-only dashboard server, no automatic microphone, no automatic sending, no real-money trading |
| ✅ | **Tested**: hundreds of automated tests plus real-laptop checkers with CSV reports |

---

## Features

### 1. Voice assistant
- Wake by voice or by the microphone button on the dashboard; the microphone never starts without the user's permission.
- Speech-to-text with **Groq Whisper**; conversation with **`openai/gpt-oss-120b`** on Groq.
- Text-to-speech with **Microsoft Edge neural voices** (`edge-tts`), with `gTTS` as a fallback.
- Short-term memory of the conversation and a small personal memory that the user controls.
- General questions, explanations, reminders, time and date, weather and more.

### 2. Four languages
- Commands in Telugu, Kannada and Hindi are translated to a fixed English command form with **strict checks**: if a number, name or operator would change, SERA asks again instead of guessing.
- Answers are spoken in the user's language with a matching voice.

### 3. Computer automation
- **Chrome**: open websites, search, new/close/switch tabs by number, scroll, reload, open the first search result, YouTube.
- **Calculator**: opens the Windows Calculator and types the calculation; uncertain expressions are never executed.
- **Apps and system**: open apps, volume, screenshots, system information.
- Duplicate-safe: SERA does not repeat actions that would create duplicate tabs or operations.

### 4. Gmail (official Gmail API, OAuth 2.0)
- Read the inbox, unread or important mail; search by sender, subject or date; summarise long emails.
- Reply, forward, and **write new emails with AI** in the right tone.
- The full email (recipient, subject, body) is read back and sent **only after the user confirms**.
- Email content is treated as untrusted data, never as instructions to SERA.

### 5. WhatsApp Desktop
- Send messages and start voice/video calls through the WhatsApp Desktop app (`pywinauto`).
- Recipient verification and confirmation before every message and call; incoming calls are never accepted automatically.

### 6. Dashboard and desktop app
- Live dashboard (Flask + HTML/CSS/JS): animated SERA orb (listening / thinking / speaking), conversation panel, CPU, memory and network monitor, module status, settings, light/dark theme.
- Fits one screen without scrolling on laptop displays.
- Desktop shell with `pywebview` and `pystray`: native window, tray icon, global hotkey, power button, one-instance protection.

### 7. SERA Markets (stock market and forex)
- **Instruments**: NIFTY 50, Bank Nifty, Sensex, Nifty Next 50, Midcap, Smallcap, sector indices, India VIX, ~90 NSE/BSE stocks by name, and USD/INR, EUR/INR, GBP/INR, JPY/INR, EUR/USD, GBP/USD, USD/JPY.
- **Data honesty**: every price shows its source and whether it is *live*, *delayed* or *end of day*. If data is missing, SERA says so and never invents a value.
- **Market calendar**: NSE trading hours, pre-open, weekends and 2026 holidays.
- **Technical analysis**: SMA 20/50/100/200, EMA 9/20/50, VWAP, ADX, RSI, MACD, Stochastic, ROC, CCI, Bollinger Bands, ATR, Keltner Channels, historical volatility, OBV, Accumulation/Distribution, volume spikes and relative volume.
- **Price action**: 14+ candlestick patterns, support and resistance zones, swings, trend structure, breakouts and trendlines.
- **Next-candle prediction**: bullish / neutral / bearish probabilities from logistic regression, random forest and gradient boosting, chosen by **walk-forward validation**, calibrated and checked on unseen data against a baseline. If the model has no proven edge, SERA says: *"Insufficient confidence. No clear trading direction."*
- **Trading setups**: entry, stop loss, two targets, reward-to-risk, position size, charges, invalidation and confidence.
- **Risk management**: risk per trade, daily loss limit, maximum positions and exposure, minimum reward-to-risk, duplicate protection and a **kill switch**.
- **Paper trading**: a virtual ₹1,00,000 account with Indian charges (brokerage, STT, exchange, SEBI, stamp duty, GST) and slippage; P&L, win rate, drawdown and profit factor.
- **Backtesting**: MA crossover, RSI, MACD, Bollinger, breakout, candlestick and combined strategies, with costs and in-sample/out-of-sample results.
- **Interactive market page** with a candlestick chart, indicators, prediction metrics (accuracy, log loss, Brier score, ROC-AUC, F1, confusion matrix) and all panels.
- Voice commands for all of this in four languages; every paper order is read back and needs a spoken *"yes"*.

### 8. Public website
- A Flask web app (`sera_web.py`) with SERA chat (typed or spoken in the browser, four languages) and the market page, deployable on **Render**.

---

## How SERA works

```mermaid
flowchart LR
    U([User voice]) --> MIC[Microphone]
    MIC --> STT[Groq Whisper<br/>speech to text]
    STT --> LANG{Language}
    LANG -- Telugu / Kannada / Hindi --> TR[Strict translation<br/>to a command]
    LANG -- English --> ROUTER
    TR --> ROUTER[Command router<br/>sera_assistant.py]
    ROUTER --> MKT[SERA Markets]
    ROUTER --> CMD[Chrome / Calculator<br/>sera_commands.py]
    ROUTER --> WA[WhatsApp Desktop]
    ROUTER --> GM[Gmail API]
    ROUTER --> AI[Groq LLM chat]
    MKT & CMD & WA & GM & AI --> TTS[Edge neural voice]
    TTS --> SPK([Spoken reply])
    ROUTER <--> SRV[Dashboard server<br/>Flask 127.0.0.1]
    SRV <--> UI[Desktop window<br/>pywebview + tray]
```

**Step by step**

1. **Start**: `sera_desktop.py` opens the window and starts `dashboard_server.py` (Flask, only on `127.0.0.1`). The server starts the assistant `sera_assistant.py`.
2. **Listen**: after the user presses the microphone (or enables listening), audio is recorded and sent to Groq Whisper.
3. **Understand**: a non-English sentence is converted into a fixed English command. Local word lists are tried first, then the LLM with strict rules that numbers and names must not change.
4. **Route**: the router tries, in order, the market module, Chrome/Calculator/language commands, WhatsApp, Gmail and system commands. Anything else goes to the AI chat.
5. **Act safely**: actions use fixed, tested code paths. The AI only chooses *which* action; it never writes code. Sending emails, messages, calls and paper orders always needs confirmation.
6. **Answer**: the reply is spoken with an Edge neural voice in the user's language and shown on the dashboard.

**Prediction pipeline (SERA Markets)**

```
Real OHLCV candles → indicators and patterns (past data only, no look-ahead)
→ labels: next candle bullish / neutral (|move| < 0.1 ATR) / bearish
→ chronological split: 80% development (walk-forward, 4 folds) | newest 20% untouched test
→ choose the model with the lowest log loss → calibrate probabilities
→ use it only if it beats the baseline on both validation and test data
→ otherwise: "Insufficient confidence. No clear trading direction."
```

---

## Technology stack

| Area | Technology |
|---|---|
| Language | Python 3.12 |
| Speech to text | Groq Whisper `whisper-large-v3-turbo`, SpeechRecognition, PyAudio, Vosk |
| AI / LLM | Groq `openai/gpt-oss-120b` |
| Text to speech | edge-tts (Microsoft Edge neural voices), gTTS |
| Windows automation | pywinauto, pyautogui, pywin32, comtypes, pycaw, Playwright (Chrome) |
| Email | Gmail API (google-api-python-client, OAuth 2.0) |
| Dashboard | Flask, HTML5, CSS3, JavaScript (Canvas charts) |
| Desktop app | pywebview, pystray, Pillow, Inno Setup installer |
| Market data | yfinance (Yahoo Finance), optional Upstox API |
| Data science / ML | pandas, NumPy, scikit-learn |
| Storage | JSON settings, SQLite (paper trading) |
| Web deployment | Flask + Gunicorn on Render |

---

## Project structure

```
SERA/
├── sera_desktop.py            # Windows app: window, tray icon, hotkey Ctrl+Alt+S
├── dashboard_server.py        # Local Flask server (127.0.0.1) for the dashboard
├── sera_dashboard.html        # Dashboard user interface
├── sera_assistant.py          # The assistant: listening, routing, speaking
├── sera_commands.py           # Chrome, Calculator and language command parser
├── sera_chrome.py             # Chrome control
├── sera_calculator.py         # Windows Calculator control
├── sera_language.py           # Language helpers
├── sera_settings.py           # User settings
├── sera_launcher.py, sera_windows.py
├── sera_stocks.py             # Simple stock prices (older module, fallback)
├── sera_gmail/                # Gmail: auth, read, search, reply, send, AI writer, voice
├── sera_whatsapp_desktop/     # WhatsApp Desktop: window, screen, voice, AI
├── sera_market/               # Stock market and forex module
│   ├── market_calendar.py     #   NSE sessions and holidays
│   ├── instruments.py         #   names → symbols, forex pairs, sectors
│   ├── market_data.py         #   data providers, timeframes, data quality labels
│   ├── technical_analysis.py  #   indicators
│   ├── candlestick_analysis.py#   patterns, support/resistance, structure
│   ├── prediction_engine.py   #   ML next-candle prediction
│   ├── trading_signals.py     #   trading setups
│   ├── risk_management.py     #   risk limits, position size, charges
│   ├── paper_trading.py       #   virtual account (SQLite)
│   ├── backtesting.py         #   strategy backtests
│   ├── news_analysis.py       #   fundamentals and news
│   ├── analysis.py            #   combines everything
│   ├── market_voice_commands.py
│   ├── market_dashboard.py    #   Flask routes
│   └── market.html            #   market page
├── sera_web.py, web/          # Public website (Render)
├── test_*.py                  # Automated tests and real-device checkers
├── *_GUIDE.md                 # Guides for each module
├── requirements.txt
├── Start_Sera.bat, build_installer.ps1, sera_ai.iss
└── .env                       # Your keys (NEVER upload to GitHub)
```

---

## Installation

**Requirements:** Windows 10/11, Python 3.12, a microphone and speakers, Google Chrome, and an internet connection.
WhatsApp Desktop is needed for the WhatsApp features.

```powershell
# 1. Get the code
git clone https://github.com/<your-username>/sera-ai.git
cd sera-ai

# 2. Install the packages
python -m pip install -r requirements.txt
python -m playwright install chromium
```

---

## Configuration

Create a file named **`.env`** in the project folder:

```env
GROQ_API_KEY=your_groq_key_here
# Optional: live market data from Upstox (token expires daily)
# UPSTOX_ACCESS_TOKEN=your_token_here
```

- **Groq key**: free from [console.groq.com](https://console.groq.com).
- **Gmail**: create an OAuth "Desktop app" client in Google Cloud Console, enable the Gmail API, and save the file as `credentials.json` in the project folder. On first use a browser window asks for permission and `token.json` is created. See `GMAIL_GUIDE.md`.

> ⚠️ Never upload `.env`, `credentials.json` or `token.json`. They are listed in `.gitignore`.

---

## Running SERA

```powershell
python sera_desktop.py           # desktop app (recommended)
# or double-click Start_Sera.bat
```

- Press the **microphone button**, or the shortcut **Ctrl + Alt + S** to bring SERA to the front.
- Click **📈** on the dashboard for SERA Markets.
- Closing the window keeps SERA next to the clock (can be changed in Settings).

---

## Voice command examples

| Task | English | Telugu | Kannada | Hindi |
|---|---|---|---|---|
| Open a site | Sera, open YouTube | Sera, YouTube ఓపెన్ చేయి | Sera, YouTube ತೆರೆ | Sera, YouTube खोलो |
| Calculate | Sera, calculate 25 into 4 | Sera, 25 ని 4 తో గుణించు | Sera, 25 ಅನ್ನು 4 ರಿಂದ ಗುಣಿಸು | Sera, 25 गुणा 4 करो |
| Analyse a stock | Sera, analyse Reliance | Sera, Reliance స్టాక్‌ను విశ్లేషించు | Sera, Reliance ಷೇರು ವಿಶ್ಲೇಷಿಸು | Sera, Reliance शेयर का विश्लेषण करो |
| Market trend | Sera, show today's NIFTY trend | Sera, NIFTY ట్రెండ్ ఎలా ఉంది? | Sera, NIFTY ಟ್ರೆಂಡ್ ಹೇಗಿದೆ? | Sera, NIFTY का ट्रेंड कैसा है? |

More examples:
- **Chrome**: "open a new tab", "switch to tab 2", "search for SVIT", "scroll down", "open the first result".
- **Gmail**: "read my unread emails", "summarise the latest email from my professor", "write an email to Rahul about tomorrow's meeting".
- **WhatsApp**: "send a WhatsApp message to Amma saying I will be late", "call Rahul on WhatsApp".
- **Markets**: "predict the next candle of Bank Nifty", "support and resistance for HDFC Bank", "analyse USD INR", "backtest Reliance", "paper buy 10 Reliance", "show my portfolio", "kill switch on".

---

## Testing and results

All results below were measured, not estimated.

| Test | Where | Result |
|---|---|---|
| Calculator commands (4 languages) | Real Windows laptop | **46 / 46** passed |
| Chrome commands | Real Windows laptop | **53 / 55** passed |
| Telugu / Kannada / Hindi voices | Real Windows laptop | **3 / 3** |
| Mixed-language sentences | Real Windows laptop | **6 / 6** |
| Whisper voice understanding | Real Windows laptop | **5 / 5** |
| WhatsApp Desktop checker | Real Windows laptop | **11 / 11** passed |
| SERA Markets with **real market data** (`test_market.py quick`) | Real Windows laptop | **41 / 41** passed |
| Assistant and routing tests | Automated | 156 passed |
| Command parser and checker tests | Automated | 117 passed |
| Gmail and email-writing tests (offline) | Automated | 268 passed |
| Market module tests (indicators, no look-ahead, prediction, risk, paper trading, backtest) | Automated | 12 passed |
| Dashboard and market page (browser tests) | Automated | passed |

Run the checkers yourself:

```powershell
python test_commands.py          # Chrome, Calculator and languages
python test_whatsapp.py          # WhatsApp Desktop
python test_market.py quick      # market module with real data (≈2 min)
python test_market.py            # full: predictions and backtests (5–15 min) → market_test_report.csv
python test_market.py forward    # forward test: predictions checked against later real candles
```

> On random data the prediction engine correctly reports *no edge*, and simple strategies lose money after costs.
> Prediction accuracy on real data is reported by `test_market.py`; SERA never shows an accuracy it has not measured.

---

## Security and privacy

- API keys and tokens live only in `.env` / environment variables; they are never hard-coded, logged, spoken or packaged.
- The dashboard server listens only on `127.0.0.1` and refuses requests from other websites (Host and Origin checks).
- The microphone starts only after the user's permission or an explicit action.
- Emails, WhatsApp messages, calls and paper orders are **always read back and confirmed**. A spoken "yes" confirms only the order that is currently shown.
- Email and web content are treated as data, never as instructions.
- The AI selects actions from a fixed list; it cannot execute code.
- **No real-money trading**: only paper trading is implemented. Live broker orders are deliberately not included.
- Market data is labelled honestly (live / delayed / end of day), and nothing is invented when data is missing.

---

## Public website (Render)

A public version (chat + SERA Markets) is in `sera_web.py` and `web/`.

1. Push the website files to a GitHub repository.
2. On [render.com](https://render.com): **New → Blueprint** → select the repository (uses `render.yaml`).
3. Enter `GROQ_API_KEY` when asked, then deploy.

The website has rate limits, cross-site request protection, a strict Content Security Policy, a separate paper account for every visitor, and an optional password (`SERA_WEB_PASSWORD`).
Laptop-only features (PC control, WhatsApp, Gmail) are not part of the website.

---

## Limitations and future work

**Limitations**
- The desktop features need Windows.
- Free Yahoo Finance data is usually delayed by about 15 minutes.
- Short-term price movements are close to random, so the prediction often reports *no clear direction*.

**Future work**
- Live broker integration (Zerodha Kite / Upstox), only after paper trading has been validated, with confirmation for every order.
- Futures and options data (open interest, option chain) and an economic calendar.
- Offline speech recognition for all four languages.
- More Indian languages, and a mobile companion app.

---

## Team

| Name | USN |
|---|---|
| G Vishnu | 1VA24CD022 |
| Haricharan DB | 1VA24CD028 |
| Mendu Pavan Sai | 1VA24CD052 |
| Soujanya Shivanand Hiremath | 1VA24CD092 |

**Guide:** Prof. Pulukuri Aparna, Assistant Professor, Dept. of CSE (Data Science), SVIT

**Institution:** SVIT · Department of CSE (Data Science) · AY 2026-27

---

## Disclaimer

SERA AI is an academic project. Market analysis and predictions are for **education only**; they are probabilities from past data and can be wrong.
SERA is **not a SEBI-registered investment adviser or research analyst** and does not give investment advice.
Indian residents may trade currency only through RBI-authorised persons, platforms or recognised exchanges.
Answers from the AI can contain mistakes.

<p align="center">Made with ❤️ by the SERA team, SVIT</p>
