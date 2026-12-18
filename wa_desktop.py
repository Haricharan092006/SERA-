"""What Sera can do in WhatsApp Desktop. Every action checks the result on the screen before it reports success."""
import difflib
import json
import logging
import os
import re
import time

from .wa_screen import LABELS, WhatsAppError, key, tidy

log = logging.getLogger("sera.gmail.whatsapp")
FOLDER = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NAMES_FILE = os.path.join(FOLDER, "sera_whatsapp_contacts.json")


class SeveralChats(Exception):
    """More than one chat fits, or the name only sounds similar. The user must decide."""
    def __init__(self, chats, sure=True):
        super().__init__("several chats")
        self.chats, self.sure = chats, sure


class WhatsAppDesktop:
    def __init__(self, window=None, sleep=time.sleep, clock=time.monotonic):
        if window is None:
            from .wa_window import WhatsAppWindow
            window = WhatsAppWindow()
        self.window, self.sleep, self.clock = window, sleep, clock
        self.chat = ""                          # the conversation we talk about
        self._typed = ""                        # text that Sera put into the message field herself
        self._recent = {}                       # (chat, text) -> time, against sending twice
        self.relaunched = 0.0

    # ------------------------------------------------------------ waiting
    def look(self):
        return self.window.snapshot()

    def wait(self, test, seconds, step=0.35):
        """Look again and again until test(screen) gives something. Returns it, or None after the time."""
        end = self.clock() + seconds
        while True:
            try:
                result = test(self.look())
                if result:
                    return result
            except WhatsAppError as problem:
                if problem.kind not in ("missing", "ui"):
                    raise
            if self.clock() >= end:
                return None
            self.sleep(step)

    # ------------------------------------------------------------ opening
    def open(self, big=False, seconds=45):
        """Start WhatsApp if needed and bring it to the front. Returns ready, login or loading."""
        if not self.window.running():
            self.window.launch()
            end = self.clock() + 30
            while not self.window.running():
                if self.clock() > end:
                    raise WhatsAppError("WhatsApp did not open. Please try to open it once by hand.", "setup")
                self.sleep(0.5)
        self.window.focus(big)
        state = self.wait(lambda s: s.state if s.state in ("ready", "login") else None, seconds)
        return state or self.look().state

    def wait_for_login(self, seconds=180):
        return bool(self.wait(lambda s: s.state == "ready", seconds, step=1.5))

    def ready(self):
        """Make sure that WhatsApp is open, logged in and in front. Opens it again after a crash."""
        state = self.open()
        if state == "login":
            raise WhatsAppError("WhatsApp is waiting for your login. Please scan the code on the screen with your phone.", "login")
        if state == "loading":
            raise WhatsAppError("WhatsApp is still loading your chats. Please try again in a moment.", "ui")
        if state != "ready":
            raise WhatsAppError("WhatsApp is open, but I do not recognize its screen. Run test_whatsapp.py, so that this can be repaired.", "ui")
        return self.look()

    # ------------------------------------------------------------ names that you taught Sera ("my father")
    @staticmethod
    def nicknames():
        try:
            with open(NAMES_FILE, encoding="utf-8") as file:
                return {k: str(v) for k, v in json.load(file).items()}
        except (OSError, ValueError, AttributeError):
            return {}

    def save_nickname(self, name, contact):
        names = self.nicknames()
        names[self.plain(name)] = contact
        with open(NAMES_FILE, "w", encoding="utf-8") as file:
            json.dump(names, file, ensure_ascii=False, indent=2)

    @staticmethod
    def plain(name):
        name = re.sub(r"^(?:my|the|our)\s+", "", tidy(name).lower().strip(" .,!?"))
        return re.sub(r"(?:'s|\s+(?:chat|conversation))$", "", name)

    # ------------------------------------------------------------ finding a chat
    def search(self, text):
        """Type into the search field and wait until the list is quiet."""
        screen = self.ready()
        box = screen.search_box
        self.window.click(box)
        self.window.key("ctrl", "a")
        if text:
            self.window.paste(text)
        else:
            self.window.key("backspace")
        before, calm, end = None, 0, self.clock() + 6
        while self.clock() < end:
            self.sleep(0.4)
            screen = self.look()
            now = [(c.title, c.section, c.preview) for c in screen.chats]
            calm = calm + 1 if now == before else 0
            before = now
            if calm >= 2 and (now or calm >= 5):
                break
        return screen

    def matches(self, name):
        """Chats for a spoken name: (chats, sure). sure is False when the names only sound similar."""
        wanted = key(name)
        found = [c for c in self.search(name).chats if c.section != "messages"]
        exact = [c for c in found if key(c.title) == wanted]
        if exact:
            return exact, True
        whole = [c for c in found if re.search(r"(?<!\w)" + re.escape(wanted) + r"(?!\w)", key(c.title))]
        if whole:
            return whole, True
        # WhatsApp needs the right spelling. Search for parts of the name and compare here.
        words, seen = wanted.split(), {key(c.title): c for c in found}
        for part in list(dict.fromkeys([w for w in words if len(w) > 2] + [w[:3] for w in words if len(w) > 3] + [w[:2] for w in words if len(w) > 3]))[:5]:
            for c in self.search(part).chats:
                if c.section != "messages":
                    seen.setdefault(key(c.title), c)

        def likeness(c):
            title = key(c.title)
            score = difflib.SequenceMatcher(None, wanted, title).ratio()
            if len(words) == 1:
                score = max([score] + [difflib.SequenceMatcher(None, wanted, w).ratio() for w in title.split()])
            return score
        ranked = sorted(seen.values(), key=likeness, reverse=True)
        close = [c for c in ranked[:4] if likeness(c) >= 0.72 and likeness(ranked[0]) - likeness(c) < 0.1]
        return close, False

    def open_chat(self, name, chosen=None):
        """Open one conversation and prove it. Raises SeveralChats when the user must choose."""
        name = self.nicknames().get(self.plain(name), None) or self.plain(name)
        if not name:
            raise WhatsAppError("Which chat do you mean?", "input")
        screen = self.ready()
        if chosen is None and key(screen.open_title) == key(name) and screen.composer is not None:
            self.chat = screen.open_title
            return self.chat
        if chosen is None:
            found, sure = self.matches(name)
            if not found:
                raise WhatsAppError(f"I could not find {name} in WhatsApp.", "missing")
            if len(found) > 1 or not sure:
                raise SeveralChats(found, sure)
            chosen, place = found[0].title, 0
        else:
            chosen, place = chosen
            self.search(chosen)
        rows = [c for c in self.look().chats if c.section != "messages" and key(c.title) == key(chosen)]
        if len(rows) <= place:
            raise WhatsAppError(f"The chat with {chosen} disappeared from the list, so I stopped.", "ui")
        self.window.click(rows[place].node)
        if not self.wait(lambda s: s.is_open(chosen), 8):
            raise WhatsAppError(f"WhatsApp did not open the chat with {chosen}, so I stopped.", "ui")
        self.wait(lambda s: s.composer is not None or s.messages, 4)
        self.chat = chosen
        log.info("a chat is open")
        return chosen

    def use_open_chat(self):
        self.ready()
        screen = self.wait(lambda s: s.open_title and s, 3)     # while WhatsApp redraws, the header is missing for a moment
        if not screen:
            raise WhatsAppError("No chat is open. Say, for example: open Rahul's chat.", "input")
        self.chat = screen.open_title
        return self.chat

    def check_open(self, chat):
        """The same chat must still be open directly before something is sent."""
        self.ready()
        screen = self.wait(lambda s: s.is_open(chat) and s, 2.5)
        if not screen:
            raise WhatsAppError(f"The open chat is no longer {chat}, so I sent nothing.", "ui")
        return screen

    # ------------------------------------------------------------ lists
    def filter(self, name):
        """Press All, Unread or Groups above the chats. Returns False when WhatsApp does not show these buttons."""
        self.search("")
        tab = self.look().one(name + " tab")
        if tab is None:
            return False
        self.window.click(tab)
        self.sleep(0.8)
        return True

    def recent(self, count=8):
        self.filter("all")
        return [c for c in self.look().chats if c.section == "chats"][:count]

    def unread(self, groups=False):
        """Chats with unread messages. This opens no chat, so nothing is marked as read."""
        self.filter("all")
        everything = [key(c.title) for c in self.look().chats]
        found = []
        if self.filter("unread"):
            rows = [c for c in self.look().chats if c.section == "chats"]
            found = [c for c in rows if c.unread]
            if not found and rows and [key(c.title) for c in rows] != everything:
                found = rows                    # the list is filtered, but WhatsApp gives no numbers
                for c in found:
                    c.unread, c.counted = 1, False
        self.filter("all")
        return [c for c in found if self.is_group(c)] if groups else found

    @staticmethod
    def is_group(chat):
        """In a group, the preview begins with the name of the writer: "Amit : Meeting at 11"."""
        return bool(re.match(r"[^:]{1,60}? ?: ", chat.preview)) and not re.match(r"(?i)https?:", chat.preview)

    # ------------------------------------------------------------ reading
    def messages(self, more=0):
        """Messages of the open chat. more: how many times to scroll up for older ones."""
        screen = self.look()
        found = self.wait(lambda s: s.messages, 4) or screen.messages
        for _ in range(more):
            if not found:
                break
            self.window.scroll_up(self.look())      # with the mouse wheel: a click could open a picture or a file
            self.sleep(0.8)
            older = self.look().messages
            known = {(m.day, m.time, m.text, m.mine) for m in found}
            fresh = [m for m in older if (m.day, m.time, m.text, m.mine) not in known]
            if not fresh:
                break
            found = fresh + found
        return found

    # ------------------------------------------------------------ sending
    def sent_recently(self, chat, text):
        return self.clock() - self._recent.get((key(chat), key(text)), -1e9) < 180

    @staticmethod
    def _mine(screen, text=None):
        return [m for m in screen.messages if m.mine and (text is None or key(text) in key(m.text))]

    def send_text(self, chat, text):
        """Type, compare, press Enter once, and look for the new message. Returns its status."""
        text = text.strip()
        screen = self.check_open(chat)
        box = screen.composer
        if box is None:
            raise WhatsAppError(f"WhatsApp shows no message field for {chat}. You may not be allowed to write there.", "ui")
        old = screen.text_of(box)
        if old and key(old) not in (key(text), key(self._typed)):
            raise WhatsAppError("There is already an unsent text in this chat. Please send or delete it first.", "input")
        self.window.click(box)
        if old:
            self.window.key("ctrl", "a")
            self.window.key("backspace")
        self._typed = text
        self.window.paste(text)

        def typed(s):
            return s.composer is not None and key(s.text_of(s.composer)) == key(text)
        if not self.wait(typed, 4):
            raise WhatsAppError("I could not write the text exactly as you said it, so I did not send it.", "ui")
        screen = self.check_open(chat)
        before = len(self._mine(screen, text))
        self._recent[(key(chat), key(text))] = self.clock()         # from here on it may be out
        self.window.key("enter")
        done = self.wait(lambda s: len(self._mine(s, text)) > before and s, 10)
        if not done:
            now = self.look()
            if now.composer is not None and key(now.text_of(now.composer)) == key(text):
                self._recent.pop((key(chat), key(text)), None)
                raise WhatsAppError("WhatsApp did not send the message. The text is still in the message field.", "ui")
            raise WhatsAppError("The text left the message field, but I cannot see the message. Please look at the chat before you send it again.", "uncertain")
        self._typed = ""
        newest = self.wait(lambda s: (self._mine(s, text) or [None])[-1] and self._mine(s, text)[-1].status not in ("", "waiting for the connection") and self._mine(s, text)[-1], 4)
        status = newest.status if newest else (self._mine(self.look(), text) or [done.messages[-1]])[-1].status
        log.info("a message was sent (%s)", status or "status unknown")
        return status

    def attach(self, chat, paths):
        """Put files into the chat. WhatsApp then shows a preview; nothing is sent yet."""
        box = self.check_open(chat).composer
        if box is None:
            raise WhatsAppError(f"WhatsApp shows no message field for {chat}.", "ui")
        self.window.click(box)
        self.window.paste_files(paths)
        names = [os.path.basename(p) for p in paths]

        def preview(s):
            return s.one("send") is not None and (s.composer is None or not s.is_open(chat) or s.says(r"(?i)add a caption|add file|\bpages?\b|preview") or any(key(n) in key(x.name) for n in names for x in s.nodes)) and s
        screen = self.wait(preview, 12)
        if not screen:
            raise WhatsAppError("WhatsApp did not accept the file, so I sent nothing.", "ui")
        return all(any(key(n) in key(x.name) for x in screen.nodes) for n in names)     # True when the names are visible too

    def send_attachment(self, chat):
        screen = self.look()
        button = screen.one("send")
        if button is None:
            raise WhatsAppError("The preview of the file is gone, so I sent nothing.", "ui")
        self.window.click(button)

        def out(s):
            return s.one("send") is None and s.is_open(chat) and s.messages and s.messages[-1].mine and s.messages[-1]
        newest = self.wait(out, 25)
        if not newest:
            raise WhatsAppError("I pressed Send, but I cannot see the file in the chat yet. It may still be uploading, so please look before you send it again.", "uncertain")
        return newest.status

    def drop_attachment(self):
        button = self.look().one("close preview")
        if button is not None:
            self.window.click(button)
        else:
            self.window.key("esc")

    # ------------------------------------------------------------ voice notes
    def start_recording(self, chat):
        button = self.check_open(chat).one("record")
        if button is None:
            raise WhatsAppError("I cannot find the button for voice messages.", "ui")
        self.window.click(button)
        if not self.wait(lambda s: s.one("stop recording") is not None or s.one("discard") is not None, 5):
            raise WhatsAppError("WhatsApp did not start to record. Please check the microphone permission.", "ui")

    def pause_recording(self):
        button = self.look().one("stop recording")
        if button is not None:
            self.window.click(button)

    def finish_recording(self, chat, send):
        screen = self.look()
        button = screen.one("send" if send else "discard")
        if button is None:
            raise WhatsAppError("I cannot find the button to " + ("send" if send else "delete") + " the recording. Please use the WhatsApp window.", "ui")
        before = len(self._mine(screen))
        self.window.click(button)
        if send and not self.wait(lambda s: s.composer is not None and self._mine(s) and self._mine(s)[-1].kind == "voice note" and (len(self._mine(s)) > before or before == 0), 10):
            raise WhatsAppError("I pressed Send, but I cannot see the voice message in the chat yet. Please look at WhatsApp.", "uncertain")

    def play_last_voice_note(self):
        notes = [m for m in self.messages() if m.kind == "voice note" and not m.mine]
        if not notes:
            raise WhatsAppError("I see no voice message from the other person in this chat.", "missing")
        button = next((n for n in notes[-1].node.walk() if n.kind == "Button" and re.fullmatch(LABELS["play"], n.name, re.I)), None)
        if button is None:
            raise WhatsAppError("I cannot find the play button.", "ui")
        self.window.click(button)

    # ------------------------------------------------------------ downloads
    def download(self, message, folder=None):
        """Download one attachment. Returns the path, after the file is complete."""
        folder = folder or os.path.join(os.path.expanduser("~"), "Downloads")
        before = {f: os.path.getmtime(os.path.join(folder, f)) for f in os.listdir(folder)}
        def press(m):
            found = [n for n in m.node.walk() if n.kind in ("Button", "MenuItem") and re.fullmatch(LABELS["download"], n.name, re.I)]
            return next((n for n in found if n.name.lower().startswith("save")), found[0] if found else None)
        button = press(message)
        if button is not None:
            self.window.click(button)
        else:
            self.window.click(message.node, right=True)
            item = self.wait(lambda s: s.one("download"), 4)
            if item is None:
                self.window.key("esc")
                raise WhatsAppError("WhatsApp offers no download for this message.", "missing")
            self.window.click(item)
        end, sizes, again = self.clock() + 60, {}, button is not None and button.name.lower().startswith("download")
        while self.clock() < end:
            self.sleep(0.7)
            screen = self.look()
            name_box, save = screen.save_dialog
            if save is not None:                # "Save as..." opens the normal Windows dialog
                name = re.sub(r'[\\/:*?"<>|]', " ", self.file_name(screen, name_box, message))
                stem, ext = os.path.splitext(name)
                path, n = os.path.join(folder, name), 2
                while os.path.exists(path):
                    path, n = os.path.join(folder, f"{stem} ({n}){ext}"), n + 1
                self.window.click(name_box)
                self.window.key("ctrl", "a")
                self.window.paste(path)
                self.window.key("enter")
                if not self.wait(lambda s: s.save_dialog[1] is None, 8):
                    raise WhatsAppError("The Windows dialog for saving is still open. Please finish it by hand.", "uncertain")
                again = False
                continue
            if again:                           # WhatsApp first loads the file, and then offers "Save as..."
                same = [m for m in screen.messages if m.text == message.text and m.kind == message.kind and m.mine == message.mine]
                button = press(same[-1]) if same else None
                if button is not None and button.name.lower().startswith("save"):
                    self.window.click(button)
                    again = False
                    continue
            for f in os.listdir(folder):
                path = os.path.join(folder, f)
                if f.lower().endswith((".crdownload", ".tmp", ".part")) or not os.path.isfile(path) or before.get(f) == os.path.getmtime(path):
                    continue
                size = os.path.getsize(path)
                if size and sizes.get(f) == size:
                    return path
                sizes[f] = size
        raise WhatsAppError("I pressed Download, but no new file arrived in your Downloads folder. WhatsApp may be asking where to save it.", "uncertain")

    @staticmethod
    def file_name(screen, box, message):
        return os.path.basename(screen.text_of(box).strip('"')) or message.text or "WhatsApp file"

    # ------------------------------------------------------------ calls
    def start_call(self, chat, video=False):
        """Press the call button. Returns what WhatsApp shows: started, ringing, connected or failed."""
        screen = self.check_open(chat)
        if screen.call[0] in ("started", "ringing", "connected"):
            raise WhatsAppError("There is already a call. Say: end the call.", "input")
        what, low = "video" if video else "voice", screen._top + 130 * screen.scale

        def in_header(n):
            return n.rect[0] >= screen.split - 5 and n.rect[1] < low
        button = screen.one(what, where=in_header)
        if button is None:
            menu = screen.one("call menu", where=in_header)
            if menu is not None:
                self.window.click(menu)
                button = self.wait(lambda s: s.one(what), 4)
        if button is None:
            raise WhatsAppError(f"I cannot find the {what} call button in this chat. Calls may not be available for it.", "ui")
        self.window.click(button)
        state = self.wait(lambda s: s.call if s.call[0] != "none" else None, 12)
        if not state:
            # Some versions ask once more, or ask for the microphone.
            raise WhatsAppError("I pressed the call button, but WhatsApp shows no call. Please look at the window. It may ask for a permission.", "uncertain")
        return state

    def call_state(self):
        return self.look().call

    def end_call(self):
        for attempt in range(4):                # the window redraws when the call connects, and a click can get lost
            screen = self.look()
            button = screen.one("end", where=lambda n: not screen._in_row(n) and not re.fullmatch(r"(?i)cancel", n.name)) or (screen.call[0] != "none" and screen.one("end")) or None
            if button is None:
                if attempt:
                    return
                raise WhatsAppError("I see no active WhatsApp call.", "missing")
            self.window.click(button)
            if self.wait(lambda s: s.call[0] in ("none", "failed"), 2.5):
                return
        raise WhatsAppError("I pressed End call, but the call is still on the screen.", "uncertain")

    def set_switch(self, what, on):
        """Turn the microphone or the camera on or off during a call. Returns False when it already was like that."""
        screen = self.look()
        if screen.call[0] == "none":
            raise WhatsAppError("There is no active WhatsApp call.", "missing")
        button, now = screen.switch(what)
        if button is None:
            raise WhatsAppError(f"I cannot find the {what} button in the call window.", "ui")
        if now is on:
            return False
        if now is None:
            raise WhatsAppError(f"I found the {what} button, but WhatsApp does not say whether it is on or off, so I did not press it.", "ui")
        for _ in range(3):
            self.window.click(button)
            if self.wait(lambda s: s.switch(what)[1] is on, 2.5):
                return True
            button, now = self.look().switch(what)
            if button is None or now is not (not on):
                break                           # unclear: do not press it again
        if self.look().switch(what)[1] is not on:
            raise WhatsAppError(f"I pressed the {what} button, but I cannot see the change.", "uncertain")
        return True

    def answer_call(self, accept):
        screen = self.look()
        if screen.incoming_call is None:
            raise WhatsAppError("Nobody is calling on WhatsApp at the moment.", "missing")
        for _ in range(3):
            button = screen.one("accept" if accept else "decline")
            if button is not None:
                self.window.click(button)
            if self.wait(lambda s: s.incoming_call is None, 3.5):
                return
            screen = self.look()
        raise WhatsAppError("I pressed the button, but WhatsApp still rings.", "uncertain")
