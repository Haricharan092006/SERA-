"""Shared helpers: errors, safe API calls, logging and text tools."""
import html
import logging
import logging.handlers
import os
import random
import re
import time
from datetime import datetime
from html.parser import HTMLParser

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

log = logging.getLogger("sera.gmail")


def set_up_logging():
    """sera_gmail.log holds actions and errors. It never holds email text, passwords or tokens."""
    if log.handlers:
        return
    log.setLevel(logging.INFO)
    log.propagate = False
    try:
        handler = logging.handlers.RotatingFileHandler(
            os.path.join(PROJECT_DIR, "sera_gmail.log"), maxBytes=500_000, backupCount=1, encoding="utf-8")
    except OSError:
        handler = logging.NullHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(handler)


class GmailError(Exception):
    """A problem that Sera can say aloud. kind: login, setup, network, quota, missing, permission, input, uncertain, api"""

    def __init__(self, message, kind="api"):
        super().__init__(message)
        self.kind = kind


class Cancelled(Exception):
    """The user cancelled the operation."""


def explain(error):
    """Turn any error of the Google libraries into a GmailError with a clear sentence."""
    if isinstance(error, GmailError):
        return error
    name = type(error).__name__
    status = getattr(getattr(error, "resp", None), "status", None)
    detail = ""
    if status is not None:
        content = getattr(error, "content", b"") or b""
        detail = (content.decode("utf-8", "ignore") if isinstance(content, bytes) else str(content)).lower()
        status = int(status)
        if status == 401:
            return GmailError("My Gmail login has expired.", "login")
        if status == 403 and ("accessnotconfigured" in detail or "has not been used" in detail or "service_disabled" in detail):
            which = "Google People API" if "people" in detail else "Gmail API"
            return GmailError(f"The {which} is not enabled in your Google Cloud project.", "setup")
        if status == 403 and ("insufficient" in detail or "scope" in detail):
            return GmailError("I do not have permission for that. Please sign in to Gmail again.", "permission")
        if status == 429 or (status == 403 and ("ratelimit" in detail or "quota" in detail)):
            return GmailError("Gmail says that I sent too many requests. Please try again in a minute.", "quota")
        if status == 404:
            return GmailError("That email does not exist any more.", "missing")
        if status == 413:
            return GmailError("The email is too large for Gmail.", "input")
        if status >= 500:
            return GmailError("Gmail has a problem at the moment.", "network")
        return GmailError("Gmail did not accept that request.", "api")
    if name == "RefreshError":
        return GmailError("My Gmail login has expired.", "login")
    if isinstance(error, (TimeoutError, ConnectionError, OSError)) or name in (
            "ServerNotFoundError", "TransportError", "HttpLib2Error", "IncompleteRead", "BadStatusLine",
            "RemoteDisconnected", "SSLError", "ResumableUploadError"):
        return GmailError("I could not reach Gmail. Please check your internet connection.", "network")
    return GmailError("Something went wrong with Gmail. The details are in sera_gmail.log.", "api")


def run(request, safe_to_repeat=True, attempts=3):
    """Execute one API request. Only requests that are safe to repeat are tried again."""
    for attempt in range(1, attempts + 1):
        try:
            return request.execute()
        except Exception as error:
            problem = explain(error)
            log.warning("request failed (%s, attempt %d): %s", problem.kind, attempt, type(error).__name__)
            if problem.kind not in ("network", "quota") or not safe_to_repeat or attempt == attempts:
                raise problem from error
            time.sleep(min(8, 2 ** attempt) + random.random())


# ------------------------------------------------------------ text
class _HtmlText(HTMLParser):
    """Readable text of an HTML email. Scripts, styles and hidden text are left out."""
    BLOCKS = {"p", "div", "br", "tr", "li", "h1", "h2", "h3", "h4", "table", "blockquote"}
    EMPTY = {"br", "img", "hr", "input", "meta", "link", "col", "area", "base", "wbr", "source"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in self.EMPTY:
            if tag == "br" and not self.skip:
                self.out.append("\n")
            return
        style = (dict(attrs).get("style") or "").replace(" ", "").lower()
        if self.skip or tag in ("script", "style", "head", "title") or "display:none" in style or "visibility:hidden" in style:
            self.skip += 1
        elif tag in self.BLOCKS:
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in self.EMPTY:
            return
        if self.skip:
            self.skip -= 1
        elif tag in self.BLOCKS:
            self.out.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.out.append(data)


def html_to_text(source):
    parser = _HtmlText()
    try:
        parser.feed(source)
        parser.close()
        text = "".join(parser.out)
    except Exception:
        text = ""
    if not text.strip():        # badly broken HTML
        text = html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"(?is)<(script|style).*?</\1>", " ", source)))
    return tidy(text)


def tidy(text):
    text = text.replace("\r\n", "\n").replace("\u200b", "").replace("\u200c", "").replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\n\s*\n\s*\n+", "\n\n", "\n".join(line.strip() for line in text.split("\n"))).strip()


_QUOTE_START = re.compile(
    r"(?im)^(?:on .{5,200}? wrote:|-{2,} ?(?:original|forwarded) message ?-{2,}|from: .+\n(?:sent|date|to): .+)\s*$", re.S)


def without_quotes(text):
    """Only the new text of an email, without the older messages below it."""
    for m in re.finditer(r"(?im)^(?:on [^\n]{5,200}(?:\n[^\n]{0,120})?wrote:|-{2,} ?(?:original|forwarded) message ?-{2,})\s*$", text):
        if text[:m.start()].strip():
            text = text[:m.start()]
            break
    lines = [x for x in text.split("\n") if not x.startswith(">")]
    return tidy("\n".join(lines))


def for_speech(text):
    """Links and long codes sound bad when they are read aloud."""
    text = re.sub(r"<?https?://(?:www\.)?([^/\s>]+)\S*", r"a link to \1", text)
    text = re.sub(r"\S{45,}", " ", text)
    text = re.sub(r"[*_#|<>\[\]{}~=-]{2,}", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def polish(text):
    """Dictated speech arrives without capitals: 'i will attend' becomes 'I will attend.'"""
    text = re.sub(r"\s+", " ", text).strip()
    for said, sign in ((r"\s*\b(?:new line|next line)\b\s*", "\n"), (r"\s+(?:full stop|period)\b", "."), (r"\s+comma\b", ","),
                       (r"\s+question mark\b", "?"), (r"\s+exclamation mark\b", "!")):
        text = re.sub(said, sign, text, flags=re.I)
    text = re.sub(r"\bi\b(?=$|[\s',.!?])", "I", text)
    text = re.sub(r"(^|[.!?]\s+|\n)([a-z])", lambda m: m.group(1) + m.group(2).upper(), text)
    if text and text[-1] not in ".!?:,\n":
        text += "?" if re.match(r"(?i)(?:can|could|will|would|are|is|do|did|what|when|where|who|why|how|shall|may)\b", text) else "."
    return text


def say_date(when, now=None):
    if when is None:
        return "an unknown date"
    now = now or datetime.now().astimezone()
    clock = when.strftime("%I:%M %p").lstrip("0")
    days = (now.date() - when.date()).days
    if days == 0:
        return f"today at {clock}"
    if days == 1:
        return f"yesterday at {clock}"
    if 1 < days < 7:
        return f"{when:%A} at {clock}"
    return f"{when.day} {when:%B}" + ("" if when.year == now.year else f" {when.year}")


def say_address(address):
    return address.replace("@", " at ").replace(".", " dot ").replace("_", " underscore ").replace("-", " dash ")


def plural(count, word, many=None):
    return f"{count} {word if count == 1 else many or word + 's'}"
