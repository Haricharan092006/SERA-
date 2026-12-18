"""Market commands by voice. Sentences arrive in English (Telugu, Kannada and Hindi are translated before, by SERA's language layer).

Every order here is a PAPER order: no broker is connected. Each one is read back and placed only after "yes".
"""
import re

from . import later
A = later("analysis")
bt = later("backtesting")
from . import instruments as ins
from . import market_calendar as cal
md = later("market_data")
na = later("news_analysis")
pt = later("paper_trading")
rm = later("risk_management")

TF_WORDS = [
    (r"\b(?:1|one)[ -]?(?:minute|min)s?\b", "1m"), (r"\b(?:3|three)[ -]?(?:minute|min)s?\b", "3m"), (r"\b(?:5|five)[ -]?(?:minute|min)s?\b", "5m"),
    (r"\b(?:15|fifteen)[ -]?(?:minute|min)s?\b", "15m"), (r"\b(?:30|thirty)[ -]?(?:minute|min)s?\b|\bhalf[ -]an?[ -]hour\b", "30m"),
    (r"\b(?:4|four)[ -]?(?:hour|hr)s?\b", "4h"), (r"\b(?:1|one)[ -]?(?:hour|hr)\b|\bhourly\b|\ban hour\b", "1h"), (r"\bweekly\b|\b(?:1|one)[ -]?week\b", "1w"),
    (r"\bdaily\b|\b(?:1|one)[ -]?day\b|\bday candle\b|\bswing\b", "1d"), (r"\bintraday\b", "5m"),
]
MARKET_WORDS = re.compile(r"\b(?:stock|stocks|share|shares|nifty|sensex|market|candle|bullish|bearish|trend|support|resistance|portfolio|position|positions|"
                          r"trade|trading|setup|backtest|forex|usd|inr|eur|gbp|jpy|rupee|dollar|fundamentals|p ?e ratio|kill switch|paper)\b")


NOT_MARKET = re.compile(r"\b(?:email|e-mail|mail|message|messages|file|files|document|code|image|photo|picture|screen|text|video|chat|page|website|essay|resume|data set|dataset)\b")


def _known(name):
    """An instrument from SERA's own lists only (no guessing of symbols), else None."""
    try:
        inst = ins.resolve(_strip(name))
    except ins.Unclear:
        return None
    return None if any("taken as spoken" in n for n in inst.notes) else inst


def timeframe(text):
    for pattern, tf in TF_WORDS:
        if re.search(pattern, text):
            return tf, re.sub(pattern, " ", text)
    return None, text


def _strip(text):
    text = re.sub(r"\b(?:on|in|for|of|at|using|with)?\s*(?:the\s+)?(?:timeframe|time frame|chart|candles?|candle chart)\b", " ", text)
    text = re.sub(r"^(?:the |a |an )|\b(?:please|now|today's|todays|today|right now|currently|stock|share|price)\b", " ", text)
    return re.sub(r"\s+", " ", text).strip(" ,.?")


class MarketVoice:
    def __init__(self, speak, ask, said_yes, show=None, publish=None, report=print):
        self.speak, self.ask, self.said_yes, self.show, self.publish, self.report = speak, ask, said_yes, show or (lambda text: None), publish or (lambda kind, data: None), report
        self.instrument, self.result, self.timeframe = None, None, "1d"
        self.pending = None

    # -------------------------------------------------- understanding
    def handle(self, command):
        """True when this was a market command (handled, also when it failed)."""
        c = command.lower().strip(" .?!")
        try:
            return self._route(c)
        except md.DataUnavailable as error:
            self.speak(f"I could not get market data. {error}")
            return True
        except ins.Unclear as unclear:
            return self._unclear(unclear, c)

    def _route(self, c):
        tf, rest = timeframe(c)
        if re.search(r"\b(?:kill switch on|activate (?:the )?kill switch|stop all (?:new )?(?:paper )?trad(?:es|ing)|turn on (?:the )?kill switch)\b", c):
            rm.save({"kill_switch": True})
            self.speak("Kill switch is on. No new paper orders will be placed.")
            return True
        if re.search(r"\b(?:kill switch off|deactivate (?:the )?kill switch|turn off (?:the )?kill switch|resume (?:paper )?trading)\b", c):
            rm.save({"kill_switch": False})
            self.speak("Kill switch is off. New paper orders are allowed again, within your risk limits.")
            return True
        if self.pending and re.fullmatch(r"(?:cancel|don't|do not|no)(?: (?:this|that|the))?(?: (?:paper )?order| trade)?", c):
            self.pending = None
            self.speak("The order is cancelled. Nothing was placed.")
            return True
        if re.search(r"\b(?:show|tell|what(?:'s| is| are)?|read)\b.*\b(?:my )?(?:portfolio|open positions|positions|trading balance|paper balance|balance|paper account|trade history|closed trades)\b", c) or c in ("portfolio", "my portfolio", "open positions"):
            return self._portfolio()
        m = re.search(r"\b(?:exit|close|square off)\b(?: (?:this|my|the|all))*(?: paper)? (?:position|positions|trade)s?(?: (?:in|of|on|for) (?P<x>.+))?$", c)
        if m:
            return self._close(m.group("x"))
        m = re.match(r"(?:paper )?(?P<side>buy|sell)(?: (?P<qty>\d+))?(?: shares?| units?)?(?: of)? (?P<x>.+?)(?: (?:in|on|with) paper(?: trading)?)?$", c)
        if m and ("paper" in c or m.group("qty")):
            return self._order(m.group("side"), int(m.group("qty") or 0), m.group("x"))
        if re.search(r"\b(?:paper trade|take|place) (?:this|the) (?:setup|trade)\b", c):
            return self._order_setup()
        if re.search(r"\b(?:calculate|show|explain|what is)\b.*\b(?:risk|trading setup|trade setup|setup)\b", c) and not re.search(r"\b(?:of|for) (?!this|the setup|it)\w", c):
            return self._setup_only()
        m = re.match(r"(?:compare) (?P<a>.+?) (?:and|with|vs|versus|to) (?P<b>.+)$", _strip(rest))
        if m:
            return self._compare(m.group("a"), m.group("b"), tf)
        if re.search(r"\b(?:market overview|how is the market|how's the market|market today|top gainers|top losers|most active|market breadth|sector performance|show the market)\b", c):
            return self._overview()
        if re.search(r"\b(?:strongest|strong bullish momentum|best performing|top momentum)\b.*\bstocks?\b|\bstocks? with strong\b", c):
            return self._strongest()
        m = re.match(r"backtest(?: (?:the|a))?(?: (?P<s>moving average|ma crossover|ma cross|rsi|macd|bollinger|breakout|candlestick|candle|combined|ml|machine learning))?(?: strategy| crossover)?(?: (?:on|for|of) (?P<x>.+))?$", _strip(rest))
        if m:
            return self._backtest(m.group("s"), m.group("x"), tf)
        m = re.search(r"\b(?:fundamentals|financials|company details|p ?e ratio|valuation|company information)\b(?: (?:of|for))? (?P<x>.+)$", c)
        if m:
            return self._fundamentals(_strip(m.group("x")))
        m = re.search(r"\bnews (?:about|of|for|on) (?P<x>.+)$", c)
        if m:
            return self._news(_strip(m.group("x")))
        m = re.search(r"\bwhy (?:is|are) (?P<x>.+?) (?P<d>falling|rising|going down|going up|down|up|dropping|crashing)\b", c)
        if m:
            return self._why(m.group("x"), m.group("d"), tf)
        predict = re.search(r"\b(?:predict|prediction|forecast|next candle|bullish (?:and|or) bearish probabilit|probabilit)", c)
        if predict:
            m = re.search(r"\b(?:of|for|on) (?P<x>.+)$", _strip(rest))
            name = m.group("x") if m else None
            if name:
                name = re.sub(r"^(?:the )?(?:next )?(?:candle|prediction)s?(?: of| for)? ", "", name)
            return self._analyse(name, tf, mode="predict")
        m = re.search(r"\b(?:support and resistance|support & resistance|support levels?|resistance levels?)\b(?: (?:for|of|on))?(?: (?P<x>.+))?$", _strip(rest))
        if m:
            return self._analyse(m.group("x"), tf, mode="levels")
        m = re.match(r"(?:is|are) (?P<x>.+?) (?:bullish|bearish|going up|going down)(?: or (?:bullish|bearish|down|up))?$", _strip(rest))
        if m:
            return self._analyse(m.group("x"), tf, mode="trend")
        m = re.match(r"(?:show|what is|what's|tell me|how is|how's)?(?: me)?(?: the)? ?(?P<x>.+?)(?:'s)? trend(?: (?:of|for) (?P<y>.+))?$", _strip(rest))
        if m and (m.group("y") or m.group("x")):
            return self._analyse(m.group("y") or m.group("x"), tf or "1d", mode="trend")
        m = re.match(r"(?:analy[sz]e|analysis of|technical analysis(?: of)?|check|scan|study)(?: the)?(?: stock| share| forex| currency| pair| index)? (?P<x>.+)$", _strip(rest))
        if m and NOT_MARKET.search(m.group("x")):
            return False
        if m and (m.group(0).startswith(("check ", "scan ", "study ")) and not _known(m.group("x"))):
            return False
        if m:
            return self._analyse(m.group("x"), tf, mode="full")
        m = re.match(r"(?:what is|what's|tell me)?(?: the)? ?(?:share price|stock price|price|rate|quote|value|exchange rate) (?:of )?(?P<x>.+)$", c)
        if m and _known(m.group("x")):
            return self._quote(_known(m.group("x")))
        return False

    def _unclear(self, unclear, command):
        if not unclear.choices:
            self.speak(f"I could not find a listed instrument called {unclear.name}. Please say the company name or the NSE symbol.")
            return True
        options = ", ".join(unclear.choices[:-1]) + " or " + unclear.choices[-1] if len(unclear.choices) > 1 else unclear.choices[0]
        answer = (self.ask(f"Which one do you mean: {options}?") or "").lower()
        for choice in unclear.choices:
            code = re.sub(r".*\((.+)\)$", r"\1", choice)
            if code.lower() in answer.replace(" ", "") or choice.lower().split(" (")[0] in answer:
                return self.handle(command.replace(unclear.name.lower(), code.lower()))
        self.speak("I did not understand which one. Please say the full name or the NSE symbol.")
        return True

    def _instrument(self, name):
        name = _strip(name or "")
        if not name or re.fullmatch(r"(?:it|this|that|this stock|the stock|same|same one|this pair)", name):
            if not self.instrument:
                self.speak("Which stock, index or currency pair do you mean?")
                return None
            return self.instrument
        return A.resolve(name)

    # -------------------------------------------------- actions
    def _analyse(self, name, tf, mode):
        inst = self._instrument(name)
        if inst is None:
            return True
        tf = tf or (self.timeframe if inst == self.instrument else "1d")
        if mode == "predict" and tf == "1d" and not name and self.timeframe:
            tf = self.timeframe
        first = mode in ("predict", "full")
        self.speak(f"Analysing {inst.name} on {md.NAMES[tf]} candles." + (" The first prediction for a chart takes up to a minute." if first else ""))
        r = A.analyse(inst, tf, predict=mode in ("predict", "full", "trend"), report=self.report)
        self.instrument, self.result, self.timeframe = inst, r, tf
        self.publish("analysis", r)
        self.show(summary_text(r))
        if mode == "predict":
            self.speak(say_prediction(r))
        elif mode == "levels":
            self.speak(say_levels(r))
        elif mode == "trend":
            self.speak(say_trend(r))
        else:
            self.speak(say_analysis(r))
        return True

    def _quote(self, inst):
        q = A.data().quote(inst)
        self.instrument = inst
        self.publish("quote", q)
        self.speak(say_quote(q))
        return True

    def _compare(self, a, b, tf):
        first, second = A.resolve(_strip(a)), A.resolve(_strip(b))
        tf = tf or "1d"
        self.speak(f"Comparing {first.name} and {second.name} on {md.NAMES[tf]} candles.")
        ra, rb = A.analyse(first, tf, predict=False, report=self.report), A.analyse(second, tf, predict=False, report=self.report)
        self.publish("compare", {"a": ra, "b": rb})
        parts = []
        for r in (ra, rb):
            q = r.get("quote") or {}
            change = f", {q['change_pct']:+.2f} percent today" if q.get("change_pct") is not None else ""
            parts.append(f"{r['name']}: trend {r['trend']}, RSI {r['indicators'].get('rsi')}{change}")
        self.speak(". ".join(parts) + f". Data: {ra['source']}, {ra['quality']}.")
        self.instrument, self.result = second, rb
        return True

    def _why(self, name, direction, tf):
        inst = self._instrument(name)
        if inst is None:
            return True
        r = A.analyse(inst, tf or "1d", predict=False, report=self.report)
        self.instrument, self.result = inst, r
        news = na.news(A.data().provider(md.YahooProvider), inst)
        r["news"] = news
        self.publish("analysis", r)
        technical = [t for g, t, s in r["evidence"] if (s < 0 if direction in ("falling", "going down", "down", "dropping", "crashing") else s > 0)][:3]
        text = f"Technical evidence for {inst.name}: " + (" ".join(technical) if technical else "no strong signal in the indicators.")
        if news:
            text += f" Latest headline from {news[0]['publisher']}: {news[0]['title']}. Headlines are not verified causes, only possible reasons."
        else:
            text += " I found no recent news for it."
        self.speak(text)
        return True

    def _overview(self):
        self.speak("Getting the market overview.")
        o = A.overview(report=self.report)
        self.publish("overview", o)
        parts = [f"{i['name']} {i['price']:,.2f}, {i['change_pct']:+.2f} percent" for i in o["indices"][:3] if i.get("change_pct") is not None]
        text = (". ".join(parts) + ". ") if parts else "Index data is not available. "
        if o.get("breadth"):
            b = o["breadth"]
            text += f"In SERA's NIFTY 50 list {b['advancing']} stocks rose and {b['declining']} fell. "
        if o.get("gainers"):
            text += f"Top gainer {o['gainers'][0]['symbol']} {o['gainers'][0]['change_pct']:+.2f} percent, top loser {o['losers'][0]['symbol']} {o['losers'][0]['change_pct']:+.2f} percent. "
        self.speak(text + o["session"] + " Data from Yahoo Finance, may be delayed.")
        return True

    def _strongest(self):
        self.speak("Scanning the NIFTY 50 list for strong upward momentum on daily candles.")
        found = A.strongest(report=self.report)
        self.publish("strongest", found)
        if not found:
            self.speak("No stock in the list meets all momentum conditions right now.")
        else:
            self.speak("Strongest momentum: " + ", ".join(f"{x['symbol']} up {x['change_20d_pct']:.1f} percent in 20 days, RSI {x['rsi']}" for x in found) +
                       ". This is a technical screen, not a recommendation.")
        return True

    def _fundamentals(self, name):
        inst = self._instrument(name)
        if inst is None:
            return True
        data = na.fundamentals(A.data().provider(md.YahooProvider), inst)
        self.publish("fundamentals", {"name": inst.name, **data})
        if not data["available"]:
            self.speak(data["reason"])
            return True
        wanted = {"P/E (trailing)", "P/B", "ROE", "EPS (trailing)", "Debt to equity", "Dividend yield", "Market capitalisation"}
        self.speak(f"{inst.name}, from {data['source'].split('(')[0].strip()}: " + ". ".join(f"{l} {v}" for l, v in data["figures"] if l in wanted) + ".")
        return True

    def _news(self, name):
        inst = self._instrument(name)
        if inst is None:
            return True
        items = na.news(A.data().provider(md.YahooProvider), inst)
        self.publish("news", {"name": inst.name, "items": items})
        if not items:
            self.speak(f"I found no recent news for {inst.name}.")
        else:
            self.speak(" ".join(f"{i['publisher']}: {i['title']}." for i in items[:3]))
        return True

    def _backtest(self, strategy, name, tf):
        inst = self._instrument(name)
        if inst is None:
            return True
        key = {"moving average": "ma_cross", "ma crossover": "ma_cross", "ma cross": "ma_cross", "rsi": "rsi", "macd": "macd", "bollinger": "bollinger", "breakout": "breakout",
               "candlestick": "candles", "candle": "candles", "combined": "combined", "ml": "combined", "machine learning": "combined"}.get(strategy or "", "ma_cross")
        tf = tf or "1d"
        self.speak(f"Backtesting {bt.STRATEGIES[key]} on {inst.name}, {md.NAMES[tf]} candles.")
        frame = A.data().candles(inst, tf).frame
        r = bt.run(frame, key, md.TIMEFRAMES[tf][2] < 1440)
        r["instrument"] = inst.name
        self.publish("backtest", r)
        a, o = r["all"], r["out_of_sample"]
        if not a["trades"]:
            self.speak("The strategy made no trades in this period.")
            return True
        self.speak(f"{a['trades']} trades, win rate {a['win_rate']} percent, net result {a['net_pnl']:,.0f} rupees on one lakh, maximum drawdown {a['max_drawdown_pct']} percent. "
                   f"In the newest 30 percent of the data, which is out of sample: {o.get('trades', 0)} trades, net {o.get('net_pnl', 0):,.0f} rupees. Past results do not predict future results.")
        return True

    def _portfolio(self):
        acc = self._account()
        self.publish("paper", acc)
        text = f"Paper trading account. Balance {acc['balance']:,.0f} rupees, realised profit or loss {acc['realised']:,.0f}, open positions {len(acc['open'])}"
        if acc["open"]:
            text += ": " + ", ".join(f"{p['side']} {p['qty']} {p['symbol'].replace('.NS', '')} at {p['entry']:,.2f}" + (f", now {p['unrealised']:+,.0f}" if p["unrealised"] is not None else "") for p in acc["open"][:4])
        if acc["trades"]:
            text += f". {acc['trades']} closed trades, win rate {acc['win_rate']} percent"
        self.speak(text + ". This is simulated money.")
        return True

    def _account(self):
        acc = pt.account()
        prices = {}
        for p in acc["open"]:
            try:
                inst = ins.Instrument(p["symbol"], p["name"], "NSE", "forex" if "=" in p["symbol"] else "stock")
                c = A.data().candles(inst, "5m")
                pt.update({p["symbol"]: c.frame})
                prices[p["symbol"]] = float(c.frame["Close"].iloc[-1])
            except md.DataUnavailable:
                pass
        return pt.account(prices)

    def _order(self, side, qty, name):
        inst = A.resolve(_strip(name))
        r = self.result if self.result and self.instrument and self.instrument.symbol == inst.symbol else A.analyse(inst, self.timeframe or "1d", predict=False, report=self.report)
        self.instrument, self.result = inst, r
        price, atr = r["price"], r["atr"]
        stop = round(price - 1.5 * atr, 2) if side == "buy" else round(price + 1.5 * atr, 2)
        target = round(price + 3 * atr, 2) if side == "buy" else round(price - 3 * atr, 2)
        if not qty:
            qty, _ = rm.position_size(price, stop)
        return self._confirm(inst, side, qty, price, stop, target, r, "voice order")

    def _order_setup(self):
        s = (self.result or {}).get("setup")
        if not s or s.get("kind") == "No trade":
            self.speak("There is no active trading setup. Ask me to analyse an instrument first.")
            return True
        side = "buy" if s["direction"] == "bullish" else "sell"
        return self._confirm(self.instrument, side, s["quantity"], self.result["price"], s["stop"], s["target1"], self.result, "SERA setup")

    def _confirm(self, inst, side, qty, price, stop, target, r, source):
        cost = rm.charges(price, qty, side) if inst.kind != "forex" else 0
        loss = abs(price - stop) * qty
        order = {"symbol": inst.symbol, "name": inst.name, "side": side, "qty": qty, "price": price, "stop": stop, "target": target}
        self.pending = dict(order)
        self.publish("order", {**order, "label": pt.LABEL, "est_charges": cost, "max_loss": loss, "quality": r["quality"], "exchange": inst.exchange})
        question = (f"Paper trade, simulated: {side} {qty} {inst.name} on {inst.exchange}, market order at about {price:,.2f}, stop loss {stop:,.2f}, target {target:,.2f}. "
                    f"Estimated charges {cost:,.0f} rupees. Planned maximum loss about {loss:,.0f} rupees; a real loss can be larger if the price gaps. "
                    f"The price is {r['quality']}. Shall I place this paper trade?")
        answer = self.ask(question)
        if self.pending != order:
            self.speak("The order changed while I was asking, so I placed nothing.")
            return True
        self.pending = None
        if not self.said_yes(answer):
            self.speak("Okay, no order was placed.")
            return True
        trade, why = pt.place(inst.symbol, inst.name, side, qty, price, stop, target, intraday=True, source=source, session_open=cal.session()["open"], kind=inst.kind)
        if why:
            self.speak("I did not place it: " + " ".join(why))
        else:
            self.speak(f"Paper trade number {trade} is open. No real order was sent.")
            self.publish("paper", self._account())
        return True

    def _close(self, name):
        acc = pt.account()
        targets = acc["open"]
        if name and not re.fullmatch(r"(?:all|everything|them)", name.strip()):
            try:
                inst = A.resolve(_strip(name))
                targets = [p for p in targets if p["symbol"] == inst.symbol]
            except ins.Unclear:
                targets = []
        elif not name and self.instrument:
            same = [p for p in targets if p["symbol"] == self.instrument.symbol]
            targets = same or targets[-1:]
        if not targets:
            self.speak("There is no matching open paper position.")
            return True
        names = ", ".join(f"{p['side']} {p['qty']} {p['symbol'].replace('.NS', '')}" for p in targets)
        if not self.said_yes(self.ask(f"Close the paper position {names} at the latest price?")):
            self.speak("Okay, the positions stay open.")
            return True
        results = []
        for p in targets:
            inst = ins.Instrument(p["symbol"], p["name"], "NSE", "forex" if "=" in p["symbol"] else "stock")
            price = float(A.data().candles(inst, "5m", fresh=True).frame["Close"].iloc[-1])
            results.append(pt.close(p["id"], price))
        self.speak(f"Closed. Profit or loss: {', '.join(f'{x:+,.0f}' for x in results if x is not None)} rupees, simulated.")
        self.publish("paper", self._account())
        return True

    def _setup_only(self):
        if not self.result:
            self.speak("Ask me to analyse an instrument first, then I can explain the setup and its risk.")
            return True
        self.speak(say_setup(self.result))
        return True


# ============================================================ sentences
def _money(x):
    return f"{x:,.2f}"


def say_quote(q):
    if q.get("error"):
        return q["error"]
    text = f"{q['name']} is at {_money(q['price'])}"
    if q.get("change_pct") is not None:
        text += f", {'up' if q['change'] >= 0 else 'down'} {abs(q['change_pct']):.2f} percent from the previous close of {_money(q['prev_close'])}"
    return text + f". Source {q['source']}, {q['quality']}."


def say_trend(r):
    return (f"{r['name']} on {r['timeframe_name']} candles: the trend is {r['trend']}. RSI {r['indicators'].get('rsi')}. "
            + (" ".join(t for g, t, s in r["evidence"] if g == "structure")[:300]) + f" Data: {r['source']}, {r['quality']}.")


def say_levels(r):
    sup = ", ".join(_money(a) for a, _ in r["support"]) or "none found"
    res = ", ".join(_money(a) for a, _ in r["resistance"]) or "none found"
    return f"{r['name']}, {r['timeframe_name']}: support near {sup}. Resistance near {res}. Last price {_money(r['price'])}."


def say_prediction(r):
    p = r.get("prediction") or {}
    if p.get("status") in (None, "unavailable"):
        return p.get("message", "No prediction is available.")
    t = p["test"]
    perf = (f" On {t['samples']} unseen past candles this model was right {t['accuracy'] * 100:.0f} percent of the time, "
            f"against {p['baseline_test']['accuracy'] * 100:.0f} percent for always guessing the most common class.")
    if p["status"] != "ok":
        return f"Next {r['timeframe_name']} candle of {r['name']}: {p['message']}" + perf
    return (f"Next {r['timeframe_name']} candle of {r['name']}: bullish {p['bullish'] * 100:.0f} percent, bearish {p['bearish'] * 100:.0f} percent, "
            f"neutral {p['neutral'] * 100:.0f} percent. {p['message']} Confidence is {p['confidence']}." + perf +
            " This is a probability, not a certainty.")


def say_setup(r):
    s = r["setup"]
    if s["kind"] == "No trade":
        return f"No trade setup for {r['name']}. {s['why']}"
    return (f"{s['kind']} on {r['name']}, {r['timeframe_name']}. Entry {s['entry_zone'][0]:,.2f} to {s['entry_zone'][1]:,.2f}, stop loss {s['stop']:,.2f}, "
            f"target one {s['target1']:,.2f}, target two {s['target2']:,.2f}, reward to risk {s['reward_risk']}. With your risk settings: {s['quantity']} units, "
            f"planned maximum loss {s['max_loss']:,.0f} rupees, estimated charges {s['est_charges']:,.0f} rupees. Confidence: {s['confidence']}. {s['invalidation']} {s['why']}")


def say_analysis(r):
    q = r.get("quote") or {}
    text = f"{r['name']}, {r['exchange']}."
    if q.get("price") is not None:
        text += f" Last price {_money(q['price'])}"
        if q.get("change_pct") is not None:
            text += f", {q['change_pct']:+.2f} percent today"
        text += "."
    text += f" On {r['timeframe_name']} candles the trend is {r['trend']}."
    ind = r["indicators"]
    if ind.get("rsi") is not None:
        text += f" RSI {ind['rsi']}."
    text += " " + say_levels(r).split(": ", 1)[1]
    p = r.get("prediction") or {}
    if p.get("status") == "ok":
        text += f" Next candle: bullish {p['bullish'] * 100:.0f} percent, bearish {p['bearish'] * 100:.0f} percent."
    elif p.get("status") in ("no edge", "uncertain"):
        text += " Next candle: insufficient confidence, no clear direction."
    s = r["setup"]
    text += f" Setup: {s['kind']}." if s["kind"] != "No trade" else " Setup: no trade."
    return text + f" Data: {r['source']}, {r['quality']}. The details are on the market dashboard."


def summary_text(r):
    return say_analysis(r)
