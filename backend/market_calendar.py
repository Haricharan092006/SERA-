"""Trading sessions of NSE and BSE (equity), with the official holiday lists."""
from datetime import date, datetime, time, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
OPEN, CLOSE = time(9, 15), time(15, 30)
PRE_OPEN = time(9, 0)

# Weekday trading holidays, equity segment. Source: NSE circular for 2026 (Jan 15 added later by NSE).
HOLIDAYS = {
    2026: {
        date(2026, 1, 15): "Municipal Corporation Election in Maharashtra", date(2026, 1, 26): "Republic Day", date(2026, 3, 3): "Holi",
        date(2026, 3, 26): "Shri Ram Navami", date(2026, 3, 31): "Shri Mahavir Jayanti", date(2026, 4, 3): "Good Friday",
        date(2026, 4, 14): "Dr. Baba Saheb Ambedkar Jayanti", date(2026, 5, 1): "Maharashtra Day", date(2026, 5, 28): "Bakri Id",
        date(2026, 6, 26): "Muharram", date(2026, 9, 14): "Ganesh Chaturthi", date(2026, 10, 2): "Mahatma Gandhi Jayanti",
        date(2026, 10, 20): "Dussehra", date(2026, 11, 10): "Diwali-Balipratipada", date(2026, 11, 24): "Prakash Gurpurb Sri Guru Nanak Dev",
        date(2026, 12, 25): "Christmas",
    },
}


def now():
    return datetime.now(IST)


def known_year(day):
    return day.year in HOLIDAYS


def is_trading_day(day):
    """True or False. For a year without a published list, only weekends are known: see known_year()."""
    return day.weekday() < 5 and day not in HOLIDAYS.get(day.year, {})


def session(at=None):
    """{"open": bool, "state": ..., "message": ..., "next_open": datetime}"""
    at = (at or now()).astimezone(IST)
    day = at.date()
    note = "" if known_year(day) else f" The {day.year} holiday list is not in SERA yet, so holidays are not checked."
    if not is_trading_day(day):
        reason = HOLIDAYS.get(day.year, {}).get(day) or ("weekend" if day.weekday() >= 5 else "holiday")
        return {"open": False, "state": "closed", "message": f"Indian equity market is closed today ({reason}).{note}", "next_open": next_open(at)}
    t = at.time()
    if t < PRE_OPEN:
        state, text = "closed", "The market opens at 9:15 am."
    elif t < OPEN:
        state, text = "pre-open", "Pre-open session. Normal trading starts at 9:15 am."
    elif t < CLOSE:
        return {"open": True, "state": "open", "message": f"Market is open until 3:30 pm.{note}", "next_open": None}
    else:
        state, text = "closed", "The market closed at 3:30 pm today."
    return {"open": False, "state": state, "message": text + note, "next_open": next_open(at)}


def next_open(at):
    day = at.date()
    if at.time() >= OPEN:
        day += timedelta(days=1)
    for _ in range(15):
        if is_trading_day(day):
            return datetime.combine(day, OPEN, IST)
        day += timedelta(days=1)
    return None


def last_session_day(at=None):
    at = (at or now()).astimezone(IST)
    day = at.date() if at.time() >= OPEN else at.date() - timedelta(days=1)
    while not is_trading_day(day):
        day -= timedelta(days=1)
    return day
