"""Flask routes for the market page. The server only listens on 127.0.0.1, and its origin check protects these routes too.
No API key ever goes to the page."""
import json
import os
import threading
import time
from pathlib import Path

from flask import Blueprint, Response, jsonify, request, send_from_directory

from . import later
A = later("analysis")
bt = later("backtesting")
from . import instruments as ins
from . import market_calendar as cal
md = later("market_data")
na = later("news_analysis")
pt = later("paper_trading")
rm = later("risk_management")

bp = Blueprint("market", __name__)
WEB = os.environ.get("SERA_WEB") == "1"      # the public website (Render)


@bp.errorhandler(ImportError)
def _missing_package(error):
    print("[Market] A package is missing or broken:", repr(error)[:200])
    return _json({"error": "packages", "message": "The market part needs Python packages that are missing or broken. In PowerShell run: python -m pip install yfinance pandas numpy scikit-learn  and then restart SERA."}, 503)
HERE = Path(__file__).resolve().parent
_view = {"version": 0, "kind": None, "data": None}
_view_lock = threading.Lock()
_cache, _cache_lock = {}, threading.Lock()


def _json(data, status=200):
    return Response(json.dumps(data, default=_plain), status=status, mimetype="application/json")


def _plain(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return str(x)


def _cached(key, seconds, make):
    with _cache_lock:
        hit = _cache.get(key)
    if hit and time.time() - hit[0] < seconds:
        return hit[1]
    value = make()
    with _cache_lock:
        _cache[key] = (time.time(), value)
    return value


def _error(error):
    if isinstance(error, ins.Unclear):
        return _json({"error": "unclear", "message": f"'{error.name}' is unclear." + (f" Did you mean: {', '.join(error.choices)}?" if error.choices else " Please use the NSE symbol."), "choices": error.choices}, 400)
    if isinstance(error, md.DataUnavailable):
        return _json({"error": "data", "message": str(error)}, 502)
    if isinstance(error, ValueError):
        return _json({"error": "invalid", "message": str(error)}, 400)
    raise error


@bp.route("/market")
def page():
    return send_from_directory(HERE, "market.html")


@bp.route("/api/market/view", methods=["GET", "POST"])
def view():
    """The assistant posts what it analysed by voice; the page shows it. Not on the public website."""
    if WEB:
        return _json({"version": 0, "web": True}, 403 if request.method == "POST" else 200)
    if request.method == "POST":
        payload = request.get_json(silent=True) or {}
        with _view_lock:
            _view.update(version=_view["version"] + 1, kind=str(payload.get("kind"))[:30], data=payload.get("data"))
        return jsonify({"success": True})
    since = int(request.args.get("since", 0) or 0)
    with _view_lock:
        if _view["version"] == since:
            return jsonify({"version": since})
        return _json(dict(_view))


@bp.route("/api/market/analyse")
def analyse():
    q, tf = request.args.get("q", "").strip()[:60], request.args.get("tf", "1d")
    if tf not in md.TIMEFRAMES:
        return _json({"error": "invalid", "message": "Unknown timeframe."}, 400)
    try:
        inst = A.resolve(q)
        r = _cached(("a", inst.symbol, tf), 180 if WEB else 30, lambda: A.analyse(inst, tf, predict=request.args.get("predict", "1") == "1"))
        return _json(r)
    except Exception as error:
        return _error(error)


@bp.route("/api/market/overview")
def overview():
    try:
        return _json(_cached("overview", 900 if WEB else 90, A.overview))
    except Exception as error:
        return _error(error)


@bp.route("/api/market/session")
def session():
    s = cal.session()
    return _json({"open": s["open"], "state": s["state"], "message": s["message"]})


@bp.route("/api/market/details")
def details():
    try:
        inst = A.resolve(request.args.get("q", "")[:60])
        provider = A.data().provider(md.YahooProvider)
        return _json(_cached(("d", inst.symbol), 600, lambda: {"name": inst.name, "fundamentals": na.fundamentals(provider, inst), "news": na.news(provider, inst),
                                                            "forex_events": na.FOREX_EVENTS if inst.kind == "forex" else None}))
    except Exception as error:
        return _error(error)


def _account():
    acc = pt.account()
    prices = {}
    for p in acc["open"]:
        try:
            inst = ins.Instrument(p["symbol"], p["name"], "NSE", "forex" if "=" in p["symbol"] else "stock")
            frame = A.data().candles(inst, "5m").frame
            pt.update({p["symbol"]: frame})
            prices[p["symbol"]] = float(frame["Close"].iloc[-1])
        except md.DataUnavailable:
            pass
    return pt.account(prices)


@bp.route("/api/market/paper")
def paper():
    return _json({**_account(), "risk": rm.load(), "costs": rm.COSTS})


@bp.route("/api/market/paper/order", methods=["POST"])
def paper_order():
    """A simulated order from the page. The page shows the full order and asks before it sends this."""
    p = request.get_json(silent=True) or {}
    try:
        inst = A.resolve(str(p.get("q", ""))[:60])
        side = p.get("side")
        if side not in ("buy", "sell"):
            raise ValueError("Side must be buy or sell.")
        qty, stop = int(p.get("qty", 0)), float(p.get("stop") or 0)
        target = float(p["target"]) if p.get("target") else None
        price = float(A.data().candles(inst, "5m" if inst.kind != "forex" else "1h", fresh=True).frame["Close"].iloc[-1])
        if abs(price - float(p.get("price_seen", price))) > price * 0.005:
            return _json({"error": "changed", "message": f"The price moved to {price:,.2f} since you checked the order. Please check it again."}, 409)
        trade, why = pt.place(inst.symbol, inst.name, side, qty, price, stop, target, source="dashboard", session_open=cal.session()["open"], kind=inst.kind)
        if why:
            return _json({"error": "blocked", "message": " ".join(why)}, 400)
        return _json({"success": True, "trade": trade, "label": pt.LABEL})
    except Exception as error:
        return _error(error)


@bp.route("/api/market/paper/close", methods=["POST"])
def paper_close():
    p = request.get_json(silent=True) or {}
    acc = pt.account()
    pos = next((x for x in acc["open"] if x["id"] == int(p.get("id", -1))), None)
    if not pos:
        return _json({"error": "invalid", "message": "No such open paper position."}, 400)
    try:
        inst = ins.Instrument(pos["symbol"], pos["name"], "NSE", "forex" if "=" in pos["symbol"] else "stock")
        price = float(A.data().candles(inst, "5m", fresh=True).frame["Close"].iloc[-1])
    except Exception as error:
        return _error(error)
    return _json({"success": True, "pnl": pt.close(pos["id"], price, "closed on the dashboard")})


@bp.route("/api/market/paper/reset", methods=["POST"])
def paper_reset():
    pt.reset()
    return _json({"success": True})


@bp.route("/api/market/risk", methods=["GET", "POST"])
def risk():
    if request.method == "POST":
        try:
            return _json(rm.save(request.get_json(silent=True) or {}))
        except ValueError as error:
            return _json({"error": "invalid", "message": str(error)}, 400)
    return _json(rm.load())


@bp.route("/api/market/backtest", methods=["POST"])
def backtest():
    p = request.get_json(silent=True) or {}
    try:
        inst = A.resolve(str(p.get("q", ""))[:60])
        tf, name = p.get("tf", "1d"), p.get("strategy", "ma_cross")
        if tf not in md.TIMEFRAMES or name not in bt.STRATEGIES:
            raise ValueError("Unknown timeframe or strategy.")
        frame = A.data().candles(inst, tf).frame
        r = bt.run(frame, name, md.TIMEFRAMES[tf][2] < 1440)
        r["instrument"] = inst.name
        return _json(r)
    except Exception as error:
        return _error(error)
