"""Next-candle prediction: bullish, bearish or neutral, with probabilities that were tested on unseen data.

Label of candle t: the NEXT candle (t+1). Bullish if close > open, bearish if close < open, neutral if
|close - open| < NEUTRAL x ATR(t). Features at t use candles up to t only.

Models compared: always-the-usual-class baseline, logistic regression, random forest, gradient boosting.
Selection: walk-forward folds on the older 80 % (log loss). Report: the newest 20 %, never used for training or selection.
A model is used only if it beats the baseline on that unseen 20 %. Otherwise: "Insufficient confidence".
"""
import hashlib
import os
import pickle
import time
import warnings
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from . import technical_analysis as ta
from . import candlestick_analysis as ca

NEUTRAL = 0.1            # bodies smaller than 0.1 ATR count as neutral
CLASSES = ["bearish", "neutral", "bullish"]
MIN_ROWS = 400
DECIDE = 0.55            # a direction needs at least this probability, and an edge over the baseline
_BACKEND = Path(__file__).resolve().parent.parent
# GitHub layout (backend/ next to models/): trained models go to models/market; otherwise sera_market_data/models
MODEL_DIR = (_BACKEND.parent / "models" / "market") if (_BACKEND.parent / "models").is_dir() and (_BACKEND.parent / "frontend").is_dir() \
    else _BACKEND / "sera_market_data" / "models"
VERSION = 3


def features(f, intraday):
    """Feature table, one row per candle, each row only from that candle and earlier."""
    c, o, h, l, v = f["Close"], f["Open"], f["High"], f["Low"], f["Volume"]
    a = ta.atr(f)
    x = pd.DataFrame(index=f.index)
    for n in (1, 3, 5, 10):
        x[f"ret{n}"] = c.pct_change(n)
    x["rsi"] = ta.rsi(c) / 100
    m, s, hist = ta.macd(c)
    x["macd_hist"] = hist / a
    x["macd_slope"] = hist.diff() / a
    k, d = ta.stochastic(f)
    x["stoch"] = k / 100
    x["roc"] = ta.roc(c) / 100
    x["cci"] = ta.cci(f) / 200
    adx, pdi, mdi = ta.adx(f)
    x["adx"] = adx / 100
    x["di"] = (pdi - mdi) / 100
    for n in (9, 20, 50):
        x[f"d_ema{n}"] = (c - ta.ema(c, n)) / a
    x["ema20_50"] = (ta.ema(c, 20) - ta.ema(c, 50)) / a
    up, mid, low = ta.bollinger(c)
    x["bb_pos"] = (c - low) / (up - low).replace(0, np.nan)
    x["bb_width"] = (up - low) / mid
    x["atr_pct"] = a / c
    x["atr_change"] = a / a.shift(10) - 1
    rng = (h - l).replace(0, np.nan)
    x["body"] = (c - o) / rng
    x["upper"] = (h - np.maximum(o, c)) / rng
    x["lower"] = (np.minimum(o, c) - l) / rng
    x["body_atr"] = (c - o) / a
    for lag in (1, 2):
        x[f"body_lag{lag}"] = x["body"].shift(lag)
    x["streak"] = np.sign(c - o).rolling(3).sum() / 3
    x["hh20"] = (c - h.rolling(20).max()) / a
    x["ll20"] = (c - l.rolling(20).min()) / a
    if v.fillna(0).sum() > 0:
        vm = v.rolling(20).mean().replace(0, np.nan)
        x["rel_vol"] = np.log1p(v / vm)
        x["obv_slope"] = (ta.obv(f).diff(10)) / (vm * 10)
        if intraday:
            x["d_vwap"] = (c - ta.vwap(f)) / a
    if intraday:
        minute = f.index.hour * 60 + f.index.minute
        x["tod_sin"], x["tod_cos"] = np.sin(2 * np.pi * minute / 1440), np.cos(2 * np.pi * minute / 1440)
        x["first_hour"] = (minute < 10 * 60 + 15).astype(float)
    x["dow"] = f.index.dayofweek / 4
    return x.replace([np.inf, -np.inf], np.nan), a


def labels(f, a):
    """Class of the NEXT candle: 0 bearish, 1 neutral, 2 bullish. The last row has no label."""
    body = (f["Close"] - f["Open"]).shift(-1)
    y = np.where(body.abs() < NEUTRAL * a, 1, np.where(body > 0, 2, 0)).astype(float)
    y[-1] = np.nan
    return pd.Series(y, index=f.index)


def _models():
    from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    if os.environ.get("SERA_LIGHT_MODELS") == "1":       # small cloud servers: only the quick model
        return {"Logistic regression": lambda: make_pipeline(StandardScaler(), LogisticRegression(C=0.3, max_iter=2000))}
    return {
        "Logistic regression": lambda: make_pipeline(StandardScaler(), LogisticRegression(C=0.3, max_iter=2000)),
        "Random forest": lambda: RandomForestClassifier(n_estimators=200, max_depth=6, min_samples_leaf=25, max_features="sqrt", n_jobs=-1, random_state=7),
        "Gradient boosting": lambda: HistGradientBoostingClassifier(max_depth=3, learning_rate=0.05, max_iter=200, min_samples_leaf=40, l2_regularization=1.0, random_state=7),
    }


class Baseline:
    """Always the class frequencies of the training data."""
    def fit(self, X, y):
        counts = np.bincount(y.astype(int), minlength=3) + 1
        self.p = counts / counts.sum()
        self.classes_ = np.arange(3)
        return self

    def predict_proba(self, X):
        return np.tile(self.p, (len(X), 1))


def _full_proba(model, X):
    """Probabilities for all three classes, also when a class was missing in training."""
    p = model.predict_proba(X)
    out = np.zeros((len(X), 3))
    for j, cls in enumerate(model.classes_):
        out[:, int(cls)] = p[:, j]
    return np.clip(out, 1e-6, 1)


def _logloss(y, p):
    return float(-np.mean(np.log(p[np.arange(len(y)), y.astype(int)])))


def _brier(y, p):
    onehot = np.eye(3)[y.astype(int)]
    return float(np.mean(np.sum((p - onehot) ** 2, axis=1)))


def _calibrate(model_factory, X, y):
    """Sigmoid calibration fitted on later folds than the model saw (no shuffling)."""
    from sklearn.calibration import CalibratedClassifierCV
    from sklearn.model_selection import TimeSeriesSplit
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            model = CalibratedClassifierCV(model_factory(), method="sigmoid", cv=TimeSeriesSplit(3))
            model.fit(X, y)
            return model
        except Exception:
            return model_factory().fit(X, y)


def metrics(y, p, decide=DECIDE):
    from sklearn.metrics import accuracy_score, confusion_matrix, precision_recall_fscore_support, roc_auc_score
    pred = p.argmax(1)
    prec, rec, f1, _ = precision_recall_fscore_support(y, pred, labels=[0, 1, 2], zero_division=0)
    out = {"samples": int(len(y)), "accuracy": float(accuracy_score(y, pred)), "log_loss": _logloss(y, p), "brier": _brier(y, p),
           "precision": dict(zip(CLASSES, map(float, prec))), "recall": dict(zip(CLASSES, map(float, rec))), "f1": dict(zip(CLASSES, map(float, f1))),
           "macro_f1": float(np.mean(f1)), "confusion": confusion_matrix(y, pred, labels=[0, 1, 2]).tolist(),
           "class_share": dict(zip(CLASSES, map(float, np.bincount(y.astype(int), minlength=3) / len(y))))}
    try:
        out["roc_auc"] = float(roc_auc_score(y, p, multi_class="ovr", labels=[0, 1, 2]))
    except ValueError:
        out["roc_auc"] = None
    # Direction only: bullish vs bearish on the candles where the model is decided.
    direction = np.where(p[:, 2] >= p[:, 0], 2, 0)
    sure = np.maximum(p[:, 0], p[:, 2]) >= decide
    moving = y != 1
    if (sure & moving).sum():
        out["decided_share"] = float(sure.mean())
        out["decided_direction_accuracy"] = float((direction[sure & moving] == y[sure & moving]).mean())
        out["decided_count"] = int((sure & moving).sum())
    else:
        out["decided_share"], out["decided_direction_accuracy"], out["decided_count"] = float(sure.mean()), None, 0
    return out


def train(f, intraday, timeframe, folds=4, report=print):
    """Compare the models without looking into the future. Returns a dict with the chosen model and honest numbers."""
    X, a = features(f, intraday)
    y = labels(f, a)
    data = pd.concat([X, y.rename("y")], axis=1).dropna()
    if len(data) < MIN_ROWS:
        raise ValueError(f"Only {len(data)} usable candles; at least {MIN_ROWS} are needed to train and test a model.")
    Xv, yv = data.drop(columns="y").to_numpy(), data["y"].to_numpy().astype(int)
    cols = list(data.columns[:-1])
    n = len(data)
    test_start = int(n * 0.8)
    dev_X, dev_y = Xv[:test_start - 1], yv[:test_start - 1]            # one-candle gap: the label of the last dev row is the first test candle
    test_X, test_y = Xv[test_start:], yv[test_start:]
    factories = {"Baseline (class frequencies)": Baseline, **_models()}
    # Walk-forward on the development part: train on the past, validate on the next block.
    edges = np.linspace(int(len(dev_y) * 0.4), len(dev_y), folds + 1).astype(int)
    scores = {name: [] for name in factories}
    for k in range(folds):
        tr_end, va_end = edges[k] - 1, edges[k + 1]
        if len(set(dev_y[:tr_end])) < 2:
            continue
        for name, make in factories.items():
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                model = make().fit(dev_X[:tr_end], dev_y[:tr_end])
            scores[name].append(_logloss(dev_y[edges[k]:va_end], _full_proba(model, dev_X[edges[k]:va_end])))
    validation = {name: float(np.mean(s)) for name, s in scores.items() if s}
    best = min((name for name in validation if not name.startswith("Baseline")), key=validation.get)
    report(f"[Prediction] Walk-forward log loss (lower is better): " + ", ".join(f"{k} {v:.4f}" for k, v in validation.items()) + f". Chosen: {best}.")
    # Final out-of-sample test: fit on all development data, score on the untouched newest 20 %.
    chosen = _calibrate(factories[best], dev_X, dev_y)
    base = Baseline().fit(dev_X, dev_y)
    test = metrics(test_y, _full_proba(chosen, test_X))
    test_base = metrics(test_y, _full_proba(base, test_X))
    beats = test["log_loss"] < test_base["log_loss"] - 0.002 and validation[best] < validation["Baseline (class frequencies)"]
    # The model that is used later learns from all data, with the same settings.
    final = _calibrate(factories[best], Xv[:-1], yv[:-1])
    return {"model": final, "columns": cols, "chosen": best, "validation": validation, "test": test, "baseline_test": test_base, "useful": bool(beats),
            "timeframe": timeframe, "trained_at": datetime.now().isoformat(timespec="seconds"), "rows": n, "test_from": str(data.index[test_start]),
            "test_to": str(data.index[-1]), "neutral_threshold": NEUTRAL, "version": VERSION}


def _path(symbol, timeframe):
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    return MODEL_DIR / f"{hashlib.md5(symbol.encode()).hexdigest()[:10]}_{symbol.replace('^', '').replace('=', '')}_{timeframe}.pkl"


def get_model(symbol, f, intraday, timeframe, max_age_hours=None, report=print):
    """A trained model from disk, or a new one. Intraday models are retrained after 12 hours, others after 3 days."""
    path = _path(symbol, timeframe)
    max_age_hours = max_age_hours or (12 if intraday else 72)
    if path.is_file() and time.time() - path.stat().st_mtime < max_age_hours * 3600:
        try:
            with open(path, "rb") as fh:
                saved = pickle.load(fh)
            if saved.get("version") == VERSION:
                return saved
        except Exception:
            pass
    report(f"[Prediction] Training models for {symbol} {timeframe} on {len(f)} candles...")
    saved = train(f, intraday, timeframe, report=report)
    with open(path, "wb") as fh:
        pickle.dump(saved, fh)
    return saved


def predict(saved, f, intraday):
    """Probabilities for the candle after the last COMPLETED candle in f."""
    X, a = features(f, intraday)
    row = X.iloc[[-1]][saved["columns"]]
    if row.isna().any(axis=1).iloc[0]:
        return {"status": "unavailable", "reason": "Not enough recent candles to compute every feature."}
    p = _full_proba(saved["model"], row.to_numpy())[0]
    bull, neutral, bear = float(p[2]), float(p[1]), float(p[0])
    out = {"bullish": bull, "neutral": neutral, "bearish": bear, "based_on_candle": f.index[-1].isoformat(), "model": saved["chosen"],
           "model_trained": saved["trained_at"], "test": saved["test"], "baseline_test": saved["baseline_test"], "useful": saved["useful"],
           "validation": saved["validation"], "test_period": [saved["test_from"], saved["test_to"]]}
    top = max(bull, bear)
    edge = abs(bull - bear)
    if not saved["useful"]:
        out.update(status="no edge", direction="none", message="Insufficient confidence. No clear trading direction. On unseen past data this model was not better than simply guessing the usual class, so its probabilities are not used for a direction.")
    elif top < DECIDE or edge < 0.1:
        out.update(status="uncertain", direction="none", message="Insufficient confidence. No clear trading direction.")
    else:
        out.update(status="ok", direction="bullish" if bull > bear else "bearish", message=f"The next candle is somewhat more likely to be {'bullish' if bull > bear else 'bearish'}.")
    out["confidence"] = "low" if out["status"] != "ok" else ("moderate" if top < 0.65 else "higher")
    return out


def check_past(f, saved, intraday, last=30):
    """Compare predictions with what actually happened for the last `last` candles (those are inside the training data
    of the saved model, so this only shows how the output looks; the honest score is saved['test'])."""
    X, a = features(f, intraday)
    y = labels(f, a)
    rows = X.iloc[-last - 1:-1][saved["columns"]].dropna()
    p = _full_proba(saved["model"], rows.to_numpy())
    actual = y.loc[rows.index].to_numpy().astype(int)
    return [{"time": str(t), "predicted": CLASSES[int(q.argmax())], "bullish": float(q[2]), "actual": CLASSES[a_]} for t, q, a_ in zip(rows.index, p, actual)]
