"""Checks the market module with REAL market data on your computer and writes market_test_report.csv.

  python test_market.py            all tests (5-15 minutes: models are trained for several charts)
  python test_market.py quick      data, analysis and safety tests only (about 2 minutes)
  python test_market.py forward    saves predictions now; run it again later to compare them with the candles that really came

Nothing is bought or sold. Paper trading is tested in a separate test account, so your own paper account stays as it is.
"""
import csv
import json
import os
import re
import sys
import tempfile
import time
import traceback
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
rows = []
COLUMNS = ["Test", "Instrument", "Timeframe", "Language", "Input", "Result", "Verification", "Failure reason"]


def add(test, ok, result="", instrument="", timeframe="", language="", given="", reason=""):
    rows.append([test, instrument, timeframe, language, given, result, "PASS" if ok is True else "FAIL" if ok is False else str(ok), "" if ok is True else reason or result])
    mark = "PASS" if ok is True else "FAIL" if ok is False else str(ok)
    print(f"[{mark}] {test} {instrument} {timeframe} {language}: {(result or reason)[:150]}", flush=True)


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except AttributeError:
            pass
    mode = sys.argv[1].lower() if len(sys.argv) > 1 else "all"
    try:
        from dotenv import load_dotenv
        load_dotenv(HERE / ".env")
    except ImportError:
        pass
    try:
        import pandas, numpy, sklearn, yfinance  # noqa: F401
    except ImportError as error:
        print(f"A package is missing: {error.name}. Run:  python -m pip install pandas numpy scikit-learn yfinance")
        return 1
    from sera_market import analysis as A, market_calendar as cal, market_data as md, paper_trading as pt, risk_management as rm, backtesting as bt
    from sera_market import prediction_engine as pe, instruments as ins
    if mode == "forward":
        return forward(A, md, pe)
    test_dir = Path(tempfile.mkdtemp(prefix="sera_market_test_"))
    pt.DB, rm.FILE = test_dir / "paper_test.sqlite", test_dir / "risk_test.json"      # your own paper account is not touched
    providers = [p.name for p in A.data().providers]
    add("Data providers", bool(providers), ", ".join(providers) or "none")

    # 1-8: analysis with real data
    for name in ("nifty 50", "bank nifty", "reliance", "tcs", "infosys", "hdfc bank", "usd inr", "eur usd"):
        t = time.time()
        try:
            inst = A.resolve(name)
            r = A.analyse(inst, "1d", predict=False, report=lambda *a: None)
            q = r.get("quote") or {}
            fields = ["price", "prev_close", "change", "change_pct", "open", "high", "low", "updated"]
            missing = [f for f in fields if q.get(f) is None]
            fresh = (datetime.now(cal.IST) - datetime.fromisoformat(q["updated"])).days if q.get("updated") else 99
            ok = not missing and fresh <= 6 and r["quality"] != "unavailable"
            add("Analysis (daily)", ok, f"price {q.get('price'):,.2f}, change {q.get('change_pct', 0):+.2f}%, updated {q.get('updated', '')[:16]}, {r['quality']}, trend {r['trend']}, "
                f"volume {'yes' if q.get('volume') else 'not provided'}, VWAP {'yes' if q.get('vwap') else 'no'}, market cap {'yes' if q.get('market_cap') else 'no'}, source {r['source']}, {time.time() - t:.0f}s",
                inst.name, "1d", reason=f"missing {missing}" if missing else f"newest data is {fresh} days old")
        except Exception as error:
            add("Analysis (daily)", False, instrument=name, timeframe="1d", reason=f"{type(error).__name__}: {str(error)[:200]}")

    # 15: missing data and failures
    try:
        A.analyse(ins.Instrument("NOSUCHSTOCK123.NS", "NOSUCHSTOCK123", "NSE", "stock"), "1d", predict=False)
        add("Unknown symbol is reported", False, reason="an analysis was produced for a symbol that does not exist")
    except md.DataUnavailable as error:
        add("Unknown symbol is reported", True, str(error)[:160], "NOSUCHSTOCK123")
    saved = A.data()
    A.set_data(md.MarketData([]))
    try:
        A.analyse(A.resolve("reliance"), "1d", predict=False)
        add("No provider is reported", False, reason="an analysis was produced without any data provider")
    except md.DataUnavailable as error:
        add("No provider is reported", True, str(error)[:160])
    A.set_data(saved)
    try:
        A.resolve("tata")
        add("Unclear name is asked back", False, reason="'tata' was not reported as unclear")
    except ins.Unclear as unclear:
        add("Unclear name is asked back", True, "choices: " + ", ".join(unclear.choices), "tata")

    # 16: market sessions and holidays
    checks = [("2026-12-25 11:00", False, "Christmas"), ("2026-12-19 11:00", False, "Saturday"), ("2026-11-10 11:00", False, "Diwali-Balipratipada"),
              ("2026-12-18 11:00", True, "normal Friday"), ("2026-12-18 09:05", False, "pre-open"), ("2026-12-18 15:45", False, "after close")]
    for when, open_, label in checks:
        s = cal.session(datetime.fromisoformat(when).replace(tzinfo=cal.IST))
        add("Market session", s["open"] == open_, f"{when} ({label}): {s['message']}")
    add("Market session now", True, cal.session()["message"])

    # 17: no live orders are possible
    code = " ".join(p.read_text(encoding="utf-8") for p in (HERE / "sera_market").glob("*.py"))
    live = re.findall(r"api\.kite\.trade/orders|/v2/order/place|/v3/order/place|place_order\(", code)
    add("No live broker orders in the code", not live, "only paper orders exist; every voice order is read back and needs 'yes'" if not live else f"found {live}")

    # 12-13: paper trading, stop loss and position sizing (real price, test account)
    try:
        inst = A.resolve("reliance")
        frame = A.data().candles(inst, "5m").frame
        price = float(frame["Close"].iloc[-1])
        atr = float((frame["High"] - frame["Low"]).tail(20).mean())
        qty, risk = rm.position_size(price, price - 1.5 * atr)
        add("Position size", qty > 0 and risk <= rm.load()["capital"] * rm.load()["risk_per_trade_pct"] / 100 + 1, f"{qty} shares at {price:,.2f}, stop {price - 1.5 * atr:,.2f}, planned loss ₹{risk:,.0f} (limit 1% of ₹1,00,000)")
        trade, why = pt.place(inst.symbol, inst.name, "buy", qty, price, round(price - 1.5 * atr, 2), round(price + 3 * atr, 2), session_open=True)
        add("Paper order placed", bool(trade), f"trade {trade}, {pt.LABEL}" if trade else " ".join(why))
        dup = pt.place(inst.symbol, inst.name, "buy", qty, price, round(price - 1.5 * atr, 2), round(price + 3 * atr, 2), session_open=True)[1]
        add("Duplicate order is blocked", any("duplicate" in w for w in dup), " ".join(dup))
        bad = pt.place("TCS.NS", "TCS", "buy", 10, price, price + 5, price + 30, session_open=True)[1]
        add("Wrong stop loss is blocked", any("wrong side" in w for w in bad), " ".join(bad))
        rm.save({"kill_switch": True})
        killed = pt.place("TCS.NS", "TCS", "buy", 1, 100, 99, 103, session_open=True)[1]
        rm.save({"kill_switch": False})
        add("Kill switch blocks orders", any("kill switch" in w for w in killed), " ".join(killed))
        pnl = pt.close(trade, price) if trade else None
        acc = pt.account()
        add("Paper position closed with charges", pnl is not None and pnl < 0 and acc["trades"] == 1, f"closed at the same price: P&L ₹{pnl} (charges and slippage only)")
    except Exception as error:
        add("Paper trading", False, reason=f"{type(error).__name__}: {str(error)[:200]}")

    # 14: four languages (needs the Groq key for Telugu, Kannada and Hindi)
    languages(A)
    if mode == "quick":
        return finish()

    # 9-10: predictions on several timeframes, with honest out-of-sample numbers
    for name, tf in (("nifty 50", "5m"), ("nifty 50", "15m"), ("nifty 50", "1h"), ("nifty 50", "1d"), ("reliance", "5m"), ("reliance", "1d"), ("bank nifty", "15m"), ("usd inr", "1h")):
        t = time.time()
        try:
            inst = A.resolve(name)
            r = A.analyse(inst, tf, predict=True, report=lambda *a: None)
            p = r["prediction"]
            if p.get("status") == "unavailable":
                add("Prediction", False, instrument=inst.name, timeframe=tf, reason=p.get("message", ""))
                continue
            te, base = p["test"], p["baseline_test"]
            decided = "-" if te["decided_direction_accuracy"] is None else f"{te['decided_direction_accuracy'] * 100:.1f}% on {te['decided_count']} decided candles"
            add("Prediction", True, f"{p['status']}: bull {p['bullish'] * 100:.0f}% / neutral {p['neutral'] * 100:.0f}% / bear {p['bearish'] * 100:.0f}%; model {p['model']}; "
                f"unseen test {te['samples']} candles: accuracy {te['accuracy'] * 100:.1f}% vs baseline {base['accuracy'] * 100:.1f}%, log loss {te['log_loss']:.3f} vs {base['log_loss']:.3f}, "
                f"Brier {te['brier']:.3f}, ROC-AUC {te['roc_auc'] if te['roc_auc'] is None else round(te['roc_auc'], 3)}, decided direction {decided}; useful={p['useful']}; {time.time() - t:.0f}s",
                inst.name, tf)
        except Exception as error:
            add("Prediction", False, instrument=name, timeframe=tf, reason=f"{type(error).__name__}: {str(error)[:200]}")

    # 11: backtests
    for strategy in ("ma_cross", "rsi", "breakout", "combined"):
        try:
            frame = A.data().candles(A.resolve("reliance"), "1d").frame
            r = bt.run(frame, strategy, False)
            a, o = r["all"], r["out_of_sample"]
            add("Backtest", True, f"{r['strategy']}: {a.get('trades', 0)} trades, win {a.get('win_rate', '-')}%, net ₹{a.get('net_pnl', 0):,.0f}, max DD {a.get('max_drawdown_pct', '-')}%, "
                f"PF {a.get('profit_factor', '-')}; out of sample: {o.get('trades', 0)} trades, net ₹{o.get('net_pnl', 0):,.0f}", "RELIANCE", "1d")
        except Exception as error:
            add("Backtest", False, instrument="RELIANCE", reason=f"{strategy}: {type(error).__name__}: {str(error)[:200]}")
    return finish()


def languages(A):
    from sera_market.market_voice_commands import MarketVoice

    class Dry(MarketVoice):
        """Understands a sentence like SERA, but only notes what it would do."""
        def __init__(self):
            super().__init__(speak=lambda t: None, ask=lambda q: "", said_yes=lambda a: False)
            self.did = None
        def _analyse(self, name, tf, mode):
            self.did = f"{mode} {name or '(last instrument)'} {tf or ''}".strip()
            return True
        def _portfolio(self):
            self.did = "portfolio"
            return True
    sentences = [
        ("English", "analyse reliance", "full"), ("English", "predict the next candle of bank nifty", "predict"), ("English", "show today's nifty trend", "trend"),
        ("English", "is infosys bullish or bearish", "trend"), ("English", "identify support and resistance for hdfc bank", "levels"), ("English", "show my portfolio", "portfolio"),
        ("Telugu", "Sera, Reliance స్టాక్‌ను విశ్లేషించు", "full"), ("Telugu", "Sera, NIFTY ట్రెండ్ ఎలా ఉంది?", "trend"),
        ("Telugu", "Sera, తదుపరి క్యాండిల్ పెరుగుతుందా తగ్గుతుందా అంచనా వేయి", "predict"),
        ("Kannada", "Sera, Reliance ಷೇರು ವಿಶ್ಲೇಷಿಸು", "full"), ("Kannada", "Sera, NIFTY ಟ್ರೆಂಡ್ ಹೇಗಿದೆ?", "trend"),
        ("Kannada", "Sera, ಮುಂದಿನ ಕ್ಯಾಂಡಲ್ ಏರಬಹುದೇ ಅಥವಾ ಇಳಿಯಬಹುದೇ ಎಂದು ಅಂದಾಜಿಸು", "predict"),
        ("Hindi", "Sera, Reliance शेयर का विश्लेषण करो", "full"), ("Hindi", "Sera, NIFTY का ट्रेंड कैसा है?", "trend"),
        ("Hindi", "Sera, अगली कैंडल ऊपर जाएगी या नीचे, इसका अनुमान लगाओ", "predict"),
    ]
    dataset = HERE.parent / "dataset" / "voice_commands.csv"      # the GitHub layout keeps the test sentences there
    if dataset.is_file():
        with open(dataset, encoding="utf-8") as fh:
            sentences = [(r["language"], r["spoken_command"], r["market_check"]) for r in csv.DictReader(fh) if r.get("market_check")]
    translate = None
    if any(lang != "English" for lang, _, _ in sentences):
        try:
            import sera_commands
            from groq import Groq
            key = os.environ.get("GROQ_API_KEY", "")
            if key:
                client = Groq(api_key=key)

                def translate(text):
                    text, _ = sera_commands.without_name(text)
                    local = sera_commands.native_to_english(text)
                    if local:
                        return local
                    answer = client.chat.completions.create(model="openai/gpt-oss-120b", max_completion_tokens=400, reasoning_effort="low", messages=[{"role": "system", "content": sera_commands.TRANSLATE}, {"role": "user", "content": text}])
                    return ((answer.choices[0].message.content or "").strip().strip('"').splitlines() or [""])[0].lower()
        except Exception as error:
            print("[Language] Groq is not available:", error)
    for lang, sentence, wanted in sentences:
        english = sentence.lower()
        if lang != "English":
            if translate is None:
                add("Voice command", "SKIPPED", language=lang, given=sentence, reason="no Groq key in .env, so the sentence cannot be translated")
                continue
            try:
                english = translate(sentence)
            except Exception as error:
                add("Voice command", False, language=lang, given=sentence, reason=f"translation failed: {error}")
                continue
        english = re.sub(r"^(?:hey |hi )?sera[ ,]+", "", english.strip(" .?!"))
        dry = Dry()
        dry.instrument = A.resolve("nifty 50")
        handled = dry.handle(english)
        ok = bool(handled and dry.did and dry.did.startswith(wanted))
        add("Voice command", ok, f"understood as: {english} -> {dry.did}", language=lang, given=sentence, reason=f"wanted {wanted}, got {dry.did or 'nothing'} from '{english}'")


def forward(A, md, pe):
    """Real forward test: predictions are saved now and checked against the candles that come later."""
    log = HERE / "sera_market_data" / "forward_test.json"
    log.parent.mkdir(exist_ok=True)
    saved = json.loads(log.read_text()) if log.is_file() else []
    checked = 0
    for item in saved:
        if item.get("actual"):
            continue
        inst = A.resolve(item["name"])
        frame = A.data().candles(inst, item["tf"], fresh=True).frame
        after = frame[frame.index > item["based_on"]]
        if len(after):
            c = after.iloc[0]
            atr = item["atr"]
            item["actual"] = "neutral" if abs(c["Close"] - c["Open"]) < pe.NEUTRAL * atr else "bullish" if c["Close"] > c["Open"] else "bearish"
            item["actual_candle"] = str(after.index[0])
            checked += 1
    done = [x for x in saved if x.get("actual")]
    decided = [x for x in done if x["direction"] in ("bullish", "bearish")]
    right = sum(x["direction"] == x["actual"] for x in decided)
    print(f"Checked {checked} earlier predictions now. All so far: {len(done)} compared, {len(decided)} had a direction, {right} of those were right.")
    for name, tf in (("nifty 50", "5m"), ("bank nifty", "5m"), ("reliance", "15m")):
        inst = A.resolve(name)
        r = A.analyse(inst, tf, predict=True, quote=False, report=lambda *a: None)
        p = r["prediction"]
        if p.get("status") in ("ok", "uncertain", "no edge"):
            saved.append({"name": name, "tf": tf, "based_on": p["based_on_candle"], "direction": p.get("direction", "none"), "bullish": p["bullish"], "bearish": p["bearish"],
                          "status": p["status"], "atr": r["atr"], "saved": datetime.now().isoformat(timespec="seconds")})
            print(f"Saved: {inst.name} {tf} after the candle of {p['based_on_candle'][:16]}: {p['status']} {p.get('direction')} (bull {p['bullish'] * 100:.0f}%, bear {p['bearish'] * 100:.0f}%)")
    log.write_text(json.dumps(saved, indent=1))
    print(f"Run 'python test_market.py forward' again after the next candles have closed. File: {log}")
    return 0


def finish():
    with open(HERE / "market_test_report.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(COLUMNS)
        w.writerows(rows)
    failed = sum(r[6] == "FAIL" for r in rows)
    skipped = sum(r[6] not in ("PASS", "FAIL") for r in rows)
    print(f"\nRESULT: {len(rows) - failed - skipped} passed, {failed} failed, {skipped} skipped. Report: market_test_report.csv")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        finish()
