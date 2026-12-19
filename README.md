# Models

SERA uses pretrained AI models. Most of them run in the cloud through the Groq API, so nothing has to be downloaded for them.

| Model | Purpose | Where it runs | Code |
|---|---|---|---|
| `openai/gpt-oss-120b` | Conversation, translation of Telugu/Kannada/Hindi commands, writing emails and messages | Groq API | `backend/model.py` |
| `whisper-large-v3-turbo` | Speech to text (short answers, Indian languages) | Groq API | `backend/model.py`, `backend/audio_processing.py` |
| Google Speech Recognition | Speech to text for commands | Google (free web API) | `backend/sera_assistant.py` |
| Vosk `vosk-model-small-en-in-0.4` | Offline English speech recognition (fallback) | Your computer: **this folder** | `backend/sera_assistant.py` |
| Microsoft Edge neural voices | Text to speech in English, Telugu, Kannada, Hindi | edge-tts | `backend/sera_language.py`, `backend/audio_processing.py` |
| Logistic Regression / Random Forest / Gradient Boosting | Next-candle prediction for stocks and forex | Your computer, trained on real market data | `backend/sera_market/prediction_engine.py` |

## Files stored here

```
models/
├── vosk-model-small-en-in-0.4/   ← optional: download, unzip and put here (offline speech)
└── market/                       ← created automatically: trained prediction models (*.pkl)
```

- **Vosk model**: download `vosk-model-small-en-in-0.4.zip` from <https://alphacephei.com/vosk/models>, unzip it into this folder.
  Without it SERA uses only the online recognisers.
- **Market models** are trained automatically the first time a chart is predicted and retrained when they are old
  (every 12 hours for intraday charts, 72 hours for daily charts).

These files are large or machine-specific, so they are not uploaded to GitHub (see `.gitignore`).
## Screenshots
![SERA dashboard](frontend/dashboard.png)
![SERA Markets](frontend/market.png)
## Screenshots

| Dashboard | SERA Markets |
|---|---|
| ![SERA dashboard](frontend/dashboard.png) | ![SERA Markets](frontend/market.png) |

---
<p align="center">
  <a href="https://sera-ai-puvz.onrender.com"><b>🌐 Live demo: sera-ai-puvz.onrender.com</b></a><br>
  <sub>Free hosting: the first visit after a quiet period can take about a minute to load.</sub>
</p>
