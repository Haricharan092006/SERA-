"""Paper trading: simulated orders with real prices. No money and no broker are involved."""
import sqlite3
import threading
from datetime import datetime
from pathlib import Path

from . import market_calendar as cal
from . import risk_management as rm

DB = Path(__file__).resolve().parent.parent / "sera_market_data" / "paper_trading.sqlite"
VISITOR = threading.local()     # the public website gives every visitor an own account: VISITOR.db


def _path():
    return getattr(VISITOR, "db", None) or DB
LABEL = "PAPER TRADE (simulation, no real order)"
_lock = threading.Lock()


def _db():
    _path().parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(_path(), timeout=10)
    con.row_factory = sqlite3.Row
    con.executescript("""
        CREATE TABLE IF NOT EXISTS trades(id INTEGER PRIMARY KEY, symbol TEXT, name TEXT, side TEXT, qty INTEGER, entry REAL, stop REAL, target REAL,
            opened TEXT, closed TEXT, exit REAL, reason TEXT, charges REAL DEFAULT 0, pnl REAL, intraday INTEGER DEFAULT 1, source TEXT);
        CREATE TABLE IF NOT EXISTS account(key TEXT PRIMARY KEY, value REAL);
        CREATE TABLE IF NOT EXISTS log(at TEXT, text TEXT);
    """)
    return con


def _now():
    return cal.now().replace(tzinfo=None).isoformat(timespec="seconds")


def start_balance():
    with _db() as con:
        row = con.execute("SELECT value FROM account WHERE key='start'").fetchone()
        if row:
            return row["value"]
        value = rm.load()["capital"]
        con.execute("INSERT INTO account VALUES('start', ?)", (value,))
        return value


def account(prices=None):
    """Positions, history and statistics. prices: {symbol: last price} for unrealised P&L."""
    prices = prices or {}
    with _db() as con:
        rows = [dict(r) for r in con.execute("SELECT * FROM trades ORDER BY id")]
    now = datetime.fromisoformat(_now())
    open_, closed = [], []
    for r in rows:
        if r["closed"]:
            closed.append(r)
        else:
            last = prices.get(r["symbol"])
            r["last"] = last
            r["unrealised"] = None if last is None else round((last - r["entry"]) * r["qty"] * (1 if r["side"] == "buy" else -1) - r["charges"], 2)
            r["age_minutes"] = (now - datetime.fromisoformat(r["opened"])).total_seconds() / 60
            open_.append(r)
    start = start_balance()
    realised = round(sum(r["pnl"] for r in closed), 2)
    wins = [r for r in closed if r["pnl"] > 0]
    equity, peak, drawdown = start, start, 0.0
    for r in closed:
        equity += r["pnl"]
        peak = max(peak, equity)
        drawdown = max(drawdown, (peak - equity) / peak * 100 if peak else 0)
    today = now.date().isoformat()
    today_closed = [r for r in closed if r["closed"].startswith(today)]
    gross_win, gross_loss = sum(r["pnl"] for r in wins), -sum(r["pnl"] for r in closed if r["pnl"] <= 0)
    return {"label": LABEL, "start": start, "balance": round(start + realised, 2), "realised": realised,
            "unrealised": round(sum(r["unrealised"] or 0 for r in open_), 2), "open": open_, "closed": closed[-50:], "trades": len(closed),
            "win_rate": round(len(wins) / len(closed) * 100, 1) if closed else None, "max_drawdown_pct": round(drawdown, 2),
            "profit_factor": round(gross_win / gross_loss, 2) if gross_loss else None,
            "today_pnl": round(sum(r["pnl"] for r in today_closed), 2), "today_trades": len([r for r in rows if r["opened"].startswith(today)])}


def place(symbol, name, side, qty, price, stop, target=None, intraday=True, source="", session_open=True, kind="stock"):
    """A simulated order at the latest real price plus slippage. Returns (trade id or None, reasons)."""
    settings = rm.load()
    with _lock:
        acc = account()
        reasons = rm.check({"symbol": symbol, "side": side, "qty": qty, "price": price, "stop": stop, "target": target, "kind": kind}, acc, settings, session_open)
        if reasons:
            _log(f"BLOCKED {side} {qty} {symbol}: " + " ".join(reasons))
            return None, reasons
        fill = price * (1 + settings["slippage_pct"] / 100 * (1 if side == "buy" else -1))
        cost = rm.charges(fill, qty, side, intraday) if kind != "forex" else 0
        with _db() as con:
            cur = con.execute("INSERT INTO trades(symbol,name,side,qty,entry,stop,target,opened,charges,intraday,source) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                              (symbol, name, side, int(qty), round(fill, 4), stop, target, _now(), cost, int(intraday), source))
            trade = cur.lastrowid
        _log(f"OPEN #{trade} {side} {qty} {symbol} at {fill:.2f} stop {stop} target {target} ({source})")
        return trade, []


def close(trade_id, price, reason="closed by user"):
    with _lock, _db() as con:
        r = con.execute("SELECT * FROM trades WHERE id=? AND closed IS NULL", (trade_id,)).fetchone()
        if not r:
            return None
        slip = rm.load()["slippage_pct"] / 100
        fill = price * (1 - slip if r["side"] == "buy" else 1 + slip)
        exit_side = "sell" if r["side"] == "buy" else "buy"
        cost = r["charges"] + (rm.charges(fill, r["qty"], exit_side, bool(r["intraday"])) if "=" not in r["symbol"] else 0)
        pnl = (fill - r["entry"]) * r["qty"] * (1 if r["side"] == "buy" else -1) - cost
        con.execute("UPDATE trades SET closed=?, exit=?, reason=?, charges=?, pnl=? WHERE id=?", (_now(), round(fill, 4), reason, round(cost, 2), round(pnl, 2), trade_id))
    _log(f"CLOSE #{trade_id} at {fill:.2f} ({reason}) P&L {pnl:.2f}")
    return round(pnl, 2)


def update(candles_by_symbol):
    """Close positions whose stop or target was touched in candles after the entry. Stop first when both were touched."""
    closed = []
    for r in account()["open"]:
        frame = candles_by_symbol.get(r["symbol"])
        if frame is None or not len(frame):
            continue
        after = frame[frame.index.tz_localize(None) > datetime.fromisoformat(r["opened"])] if frame.index.tz is not None else frame[frame.index > datetime.fromisoformat(r["opened"])]
        for _, c in after.iterrows():
            hit_stop = c["Low"] <= r["stop"] if r["side"] == "buy" else c["High"] >= r["stop"]
            hit_target = r["target"] and (c["High"] >= r["target"] if r["side"] == "buy" else c["Low"] <= r["target"])
            if hit_stop:
                gap = c["Open"] < r["stop"] if r["side"] == "buy" else c["Open"] > r["stop"]
                closed.append((r["id"], close(r["id"], c["Open"] if gap else r["stop"], "stop loss" + (" (gap: filled worse than the stop)" if gap else ""))))
                break
            if hit_target:
                closed.append((r["id"], close(r["id"], r["target"], "target")))
                break
    return closed


def reset():
    with _db() as con:
        con.execute("DELETE FROM trades")
        con.execute("DELETE FROM account")
    _log("RESET paper account")


def _log(text):
    with _db() as con:
        con.execute("INSERT INTO log VALUES(?,?)", (_now(), text))
