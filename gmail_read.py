"""Finding and reading emails."""
import base64
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import getaddresses, parseaddr

from .gmail_utils import GmailError, for_speech, html_to_text, plural, say_date, tidy, without_quotes


@dataclass
class Attachment:
    name: str
    size: int
    kind: str
    part_id: str = ""
    attachment_id: str = ""
    data: str = ""          # small files arrive inside the message


@dataclass
class Email:
    id: str
    thread_id: str
    sender: str             # address
    sender_name: str
    subject: str
    date: datetime | None
    to: list = field(default_factory=list)          # [(name, address)]
    cc: list = field(default_factory=list)
    reply_to: list = field(default_factory=list)
    body: str = ""
    snippet: str = ""
    labels: set = field(default_factory=set)
    attachments: list = field(default_factory=list)
    message_id: str = ""
    references: str = ""
    bulk: bool = False      # newsletters and adverts

    @property
    def who(self):
        return self.sender_name or self.sender

    @property
    def unread(self):
        return "UNREAD" in self.labels

    def line(self):
        files = f", with {plural(len(self.attachments), 'attachment')}" if self.attachments else ""
        return f"from {self.who}, {say_date(self.date)}: {self.subject}{files}"


def _decode(part):
    data = part.get("body", {}).get("data", "")
    raw = base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))
    charset = "utf-8"
    for h in part.get("headers", []):
        if h["name"].lower() == "content-type":
            m = re.search(r'charset="?([\w.-]+)', h["value"], re.I)
            charset = m.group(1) if m else charset
    try:
        return raw.decode(charset)
    except (LookupError, UnicodeDecodeError):
        return raw.decode("utf-8", "replace")


def parse(message):
    payload = message.get("payload", {})
    head = {h["name"].lower(): h["value"] for h in payload.get("headers", [])}
    plain, rich, files = [], [], []

    def walk(part):
        kind, body, name = part.get("mimeType", ""), part.get("body", {}), part.get("filename", "")
        if name:
            files.append(Attachment(name, body.get("size", 0), kind, part.get("partId", ""), body.get("attachmentId", ""), body.get("data", "")))
        elif body.get("data") and kind == "text/plain":
            plain.append(_decode(part))
        elif body.get("data") and kind == "text/html":
            rich.append(_decode(part))
        for child in part.get("parts", []):
            walk(child)
    walk(payload)
    text = tidy("\n".join(plain))
    if len(text) < 20 and rich:
        text = html_to_text("\n".join(rich)) or text
    name, address = parseaddr(head.get("from", ""))
    when = None
    if message.get("internalDate"):
        when = datetime.fromtimestamp(int(message["internalDate"]) / 1000, timezone.utc).astimezone()

    def people(key):
        return [(n, a.lower()) for n, a in getaddresses([head.get(key, "")]) if "@" in a]
    labels = set(message.get("labelIds", []))
    return Email(message["id"], message.get("threadId", ""), address.lower(), name.strip(' "'), head.get("subject", "").strip() or "no subject",
                 when, people("to"), people("cc"), people("reply-to"), text, message.get("snippet", ""), labels, files,
                 head.get("message-id", ""), head.get("references", ""),
                 bool("list-unsubscribe" in head or labels & {"CATEGORY_PROMOTIONS", "CATEGORY_SOCIAL", "CATEGORY_FORUMS"}))


class GmailReader:
    def __init__(self, client):
        self.client = client

    def get(self, message_id):
        return parse(self.client.message(message_id))

    def find(self, query, limit=5, full=True, spam_trash=False):
        """Newest first."""
        ids = self.client.find_ids(query, limit, spam_trash=spam_trash)
        return [parse(self.client.message(i, full)) for i in ids]

    def latest(self, query="in:inbox"):
        found = self.find(query, 1)
        if not found:
            raise GmailError("I found no such email.", "missing")
        return found[0]

    def unread_count(self):
        return self.client.label_counts("INBOX").get("messagesUnread", 0)


def speak_email(email, full=False):
    """(first part, the rest) of what Sera says."""
    text = for_speech(email.body if full else without_quotes(email.body)) or for_speech(email.snippet)
    files = ""
    if email.attachments:
        files = f" It has {plural(len(email.attachments), 'attachment')}: {', '.join(a.name for a in email.attachments[:5])}."
    head = f"Email from {email.who}, {say_date(email.date)}. Subject: {email.subject}.{files}"
    if not text:
        return f"{head} It has no text.", ""
    if len(text) <= 900:
        return f"{head} It says: {text}", ""
    cut = text.rfind(". ", 400, 800)
    cut = cut + 1 if cut > 0 else 800
    return f"{head} It says: {text[:cut]}", text[cut:].strip()
