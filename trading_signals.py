"""Structured setups from several kinds of evidence. One indicator alone never makes a setup."""
import math

from . import risk_management as rm


def build(analysis, settings=None):
    """analysis: the dict of analysis.analyse(). Returns a setup dict; kind 'No trade' when the evidence does not agree."""
    s = settings or rm.load()
    price, atr = analysis["price"], analysis["atr"]
    groups = {}
    for group, text, score in analysis["evidence"]:
        groups.setdefault(group, []).append((score, text))
    total = {g: sum(x[0] for x in v) for g, v in groups.items()}
    votes = {g: (1 if v > 0.5 else -1 if v < -0.5 else 0) for g, v in total.items() if g in ("trend", "momentum", "volume", "structure", "pattern")}
    pred = analysis.get("prediction") or {}
    model_vote = {"bullish": 1, "bearish": -1}.get(pred.get("direction"), 0) if pred.get("status") == "ok" else 0
    votes["model"] = model_vote
    agree_up = [g for g, v in votes.items() if v > 0]
    agree_down = [g for g, v in votes.items() if v < 0]
    out = {"instrument": analysis["name"], "timeframe": analysis["timeframe_name"], "votes": votes, "price": price}
    direction = 0
    if len(agree_up) >= 3 and not agree_down and votes.get("trend", 0) >= 0:
        direction = 1
    elif len(agree_down) >= 3 and not agree_up and votes.get("trend", 0) <= 0:
        direction = -1
    if direction == 0 or not atr or not math.isfinite(atr):
        out.update(kind="No trade", direction="none",
                   why=f"The evidence does not agree. Bullish: {', '.join(agree_up) or 'none'}. Bearish: {', '.join(agree_down) or 'none'}. "
                       "A setup needs at least three groups on one side and none against it.")
        return out
    support = [lv for lv, _ in analysis["support"]]
    resistance = [lv for lv, _ in analysis["resistance"]]
    br = analysis["structure"].get("breakout")
    reversal = any(p["bias"] == direction and p["candles_ago"] <= 1 for p in analysis["patterns"]) and votes.get("trend", 0) == -direction
    if direction > 0:
        kind = "Breakout (buy)" if br == "up" else "Reversal (buy)" if reversal else "Trend-following buy"
        stop_struct = max([x for x in support if x < price - 0.3 * atr], default=price - 1.5 * atr)
        stop = min(stop_struct - 0.2 * atr, price - 1.0 * atr)
        stop = max(stop, price - 3 * atr)
        risk = price - stop
        t1, t2 = price + 1.5 * risk, price + 2.5 * risk
        blocker = min([x for x in resistance if x > price], default=None)
    else:
        kind = "Breakdown (sell)" if br == "down" else "Reversal (sell)" if reversal else "Trend-following sell"
        stop_struct = min([x for x in resistance if x > price + 0.3 * atr], default=price + 1.5 * atr)
        stop = max(stop_struct + 0.2 * atr, price + 1.0 * atr)
        stop = min(stop, price + 3 * atr)
        risk = stop - price
        t1, t2 = price - 1.5 * risk, price - 2.5 * risk
        blocker = max([x for x in support if x < price], default=None)
    rr = abs(t1 - price) / risk
    if model_vote == direction:
        confidence = "supported by the prediction model, which beat the baseline on unseen data"
    elif pred.get("status") == "ok":
        confidence = "low: the prediction model points the other way"
    else:
        confidence = "technical evidence only: the prediction model shows no proven edge here"
    notes = []
    if blocker and abs(blocker - price) < abs(t1 - price):
        notes.append(f"A {'resistance' if direction > 0 else 'support'} level at {blocker:.2f} lies before target 1, so the move may stall there.")
    qty, max_loss = rm.position_size(price, stop, s)
    cost = rm.charges(price, qty, "buy" if direction > 0 else "sell") + rm.charges(t1, qty, "sell" if direction > 0 else "buy") if qty else 0
    out.update(kind=kind, direction="bullish" if direction > 0 else "bearish",
               entry_zone=[round(price - 0.15 * atr, 2), round(price + 0.15 * atr, 2)], stop=round(stop, 2), target1=round(t1, 2), target2=round(t2, 2),
               reward_risk=round(rr, 2), quantity=qty, max_loss=max_loss, est_charges=round(cost, 2),
               confidence=confidence, invalidation=f"A close {'below' if direction > 0 else 'above'} {stop:.2f} cancels this setup.",
               why=f"Agreeing evidence: {', '.join(agree_up if direction > 0 else agree_down)}. Stop beyond the nearest {'support' if direction > 0 else 'resistance'} and at least one ATR away; targets at 1.5 and 2.5 times the risk.",
               notes=notes + ["Quantity uses your risk settings. The actual loss can be larger than planned when price gaps past the stop."])
    if rr < s["min_reward_risk"]:
        out["kind"], out["direction"] = "No trade", "none"
        out["why"] = f"Reward to risk {rr:.2f} is below your minimum of {s['min_reward_risk']}."
    return out
