"""The state of the email conversation: what Sera asked last, and which draft is waiting for an answer."""
import re
import time
from enum import Enum

from .gmail_utils import log


class State(Enum):
    IDLE = "idle"
    COLLECTING_RECIPIENT = "collecting recipient"
    COLLECTING_SUBJECT = "collecting subject"
    COLLECTING_CONTENT = "collecting content"
    SELECTING_TONE = "selecting tone"
    GENERATING_EMAIL = "generating email"
    REVIEWING_DRAFT = "reviewing draft"
    WAITING_FOR_CONFIRMATION = "waiting for confirmation"
    SENDING_EMAIL = "sending email"
    VERIFYING_SEND = "verifying send"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    ERROR = "error"


WAIT = 300          # seconds in which a late "yes" still belongs to the question "Would you like me to send it?"

_SEND = r"(?:send|sent|sand)(?: (?:it|that|this|the|my|this|email|e-mail|mail|message|reply|draft|now|right now|away|off|to (?:him|her|them)))*"
_YES = rf"(?:(?:that is|that's|thats|it is|it's|its) (?:right|correct)|yes|yeah|yea|yep|yup|yah|ya|yas|haan|sure|ok|okay|okey|alright|all right|of course|absolutely|definitely|perfect|correct|confirm(?:ed)?(?: (?:it|and))?|i confirm|approved?|go ahead(?: and)?|do it|do that|please|sir|madam|ma'am|now|and|you can|you may|{_SEND})"
_APPROVES = re.compile(rf"{_YES}(?:[ ,.!]+{_YES})*")
_ONLY_POLITE = re.compile(r"(?:please|sir|madam|ma'am|now|and|you can|you may)(?:[ ,.!]+(?:please|sir|madam|ma'am|now|and|you can|you may))*")
_CANCEL = re.compile(r"(?:no|nope|nah|cancel|stop|abort|don'?t|do not|never ?mind|not now|forget|leave it|discard|wait)\b")
_CANCEL_ONLY = re.compile(r"(?:(?:no|nope|nah|cancel|stop|abort|don'?t|do not|never ?mind|not now|forget|leave|discard|wait|send|sent|it|that|this|the|email|mail|message|draft|please|thanks|thank you|now|yet|sending)[ ,.!]*)+")
_SAVE = re.compile(r"(?:yes |no |just |please |ok )*(?:save|keep|store)(?: (?:it|that|this|the (?:email|draft|message)|as|in|to|a|my|the|gmail|draft|drafts|folder|for later))*|(?:as a |in )?drafts?")


def plain_answer(text):
    """The answer in small letters, without punctuation at the ends and without Sera's name."""
    a = re.sub(r"\s+", " ", (text or "").lower().replace("’", "'")).strip(" .,!?")
    a = re.sub(r"^(?:(?:hey|hi|ok|okay) )?(?:sera|sara|sarah|siri|shera|zara|jara)\b[ ,.!]*", "", a)
    return re.sub(r"[ ,]+(?:sera|sara|sarah)$", "", a)


def handle_email_confirmation(answer):
    """'send', 'cancel', 'save', 'silent' or 'other' (a wish for a change, or something unclear).

    Only an answer that consists of nothing but approval counts as 'send'. "Yes, but make it shorter" does not.
    """
    a = plain_answer(answer)
    if not a:
        return "silent"
    if _SAVE.fullmatch(a):
        return "save"
    if _CANCEL.match(a) and _CANCEL_ONLY.fullmatch(a):
        return "cancel"
    if _APPROVES.fullmatch(a) and not _ONLY_POLITE.fullmatch(a):
        return "send"
    return "other"


class EmailSession:
    """Keeps the pending action. The draft itself holds recipient, subject, text and the draft number in Gmail."""
    def __init__(self):
        self.state = State.IDLE
        self.tone = ""
        self.topic = ""             # what the user asked for
        self.kind = ""              # such as "wedding invitation"
        self.missing = []
        self.versions = []          # (subject, body) before each change, for "undo"
        self.asked = ""             # fingerprint of the draft that was read aloud with the question whether to send it
        self.asked_at = 0.0
        self.interrupted = False    # another command came in between

    def to(self, state):
        if state is not self.state:
            log.info("email conversation: %s -> %s", self.state.value, state.value)
            self.state = state

    def question_asked(self, draft):
        self.asked, self.asked_at, self.interrupted = draft.fingerprint(), time.monotonic(), False
        self.to(State.WAITING_FOR_CONFIRMATION)

    def waiting_for(self, draft):
        """True when this exact draft was read aloud, and the question whether to send it is still open."""
        return (draft is not None and self.state in (State.WAITING_FOR_CONFIRMATION, State.ERROR) and not self.interrupted and
                time.monotonic() - self.asked_at < WAIT and self.asked == draft.fingerprint())

    def finish(self, state):
        self.to(state)
        self.asked, self.versions = "", []
