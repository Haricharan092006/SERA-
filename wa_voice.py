"""Voice and text commands for WhatsApp Desktop. This is the only file here that talks to the user."""
import os
import re
import time
from enum import Enum

from sera_gmail.gmail_attachments import DANGEROUS, SAFE_TO_OPEN, find_files, known_folder, open_file
from sera_gmail.gmail_session import handle_email_confirmation, plain_answer
from sera_gmail.gmail_utils import GmailError, log, plural, polish
from sera_gmail.gmail_writer import TONES, identify_email_tone, likely_mishearing

from .wa_ai import WhatsAppAI
from .wa_desktop import SeveralChats, WhatsAppDesktop
from .wa_screen import WhatsAppError, key
from .wa_window import device_problem


class State(Enum):
    IDLE = "idle"
    OPENING_WHATSAPP = "opening WhatsApp"
    WAITING_FOR_LOGIN = "waiting for login"
    WHATSAPP_READY = "WhatsApp ready"
    OPENING_CHAT = "opening chat"
    READING_MESSAGES = "reading messages"
    COMPOSING_MESSAGE = "composing message"
    WAITING_FOR_CONFIRMATION = "waiting for confirmation"
    SENDING_MESSAGE = "sending message"
    INITIATING_CALL = "initiating call"
    ACTIVE_CALL = "active call"
    RECORDING = "recording"
    ERROR = "error"
    CANCELLED = "cancelled"


CONTEXT = 600       # seconds in which "reply", "read it" or "hang up" still mean WhatsApp
WAIT = 300          # seconds in which a late "yes" still belongs to the open question
_NUMBERS = {w: i for i, w in enumerate("one two three four five six seven eight nine ten".split(), 1)} | {w: i for i, w in enumerate("first second third fourth fifth".split(), 1)}
_SAY = r"(?:saying|that says|and say|telling (?:him|her|them))(?: that)?"
_FILE = r"(?:report|resume|cv|assignment|file|document|pdf|photo|picture|image|presentation|ppt|notes|spreadsheet|certificate|letter|screenshot|syllabus|video|project)s?"
_STARTS = r"(?:that|to|i|i'm|i'll|i've|i'd|we|we'll|we're|he|she|they|you|it|it's|the|this|there|please|happy|good|thank|thanks|congratulations|sorry|yes|no|ok|okay|hi|hello|are|is|can|could|will|don't|do|come|call|my|what|where|when|how|why|let|all)"
_NOBODY = r"(?:me|it|him|her|them|you|us|this|that|a|an|the function|everyone)\b"


def normal(command):
    c = " " + command.lower().replace("’", "'").strip(" .,?!") + " "
    c = re.sub(r"\bwhat'?s\s?app\b|\bwhat's up(?= (?:message|chat|call|group))", "whatsapp", c)
    c = re.sub(r"\b(video|voice|audio) ?calls?\b", r"\1 call", c)
    c = re.sub(r"^\s*(?:(?:(?:hey )?sera|please|can you|could you|will you|i want (?:you )?to|now|okay|ok)\b[ ,]*)+(?=\w)", "", c)
    c = re.sub(r"\s+(?:please|for me|now)\s*$", "", c)
    return re.sub(r"\s+", " ", c).strip()


def without_app(c):
    """The command without 'WhatsApp', which only says where."""
    c = re.sub(r"\b(?:on|in|through|via|using|from|by) (?:my )?whatsapp(?: desktop)?\b", " ", c)
    return re.sub(r"\s+", " ", re.sub(r"\b(?:my )?whatsapp(?: desktop)?\b", " ", c)).strip()


class WhatsAppAssistant:
    def __init__(self, speak, listen, said_yes, ask_ai, listen_long=None, record=None, transcribe=None, make_speech=None, desktop=None, clock=time.monotonic):
        """record(): waits while the user speaks. transcribe(path) -> text. make_speech(text, path) writes a sound file."""
        self.speak, self._listen, self.said_yes = speak, listen, said_yes
        self._listen_long = listen_long or listen
        self.record, self.transcribe, self.make_speech = record, transcribe, make_speech
        self.desk, self.ai, self.clock = desktop or WhatsAppDesktop(), WhatsAppAI(ask_ai), clock
        self.state = State.IDLE
        self.pending = None                 # {"do": function, "ask": question, "chat": name, "kind": ..., "text": ...}
        self.asked_at, self.interrupted = 0.0, False
        self.last_used = -1e9
        self.heard = []                     # messages that were read aloud last
        self.spoken = set()                 # what was already read aloud, as numbers without content
        self.saved = []
        self.in_call = ""
        self.watching = os.getenv("SERA_WHATSAPP_WATCH", "").strip().lower() in ("yes", "true", "1")
        self._watched, self._next_look, self._ringing = None, 0.0, ""
        self._rules = [(re.compile(p), f, scope) for p, f, scope in self._commands()]

    # ------------------------------------------------------------ is this for WhatsApp?
    @property
    def active(self):
        return self.clock() - self.last_used < CONTEXT

    @property
    def waiting(self):
        return self.pending is not None and not self.interrupted and self.clock() - self.asked_at < WAIT

    def interrupt(self):
        """Another part of Sera handled a command. A later 'yes' no longer belongs to WhatsApp."""
        self.interrupted = True

    def _match(self, command):
        c = normal(command)
        named = "whatsapp" in c
        if re.search(r"\b(?:e-?mails?|gmail|inbox)\b", c) and not named or "whatsapp web" in c:
            return None
        short = without_app(c)
        for pattern, function, scope in self._rules:
            if not {"any": True, "app": named, "context": named or self.active, "call": named or bool(self.in_call), "ring": named or bool(self._ringing), "saved": bool(self.saved) and self.active}[scope]:
                continue
            m = pattern.match(short)
            if m:
                return function, {k: (v or "").strip() for k, v in m.groupdict().items()}
        return (None, {}) if named and not re.match(r"(?:what is|who|how|why|explain|write|search (?:google|youtube))\b", c) else None

    def wants(self, command):
        if self.waiting and handle_email_confirmation(command) != "other":
            return True
        if self.pending is not None and self.active and re.match(r"(?:send it|try again|send it again|cancel (?:it|the (?:message|call)))$", normal(command)):
            return True
        return self._match(command) is not None

    # ------------------------------------------------------------ the command table
    def _commands(self):
        who = r"(?P<who>(?!" + _NOBODY + r").+?)"
        chat = r"(?:chat|conversation|messages?)"
        return [
            # (pattern, what to do, scope). any: always WhatsApp. context: after another WhatsApp command. app: only with the word WhatsApp.
            (r"(?:open|start|launch|show|bring up|go to)(?: the)?(?: app)?$", self.open_app, "app"),
            (r"(?P<what>maximi[sz]e|minimi[sz]e|close|exit|quit)(?: the)?(?: app| window)?$", self.window, "app"),
            (r"(?:check|status|is (?:connected|ready|working|open)|is it connected)(?: status)?$", self.status, "app"),
            (r"(?:watch|monitor|tell me about new|notify me about|announce)(?: for)?(?: my)?(?: new)?(?: messages?| calls?| and| notifications?)*$", lambda: self.watch(True), "app"),
            (r"(?:stop|don't|do not|turn off) (?:watch|watching|monitor|monitoring|notify|announc\w+|notifications?)(?: me)?(?: my)?(?: messages?| notifications?)?$", lambda: self.watch(False), "app"),
            # ---- calls
            (r"(?:end|disconnect|cut|finish|stop|cancel|hang up|drop)(?: the| this| my)?(?: voice| video)? call$|hang up(?: the (?:phone|call))?$|disconnect(?: the)? call$", self.end_call, "any"),
            (r"disconnect$|end it$|cut it$", self.end_call, "call"),
            (r"(?P<what>mute|unmute|turn off|turn on|switch off|switch on|stop|start)(?: my| the)? (?P<thing>mic|microphone|camera|webcam|video|myself)$|(?P<what2>mute|unmute)(?: me| myself)?$", self.switch, "call"),
            (r"(?P<what>mute|unmute|turn off|turn on|switch off|switch on)(?: my| the)? (?P<thing>mic|microphone|camera|webcam)(?: in the call)?$", self.switch, "any"),
            (r"(?:answer|accept|pick up|take)(?: the| this| it)?(?: call)?$", lambda: self.answer(True), "ring"),
            (r"(?:decline|reject|ignore|refuse)(?: the| this| it)?(?: call)?$", lambda: self.answer(False), "ring"),
            (r"(?:call|is the call)(?: status| connected)?$|(?:what is|what's) the call status$", self.call_status, "call"),
            (r"(?:make|start|place|do|give|have)(?: me)?(?: a| an)? (?:(?P<kind>video|voice|audio) )?call(?: to| with| for)? " + who + r"$", self.call, "any"),
            (r"(?P<kind>video|voice|audio) call(?: to| with)? " + who + r"$", self.call, "any"),
            (r"(?:call|phone|ring|dial) (?:up )?" + who + r"(?: (?:with|by|on) (?P<kind>video|voice))?$", self.call, "any"),
            # ---- voice notes
            (r"send (?:an? )?(?:voice (?:message|note)|audio message|recording) to " + who + r"(?: " + _SAY + r" (?P<text>.+))?$", self.voice_note, "any"),
            (r"send " + who + r" (?:an? )?(?:voice (?:message|note)|audio message)(?: " + _SAY + r" (?P<text>.+))?$", self.voice_note, "any"),
            (r"play (?:the |his |her |that |this )?(?:last |latest )?(?:voice (?:message|note)|audio message)(?: (?:from|of) " + who + r")?$", self.play_note, "any"),
            (r"(?P<what>transcribe|read|summari[sz]e|what (?:does|did)) (?:the |his |her |that |this )?(?:last |latest )?voice (?:message|note)(?: say)?(?: (?:from|of) " + who + r")?$", self.read_note, "any"),
            # ---- files
            (r"send (?P<file>(?:my |the |a |this )?(?:[\w' -]+ )?" + _FILE + r")(?: file)? to " + who + r"$", self.send_file, "context"),
            (r"(?:send|share) (?P<file>(?:my |the )?(?:[\w' -]+ )?" + _FILE + r")(?: file)? (?:to|with|in) (?P<who>(?:my |the )?(?:[\w' -]+ )?group)$", self.send_file, "any"),
            (r"share (?P<file>.+?) (?:with|in|to) " + who + r"$", self.send_file, "any"),
            (r"(?:download|save) (?:the |that |this |his |her )?(?:last |latest )?(?P<what>file|document|pdf|photo|picture|image|video|attachment|voice (?:message|note))(?: (?:from|of) " + who + r")?$", self.download, "context"),
            (r"open (?:the |that |this )?(?:downloaded |saved )(?:file|document|photo|picture|image|video)$|open (?:it|the file)$", self.open_saved, "saved"),
            # ---- reading
            (r"(?:who (?:has )?(?:messaged|texted|wrote)(?: to)? me|tell me who (?:messaged|texted|wrote(?: to)?) me|who sent me (?:a )?messages?)$", lambda: self.unread("names"), "any"),
            (r"(?:do i have(?: any)?|any|are there(?: any)?|check(?: for| my)?|have i got(?: any)?|how many)(?: new| unread| my)* messages?(?: do i have)?$|check$", lambda: self.unread("ask"), "app"),
            (r"(?:read|tell me|show(?: me)?)(?: out)?(?: all)?(?: of)?(?: my| the)*(?: new| unread)+ (?P<group>group )?messages?(?: aloud)?$", lambda group: self.unread("ask", bool(group)), "any"),
            (r"(?:read|check)(?: all)?(?: my| the)* messages$", lambda: self.unread("ask"), "any"),
            (r"summari[sz]e (?:my |the |all )*(?:unread |new )?messages$", lambda: self.unread("summary"), "any"),
            (r"read (?:the |my )?(?P<count>last|latest|newest|recent|last \w+|latest \w+) (?P<group>group )?messages?(?: (?:from|of|with|in) " + who + r")?$", self.read, "context"),
            (r"read (?:the )?(?P<count>last|latest|newest|recent|last \w+|latest \w+|new|unread)? ?(?:messages?|texts?) (?:from|of|in) " + who + r"$", self.read, "any"),
            (r"(?:read|what (?:did|does|has)) " + who + r"(?:'s)? (?P<count>last|latest|new|unread)? ?(?:messages?|say|send(?: me)?|written|write|sent)$", self.read, "any"),
            (r"(?:find|show me|what (?:is|was)) " + who + r"'s (?P<count>last|latest) message$", self.read, "any"),
            (r"read (?:the |my )?(?P<count>complete|whole|full|entire|all) (?:chat|conversation|messages)(?: (?:from|of|with) " + who + r")?$", self.read, "any"),
            (r"read (?:this |the |that )?" + chat + r"$|read it(?: again)?$|read (?P<count>them|again)$", lambda count="": self.read("", "last five"), "context"),
            (r"summari[sz]e (?:the |my |this )?(?:chat|conversation|group|messages?|activity)(?: (?:from|of|with|in) " + who + r")?$|summari[sz]e " + r"(?P<who2>.+? (?:chat|conversation|group))$", lambda who="", who2="": self.summarize(who or who2), "any"),
            (r"(?:show|read|list|tell me)(?: me)?(?: my| the)? recent (?:chats|conversations)$", self.recent, "any"),
            # ---- searching
            (r"(?:find|search(?: for)?|look for|show me)(?: all| the| my)* messages? (?:containing|about|with the word|with) (?:the word )?(?P<words>.+)$", self.search, "any"),
            (r"(?:search(?: for)?|find|look for) (?P<words>.+)$", self.search, "app"),
            (r"find (?:the )?messages? from " + who + r"(?: (?:last week|yesterday|today|this week))$", lambda who: self.read(who, "all"), "any"),
            # ---- replying (before sending, because "reply" is never a name)
            (r"(?:reply|respond|answer)(?: to)?(?: (?:the )?(?:last|latest|newest)(?: unread)? message)?(?: (?:from|of|in) " + who + r")?(?:,? " + _SAY + r" (?P<text>.+))?$", self.reply, "context"),
            (r"(?:reply|respond|answer) to (?:all (?:the |of the )?messages (?:from|of) )?" + who + r"(?:,? " + _SAY + r" (?P<text>.+))?$", self.reply, "any"),
            (r"(?:reply|respond|answer) (?P<tone>(?:in an? )?(?:" + "|".join(TONES) + r")(?:ly)?(?: (?:tone|way))?)$|(?:send|write|suggest|generate)(?: me)? an? (?P<tone2>\w+ )?reply$", self.reply, "context"),
            (r"(?:reply|respond|answer),? (?P<text>.+)$", self.reply, "context"),
            # ---- sending
            (r"send(?: an?| the)?(?: text)? ?(?:message)?$", lambda: self.send("", ""), "app"),
            (r"(?:send|write)(?: an?| the)?(?: text)? (?:message|text) to " + who + r"(?:,? (?:" + _SAY + r"|that) (?P<text>.+))?$", self.send, "any"),
            (r"(?:send|write) to " + who + r",? " + _SAY + r" (?P<text>.+)$", self.send, "any"),
            (r"(?:send|write) " + who + r" an?(?: text)? message(?:,? (?:" + _SAY + r"|that) (?P<text>.+))?$", self.send, "any"),
            (r"send an?(?: text)? message (?:in|on) " + who + r",? (?:" + _SAY + r"|that) (?P<text>.+)$", self.send, "any"),
            (r"(?:message|text|tell|inform) " + who + r",? (?:" + _SAY + r"|that) (?P<text>.+)$", self.send, "any"),
            (r"(?:message|text|tell) (?P<rest>(?!" + _NOBODY + r").+)$", self.tell, "any"),
            (r"(?:message|text) " + who + r"$", self.send, "any"),
            # ---- chats and names
            (r"(?:open|show|go to) (?:the )?(?:chat|conversation|group)(?: chat)? (?:with|of|called|named) " + who + r"$", self.open_chat, "any"),
            (r"(?:open|show|go to) " + who + r"(?:'s)? (?:chat|conversation)$", self.open_chat, "any"),
            (r"(?:open|show|go to) (?P<who>(?:my |the )?.+ group)$", self.open_chat, "any"),
            (r"(?:open|find|search|show) (?:the )?(?:contact |group )?" + who + r"$", self.open_chat, "app"),
            (r"(?:go )?back to (?:the )?(?:chat list|chats)$|(?:show|open) (?:the |my )?(?:chat list|chats|all chats)$", self.recent, "any"),
            (r"(?:remember|save) (?:that )?(?P<nick>my .+?) is (?:saved as |called )?(?P<who>.+)$", self.nickname, "context"),
        ]

    # ------------------------------------------------------------ entry
    def handle(self, command):
        """Returns True when the command was for WhatsApp."""
        if not self.wants(command):
            self.interrupt()
            return False
        self.last_used = self.clock()
        try:
            self._handle(command)
        except SeveralChats:
            self.speak("More than one chat fits that name. Please say the full name.")
        except _Cancelled:
            self.pending = None
            self._to(State.CANCELLED)
            self.speak("Okay, cancelled. Nothing was sent.")
        except (WhatsAppError, GmailError) as problem:
            self._to(State.ERROR)
            log.info("WhatsApp: told the user (%s)", problem.kind)
            self.speak(str(problem))
        except Exception:
            self._to(State.ERROR)
            log.exception("WhatsApp command failed")
            self.speak("Something went wrong with WhatsApp. The details are in sera_gmail.log.")
        self.last_used = self.clock()
        return True

    def _handle(self, command):
        if self.pending is not None:
            action = handle_email_confirmation(command)
            if self.waiting and action == "send" or re.match(r"(?:send it|try again|send it again)$", normal(command)):
                return self._do_pending() if self.waiting else self._ask_pending()
            if self.waiting and action == "cancel" or re.match(r"cancel\b", normal(command)):
                raise _Cancelled()
        found = self._match(command)
        if found is None or found[0] is None:
            self.speak("I did not understand that WhatsApp command. Say, for example: send a message to Rahul, read my unread messages, or video call Priya.")
            return None
        function, values = found
        self.pending = None
        return function(**values)

    def _to(self, state):
        if state is not self.state:
            log.info("WhatsApp: %s -> %s", self.state.value, state.value)
            self.state = state

    # ------------------------------------------------------------ questions
    def ask(self, question, long=False):
        self.speak(question)
        listen = self._listen_long if long else self._listen
        answer = (listen() or "").strip()
        if not answer:
            self.speak("I did not hear you. " + (question if len(question) < 90 else "Please say it again."))
            answer = (listen() or "").strip()
        if re.fullmatch(r"(?:cancel|stop|never ?mind|forget it|leave it|cancel it|nothing)", plain_answer(answer)):
            raise _Cancelled()
        return answer

    def approves(self, answer):
        return self.said_yes(answer) or handle_email_confirmation(answer) == "send"

    def confirm(self, question):
        answer = self.ask(question)
        if not self.approves(answer):
            raise _Cancelled()

    def _question(self, question, do, **about):
        """Ask before something happens. The question stays open, so a late 'yes' still works."""
        self.pending = {"ask": question, "do": do, **about}
        return self._ask_pending()

    def _ask_pending(self):
        silent = 0
        while self.pending is not None:
            p = self.pending
            if silent != 1:
                self.speak(p["ask"])
            self._to(State.WAITING_FOR_CONFIRMATION)
            self.asked_at, self.interrupted = self.clock(), False
            answer = self._listen() or ""
            action = handle_email_confirmation(answer)
            if action == "send":
                return self._do_pending()
            if action == "cancel":
                raise _Cancelled()
            if action == "silent":
                silent += 1
                if silent > 1:
                    self.asked_at = self.clock()
                    self.speak("I did nothing. It is still ready. Say yes, or cancel.")
                    return None
                self.speak("I did not hear you. Say: yes, send it. Or: cancel." if p.get("text") else "I did not hear you. Say: yes, that's right. Or: cancel.")
                continue
            silent = 0
            if p.get("text") and self._change(answer):
                continue
            self.speak("I did not understand that, so I did nothing.")
            p["misses"] = p.get("misses", 0) + 1
            if p["misses"] > 2:
                return None
        return None

    def _do_pending(self):
        p, self.pending = self.pending, None
        try:
            return p["do"]() if p["do"] else self._send(p["chat"], p["text"])
        except (WhatsAppError, GmailError) as problem:
            if problem.kind not in ("uncertain", "input"):      # never repeat what may already be out
                self.pending, self.interrupted = p, True
                raise type(problem)(f"{problem} Say: try again, or: cancel it.", problem.kind)
            raise

    # ------------------------------------------------------------ opening
    def open_app(self):
        self._to(State.OPENING_WHATSAPP)
        self.speak("Opening WhatsApp.")
        state = self.desk.open(big=True)
        if state == "login":
            self._to(State.WAITING_FOR_LOGIN)
            self.speak("Please log in. On your phone, open WhatsApp, Linked devices, and scan the code on the screen. I will wait three minutes.")
            if not self.desk.wait_for_login():
                raise WhatsAppError("WhatsApp is still not logged in. Say open WhatsApp when you are ready.", "login")
            state = "ready"
        if state != "ready":
            raise WhatsAppError("WhatsApp is open, but it is not ready yet. It may still be loading your chats.", "ui")
        self._to(State.WHATSAPP_READY)
        self.speak("WhatsApp is ready. What would you like me to do?" if not self.desk.look().offline else "WhatsApp is open, but it has no internet connection.")

    def window(self, what=""):
        if not self.desk.window.running():
            self.speak("WhatsApp is not open.")
        elif what.startswith("max"):
            self.desk.window.focus(True)
            self.speak("Done.")
        elif what.startswith("min"):
            self.desk.window.minimize()
            self.speak("Done.")
        else:
            self.desk.window.close()
            self.speak("WhatsApp is closed. You stay logged in.")

    def status(self):
        if not self.desk.window.running():
            self.speak("WhatsApp is not open.")
            return
        s = self.desk.look()
        self.speak({"ready": "WhatsApp is connected and ready." if not s.offline else "WhatsApp is open, but has no internet connection.", "login": "WhatsApp is waiting for your login.",
                    "loading": "WhatsApp is loading your chats."}.get(s.state, "WhatsApp is open, but I do not recognize its screen."))

    # ------------------------------------------------------------ choosing the right chat
    def chat(self, who):
        """Open the chat for a spoken name. Asks when several fit, or when the name only sounds similar."""
        self._to(State.OPENING_CHAT)
        who = re.sub(r"\s+(?:on|in|at)$", "", who)
        if not who:
            return self.desk.use_open_chat()
        for _ in range(3):
            try:
                return self.desk.open_chat(who)
            except SeveralChats as several:
                chats = several.chats[:5]
                if len(chats) == 1:
                    if self.approves(self.ask(f"Did you mean {chats[0].title}?")):
                        return self.desk.open_chat(chats[0].title, (chats[0].title, 0))
                    who = plain_answer(self.ask("Please say the full name."))
                    continue
                same = len({key(c.title) for c in chats}) == 1
                names = " ".join(f"{i}. {c.title}{', last message ' + c.when if same and c.when else ''}." for i, c in enumerate(chats, 1))
                answer = plain_answer(self.ask(f"I found {len(chats)} chats. {names} Which number?"))
                m = re.search(r"\b(\d|" + "|".join(_NUMBERS) + r")\b", answer)
                index = (int(m.group()) if m.group().isdigit() else _NUMBERS[m.group()]) - 1 if m else next((i for i, c in enumerate(chats) if key(c.title) == key(answer)), -1)
                if 0 <= index < len(chats):
                    place = sum(key(c.title) == key(chats[index].title) for c in chats[:index])
                    return self.desk.open_chat(chats[index].title, (chats[index].title, place))
                who = answer or who
            except WhatsAppError as problem:
                if problem.kind != "missing" or "find" not in str(problem):
                    raise
                plain = self.desk.plain(who)
                if re.match(r"(?:my|our) ", who) and plain not in self.desk.nicknames():
                    real = plain_answer(self.ask(f"I do not know the WhatsApp name of your {plain}. Under which name is it saved?"))
                    if real:
                        title = self.chat(real)
                        self.desk.save_nickname(who, title)
                        self.speak(f"I will remember that your {plain} is {title}.")
                        return title
                answer = plain_answer(self.ask(f"{problem} Please say the name again."))
                if not answer:
                    raise
                who = answer
        raise WhatsAppError("I could not find out which chat you mean, so I stopped.", "input")

    def open_chat(self, who=""):
        self.speak(f"Opened the chat with {self.chat(who)}.")

    def nickname(self, nick="", who=""):
        title = self.chat(who)
        self.desk.save_nickname(nick, title)
        self.speak(f"I will remember that {nick.replace('my', 'your', 1)} is {title}.")

    def recent(self):
        self.desk.ready()
        chats = self.desk.recent()
        self.speak("Your recent chats: " + ", ".join(c.title + (f" with {plural(c.unread, 'unread message')}" if c.unread else "") for c in chats) + "." if chats else "I see no chats.")

    # ------------------------------------------------------------ reading
    @staticmethod
    def line(m, chat, who=True):
        name = "You" if m.mine else m.sender or chat
        what = {"text": m.text, "voice note": f"a voice message{' of ' + m.text if m.text else ''}", "document": f"a document called {m.text}", "picture": "a picture" + (f", with the text: {m.text}" if m.text else ""),
                "video": "a video", "sticker": "a sticker", "call": m.text or "a call", "deleted": "a deleted message"}[m.kind]
        return (f"{name}: {what}" if m.kind == "text" else f"{name} sent {what}" if m.kind != "call" else what) if who else what

    def _read_out(self, chat, messages):
        self._to(State.READING_MESSAGES)
        self.heard = messages
        last = None
        lines = []
        for m in messages:
            name = "You" if m.mine else m.sender or chat
            lines.append(self.line(m, chat) if name != last or m.kind != "text" else m.text)
            last = name
            self.spoken.add(hash((key(chat), m.day, m.time, m.text)))
        for start in range(0, len(lines), 6):           # in parts, so that Esc can stop them
            self.speak(". ".join(x.rstrip(".") for x in lines[start:start + 6]) + ".")

    def unread(self, how="ask", groups=False):
        self.desk.ready()
        chats = self.desk.unread(groups)
        if not chats:
            self.speak("You have no unread group messages." if groups else "You have no unread WhatsApp messages.")
            return
        names = [c.title for c in chats]
        listed = ", ".join(names[:-1]) + (" and " if len(names) > 1 else "") + names[-1]
        said = f"You have {plural(sum(c.unread for c in chats), 'unread message') if all(c.counted for c in chats) else 'unread messages'} from {listed}."
        if how == "names":
            self.speak(said)
            return
        if how == "ask":
            answer = plain_answer(self.ask(said + " Should I read them one by one, summarize them, or read only the previews? Opening a chat marks it as read."))
            how = ("summary" if re.search(r"summar|short", answer) else "preview" if re.search(r"preview|without|only", answer) else
                   "read" if self.approves(answer) or re.search(r"one by one|read|all|aloud|them|first", answer) else "")
            if not how:
                self.speak("Okay, I left them unread.")
                return
        if how == "preview":
            self.speak(" ".join(f"{c.title}: {c.preview or 'no preview'}." for c in chats[:10]))
            return
        for c in chats[:10]:
            self.desk.open_chat(c.title, (c.title, 0))
            messages = self.desk.messages()
            fresh = [m for m in messages if m.unread] or [m for m in messages if not m.mine][-c.unread:]
            if how == "summary" and len(fresh) > 2:
                try:
                    self.speak(f"{c.title}: {self.ai.summary(c.title, fresh)}")
                    continue
                except GmailError as problem:
                    self.speak(f"{problem} I will read them instead.")
            if len(fresh) < c.unread:
                self.speak(f"{c.title} has {c.unread} unread messages. WhatsApp shows me the last {len(fresh)}.")
            self._read_out(c.title, fresh)

    def read(self, who="", count="", group=""):
        chat = self.chat(who)
        words = count.split()
        wanted = next((int(w) if w.isdigit() else _NUMBERS[w] for w in words if w.isdigit() or w in _NUMBERS), 0)
        everything = any(w in ("complete", "whole", "full", "entire", "all") for w in words)
        messages = self.desk.messages(more=3 if everything or wanted > 10 else 0)
        if not messages:
            raise WhatsAppError(f"I see no readable messages in the chat with {chat}.", "missing")
        if any(w in ("new", "unread") for w in words):
            messages = [m for m in messages if m.unread]
            if not messages:
                self.speak(f"There are no unread messages from {chat}.")
                return
        elif everything:
            self.speak(f"WhatsApp shows me the last {len(messages)} messages with {chat}.")
        elif wanted:
            messages = messages[-wanted:]
        elif words:                                     # the last message of the other person
            messages = [m for m in messages if not m.mine][-1:] or messages[-1:]
        else:
            messages = [m for m in messages if not m.mine][-3:] or messages[-3:]
        self._read_out(chat, messages)

    def summarize(self, who=""):
        chat = self.chat(who)
        self.speak(self.ai.summary(chat, self.desk.messages(more=2)))

    def search(self, words=""):
        words = re.sub(r"\b(?:i )?(?:received|got|sent)\b|\b(?:yesterday|today|last week|this week|last month)\b", "", words)
        words = " ".join(re.sub(r"^(?:the|a|my)\s+", "", words.strip()).split())
        screen = self.desk.search(words)
        hits = [c for c in screen.chats if c.section == "messages"]
        chats = [c for c in screen.chats if c.section != "messages"]
        if not hits and not chats:
            self.speak(f"WhatsApp shows nothing for {words}. It searches only the messages that are stored on this computer.")
            return
        if hits:
            self.speak(f"WhatsApp shows {plural(len(hits), 'message')} for {words}. " + " ".join(f"{i}. In {c.title}{', ' + c.when if c.when else ''}: {c.preview[:120]}." for i, c in enumerate(hits[:4], 1)))
        else:
            self.speak(f"I found no message with {words}, only these chats: " + ", ".join(c.title for c in chats[:4]) + ".")

    # ------------------------------------------------------------ sending
    def _trusted(self, chat):
        """Chats in SERA_WHATSAPP_TRUSTED in .env get dictated messages without a question. Empty by default."""
        return key(chat) in {key(x) for x in os.getenv("SERA_WHATSAPP_TRUSTED", "").split(",") if x.strip()}

    def tell(self, rest=""):
        """'tell rahul sharma i will be late': find out where the name ends."""
        words = rest.split()
        if len(words) < 2:
            return self.send(rest, "")
        cut = next((i for i, w in enumerate(words) if i and re.fullmatch(_STARTS, w)), 0)
        if not cut:
            titles = [key(t) for t in list(self.desk.nicknames()) + [c.title for c in (self.desk.ready(), self.desk.recent(20))[1]]]
            cut = next((n for n in (4, 3, 2, 1) if len(words) > n and any(" ".join(words[:n]) == t or n == 1 and words[0] == t.split()[0] for t in titles)), 1)
        who, text = " ".join(words[:cut]), " ".join(words[cut:])
        return self.send(who, re.sub(r"^that\s+", "", text))

    @staticmethod
    def message_text(text):
        """'to call me' becomes 'Please call me'."""
        text = re.sub(r"^(?:that|saying)\s+", "", text.strip())
        m = re.match(r"to (not )?(?=\w)(?!be\b|the\b|my\b|you\b)(.+)$", text)
        return f"Please {'do not ' if m.group(1) else ''}{m.group(2)}" if m else text

    def send(self, who="", text=""):
        if not who:
            who = plain_answer(self.ask("Who should get the message?"))
        m = re.match(r"(?P<who>.+?) at (?P<time>\d{1,2}(?::\d{2})?(?: ?[ap]\.?m\.?)?|" + "|".join(_NUMBERS) + r")(?: o'?clock)?$", who)
        if m and not text:
            answer = plain_answer(self.ask(f"Do you want to say 'at {m.group('time')}' in the message, or should it be sent at {m.group('time')}?"))
            if re.search(r"\b(?:sent|send|schedule|later|second)\b", answer):
                self.speak("I cannot send WhatsApp messages at a later time. I can send it now.")
                who = m.group("who")
            else:
                who, text = m.group("who"), f"at {m.group('time')}"
        chat = self.chat(who)
        self._to(State.COMPOSING_MESSAGE)
        if not text:
            text = self.ask(f"What should I write to {chat}?", long=True)
            if not text:
                raise WhatsAppError("I did not hear the message, so I sent nothing.", "input")
        text = self.message_text(text)
        guess = likely_mishearing(text)
        text, question = (text, guess) if guess else self.ai.correct(text)
        if question:
            text = question if self.approves(self.ask(f"Did you mean: {question}?")) else text
        self._offer(chat, polish(text))

    def _offer(self, chat, text):
        again = " You sent the same message a moment ago." if self.desk.sent_recently(chat, text) else ""
        if self._trusted(chat) and not again:
            return self._send(chat, text)
        return self._question(f"To {chat}: {text}{'' if text[-1:] in '.!?' else '.'}{again} Should I send it?", None, chat=chat, text=text)

    def _send(self, chat, text):
        self._to(State.SENDING_MESSAGE)
        self.desk.open_chat(chat, None if self.desk.look().is_open(chat) else (chat, 0))
        status = self.desk.send_text(chat, text)
        self._to(State.WHATSAPP_READY)
        self.speak(f"Your message to {chat} is in the chat, but it is {status}." if status in ("waiting for the connection", "failed") else
                   f"Your message has been sent to {chat}." + (f" It is already {status}." if status in ("delivered", "read") else ""))

    def _change(self, answer):
        """A wish for the message that waits. Returns False when it was not understood."""
        p = self.pending
        c = re.sub(r"^(?:(?:no|yes|yeah|ok|okay|please|but|and|also|can you|just)[ ,]+)+", "", plain_answer(answer))
        if re.fullmatch(r"(?:read|repeat)(?: (?:it|that|the message))?(?: again)?", c):
            return True
        if re.fullmatch(r"(?:edit|change|correct)(?: (?:it|this|the message))?", c):
            c = plain_answer(self.ask("What should I change?", long=True))
        m = re.match(r"(?:change (?:it|the message) to|write|say|it should say|send) (?P<t>.+)$", c)
        if m:
            p["text"] = polish(m.group("t"))
        else:
            tone, length = identify_email_tone(c) if re.match(r"(?:make|more|less|use|in an?|very|friendly|professional|funny|formal|emotional|casual|short|long)", c) else ("", "")
            wish = f"rewrite it in a {tone} tone, meaning {TONES[tone]}" + (f", and make it {length}" if length else "") if tone else c
            try:
                new = self.ai.edit(p["text"], wish)
            except GmailError as problem:
                self.speak(str(problem))
                return True
            if new is None:
                return False
            p["text"] = new
        p["ask"] = f"To {p['chat']}: {p['text']}{'' if p['text'][-1:] in '.!?' else '.'} Should I send it?"
        return True

    # ------------------------------------------------------------ replying
    def reply(self, who="", text="", tone="", tone2=""):
        chat = self.chat(who)
        messages = self.desk.messages()
        theirs = [m for m in messages if not m.mine]
        tone, length = identify_email_tone(tone or tone2)
        self._to(State.COMPOSING_MESSAGE)
        if not text and not tone and not length:
            last = f" {self.line(theirs[-1], chat)}{'' if theirs[-1].text[-1:] in ('.', '!', '?') else '.'}" if theirs else ""
            text = self.ask(f"The last message.{last} What should I answer? You can also say: suggest a reply." if last else f"What should I write to {chat}?", long=True)
            if not text:
                raise WhatsAppError("I did not hear the answer, so I sent nothing.", "input")
            if re.search(r"\b(?:suggest|you write|generate|professional|friendly|funny|formal|casual|emotional)\w*\b", text) and len(text.split()) < 8:
                (tone, length), text = identify_email_tone(text), ""
                tone = tone or "friendly"
        if text:
            m = re.match(r"(?P<t>.+?),? (?:in an? )?(?P<tone>" + "|".join(TONES) + r")(?:ly)?(?: (?:tone|way))?$", text)
            if not m:
                text, question = self.ai.correct(self.message_text(text))
                if question and self.approves(self.ask(f"Did you mean: {question}?")):
                    text = question
                return self._offer(chat, polish(text))
            text, tone = m.group("t"), m.group("tone")
        if not theirs and not text:
            raise WhatsAppError(f"I see no message from {chat} that I could answer.", "missing")
        self.speak("One moment, I am writing a reply.")
        return self._offer(chat, self.ai.reply(chat, messages, text, tone or "friendly", length))

    # ------------------------------------------------------------ calls
    def call(self, who="", kind=""):
        video = kind == "video"
        what = "video" if video else "voice"
        problem = device_problem(camera=video)
        if problem:
            raise WhatsAppError(problem, "setup")
        chat = self.chat(who)
        self._question(f"I am about to start a WhatsApp {what} call to {chat}. Shall I proceed?", lambda: self._call(chat, video), chat=chat)

    def _call(self, chat, video):
        self._to(State.INITIATING_CALL)
        self.desk.open_chat(chat, None if self.desk.look().is_open(chat) else (chat, 0))
        self.speak(f"Calling {chat}.")          # before the call, so that Sera's voice is not in it
        state, words = self.desk.start_call(chat, video)
        self.in_call = chat
        if state == "failed":
            self.in_call = ""
            raise WhatsAppError(f"The call did not work. WhatsApp says: {words}.", "uncertain")
        self._to(State.ACTIVE_CALL)
        log.info("call: %s", state)             # quiet from here on: the other person would hear Sera

    def call_status(self):
        state, words = self.desk.call_state()
        self.speak({"none": "There is no active WhatsApp call.", "started": "The call is being placed. It is not connected yet.", "ringing": "It is ringing.", "connected": f"The call is connected, for {words}.",
                    "failed": f"The call failed. WhatsApp says: {words}."}[state])

    def end_call(self):
        self.desk.end_call()
        self.in_call = ""
        self._to(State.WHATSAPP_READY)
        self.speak("The call has ended.")

    def switch(self, what="", thing="", what2=""):
        word = what or what2
        target = "camera" if thing in ("camera", "webcam", "video") else "microphone"
        on = word in ("unmute", "turn on", "switch on", "start")
        changed = self.desk.set_switch(target, on)
        self.speak(f"Your {target} {'is now' if changed else 'was already'} {'on' if on else 'off'}.")

    def answer(self, accept):
        self.desk.answer_call(accept)
        if accept:
            self.in_call = self._ringing or "someone"
            self._to(State.ACTIVE_CALL)
        else:
            self.speak("I declined the call.")
        self._ringing = ""

    # ------------------------------------------------------------ voice notes
    def voice_note(self, who="", text=""):
        chat = self.chat(who)
        if text and self.make_speech is not None:
            words = polish(self.message_text(text))
            self._question(f"I will send {chat} a sound file in which my voice says: {words} Should I send it?", lambda: self._speak_file(chat, words), chat=chat)
            return
        if self.record is None:
            raise WhatsAppError("I cannot record here.", "setup")
        self.confirm(f"I will record your voice message to {chat}. Speak after I say go, and stop speaking when you are done. I ask you again before I send it. Ready?")
        self._to(State.RECORDING)
        self.speak("Go.")
        self.desk.start_recording(chat)
        heard = False
        try:
            heard = self.record()
        finally:
            self.desk.pause_recording()
        answer = self.ask("The recording is finished. Should I send it?" if heard else "I heard no voice. Should I send the recording anyway?")
        send = self.approves(answer)
        self.desk.finish_recording(chat, send)
        self.speak(f"The voice message has been sent to {chat}." if send else "I deleted the recording. Nothing was sent.")

    def _speak_file(self, chat, words):
        import tempfile
        path = os.path.join(tempfile.mkdtemp(prefix="sera_"), "Voice message.wav")
        self.make_speech(words, path)
        self.desk.open_chat(chat, None if self.desk.look().is_open(chat) else (chat, 0))
        self.desk.attach(chat, [path])
        self.desk.send_attachment(chat)
        self.speak(f"The sound file has been sent to {chat}.")

    def play_note(self, who=""):
        self.chat(who)
        self.desk.play_last_voice_note()

    def read_note(self, what="", who=""):
        chat = self.chat(who)
        notes = [m for m in self.desk.messages() if m.kind == "voice note" and not m.mine]
        if not notes:
            raise WhatsAppError(f"I see no voice message from {chat}.", "missing")
        if self.transcribe is None:
            raise WhatsAppError("Turning voice messages into text needs the Groq key.", "setup")
        self.speak("One moment.")
        path = self.desk.download(notes[-1])
        words = self.transcribe(path)
        if not words:
            raise WhatsAppError("I could not understand the voice message.", "missing")
        if what.startswith("summ"):
            words = self.ai.ask("Summarize this voice message in two short sentences.", words)
        self.speak(f"{chat} says: {words}")

    # ------------------------------------------------------------ files
    def send_file(self, file="", who=""):
        found = [f for f in find_files(re.sub(r"^(?:my|the|a|this) ", "", file)) if os.path.splitext(f)[1].lower() not in DANGEROUS]
        if not found:
            raise WhatsAppError(f"I could not find {file} in Desktop, Documents, Downloads or Pictures.", "missing")

        def label(path):
            return f"{os.path.basename(path)} from {os.path.basename(os.path.dirname(path))}"
        path = found[0]
        if len(found) > 1:
            found = found[:4]
            answer = plain_answer(self.ask("I found these files. " + " ".join(f"{i}. {label(f)}." for i, f in enumerate(found, 1)) + " Which number?"))
            m = re.search(r"\b(\d|" + "|".join(_NUMBERS) + r")\b", answer)
            index = ((int(m.group()) if m.group().isdigit() else _NUMBERS[m.group()]) if m else 0) - 1
            if not 0 <= index < len(found):
                raise WhatsAppError("I did not understand which file, so I sent nothing.", "input")
            path = found[index]
        else:
            self.confirm(f"I found {label(path)}. Is that the right file?")
        chat = self.chat(who)
        shown = self.desk.attach(chat, [path])

        def send():
            self.desk.send_attachment(chat)
            self.speak(f"{os.path.basename(path)} has been sent to {chat}.")
        try:
            self._question(f"{os.path.basename(path)} is attached for {chat}{'' if shown else ', please check the preview on the screen'}. Should I send it?", send, chat=chat)
        except _Cancelled:
            self.desk.drop_attachment()
            raise

    def download(self, what="", who=""):
        chat = self.chat(who)
        kinds = {"pdf": ("document",), "document": ("document",), "photo": ("picture",), "picture": ("picture",), "image": ("picture",), "video": ("video",), "voice message": ("voice note",), "voice note": ("voice note",)}.get(
            what, ("document", "picture", "video"))
        files = [m for m in self.desk.messages() if m.kind in kinds and not m.mine and (what != "pdf" or m.text.lower().endswith(".pdf"))]
        if not files:
            raise WhatsAppError(f"I see no {what} from {chat} on the screen.", "missing")
        path = self.desk.download(files[-1], known_folder("downloads"))
        self.saved = [path]
        self.speak(f"I saved {os.path.basename(path)} in Downloads." + (" Say open the file to see it." if os.path.splitext(path)[1].lower() in SAFE_TO_OPEN else " I will not open this type of file."))

    def open_saved(self):
        open_file(self.saved[-1])
        self.speak("Opening it.")

    # ------------------------------------------------------------ watching for news
    def watch(self, on):
        self.watching, self._watched = on, None
        self.speak("I will tell you about new WhatsApp messages and calls while WhatsApp is open." if on else "Okay, I no longer announce WhatsApp messages.")

    def tick(self):
        """Called by Sera while nothing else happens. Looks at WhatsApp without opening or clicking anything."""
        if not self.watching or self.clock() < self._next_look:
            return
        self._next_look = self.clock() + 6
        try:
            if not self.desk.window.running():
                return
            screen = self.desk.look()
        except WhatsAppError:
            return
        ring = screen.incoming_call
        if ring and ring[0] != self._ringing:
            self._ringing, self.last_used = ring[0], self.clock()
            self.speak(f"{ring[0]} is calling you on WhatsApp{' with video' if ring[1] else ''}. Say answer, or decline.")
            answer = normal(self._listen() or "")
            if re.match(r"(?:answer|accept|pick up|yes)\b", answer) or re.match(r"(?:decline|reject|ignore|no)\b", answer):
                try:
                    self.answer(not re.match(r"(?:decline|reject|ignore|no)\b", answer))
                except WhatsAppError as problem:
                    self.speak(str(problem))
            return
        if not ring:
            self._ringing = ""
        if screen.state != "ready" or screen.call[0] != "none":
            return
        now = {key(c.title): (c.unread, c.title) for c in screen.chats if c.unread and c.section == "chats"}
        before, self._watched = self._watched, now
        if before is None:
            return
        fresh = [title for k, (count, title) in now.items() if count > before.get(k, (0, ""))[0]]
        if fresh:
            self.last_used = self.clock()
            self.speak(f"You received a new WhatsApp message from {' and '.join(fresh[:3])}. Should I read it?")
            if self.approves(self._listen() or ""):
                try:
                    for title in fresh[:3]:
                        self.desk.open_chat(title, (title, 0))
                        count = now[key(title)][0]
                        messages = self.desk.messages()
                        self._read_out(title, [m for m in messages if m.unread] or [m for m in messages if not m.mine][-count:])
                except WhatsAppError as problem:
                    self.speak(str(problem))


class _Cancelled(Exception):
    pass
