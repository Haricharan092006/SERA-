"""Writing and sending emails. Nothing here decides to send: gmail_voice asks you first."""
import hashlib
import html
import mimetypes
import os
import re
import time
from dataclasses import dataclass, field
from email.message import EmailMessage
from email.utils import formataddr

from .gmail_contacts import ADDRESS, Person
from .gmail_utils import GmailError, log, plural, say_address

MAX_FILES = 18_000_000      # Gmail allows 25 MB after encoding, which makes files a third larger


@dataclass
class Draft:
    to: list = field(default_factory=list)          # Person
    cc: list = field(default_factory=list)
    bcc: list = field(default_factory=list)
    subject: str = ""
    body: str = ""
    files: list = field(default_factory=list)       # paths
    carried: list = field(default_factory=list)     # (name, kind, bytes) from a forwarded email
    quoted: str = ""                                # the older conversation below the new text
    thread_id: str = ""
    in_reply_to: str = ""
    references: str = ""
    reply_to: str = ""
    kind: str = "email"                             # email, reply or forward
    written: bool = False                           # a composed email: also gets an HTML version with paragraphs
    draft_id: str = ""                              # its number in Gmail, once it was stored there
    stored: str = ""                                # fingerprint of the stored version

    def people(self):
        return self.to + self.cc + self.bcc

    def check(self):
        if not self.people():
            raise GmailError("The email has no recipient.", "input")
        for p in self.people():
            if not ADDRESS.match(p.address):
                raise GmailError(f"{p.address} is not a valid email address.", "input")
        blank = re.search(r"\[[A-Za-z][^\]\n]{1,40}\]", self.body)
        if blank:
            raise GmailError(f"The text still has a blank to fill in: {blank.group()}.", "input")
        if not self.body.strip() and not self.files and not self.quoted:
            raise GmailError("The email has no text.", "input")
        size = sum(len(data) for _, _, data in self.carried)
        for path in self.files:
            if not os.path.isfile(path):
                raise GmailError(f"The file {os.path.basename(path)} is no longer there.", "missing")
            size += os.path.getsize(path)
        if size > MAX_FILES:
            raise GmailError("The attachments are too large for Gmail.", "input")

    def build(self, sender):
        self.check()
        m = EmailMessage()
        one_line = lambda text: re.sub(r"[\r\n]+", " ", text).strip()
        m["From"] = sender
        for head, people in (("To", self.to), ("Cc", self.cc), ("Bcc", self.bcc)):
            if people:
                m[head] = ", ".join(formataddr((one_line(p.name) if p.name != p.address else "", p.address)) for p in people)
        m["Subject"] = one_line(self.subject) or "(no subject)"
        if self.reply_to:
            m["Reply-To"] = self.reply_to
        if self.in_reply_to:
            m["In-Reply-To"] = one_line(self.in_reply_to)
            m["References"] = one_line(f"{self.references} {self.in_reply_to}")
        m.set_content(self.body.rstrip() + (f"\n\n{self.quoted}" if self.quoted else "") + "\n")
        if self.written:
            m.add_alternative("<html><body>" + "".join(
                "<p>" + html.escape(block).replace("\n", "<br>") + "</p>" for block in re.split(r"\n{2,}", (self.body.rstrip() + ("\n\n" + self.quoted if self.quoted else "")).strip())
            ) + "</body></html>", subtype="html")
        for path in self.files:
            kind = mimetypes.guess_type(path)[0] or "application/octet-stream"
            with open(path, "rb") as file:
                m.add_attachment(file.read(), maintype=kind.split("/")[0], subtype=kind.split("/")[1], filename=os.path.basename(path))
        for name, kind, data in self.carried:
            main, _, sub = (kind if "/" in kind else "application/octet-stream").partition("/")
            if main in ("text", "message", "multipart"):
                main, sub = "application", "octet-stream"
            m.add_attachment(data, maintype=main, subtype=sub, filename=name)
        return m.as_bytes()

    def preview(self, with_addresses=True):
        """What Sera says before she asks whether to send."""
        def who(people):
            return ", ".join(f"{p.name}, {say_address(p.address)}" if with_addresses and p.name and p.name != p.address else
                             say_address(p.address) for p in people)
        said = f"{'Reply' if self.kind == 'reply' else 'Forward' if self.kind == 'forward' else 'Email'} to {who(self.to)}."
        if self.cc:
            said += f" C C: {who(self.cc)}."
        if self.bcc:
            said += f" B C C: {who(self.bcc)}."
        said += f" Subject: {(self.subject or 'no subject').rstrip('.!')}."
        text = re.sub(r"\s+", " ", self.body).strip()
        if text:
            said += f" The message says: {text if len(text) < 1500 else text[:1400].rsplit(' ', 1)[0] + ', and so on.'}" + ('' if text[-1] in '.!?' else '.')
        names = [f"{os.path.basename(f)} from {os.path.basename(os.path.dirname(f))}" for f in self.files] + [n for n, _, _ in self.carried]
        if names:
            said += f" {plural(len(names), 'attachment')}: {', '.join(names)}."
        return said

    def fingerprint(self):
        parts = [",".join(sorted(p.address for p in self.people())), self.subject, self.body, ",".join(self.files)]
        return hashlib.sha256("\n".join(parts).encode()).hexdigest()


class GmailSender:
    def __init__(self, client):
        self.client = client
        self._sent = {}                     # fingerprint -> time

    def sent_recently(self, draft):
        return time.time() - self._sent.get(draft.fingerprint(), 0) < 900

    def save(self, draft):
        """Keep it in the Drafts folder of Gmail. An older version of the same draft is replaced."""
        old, mark = draft.draft_id, draft.fingerprint()
        draft.draft_id = self.client.create_draft(draft.build(self.client.me()), draft.thread_id or None)
        draft.stored = mark
        if not self.client.draft_exists(draft.draft_id):
            raise GmailError("Gmail did not keep the draft.", "api")
        if old:
            try:
                self.client.delete_draft(old)
            except GmailError:
                pass                        # it was already gone
        return draft.draft_id

    def send_gmail_message(self, draft):
        """Send once. Returns the id of the sent message, or None when the answer got lost but the email went out.

        The email is first stored as a draft. Gmail deletes a draft at the moment it is sent. After a lost
        connection the draft therefore tells the truth: still there means not sent, gone means sent.
        """
        if draft.draft_id and not self.client.draft_exists(draft.draft_id):
            log.info("an earlier attempt had already sent this email")
            return None
        if not draft.draft_id or draft.stored != draft.fingerprint():
            self.save(draft)
        for attempt in range(3):
            try:
                return self.client.send_draft(draft.draft_id).get("id")
            except GmailError as problem:
                if problem.kind not in ("network", "quota", "missing"):
                    raise GmailError(f"The email was not sent. {problem} It is in your Drafts folder.", problem.kind)
                time.sleep(2 * (attempt + 1))
                try:
                    still_there = self.client.draft_exists(draft.draft_id)
                except GmailError:
                    continue                # no connection: the next round tries to look again
                if not still_there:
                    return None
        raise GmailError("I could not reach Gmail, so I could not confirm that the email was sent. I kept it. "
                         "When the internet works again, say: try again. I will check first, so it cannot go out twice.", "uncertain")

    def verify_gmail_delivery(self, draft, message_id=None):
        """Look at the message in Gmail. Returns its id only when it carries the label SENT."""
        message_id = message_id or self._find_sent(draft)
        if message_id and "SENT" in self.client.message(message_id, full=False).get("labelIds", []):
            self._sent[draft.fingerprint()] = time.time()
            log.info("sent %s %s", draft.kind, message_id)
            return message_id
        raise GmailError("The email left the Drafts folder, but I cannot see it in Sent yet. Please check before you send it again.", "uncertain")

    def send(self, draft):
        return self.verify_gmail_delivery(draft, self.send_gmail_message(draft))

    def _find_sent(self, draft):
        first = draft.people()[0].address
        subject = re.sub(r'["\\]', " ", draft.subject)
        for _ in range(3):                  # the search of Gmail can be a few seconds late
            found = self.client.find_ids(f'in:sent newer_than:1d to:{first} subject:"{subject}"', 1)
            if found:
                return found[0]
            time.sleep(3)
        return None


def person(address, name=""):
    return Person(name or address, address)
