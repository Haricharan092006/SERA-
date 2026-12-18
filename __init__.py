"""Gmail for SERA AI, through the official Gmail API.

sera_assistant.py uses GmailAssistant. The five functions below have the same names as in the old
sera_gmail.py, so that your other scripts keep working.
"""
from .gmail_utils import GmailError
from .gmail_voice import GmailAssistant

__all__ = ["GmailAssistant", "GmailError", "get_unread_emails", "search_emails", "get_full_email", "send_email", "reply_to_email"]
_client = None


def _shared():
    global _client
    if _client is None:
        from .gmail_client import GmailClient
        _client = GmailClient(notify=print)
    return _client


def _lines(emails):
    return "\n\n".join(f"{e.line()}. Preview: {e.snippet}" for e in emails)


def get_unread_emails(max_results=5):
    from .gmail_read import GmailReader
    return _lines(GmailReader(_shared()).find("in:inbox is:unread", max_results, full=False)) or "You have no unread emails."


def search_emails(query, max_results=5):
    from .gmail_read import GmailReader
    return _lines(GmailReader(_shared()).find(query, max_results, full=False)) or "I could not find any matching emails."


def get_full_email(query):
    from .gmail_read import GmailReader
    found = GmailReader(_shared()).find(query, 1)
    return f"From: {found[0].who} <{found[0].sender}>\nSubject: {found[0].subject}\n\n{found[0].body}" if found else \
        "I could not find any matching emails."


def send_email(to, subject, body):
    """Sends at once. Ask the user before you call it."""
    from .gmail_send import Draft, GmailSender, person
    return GmailSender(_shared()).send(Draft(to=[person(to)], subject=subject, body=body))


def reply_to_email(query, reply_body):
    """Sends at once. Ask the user before you call it."""
    from .gmail_read import GmailReader
    from .gmail_reply import reply
    from .gmail_send import GmailSender
    client = _shared()
    return GmailSender(client).send(reply(GmailReader(client).latest(query), reply_body, client.me()))
