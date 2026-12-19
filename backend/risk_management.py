"""Risk limits, position size and cost estimates. Limits block a trade and say why."""
import json
import threading
import math
from pathlib import Path

FILE = Path(__file__).resolve().parent.parent / "sera_market_data" / "risk_settings.json"
VISITOR = threading.local()     # the public website gives every visitor own limits: VISITOR.file


def _file():
    return getattr(VISITOR, "file", None) or FILE
DEFAULTS = {
    "capital": 100000.0, "risk_per_trade_pct": 1.0, "max_daily_loss_pct": 3.0, "max_open_positions": 3, "max_exposure_pct": 60.0,
    "min_reward_risk": 1.5, "max_trades_per_day": 5, "market_hours_only": True, "duplicate_minutes": 10, "kill_switch": False,
    "slippage_pct": 0.05,
}
# Cost assumptions for an Indian discount broker, equity. They change: check your broker's charges page and edit them here.
COSTS = {"brokerage_flat": 20.0, "brokerage_pct": 0.03, "stt_intraday_sell_pct": 0.025, "stt_delivery_pct": 0.1, "exchange_pct": 0.00297,
         "sebi_per_crore": 10.0, "stamp_intraday_buy_pct": 0.003, "stamp_delivery_buy_pct": 0.015, "gst_pct": 18.0}


def load():
    try:
        data = json.loads(_file().read_text())
    except (OSError, ValueError):
        data = {}
    out = dict(DEFAULTS)
    for k, v in data.items():
        if k in DEFAULTS and type(v) in (type(DEFAULTS[k]), int, float) and not isinstance(v, str):
            out[k] = type(DEFAULTS[k])(v)
    return out


def save(changes):
    current = load()
    for k, v in changes.items():
        if k not in DEFAULTS:
            raise ValueError(f"Unknown setting {k}")
        if isinstance(DEFAULTS[k], bool):
            if not isinstance(v, bool):
                raise ValueError(f"{k} must be true or false")
        else:
            v = float(v)
            if not math.isfinite(v) or v < 0 or (k.endswith("_pct") and v > 100):
                raise ValueError(f"{k} has an impossible value")
            v = type(DEFAULTS[k])(v)
        current[k] = v
    _file().parent.mkdir(parents=True, exist_ok=True)
    _file().write_text(json.dumps(current, indent=2))
    return current


def charges(price, qty, side, intraday=True):
    """Estimated charges of ONE side of an equity trade, in rupees."""
    value = price * qty
    c = COSTS
    brokerage = min(c["brokerage_flat"], value * c["brokerage_pct"] / 100) if intraday else 0.0
    stt = value * (c["stt_intraday_sell_pct"] / 100 if side == "sell" else 0) if intraday else value * c["stt_delivery_pct"] / 100
    exchange = value * c["exchange_pct"] / 100
    sebi = value * c["sebi_per_crore"] / 1e7
    stamp = value * (c["stamp_intraday_buy_pct"] if intraday else c["stamp_delivery_buy_pct"]) / 100 if side == "buy" else 0
    gst = (brokerage + exchange + sebi) * c["gst_pct"] / 100
    return round(brokerage + stt + exchange + sebi + stamp + gst, 2)


def position_size(entry, stop, settings=None):
    s = settings or load()
    risk_each = abs(entry - stop)
    if risk_each <= 0:
        return 0, 0.0
    budget = s["capital"] * s["risk_per_trade_pct"] / 100
    qty = int(budget // risk_each)
    qty = min(qty, int(s["capital"] * s["max_exposure_pct"] / 100 // entry))
    return max(qty, 0), round(qty * risk_each, 2)


def check(order, account, settings=None, session_open=True):
    """List of reasons why the order must not go ahead. Empty list: allowed."""
    s = settings or load()
    why = []
    if s["kill_switch"]:
        why.append("The kill switch is on: no new orders.")
    if s["market_hours_only"] and not session_open and order.get("kind") != "forex":
        why.append("The market is closed and 'market hours only' is on.")
    if order["qty"] <= 0:
        why.append("The quantity must be at least 1.")
    stop, entry = order.get("stop"), order["price"]
    if not stop:
        why.append("Every trade needs a stop loss.")
    else:
        wrong = stop >= entry if order["side"] == "buy" else stop <= entry
        if wrong:
            why.append("The stop loss is on the wrong side of the entry price.")
        risk = abs(entry - stop) * order["qty"]
        if risk > s["capital"] * s["risk_per_trade_pct"] / 100 * 1.001:
            why.append(f"Risk ₹{risk:,.0f} is more than {s['risk_per_trade_pct']}% of capital (₹{s['capital'] * s['risk_per_trade_pct'] / 100:,.0f}).")
        if order.get("target"):
            rr = abs(order["target"] - entry) / max(abs(entry - stop), 1e-9)
            if rr < s["min_reward_risk"]:
                why.append(f"Reward to risk is {rr:.2f}, below the minimum {s['min_reward_risk']}.")
    if len(account["open"]) >= s["max_open_positions"]:
        why.append(f"Already {len(account['open'])} open positions (limit {s['max_open_positions']}).")
    exposure = sum(p["entry"] * p["qty"] for p in account["open"]) + entry * order["qty"]
    if exposure > s["capital"] * s["max_exposure_pct"] / 100:
        why.append(f"Total exposure ₹{exposure:,.0f} would exceed {s['max_exposure_pct']}% of capital.")
    if account["today_pnl"] <= -s["capital"] * s["max_daily_loss_pct"] / 100:
        why.append(f"Today's loss has reached the daily limit of {s['max_daily_loss_pct']}%.")
    if account["today_trades"] >= s["max_trades_per_day"]:
        why.append(f"The daily limit of {s['max_trades_per_day']} trades is reached.")
    if any(p["symbol"] == order["symbol"] and p["side"] == order["side"] and p["age_minutes"] < s["duplicate_minutes"] for p in account["open"]):
        why.append("The same order was placed a few minutes ago (duplicate protection).")
    return why
