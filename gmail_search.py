"""Turns spoken search requests into Gmail search queries."""
import re
from datetime import datetime, timedelta

_KINDS = {"pdf": "filename:pdf", "word": "(filename:doc OR filename:docx)", "excel": "(filename:xls OR filename:xlsx OR filename:csv)",
          "spreadsheet": "(filename:xls OR filename:xlsx OR filename:csv)", "powerpoint": "(filename:ppt OR filename:pptx)",
          "presentation": "(filename:ppt OR filename:pptx)", "ppt": "(filename:ppt OR filename:pptx)",
          "image": "(filename:jpg OR filename:jpeg OR filename:png)", "photo": "(filename:jpg OR filename:jpeg OR filename:png)",
          "zip": "filename:zip", "docx": "filename:docx", "xlsx": "filename:xlsx"}
_PLACES = {"sent": "in:sent", "spam": "in:spam", "junk": "in:spam", "trash": "in:trash", "bin": "in:trash", "drafts": "in:drafts", "inbox": "in:inbox"}
_CATEGORIES = {"promotional": "promotions", "promotion": "promotions", "promotions": "promotions", "marketing": "promotions",
               "advertising": "promotions", "social": "social", "forum": "forums", "update": "updates"}
_FILLER = set("""a an the my me all any some of for with that which is are was were in on to from and or have has had email emails message messages
mail mails gmail find search show get list please received containing contains contain about having i it them those these there attachment
attachments attached file files keyword word words particular recent latest last new newest first read do inside sent by subject""".split())
_OPERATORS = re.compile(r"^(?:[-({ ]*(?:from|to|cc|subject|filename|after|before|newer_than|older_than|newer|older|category|label|in|is|has|larger|smaller)"
                        r":(?:\"[^\"]{1,80}\"|\([^()]{1,120}\)|[\w@.+/-]{1,80})[)} ]*|\"[^\"]{1,80}\"|[-\w@.+']{1,60}|OR|[(){} ])+$")


def quoted(text):
    """Make spoken words safe inside a query: they can never become search operators."""
    text = re.sub(r"[\"(){}:\\]", " ", text)
    text = re.sub(r"\s+", " ", text).strip(" -.,?!'")
    return f'"{text}"' if " " in text else text


def day_range(words, now):
    """(first moment, first moment after the period, spoken words that were used)"""
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    monday = today - timedelta(days=today.weekday())
    first = today.replace(day=1)
    fixed = {"day before yesterday": (today - timedelta(2), today - timedelta(1)), "yesterday": (today - timedelta(1), today), "today": (today, None),
             "last week": (monday - timedelta(7), monday), "this week": (monday, None),
             "last month": ((first - timedelta(1)).replace(day=1), first), "this month": (first, None)}
    for phrase, (start, end) in fixed.items():
        m = re.search(rf"\b(?:from |in |during |received |since )?(?:the )?{phrase}(?:'s)?\b", words)
        if m:
            return start, end, m.group()
    m = re.search(r"\b(?:from |in |during |within )?(?:the )?(?:last|past) (\d+|two|three|four|five|six|seven|ten) (day|week|month)s?\b", words)
    if m:
        n = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "ten": 10}.get(m.group(1)) or int(m.group(1))
        return today - timedelta(days=n * {"day": 1, "week": 7, "month": 30}[m.group(2)]), None, m.group()
    m = re.search(r"\b(?:on |from |last |received )*(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b", words)
    if m:
        wanted = "monday tuesday wednesday thursday friday saturday sunday".split().index(m.group(1))
        start = today - timedelta(days=(today.weekday() - wanted) % 7 or 7)
        return start, start + timedelta(1), m.group()
    return None, None, ""


def to_query(request, now=None):
    """Returns (query, leftover words that were used as plain keywords)."""
    now = now or datetime.now()
    text = " " + re.sub(r"\s+", " ", request.lower()).strip(" .?!") + " "
    parts = []

    def use(pattern, add):
        nonlocal text
        m = re.search(pattern, text)
        if m:
            parts.append(add(m) if callable(add) else add)
            text = text[:m.start()] + " " + text[m.end():]
        return m

    subject = use(r"\b(?:with|has|having)? ?(?:the )?subject(?: line)?(?: is| of| called| containing)? (.+?)(?= from | received | yesterday| today| last | this week| $)",
                  lambda m: f"subject:{quoted(m.group(1))}")
    ages = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6}
    use(r"\b(?:that are |which are )?(older|newer) than (?:the last )?(\d+|a|an|one|two|three|four|five|six) (day|week|month|year)s?\b(?: old| ago)?", lambda m: (
        f"{m.group(1)}_than:{(ages.get(m.group(2)) or int(m.group(2))) * {'day': 1, 'week': 7, 'month': 30, 'year': 365}[m.group(3)]}d"))
    start, end, words = day_range(text, now)
    if start:
        # Seconds since 1970, because Gmail reads plain dates in another time zone.
        parts.append(f"after:{int(start.timestamp())}" + (f" before:{int(end.timestamp())}" if end else ""))
        text = text.replace(words, " ", 1)
    use(r"\b(?:not read|unread|unopened)\b", "is:unread")
    use(r"\b(?:already )?read (?=\w*(?:promotion|social|mail|email|message|newsletter|marketing))|\bthat (?:i have|are|were) (?:already )?read\b|\balready read\b", "is:read")
    use(r"\bstarred\b", "is:starred")
    use(r"\bimportant\b", "is:important")
    use(r"\bnewsletters?\b", "category:promotions")
    use(r"\b(" + "|".join(_CATEGORIES) + r")\b", lambda m: f"category:{_CATEGORIES[m.group(1)]}")
    use(r"\bmeeting invit\w+\b|\bcalendar invit\w+\b|\binvitations?\b", "(filename:ics OR subject:invitation OR subject:meeting)")
    if use(r"\b(" + "|".join(_KINDS) + r")s?(?: (?:attachments?|files?|documents?))?\b", lambda m: _KINDS[m.group(1)]):
        parts.append("has:attachment")
    elif re.search(r"\battach(?:ment|ments|ed)\b|\bwith files?\b", text):
        parts.append("has:attachment")
    use(r"\b(?:in|from) (?:the |my )?(sent|spam|junk|trash|bin|drafts|inbox)(?: folder| mail| items)?\b", lambda m: _PLACES[m.group(1)])
    until = r"(?= about | regarding | with | containing | that | which | to | from | on | received | in | and | $)"
    if use(r"\bfrom (?:my |the )?(.+?)" + until, lambda m: f"from:{quoted(m.group(1))}") is None:
        use(r"\b(?:by|sent by) (?:my |the )?(.+?)" + until, lambda m: f"from:{quoted(m.group(1))}")
    use(r"\b(?:i sent )?to (?!me\b)(?:my |the )?(.+?)" + until, lambda m: f"to:{quoted(m.group(1))}")
    use(r"\b(?:about|regarding|related to|concerning|on the topic of|containing(?: the)?(?: particular)?(?: keyword| words?)?) (?:the |my )?(.+?)"
        r"(?= from | with | to | received | that | $)", lambda m: quoted(" ".join(w for w in m.group(1).split() if w not in ("attachment", "attachments"))))
    left = [w for w in re.findall(r"[\w@.'+-]+", text) if w.strip(".'") not in _FILLER]
    if left:
        parts.append(" ".join(quoted(w) for w in left))
    query = " ".join(dict.fromkeys(p for p in parts if p and not p.endswith(":")))
    return query, [] if subject else left


def valid_query(query):
    """Check a query that was written by the AI before Gmail gets it."""
    return bool(query) and len(query) < 300 and bool(_OPERATORS.match(query.strip()))
