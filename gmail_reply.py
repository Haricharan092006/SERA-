"""Reply, reply to all and forward. The older conversation is kept below the new text."""
import re

from .gmail_attachments import fetch
from .gmail_contacts import Person
from .gmail_send import Draft
from .gmail_utils import GmailError


def _subject(prefix, subject):
    subject = "" if subject == "no subject" else subject
    return subject if re.match(rf"(?i){prefix}:", subject) else f"{prefix}: {subject}".strip()


def _quote(email):
    when = email.date.strftime("%a, %d %b %Y at %I:%M %p") if email.date else "an earlier date"
    lines = "\n".join(f"> {line}" for line in email.body[:60000].split("\n"))
    return f"On {when}, {email.who} <{email.sender}> wrote:\n{lines}"


def reply(email, body, me, everyone=False):
    if email.sender == me:                      # answering in a conversation where you wrote last
        to = [Person(n, a) for n, a in email.to if a != me] or [Person(me, me)]         # or a note to yourself
    else:
        to = [Person(n or email.sender_name, a) for n, a in email.reply_to] or [Person(email.sender_name, email.sender)]
    if not to or not to[0].address:
        raise GmailError("I cannot tell who sent that email.", "missing")
    if re.search(r"no-?reply|do-?not-?reply|notifications?@", to[0].address):
        raise GmailError(f"{email.who} uses an address that does not accept replies.", "input")
    cc, seen = [], {p.address for p in to} | {me}
    if everyone:
        for name, address in email.to + email.cc:
            if address not in seen:
                seen.add(address)
                cc.append(Person(name, address))
    return Draft(to=to, cc=cc, subject=_subject("Re", email.subject), body=body, quoted=_quote(email), thread_id=email.thread_id,
                 in_reply_to=email.message_id, references=email.references, kind="reply")


def forward(client, email, to, note=""):
    when = email.date.strftime("%a, %d %b %Y at %I:%M %p") if email.date else ""
    people = ", ".join(f"{n} <{a}>" if n else a for n, a in email.to)
    quoted = (f"---------- Forwarded message ---------\nFrom: {email.sender_name} <{email.sender}>\nDate: {when}\n"
              f"Subject: {email.subject}\nTo: {people}\n\n{email.body}")
    files = [(a.name, a.kind, fetch(client, email, a)) for a in email.attachments]
    return Draft(to=to, subject=_subject("Fwd", email.subject), body=note, quoted=quoted, carried=files, kind="forward")
