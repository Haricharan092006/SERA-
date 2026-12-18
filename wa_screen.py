"""Understands what WhatsApp Desktop shows. It works on a copy of the Windows accessibility tree, so nothing here clicks.

WhatsApp for Windows is the web page of WhatsApp in its own window. Its controls have names such as
"Search or start a new chat", "Voice call" or "Send". All names that Sera relies on are in LABELS.
When WhatsApp changes its interface, this is the place to repair.
"""
import re
from dataclasses import dataclass, field


class WhatsAppError(Exception):
    """A problem in words that Sera can say. kind: setup, login, network, missing, ui, input, uncertain."""
    def __init__(self, message, kind="ui"):
        super().__init__(message)
        self.kind = kind


LABELS = {
    "search": r"(?:ask meta ai or )?search(?: or start (?:a )?new chat| input textbox|.*chats.*|$)",
    "composer": r"type (?:a )?(?:message|to )",
    "voice": r"(?:start )?(?:voice|audio)(?: call)?",
    "video": r"(?:start )?video(?: call)?",
    "call menu": r"(?:call|start call|calls? options?|voice and video calls?)",
    "end": r"(?:end|leave|cancel|hang up)(?: the)?(?: video| voice)?(?: call)?",
    "accept": r"(?:accept|answer)(?: (?:the )?(?:voice |video )?call)?",
    "decline": r"(?:decline|reject)(?: (?:the )?(?:voice |video )?call)?",
    "send": r"send(?: \d+ selected| message)?",
    "unread tab": r"unread(?: chats?)?(?: filter)?(?:,? ?\d+)?",
    "all tab": r"all(?: chats?)?(?: filter)?",
    "groups tab": r"groups?(?: chats?)?(?: filter)?(?:,? ?\d+)?",
    "more filters": r"more filters?|more",
    "record": r"(?:record )?voice message|record",
    "stop recording": r"(?:pause|stop)(?: recording)?",
    "discard": r"(?:delete|discard|cancel)(?: recording| voice message)?",
    "play": r"play(?: voice message| audio)?",
    "download": r"(?:download|save as)\b.*",
    "close preview": r"close|cancel|back",
}
_LOGIN = re.compile(r"scan (?:the |this |to )?(?:qr|code|log)|log in with phone|link with (?:a )?phone|steps to log ?in|stay logged in", re.I)
_LOADING = re.compile(r"loading (?:your )?chats|don.t close this (?:window|app)|organi[sz]ing messages|your messages are downloading", re.I)
_OFFLINE = re.compile(r"computer not connected|phone not connected|no internet|trying to reach|check your (?:computer|internet|connection)|^reconnecting", re.I)
_CLOCK = r"\d{1,2}[:.]\d{2}(?:\s?[ap]\.?m\.?)?"
_WHEN = re.compile(rf"(?:{_CLOCK}|today|yesterday|now|\d+ ?m|mon|tues?|wednes|thurs?|fri|satur|sun)(?:day)?|\d{{1,2}}[/.-]\d{{1,2}}[/.-]\d{{2,4}}", re.I)
_ENDS_WITH_WHEN = re.compile(rf"(.+?) ({_WHEN.pattern})$", re.I)
_TIME = re.compile(r"(?:edited ?)?(?:\d{1,2}[:.]\d{2}\s?[ap]\.?m\.?|\d{2}[:.]\d{2})", re.I)
_STATUS = {"read": "read", "delivered": "delivered", "sent": "sent", "pending": "waiting for the connection", "failed": "failed"}
_LIST = re.compile(r"chat list|search results", re.I)
_DAY = re.compile(r"today|yesterday|(?:mon|tues|wednes|thurs|fri|satur|sun)day|\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}|\d{1,2} \w+ \d{4}", re.I)
_HEADING = re.compile(r"chats|contacts|messages|groups|groups in common|other contacts", re.I)
_CARD = re.compile(r"(?:(?P<what>.+?) )?(?P<time>\d{1,2}[:.]\d{2}(?:\s?[ap]\.?m\.?)?)(?: (?P<status>read|delivered|sent|pending|failed))?$", re.I)
_UNREAD = re.compile(r"(\d+) unread messages?", re.I)
_INFO = re.compile(r"(?:contact|group|business|community|channel) info ", re.I)         # "Contact info Rahul Sharma"
_NOT_A_NAME = re.compile(r"online|typing.*|recording.*|last seen.*|click here.*|select for.*|tap here.*|profile details|menu|search.*|get the app.*|business account", re.I)
_FILE = re.compile(r"[^\\/:*?\"<>|\n]{1,120}\.(?:pdf|docx?|xlsx?|pptx?|txt|csv|zip|jpe?g|png|mp[34]|wav|ogg|opus|apk|exe)$", re.I)
_ICONS = re.compile(r"(?:default|msg|status|ic|wds|tail|down|forward|audio|media|chevron|lock|x|meta)(?:-[a-z0-9]+)+(?:-?refreshed)?", re.I)     # names of small pictures


@dataclass(eq=False)
class Node:
    kind: str                       # control type: Button, Edit, Text, DataItem ...
    name: str = ""
    rect: tuple = (0, 0, 0, 0)      # left, top, right, bottom
    value: str = ""
    enabled: bool = True
    hidden: bool = False
    children: list = field(default_factory=list)
    parent: object = None
    ref: object = None              # the real Windows element
    window: int = 0                 # handle of its window; only the topmost control has it

    def walk(self):
        yield self
        for child in self.children:
            yield from child.walk()

    @property
    def leaves(self):
        """Visible pieces of text below this node, in reading order."""
        out = []
        for n in self.walk():
            if n.kind in ("Text", "Image") and n.name.strip() and not any(c.kind == "Text" for c in n.children):
                name = n.name.strip()
                if not _ICONS.fullmatch(name):
                    out.append(n)
        return out

    @property
    def middle(self):
        return (self.rect[0] + self.rect[2]) // 2, (self.rect[1] + self.rect[3]) // 2

    @property
    def wide(self):
        return self.rect[2] - self.rect[0]

    def inside(self, other):
        n = self.parent
        while n is not None:
            if n is other:
                return True
            n = n.parent
        return False


@dataclass
class Chat:
    title: str
    when: str = ""
    preview: str = ""
    unread: int = 0
    counted: bool = True            # False: unread, but WhatsApp does not say how many
    section: str = "chats"          # chats, contacts or messages (a hit inside a conversation)
    node: Node = None


@dataclass
class Message:
    text: str
    time: str = ""
    mine: bool = False
    sender: str = ""
    kind: str = "text"              # text, voice note, picture, video, document, sticker, call, deleted
    status: str = ""
    day: str = ""
    unread: bool = False            # below the line "3 unread messages"
    node: Node = None


def tidy(text):
    text = re.sub("[\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufe0f]", "", (text or "").replace("\xa0", " ").replace("\u202f", " "))
    return re.sub(r"\s+", " ", text).strip()


def key(text):
    """For comparing names and messages: no capitals, no doubled spaces."""
    return tidy(text).casefold()


class Screen:
    def __init__(self, roots, scale=1.0):
        self.roots, self.scale = roots, scale or 1.0
        self._drop_copies()
        self.nodes = [n for r in roots for n in r.walk()]
        for n in self.nodes:
            n.name = tidy(n.name)
        self.order = {id(n): i for i, n in enumerate(self.nodes)}
        self.web = [n for n in self.nodes if n.kind == "Document" or self._above(n, ("Document",))] or self.nodes       # the page with the chats
        # Buttons that may be pressed: those of the page and of the call window, but never the frame of a window.
        page = {id(n) for n in self.web}
        calls = {id(n) for root in self.roots if root.kind == "Window" and not any(n.kind == "Document" for n in root.walk()) for n in root.walk()
                 if not re.fullmatch(r"(?i)minimi[sz]e|maximi[sz]e|restore|close|system", n.name) and not self._above(n, ("TitleBar", "MenuBar"))}
        self.page = page | calls

    def _drop_copies(self):
        """Windows shows the page of WhatsApp twice, with the same place and name. Keep the fuller copy."""
        pages = {}
        for root in list(self.roots):
            for n in list(root.walk()):
                if n.kind == "Document" and n.wide > 0 and not self._above(n, ("Document",)):
                    pages.setdefault(n.rect, []).append(n)
        for copies in pages.values():
            best = max(copies, key=lambda n: sum(1 for _ in n.walk()))
            for n in copies:
                if n is not best:
                    if n.parent is not None:
                        n.parent.children.remove(n)
                    else:
                        self.roots = [r for r in self.roots if r is not n]

    @staticmethod
    def _above(n, kinds):
        """Is one of the boxes around this control of such a kind?"""
        n = n.parent
        while n is not None:
            if n.kind in kinds:
                return True
            n = n.parent
        return False

    # ------------------------------------------------------------ finding controls
    def find(self, label, kinds=("Button", "MenuItem", "SplitButton", "TabItem", "Hyperlink", "ListItem", "CheckBox", "RadioButton"), where=None):
        pattern = re.compile(LABELS.get(label, label), re.I)
        return [n for n in self.nodes if n.kind in kinds and n.enabled and not n.hidden and n.wide > 0 and (id(n) in self.page or not self.page) and
                pattern.fullmatch(n.name.strip()) and (where is None or where(n))]

    def one(self, label, where=None):
        found = self.find(label, where=where)
        return found[0] if found else None

    def says(self, pattern):
        """The first text on the screen that contains the pattern. Chats and messages do not count: people can write anything."""
        return next((n for n in self.nodes if not self._in_row(n) and n.kind in ("Text", "Button", "Group", "Document", "Pane", "Image") and len(n.name) < 300 and re.search(pattern, n.name)), None)

    @property
    def search_box(self):
        pattern = re.compile(LABELS["search"], re.I)
        edits = [n for n in self.web if n.kind in ("Edit", "ComboBox") and not n.hidden and n.wide > 0]
        boxes = [n for n in edits if pattern.match(n.name)]
        if not boxes:
            # The field loses its name as soon as something is typed. It is then the edit field at the top above the list of chats.
            page = [n for n in self.web if n.kind == "Document" and n.wide > 0]
            width = max((n.wide for n in page), default=0)
            lists = [n.rect[2] for n in self.web if n.kind in ("DataGrid", "List", "Table") and _LIST.match(n.name)]
            edge = max(lists, default=width * 0.45)
            boxes = [n for n in edits if not n.name and n.rect[0] < edge and n.rect[2] <= edge + 5 and n.rect[1] < self._top + 220 * self.scale]
        return min(boxes, key=lambda n: (n.rect[0], n.rect[1]), default=None)

    @property
    def split(self):
        """The x position where the list of chats ends and the open chat begins."""
        edges = [n.rect[2] for n in self.web if n.kind in ("DataGrid", "List", "Table") and _LIST.match(n.name)]
        box = self.search_box
        return max(edges + ([box.rect[2]] if box else []), default=0)

    @property
    def composer(self):
        boxes = [n for n in self.web if n.kind == "Edit" and not n.hidden and n.wide > 0 and n.rect[0] >= self.split - 5 and n is not self.search_box]
        named = [n for n in boxes if re.match(LABELS["composer"], n.name, re.I)]
        return max(named or [n for n in boxes if not n.name], key=lambda n: n.rect[1], default=None)

    @staticmethod
    def text_of(box):
        """What is written in an edit field, without its grey hint."""
        value = tidy(box.value)
        if not value:
            value = tidy(" ".join(n.name for n in box.walk() if n is not box and n.kind in ("Text", "Image") and not n.children))
        return "" if key(value) == key(box.name) or re.fullmatch(LABELS["composer"] + r".*", value, re.I) and key(value) in key(box.name) else value

    # ------------------------------------------------------------ general state
    @property
    def state(self):
        """ready, login, loading or unknown."""
        if self.search_box is not None or any(n.kind == "DataGrid" and _LIST.match(n.name) for n in self.nodes):
            return "ready"
        if self.says(_LOADING):
            return "loading"
        return "login" if self.says(_LOGIN) else "unknown"

    @property
    def offline(self):
        return self.says(_OFFLINE) is not None

    # ------------------------------------------------------------ the list on the left
    @property
    def chats(self):
        """The rows of the list. A row is called "Rahul 9:41 pm See you", and its first cell "Rahul 9:41 pm"."""
        split, box, rows = self.split, self.search_box, []
        left = box.rect[0] if box else 0
        for n in self.web:
            if n.kind in ("DataItem", "ListItem") and n.name and n.wide > 0.5 * (split - left) and n.rect[0] < split - 5 and n.rect[2] <= split + 5 and not any(n.inside(r) for r in rows[-1:]):
                rows.append(n)
        out, section = [], "chats"
        for row in rows:
            if box and row.rect[1] < box.rect[1] and not row.hidden:
                continue
            cells = [x for x in row.walk() if x is not row and x.kind in ("DataItem", "ListItem")]
            if _HEADING.fullmatch(row.name) or not cells and [x.name for x in row.leaves] == [row.name] and not row.hidden:
                section = row.name.lower()
                continue
            title, when, preview = self._parts(row)
            if not title or _WHEN.fullmatch(title) or title.lower() in ("archived", "chats", "contacts", "messages"):
                continue
            unread = _UNREAD.search(" ".join(n.name for n in row.walk()))
            out.append(Chat(title, when, preview, int(unread.group(1)) if unread else 0, section=section if section in ("contacts", "messages") else "chats", node=row))
        if not any(c.section != "chats" for c in out):              # headings outside of the rows
            headings = sorted((n.rect[1], n.name.lower()) for n in self.web if n.kind in ("Text", "Header") and _HEADING.fullmatch(n.name) and n.rect[2] <= split + 5 and
                              not self._in_row(n) and box and n.rect[1] > box.rect[1])
            for c in out:
                found = next((h for top, h in reversed(headings) if top <= c.node.rect[1]), "chats")
                c.section = found if found in ("contacts", "messages") else "chats"
        return out

    @staticmethod
    def _parts(row):
        """(title, time, preview) of one row."""
        noise = r"(?:\s*(?:pinned(?: chat)?|muted(?: chat)?|\d+ unread messages?|unread))*$"
        cells = [n for n in row.walk() if n is not row and n.kind in ("DataItem", "ListItem") and n.name and n.name != row.name]
        if cells:
            first = cells[0].name
            m = _ENDS_WITH_WHEN.match(first)
            title, when = (m.group(1), m.group(2)) if m else (first, "")
            rest = row.name[row.name.find(first) + len(first):] if first in row.name else ""
            return title.strip(), when, re.sub(noise, "", rest, flags=re.I).strip()
        names = [n.name for n in row.leaves]
        title = next((n for n in names if not _WHEN.fullmatch(n) and not _UNREAD.fullmatch(n) and not re.fullmatch(r"(?i)(?:pinned|muted)(?: chat)?", n)), "")
        if title:
            rest = names[names.index(title) + 1:]
            when = next((n for n in rest if _WHEN.fullmatch(n)), "")
            return title, when, " ".join(n for n in rest if n != when and not _UNREAD.search(n) and not n.isdigit() and n.lower() not in ("pinned", "muted", *_STATUS))
        m = re.match(rf"(?i)(?:view status )?(.+?) ({_WHEN.pattern})(?: (.*))?$", row.name)
        return (m.group(1), m.group(2), re.sub(noise, "", m.group(3) or "", flags=re.I).strip()) if m else (row.name, "", "")

    # ------------------------------------------------------------ the open chat
    @property
    def _top(self):
        pages = [n.rect[1] for n in self.web if n.kind == "Document" and n.wide > 0]
        return min(pages, default=min((n.rect[1] for n in self.web if n.wide > 0), default=0))

    @property
    def header(self):
        """Texts at the top of the open chat."""
        if self.composer is None and not self.messages_area:
            return []
        # The first message can be directly below the header and may hold a name as well. So the height comes from the buttons of the header.
        low, split = self._top + 110 * self.scale, self.split
        buttons = [n.rect[3] for n in self.web if n.kind in ("Button", "MenuItem") and n.rect[0] >= split - 5 and n.rect[3] < low and n.wide > 0 and
                   re.fullmatch(r"(?i)menu|more options|search.*|profile details|" + _INFO.pattern + ".+|" + "|".join((LABELS["voice"], LABELS["video"], LABELS["call menu"])), n.name)]
        low = max(buttons) + 14 * self.scale if buttons else self._top + 105 * self.scale
        return [n for n in self.web if n.kind in ("Text", "Button", "Group", "Header") and n.name and n.rect[0] >= split - 5 and n.rect[3] <= low and n.wide > 0 and not self._in_row(n)]

    @staticmethod
    def _in_row(n):
        while n is not None:
            if n.kind in ("DataItem", "ListItem"):
                return True
            n = n.parent
        return False

    @property
    def open_title(self):
        for n in self.header:
            if n.kind == "Button" and _INFO.match(n.name):
                return _INFO.sub("", n.name, count=1).strip()
        for n in self.header:
            if n.kind == "Text" and not _NOT_A_NAME.fullmatch(n.name) and not _WHEN.fullmatch(n.name) and not _ICONS.fullmatch(n.name):
                return n.name
        return ""

    def is_open(self, title):
        """True when the header or the message field names exactly this chat."""
        info = [n for n in self.header if n.kind == "Button" and _INFO.match(n.name)]
        if info:                                # the button names the chat exactly
            return any(key(_INFO.sub("", n.name, count=1)) == key(title) for n in info)
        if any(key(n.name) == key(title) for n in self.header):
            return True
        box = self.composer
        return box is not None and bool(re.fullmatch(r"type (?:a message )?to (?:group )?" + re.escape(key(title)) + r"\W*", key(box.name)))

    @property
    def members(self):
        """Names in the second line of a group header."""
        for n in self.header:
            if n.kind == "Text" and n.name.count(",") >= 1 and key(n.name) != key(self.open_title):
                return [x.strip() for x in n.name.split(",") if x.strip()]
        return []

    @property
    def messages_area(self):
        split, top = self.split, self._top + 60 * self.scale
        return [n for n in self.web if n.rect[0] >= split - 5 and n.rect[1] >= top - 5 and _TIME.fullmatch(n.name) and n.kind == "Text"] if split else []

    @property
    def messages(self):
        """The messages that are loaded on the screen, oldest first.

        Every message has exactly one time of day. The largest box around a time that holds no second time is the message.
        """
        rows = self._message_rows
        if rows:
            return self._from_rows(rows)
        box, out = self.composer, []
        times = [n for n in self.messages_area if box is None or not n.inside(box)]
        marks = set(map(id, times))
        fence = []                          # things that never belong to a message
        for n in [box, self.search_box] + self.header + [n for n in self.web if n.kind == "Text" and (_DAY.fullmatch(n.name) or _UNREAD.fullmatch(n.name))]:
            while n is not None:
                fence.append(id(n))
                n = n.parent
        fence = set(fence) - marks
        divider = next((n for n in self.web if n.kind in ("Text", "Group") and n.rect[0] >= self.split - 5 and _UNREAD.fullmatch(n.name) and not n.hidden), None)
        area = None
        seen = set()
        for mark in times:
            node = mark
            while node.parent is not None and node.parent.kind not in ("Document", "Window", "DataGrid", "List") and id(node.parent) not in fence and sum(id(x) in marks for x in node.parent.walk()) == 1:
                node = node.parent
            if id(node) in seen:
                continue
            seen.add(id(node))
            if area is None:
                area = node.parent
            message = self._message(node, mark)
            message.unread = divider is not None and not message.mine and self.order[id(node)] > self.order[id(divider)]
            out.append(message)
        if out and area is not None:
            days = [(self.order[id(n)], n.name) for n in self.web if n.kind == "Text" and n.rect[0] >= self.split - 5 and _DAY.fullmatch(n.name)]
            for m in out:
                place = self.order[id(m.node)]
                m.day = next((name.lower() for at, name in reversed(days) if at < place), "")
        return out

    @property
    def _message_rows(self):
        """In WhatsApp Desktop every message is one row of the open chat."""
        split, box, rows = self.split, self.composer, []
        if not split:
            return []
        for n in self.web:
            if n.kind in ("DataItem", "ListItem") and n.rect[0] >= split - 5 and n.wide > 0 and not any(n.inside(r) for r in rows[-1:]) and (box is None or not box.inside(n)) and (
                    n.hidden or n.rect[1] >= self._top - 5):
                rows.append(n)
        return rows

    def _from_rows(self, rows):
        out, day, after = [], "", False
        marks = {id(n): ("day", n.name.lower()) for n in self.web if n.kind == "Text" and n.rect[0] >= self.split - 5 and _DAY.fullmatch(n.name)}
        marks |= {id(n): ("unread", "") for n in self.web if n.kind in ("Text", "Group") and n.rect[0] >= self.split - 5 and _UNREAD.fullmatch(n.name)}
        starts = {id(r): r for r in rows}
        for n in self.web:
            if id(n) in marks:
                what, name = marks[id(n)]
                day, after = (name, after) if what == "day" else (day, True)
            elif id(n) in starts:
                m = self._message(n, next((x for x in n.walk() if x.kind == "Text" and _TIME.fullmatch(x.name)), None))
                m.day = day
                if not m.mine and not m.sender and out and not out[-1].mine:
                    m.sender = out[-1].sender           # WhatsApp names the writer only at the first of several messages
                if m.text or m.kind != "text":
                    out.append(m)
                    m.unread = after and not m.mine
                    if any(id(x) in marks and marks[id(x)][0] == "unread" for x in n.walk()):
                        out.pop()
        return out

    def _message(self, node, mark):
        everything = [n for n in node.walk() if n.name]
        names = [n.name for n in everything]
        joined = " ".join(names)
        # Text inside of buttons is the quoted message, the time or the name of a file, not what was written.
        buttons = {id(n) for b in everything if b.kind == "Button" for n in b.walk()}
        leaves = [n for n in node.leaves if n is not mark and id(n) not in buttons]
        status = next((_STATUS[n.name.lower()] for n in everything if n.kind != "Text" and n.name.lower() in _STATUS), "")
        time, card = mark.name if mark is not None else "", ""
        for n in everything:                    # a file is one button: "PDF Notes.pdf 9 pages • PDF • 99 kB 9:41 pm Read"
            m = _CARD.match(n.name) if n.kind in ("Button", "Hyperlink", "Group") else None
            if m:
                time = time or m.group("time") or ""
                status = status or _STATUS.get((m.group("status") or "").lower(), "")
                if re.search(r"•|\.\w{2,5}\b|\bcall\b", m.group("what") or ""):
                    card = m.group("what")
        label = next((n.name[:-1] for n in everything if n.kind not in ("Text", "Button", "Hyperlink") and re.fullmatch(r"[^:]{1,60}:", n.name)), "")
        mine = label.lower() == "you" or bool(status)
        if not label and not status and leaves:
            page = [n for n in self.nodes if n.kind == "Document" and n.wide > 0]
            right = max((n.rect[2] for n in page), default=node.rect[2])
            left = self.split
            mine = min(n.rect[0] for n in leaves) - left > right - max(n.rect[2] for n in leaves)
        elif not label and not status:
            parts = [n for n in everything if n is not node and n.kind == "Button" and not re.match(r"(?i)forward", n.name) and n.wide > 0]
            mine = bool(parts) and min(n.rect[0] for n in parts) - node.rect[0] > node.rect[2] - max(n.rect[2] for n in parts)
        texts = [n.name for n in leaves if not (n.kind == "Image" and n.name.lower() in _STATUS) and n.name != label + ":" and not _TIME.fullmatch(n.name) and n.name.lower() not in ("edited", "forwarded", "starred")]
        sender = "" if mine else label
        if not mine and not label and len(texts) > 1 and any(key(texts[0]).lstrip("~ ") in (key(m).lstrip("~ "), key(m).split()[0]) for m in self.members if m.lower() != "you"):
            sender = texts[0].lstrip("~ ")
        if sender and texts and key(texts[0]).lstrip("~ ") == key(sender).lstrip("~ "):
            texts = texts[1:]
        kind, text = "text", tidy(" ".join(texts))
        file = next((t for t in texts if _FILE.search(t)), "")
        if card and not file and not re.match(r"(?i)(?:missed )?(?:voice|video|group) (?:voice |video )?call", card):
            m = re.match(r"(?i)(?:[a-z0-9]{2,5} )?(.+?\.[a-z0-9]{2,5})(?= \d+ pages?\b| [a-z0-9]{2,5} •| •|$)", card)
            file = m.group(1) if m else card.split(" • ")[0]
        if re.search(r"play voice message|voice message", joined, re.I):
            kind, text = "voice note", next((t for t in texts if re.fullmatch(r"\d{1,2}:\d{2}", t)), "")
        elif file:
            kind, text = "document", file
        elif card and re.match(r"(?i)(?:missed )?(?:voice|video|group) (?:voice |video )?call", card):
            kind, text = "call", card.replace(" • ", ", ")
        elif re.search(r"missed (?:voice|video) call|(?:voice|video) call\b.*(?:no answer|\d|declined)", joined, re.I) and len(text) < 60:
            kind = "call"
        elif re.search(r"this message was deleted|you deleted this message", joined, re.I):
            kind = "deleted"
        elif re.search(r"(?:open|view) (?:picture|photo|image)|^photo$", joined, re.I | re.M):
            kind = "picture"
        elif re.search(r"(?:play|open|view) video", joined, re.I):
            kind = "video"
        elif re.search(r"\bsticker\b", joined, re.I) and len(text) < 30:
            kind = "sticker"
        return Message(text, time, mine, sender, kind, status, node=node)

    @property
    def save_dialog(self):
        """(field for the file name, Save button) of the Windows dialog, or (None, None)."""
        for root in self.roots:
            if root.kind != "Window" or any(n.kind == "Document" for n in root.walk()):
                continue
            save = next((n for n in root.walk() if n.kind == "Button" and re.fullmatch(r"(?i)&?save", n.name)), None)
            name = next((n for n in root.walk() if n.kind == "Edit" and re.match(r"(?i)file name", n.name)), None)
            if save is not None and name is not None:
                return name, save
        return None, None

    # ------------------------------------------------------------ calls
    @property
    def incoming_call(self):
        """(name, is video) while WhatsApp rings, otherwise None."""
        accept, decline = self.one("accept"), self.one("decline")
        if accept is None or decline is None:
            return None
        box = accept.parent
        while box.parent is not None and not decline.inside(box):
            box = box.parent
        for _ in range(4):
            names = [n.name for n in box.leaves if not re.search(r"(?i)\b(?:call|accept|decline|ringing|whatsapp|end-to-end|incoming|reply)\b", n.name) and not _TIME.fullmatch(n.name)]
            if names or box.parent is None:
                break
            box = box.parent
        return (names[0] if names else "Someone"), bool(re.search(r"(?i)video", " ".join(n.name for n in box.walk())))

    @property
    def call(self):
        """('none' | 'started' | 'ringing' | 'connected' | 'failed', words on the screen)."""
        trouble = self.says(r"(?i)^(?:no answer|call (?:failed|declined|ended|unavailable)|declined|unavailable|not available|couldn.t (?:place|connect|complete).*|busy|.*on another call.*|call couldn.t.*)")
        end = self.one("end", where=lambda n: not self._in_row(n) and (not re.fullmatch(r"(?i)cancel", n.name) or self.says(r"(?i)\b(?:calling|ringing)") is not None))
        if end is None:
            return ("failed", trouble.name) if trouble else ("none", "")
        near = end
        for _ in range(8):
            if near.parent is None:
                break
            near = near.parent
            texts = [n.name for n in near.leaves]
            if any(re.search(r"(?i)\b(?:ringing|calling|connecting|reconnecting)\b", t) or re.fullmatch(r"\d{1,2}:\d{2}(?::\d{2})?", t) for t in texts):
                for t in texts:
                    if re.search(r"(?i)\bringing\b", t):
                        return "ringing", t
                    if re.search(r"(?i)\b(?:calling|connecting)\b", t):
                        return "started", t
                return "connected", next(t for t in texts if re.fullmatch(r"\d{1,2}:\d{2}(?::\d{2})?", t))
        if trouble:
            return "failed", trouble.name
        return "started", ""

    def switch(self, what):
        """(button, is it on?) for 'microphone' or 'camera' in a call. is it on? is None when the label does not tell."""
        for n in self.find(r".*\b(?:mic|microphone|mute|unmute)\b.*" if what == "microphone" else r".*\b(?:camera|video)\b.*"):
            name = n.name.lower()
            if self._in_row(n) or re.search(r"settings|options|select|device|switch to|call$", name):
                continue
            # "Turn camera off" is an offer, so the camera is on now. "Camera off" alone is a state.
            if re.search(r"\bunmute\b|\bturn on\b|\bturn .*\bon$|\bstart (?:video|camera)", name):
                return n, False
            if re.search(r"\bmute\b|\bturn off\b|\bturn .*\boff$|\bstop (?:video|camera)", name):
                return n, True
            if re.search(r"\b(?:on|off|muted|unmuted)$", name):
                return n, bool(re.search(r"\b(?:on|unmuted)$", name))
            return n, None
        return None, None


SAFE_WORDS = set(("search or start a new chat ask meta ai type message to group send attach menu voice video call calls end accept decline answer mute unmute microphone mic camera turn on off chat list "
                  "results chats contacts messages unread all groups favourites favorites filter new archived starred profile details photo photos videos document documents sticker audio poll event contact play "
                  "pause delete discard record download save as open close cancel back reply forward pin read delivered sent pending today yesterday ringing calling connecting reconnecting whatsapp settings status "
                  "channels communities community locked pinned muted input textbox minimize maximize restore main page web content selected you your scan qr code log in with phone number link loading am pm "
                  "more options emoji emojis gifs stickers selector message. results. view picture image info the in a of").split())


def masked(text):
    """For reports: keeps the words of the interface and hides everything that people wrote."""
    return re.sub(r"[^\W_]+", lambda m: m.group() if m.group().lower() in SAFE_WORDS else ("9" if m.group().isdigit() else "x") * min(len(m.group()), 8), text[:120])
