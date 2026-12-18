"""Controls the Google Chrome window that you see, with its own keyboard shortcuts.

Windows UI Automation tells which tabs are open, which one is active, the address and whether the page still loads.
Sera compares this before and after each action, so she does not say "done" when nothing happened.
The words of a web page are data. They are read aloud, and never carried out as commands.
"""
import os
import re
import shutil
import subprocess
import time
import urllib.parse
from dataclasses import dataclass, field


class ChromeError(Exception):
    """A problem in words that Sera can say."""


SITES = {
    "youtube": ("YouTube", "https://www.youtube.com"), "google": ("Google", "https://www.google.com"), "gmail": ("Gmail", "https://mail.google.com"),
    "whatsapp web": ("WhatsApp Web", "https://web.whatsapp.com"), "instagram": ("Instagram", "https://www.instagram.com"), "facebook": ("Facebook", "https://www.facebook.com"),
    "chatgpt": ("ChatGPT", "https://chatgpt.com"), "chat gpt": ("ChatGPT", "https://chatgpt.com"), "google drive": ("Google Drive", "https://drive.google.com"),
    "drive": ("Google Drive", "https://drive.google.com"), "google docs": ("Google Docs", "https://docs.google.com"), "google maps": ("Google Maps", "https://maps.google.com"),
    "maps": ("Google Maps", "https://maps.google.com"), "google translate": ("Google Translate", "https://translate.google.com"), "google classroom": ("Google Classroom", "https://classroom.google.com"),
    "google meet": ("Google Meet", "https://meet.google.com"), "google calendar": ("Google Calendar", "https://calendar.google.com"), "google photos": ("Google Photos", "https://photos.google.com"),
    "linkedin": ("LinkedIn", "https://www.linkedin.com"), "twitter": ("Twitter", "https://x.com"), "github": ("GitHub", "https://github.com"),
    "stack overflow": ("Stack Overflow", "https://stackoverflow.com"), "wikipedia": ("Wikipedia", "https://www.wikipedia.org"), "amazon": ("Amazon", "https://www.amazon.in"),
    "flipkart": ("Flipkart", "https://www.flipkart.com"), "netflix": ("Netflix", "https://www.netflix.com"), "hotstar": ("Hotstar", "https://www.hotstar.com"),
    "reddit": ("Reddit", "https://www.reddit.com"), "pinterest": ("Pinterest", "https://www.pinterest.com"), "gemini": ("Gemini", "https://gemini.google.com"), "claude": ("Claude", "https://claude.ai"),
    "telegram web": ("Telegram Web", "https://web.telegram.org"), "irctc": ("IRCTC", "https://www.irctc.co.in"),
}
_STATE = re.compile(r"\s+[-–] (?:memory usage|high memory usage|audio playing|audio muted|audio|camera|microphone|crashed|part of|inactive tab|pinned|tab content|bluetooth|usb|updated|desktop shared|in picture).*$", re.I)
_RISKY = re.compile(r"\b(?:buy|pay|purchase|order|checkout|place order|delete|remove|send|submit|confirm|post|publish|transfer|subscribe|unsubscribe|sign out|log ?out|accept|agree|allow|install|download)\b", re.I)


@dataclass
class Tab:
    name: str
    active: bool = False
    ref: object = None


@dataclass
class View:
    """What Chrome shows around the page."""
    tabs: list = field(default_factory=list)
    title: str = ""
    address: str = ""
    loading: bool = False
    page: object = None             # the control of the web page
    found: str = ""                 # "3/12" from the find box
    reload: object = None           # the button that is an arrow, and an X while the page loads
    can_back: object = None
    can_forward: object = None

    @property
    def active(self):
        return next((i for i, t in enumerate(self.tabs) if t.active), None)


def _short(name):
    """A tab name without "Memory usage ..." and without the number of notifications, as in "(12) YouTube"."""
    return re.sub(r"^\(\d+\+?\) (?=\S)", "", _STATE.sub("", name).strip())


def found_count(text):
    """ "3/12", "3 of 12" or "Result 3 of 12 for ..." -> "3/12". Nothing found -> "0/0"."""
    if len(text) > 160:
        return ""
    if re.match(r"\s*no (?:results|matches)\b", text, re.I):
        return "0/0"
    match = re.match(r"\s*(?:result |match )?(\d+) ?(?:/|of) ?(\d+)(?=$|\s|[.,])", text, re.I)
    return f"{match.group(1)}/{match.group(2)}" if match else ""


def is_stop_picture(image):
    """True for the X. Its lines cross in the middle; the round reload arrow is empty there. This works with light and dark colours."""
    image = image.convert("L")
    width, height = image.size
    if width < 12 or height < 12:
        return False
    middle_x, middle_y, reach = width // 2, height // 2, max(6, min(width, height) // 3)
    pixel = image.load()
    area = [pixel[x, y] for x in range(middle_x - reach, middle_x + reach) for y in range(middle_y - reach, middle_y + reach) if 0 <= x < width and 0 <= y < height]
    ground = sorted(area)[len(area) // 2]
    strongest = max(abs(v - ground) for v in area)
    near = max(1, min(width, height) // 24)
    middle = max(abs(pixel[x, y] - ground) for x in range(middle_x - near, middle_x + near + 1) for y in range(middle_y - near, middle_y + near + 1))
    return strongest > 40 and middle > strongest * 0.5


def _own_page(address):
    """Links of Google itself, such as "Images" or an advertisement, are no search results."""
    host = urllib.parse.urlsplit(address).hostname or ""
    return bool(re.search(r"(?:^|\.)(?:google(?:\.[a-z]{2,3}){1,2}|googleadservices\.com|googleusercontent\.com|gstatic\.com)$", host))


def search_results(links, youtube, automation_id):
    """[(title, control)] of the results in their order, without doubles."""
    if youtube:
        found = [x for x in links if automation_id(x[3]) == "video-title"]
        if not found:                               # picture and title lead to the same video: keep the longer name
            best = {}
            for x in links:
                video = re.search(r"/watch\?(?:.*&)?v=([\w-]+)", x[1])
                if video and (video.group(1) not in best or len(x[0]) > len(best[video.group(1)][0])):
                    best[video.group(1)] = x
            found = list(best.values())
    else:
        outside = [x for x in links if x[1] and not _own_page(x[1])]
        found = [x for x in outside if x[2]]
        found = found or [x for x in links if re.search(r" › |https?://", x[0])]
        found = found or [x for x in outside if len(x[0]) > 15]
    out, seen = [], set()
    for name, address, _, control in found:
        key = address.split("#")[0] or name
        if key not in seen:
            seen.add(key)
            out.append((name, control))
    return out


class ChromeScreen:
    """The only part that touches Windows. The tests use a copy without Windows."""
    def windows(self):
        """All Chrome windows, the one used last first."""
        import psutil
        import win32gui
        import win32process
        found = []

        def owned(hwnd):                            # small windows that belong to another window, such as a bubble
            try:
                return bool(win32gui.GetWindow(hwnd, 4))
            except Exception:
                return False

        def look(hwnd, _):
            if win32gui.IsWindowVisible(hwnd) and win32gui.GetClassName(hwnd).startswith("Chrome_WidgetWin") and win32gui.GetWindowText(hwnd):
                try:
                    if psutil.Process(win32process.GetWindowThreadProcessId(hwnd)[1]).name().lower() == "chrome.exe" and not owned(hwnd):
                        found.append(hwnd)
                except psutil.Error:
                    pass
            return True
        win32gui.EnumWindows(look, None)
        return found

    def program(self):
        for path in (shutil.which("chrome"), *(os.path.expandvars(rf"%{v}%\Google\Chrome\Application\chrome.exe") for v in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"))):
            if path and os.path.isfile(path):
                return path
        return None

    def start(self, url=""):
        path = self.program()
        command = [path] if path else ["cmd", "/c", "start", "", "chrome"]
        subprocess.Popen(command + ([url] if url else []), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def front(self, hwnd):
        import sera_windows
        return sera_windows.to_front(hwnd)

    def title(self, hwnd):
        import win32gui
        return win32gui.GetWindowText(hwnd)

    def look(self, hwnd):
        """Walk through the frame of Chrome, and never into the web page, which can be huge."""
        from pywinauto import Desktop
        view = View(title=self.title(hwnd))
        level, seen = [Desktop(backend="uia").window(handle=hwnd).wrapper_object()], 0
        while level and seen < 900:
            following = []
            for control in level:
                try:
                    children = control.children()
                except Exception:
                    continue
                for child in children:
                    seen += 1
                    try:
                        info = child.element_info
                        kind, name, klass = info.control_type, info.name or "", info.class_name or ""
                        if kind == "Document":
                            if view.page is None and child.rectangle().height() > 100:
                                view.page = child
                            continue
                        if kind == "TabItem":
                            view.tabs.append(Tab(_short(name), self._selected(child), child))
                            continue
                        if kind == "Edit" and not view.address and (klass.startswith("Omnibox") or re.search(r"address|search bar", name, re.I)):
                            view.address = self._value(child)
                        elif kind == "Button":
                            if klass == "ReloadButton" or name in ("Reload", "Stop", "Reload this page"):
                                view.reload, view.loading = child, self.is_loading(child)
                            elif name == "Back":
                                view.can_back = info.enabled
                            elif name == "Forward":
                                view.can_forward = info.enabled
                        elif kind not in ("Button", "Edit") and found_count(name):
                            view.found = found_count(name)
                        following.append(child)
                    except Exception:
                        continue
            level = following
        if view.tabs and view.active is None:
            page = _short(re.sub(r" - Google Chrome.*$", "", view.title))
            for tab in view.tabs:
                if tab.name == page:
                    tab.active = True
                    break
        return view

    def is_loading(self, button):
        """Does the page load? The button tells it in words, or with its picture: an X instead of the round arrow."""
        info = button.element_info
        words = [info.name or ""]
        for number in (30013, 30159):               # help text and full description
            try:
                words.append(str(info.element.GetCurrentPropertyValue(number) or ""))
            except Exception:
                pass
        if any(re.match(r"\s*stop\b", w, re.I) for w in words):
            return True
        try:
            from PIL import ImageGrab
            r = button.rectangle()
            return is_stop_picture(ImageGrab.grab((r.left, r.top, r.right, r.bottom), all_screens=True))
        except Exception:
            return False

    def _windows_below(self, hwnd):
        """Inner windows of Chrome, and small windows that belong to it, such as the find box."""
        import win32gui
        found = []

        def add(h, _):
            if win32gui.IsWindowVisible(h):
                found.append(h)
            return True

        def owned(h, _):
            try:
                if win32gui.IsWindowVisible(h) and win32gui.GetWindow(h, 4) == hwnd:
                    found.append(h)
            except Exception:
                pass
            return True
        for walk in (lambda: win32gui.EnumChildWindows(hwnd, add, None), lambda: win32gui.EnumWindows(owned, None)):
            try:
                walk()
            except Exception:
                pass
        return found

    def find_page(self, hwnd):
        """The control of the web page, also when Chrome has not told Windows about it yet. Asking for it wakes Chrome up."""
        import win32gui
        from pywinauto import Desktop
        desktop = Desktop(backend="uia")
        inner = [h for h in self._windows_below(hwnd) if win32gui.GetClassName(h) == "Chrome_RenderWidgetHostHWND"]
        size = {h: (lambda r: (r[2] - r[0]) * (r[3] - r[1]))(win32gui.GetWindowRect(h)) for h in inner}
        for h in sorted(inner, key=lambda h: -size[h])[:1]:
            try:
                control = desktop.window(handle=h).wrapper_object()
                if control.element_info.control_type == "Document":
                    return control
                for child in control.children():
                    if child.element_info.control_type == "Document":
                        return child
            except Exception:
                pass
        try:                                        # what is in the middle of the window?
            left, top, right, bottom = win32gui.GetWindowRect(hwnd)
            control = desktop.from_point((left + right) // 2, top + (bottom - top) * 3 // 5)
            page = None
            for _ in range(60):
                if control is None or control.element_info.handle == hwnd:
                    break
                if control.element_info.control_type == "Document":
                    page = control                  # the outermost one, not a small frame inside
                control = control.parent()
            return page
        except Exception:
            return None

    def find_count(self, hwnd):
        """"3/12" of the find box, which can be a window of its own."""
        from pywinauto import Desktop
        import win32gui
        for h in self._windows_below(hwnd):
            try:
                if win32gui.GetClassName(h) == "Chrome_RenderWidgetHostHWND":
                    continue
                for control in Desktop(backend="uia").window(handle=h).wrapper_object().descendants():
                    if control.element_info.control_type not in ("Button", "Edit", "TabItem") and found_count(control.element_info.name or ""):
                        return found_count(control.element_info.name)
            except Exception:
                continue
        return ""

    @staticmethod
    def _pattern(control, name):
        from pywinauto.uia_defines import get_elem_interface
        return get_elem_interface(control.element_info.element, name)

    def _selected(self, control):
        try:
            return bool(self._pattern(control, "SelectionItem").CurrentIsSelected)
        except Exception:
            return False

    def _value(self, control):
        try:
            return self._pattern(control, "Value").CurrentValue or ""
        except Exception:
            return ""

    def select_tab(self, tab):
        try:
            self._pattern(tab.ref, "SelectionItem").Select()
        except Exception:
            tab.ref.click_input()

    def page_id(self, page):
        """Changes when Chrome builds the page again."""
        try:
            return tuple(page.element_info.element.GetRuntimeId())
        except Exception:
            return None

    def keys(self, *names):
        import pyautogui
        for name in names:
            pyautogui.hotkey(*name) if isinstance(name, tuple) else pyautogui.press(name)
            time.sleep(0.05)

    def paste(self, text):
        """Paste instead of type: no letter is lost, and Chrome does not complete the address. The clipboard is given back."""
        import pyperclip
        import pyautogui
        try:
            before = pyperclip.paste()
        except Exception:
            before = ""
        pyperclip.copy(text)
        time.sleep(0.1)
        pyautogui.hotkey("ctrl", "v")
        time.sleep(0.25)
        try:
            pyperclip.copy(before)
        except Exception:
            pass

    def clipboard(self, text=None):
        import pyperclip
        if text is not None:
            pyperclip.copy(text)
        return pyperclip.paste()

    def wheel(self, hwnd, page, amount):
        """Turn the mouse wheel over the middle of the page. The mouse goes back to its place."""
        import pyautogui
        import win32gui
        if page is not None:
            r = page.rectangle()
            box = (r.left, r.top, r.right, r.bottom)
        else:
            box = win32gui.GetWindowRect(hwnd)
        here = pyautogui.position()
        pyautogui.moveTo((box[0] + box[2]) // 2, box[1] + (box[3] - box[1]) * 2 // 3)
        pyautogui.scroll(amount)
        pyautogui.moveTo(*here)

    def focus_page(self, page):
        if page is not None:
            try:
                page.element_info.element.SetFocus()
                return True
            except Exception:
                pass
        return False

    def position(self, page):
        """How far the page is scrolled, from 0 to 100. None when Chrome does not tell."""
        try:
            value = self._pattern(page, "Scroll").CurrentVerticalScrollPercent
            return value if value >= 0 else None
        except Exception:
            return None

    def items(self, page, kinds=("Hyperlink", "Button", "MenuItem", "TabItem", "CheckBox", "RadioButton", "ListItem", "Edit", "ComboBox")):
        """[(kind, name, control)] of the visible things on the page. The first request wakes up the accessibility of Chrome."""
        area = page.rectangle()
        for _ in range(4):
            out = []
            for kind in kinds:
                try:
                    found = page.descendants(control_type=kind)
                except Exception:
                    continue
                for control in found:
                    try:
                        info = control.element_info
                        r = info.rectangle
                        if info.visible and r.bottom > area.top and r.top < area.bottom and r.right > r.left:
                            out.append((r.top, r.left, kind, info.name or "", control))
                    except Exception:
                        continue
            if out:
                return [x[2:] for x in sorted(out, key=lambda x: x[:2])]
            time.sleep(0.7)
        return []

    def links(self, page):
        """[(name, address, has a heading, control)] of all links in the order of the page, also below the visible part."""
        for _ in range(4):
            out = []
            try:
                found = page.descendants(control_type="Hyperlink")
            except Exception:
                found = []
            for control in found[:400]:
                try:
                    name = (control.element_info.name or "").strip()
                    if name:
                        address = self._address(control)
                        outside = bool(address) and not _own_page(address)
                        out.append((name, address, outside and self._heading(control), control))
                except Exception:
                    continue
            if out:
                return out
            time.sleep(0.7)
        return []

    def _address(self, control):
        for pattern in ("Value", "LegacyIAccessible"):
            try:
                value = self._pattern(control, pattern).CurrentValue or ""
                if re.match(r"https?://", value):
                    return value
            except Exception:
                continue
        return ""

    def _heading(self, control, depth=3):
        """Search results have their title as a heading inside the link."""
        try:
            for child in control.children():
                info = child.element_info
                level = info.element.GetCurrentPropertyValue(30173)
                if isinstance(level, int) and 80051 <= level <= 80059 or (info.element.CurrentLocalizedControlType or "").lower() == "heading":
                    return True
                if depth > 1 and self._heading(child, depth - 1):
                    return True
        except Exception:
            pass
        return False

    def is_password(self, control):
        try:
            return bool(control.element_info.element.CurrentIsPassword)
        except Exception:
            return False

    def automation_id(self, control):
        return control.element_info.automation_id or ""

    def click(self, control):
        try:
            self._pattern(control, "Invoke").Invoke()
        except Exception:
            try:                                    # the mouse can only click what is on the screen
                self._pattern(control, "ScrollItem").ScrollIntoView()
                time.sleep(0.4)
            except Exception:
                pass
            control.click_input()

    def focus(self, control):
        try:
            control.element_info.element.SetFocus()
        except Exception:
            control.click_input()

    def text(self, page):
        """The visible words of the page."""
        try:
            parts = self._pattern(page, "Text").GetVisibleRanges()
            text = " ".join(parts.GetElement(i).GetText(4000) for i in range(parts.Length))
            if len(text.strip()) > 40:
                return text
        except Exception:
            pass
        return " ".join(name for _, name, _ in self.items(page, ("Text",)) if name.strip())

    def minimize(self, hwnd):
        self._show(hwnd, 6)

    def maximize(self, hwnd):
        self._show(hwnd, 3)

    def restore(self, hwnd):
        self._show(hwnd, 9)

    @staticmethod
    def _show(hwnd, how):
        import win32gui
        win32gui.ShowWindow(hwnd, how)

    def state(self, hwnd):
        import win32gui
        return "minimized" if win32gui.IsIconic(hwnd) else "maximized" if win32gui.GetWindowPlacement(hwnd)[1] == 3 else "normal"

    def close(self, hwnd):
        import win32con
        import win32gui
        win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)


class ChromeControl:
    def __init__(self, screen=None, confirm=lambda question: False, sleep=time.sleep):
        self.screen, self.confirm, self.sleep = screen or ChromeScreen(), confirm, sleep
        self.before = []                            # names of the tabs that were active earlier, the last one at the end
        self.opened = []                            # names of the pages that Sera opened
        self._find_box = False                      # the find box is open since the last command

    # -------------------------------------------------- helpers
    def _wait(self, check, seconds, step=0.2):
        end = time.monotonic() + seconds
        while True:
            value = check()
            if value or time.monotonic() > end:
                return value
            self.sleep(step)

    def _window(self):
        """The Chrome window that was used last, in front and ready for keys."""
        windows = self.screen.windows()
        if not windows:
            raise ChromeError("Google Chrome is not open.")
        if not self.screen.front(windows[0]):
            raise ChromeError("I could not bring Chrome to the front, so I did nothing.")
        if self._find_box:                          # it would catch the next keys
            self._find_box = False
            self.screen.keys("esc")
        return windows[0]

    def _view(self, hwnd):
        try:
            return self.screen.look(hwnd)
        except Exception as error:
            print("[Chrome] The window cannot be read:", repr(error)[:150])
            return View(title=self.screen.title(hwnd))

    def _remember(self, view):
        if view.active is not None:
            name = view.tabs[view.active].name
            if not self.before or self.before[-1] != name:
                self.before = [*self.before, name][-10:]

    def _keys(self, hwnd, *keys):
        if not self.screen.front(hwnd):
            raise ChromeError("Chrome is no longer in front, so I stopped.")
        self.screen.keys(*keys)

    def _focus(self, hwnd, page):
        """Put the keyboard into the page. Opening and closing the find box does that without a click."""
        if page is None or not self.screen.focus_page(page):
            self._keys(hwnd, ("ctrl", "f"), "esc")

    @staticmethod
    def _real_title(title):
        """False while a tab still shows its address instead of the title of the page."""
        name = re.sub(r" - Google Chrome.*$", "", title).strip().lower()
        return bool(name) and not re.match(r"(?:https?://|[\w-]+(?:\.[\w-]+)+(?:[/?:]|$))", name) and name not in ("new tab", "untitled", "about:blank", "loading...", "google chrome")

    @staticmethod
    def _blank(view):
        return view.active is not None and (view.tabs[view.active].name.lower() in ("new tab", "untitled", "about:blank") or not view.address and "new tab" in view.title.lower())

    # -------------------------------------------------- window
    def is_open(self):
        return bool(self.screen.windows())

    def open(self, url=""):
        windows = self.screen.windows()
        if windows and not url:
            if not self.screen.front(windows[0]):
                raise ChromeError("Chrome is open, but I could not bring it to the front.")
            return "Chrome is open."
        self.screen.start(url)
        hwnd = self._wait(lambda: (self.screen.windows() or [0])[0], 15, 0.3)
        if not hwnd:
            raise ChromeError("Google Chrome did not open.")
        self.screen.front(hwnd)
        self._wait(lambda: self._view(hwnd).tabs, 5)
        return "Chrome is open."

    def close(self):
        windows = self.screen.windows()
        if not windows:
            raise ChromeError("Google Chrome is not open.")
        for hwnd in windows:
            self.screen.close(hwnd)
        if not self._wait(lambda: not self.screen.windows(), 6, 0.3):
            raise ChromeError("Chrome did not close. It may be asking you something.")
        return "Chrome is closed."

    def window(self, how):
        windows = self.screen.windows()
        if not windows:
            raise ChromeError("Google Chrome is not open.")
        hwnd = windows[0]
        getattr(self.screen, how)(hwnd)
        wanted = {"minimize": ("minimized",), "maximize": ("maximized",), "restore": ("normal", "maximized")}[how]
        if not self._wait(lambda: self.screen.state(hwnd) in wanted, 2):
            raise ChromeError(f"Chrome did not {how}.")
        if how == "restore":
            self.screen.front(hwnd)
        return {"minimize": "Chrome is minimized.", "maximize": "Chrome is maximized.", "restore": "Chrome is restored."}[how]

    # -------------------------------------------------- tabs
    def _more_tabs(self, hwnd, before, seconds=5):
        if not before.tabs:                         # the tabs cannot be read: look at the title at least
            return self._wait(lambda: self.screen.title(hwnd) != before.title, 2)
        return self._wait(lambda: len(self._view(hwnd).tabs) > len(before.tabs), seconds)

    def new_tab(self):
        if not self.is_open():
            self.open()
            return "I opened Chrome with a new tab."
        hwnd = self._window()
        view = self._view(hwnd)
        self._remember(view)
        self._keys(hwnd, ("ctrl", "t"))
        if not self._more_tabs(hwnd, view):
            raise ChromeError("I pressed the keys for a new tab, but I cannot see one.")
        return "A new tab is open."

    def _index(self, view, which):
        """Number of a tab, from a number (1 is the first, -1 the last) or a name. Raises when it is not there or not clear."""
        if not view.tabs:
            raise ChromeError("I cannot read the tabs of Chrome right now.")
        if isinstance(which, int):
            index = len(view.tabs) - 1 if which == -1 else which - 1
            if not 0 <= index < len(view.tabs):
                raise ChromeError(f"There is no tab number {which}. {len(view.tabs)} tabs are open.")
            return index
        found = self._named(view, which)
        if not found:
            raise ChromeError(f"I cannot find a tab with {which}.")
        return found[0]

    @staticmethod
    def _named(view, name):
        words = re.findall(r"\w+", name.lower())
        joined = "".join(words)
        scored = []
        for i, tab in enumerate(view.tabs):
            text = tab.name.lower()
            if joined and (joined in re.sub(r"\W", "", text) or all(re.search(rf"\b{re.escape(w)}", text) for w in words)):
                scored.append((not re.search(rf"(?:^|[-–|] ){re.escape(name.lower())}$", text), i))     # "... - YouTube" comes first
        return [i for _, i in sorted(scored)]

    def _go_to(self, hwnd, view, index):
        if view.active == index:
            return view
        if index < 8:
            self._keys(hwnd, ("ctrl", str(index + 1)))
        else:
            self.screen.select_tab(view.tabs[index])
        new = []

        def there():
            new[:] = [self._view(hwnd)]
            return new[0].active == index
        if not self._wait(there, 2.5):
            if index < 8:
                self.screen.select_tab(view.tabs[index])
            if not self._wait(there, 2):
                raise ChromeError(f"Chrome did not switch to tab {index + 1}.")
        return new[0]

    def _find(self, which):
        """(window, view, number). A name is also looked for in the other Chrome windows."""
        hwnd = self._window()
        view = self._view(hwnd)
        if isinstance(which, str):
            if which == "opened earlier":
                current = view.tabs[view.active].name if view.active is not None else ""
                for name in reversed(self.before + self.opened):
                    found = [i for i in self._named(view, name) if view.tabs[i].name != current]
                    if found:
                        return hwnd, view, found[0]
                raise ChromeError("I do not remember a page from before.")
            if not self._named(view, which):
                for other in self.screen.windows():
                    if other != hwnd:
                        there = self._view(other)
                        if self._named(there, which) and self.screen.front(other):
                            return other, there, self._named(there, which)[0]
        return hwnd, view, self._index(view, which)

    def switch_to(self, which):
        hwnd, view, index = self._find(which)
        self._remember(view)
        view = self._go_to(hwnd, view, index)
        return f"This is tab {index + 1}: {view.tabs[index].name}."

    def step(self, direction):
        hwnd = self._window()
        view = self._view(hwnd)
        if len(view.tabs) == 1:
            raise ChromeError("Only one tab is open.")
        self._remember(view)
        self._keys(hwnd, ("ctrl", "tab") if direction > 0 else ("ctrl", "shift", "tab"))
        if view.tabs:
            new = self._wait(lambda: (lambda v: v if v.active is not None and v.active != view.active else None)(self._view(hwnd)), 3)
            if not new:
                raise ChromeError("I pressed the keys, but the tab did not change.")
            return f"This is tab {new.active + 1}: {new.tabs[new.active].name}."
        if not self._wait(lambda: self.screen.title(hwnd) != view.title, 2):
            raise ChromeError("I pressed the keys, but the tab did not change.")
        return "I switched the tab."

    def switch_back(self):
        hwnd = self._window()
        view = self._view(hwnd)
        current = view.tabs[view.active].name if view.active is not None else ""
        for name in reversed(self.before):
            found = [i for i in self._named(view, name) if view.tabs[i].name != current]
            if found:
                self._remember(view)
                view = self._go_to(hwnd, view, found[0])
                return f"This is tab {found[0] + 1}: {view.tabs[found[0]].name}."
        return self.step(-1)

    def close_tab(self, which=None):
        if which is None:
            hwnd = self._window()
            view = self._view(hwnd)
        else:
            hwnd, view, index = self._find(which)
            if isinstance(which, str) and which != "opened earlier" and len(self._named(view, which)) > 1 and view.active not in self._named(view, which):
                numbers = " and ".join(str(i + 1) for i in sorted(self._named(view, which)))
                raise ChromeError(f"More than one tab fits: {numbers}. Please say the number of the tab.")
            if isinstance(which, str) and view.active in self._named(view, which):
                index = view.active
            view = self._go_to(hwnd, view, index)
        name = view.tabs[view.active].name if view.active is not None else ""
        self._keys(hwnd, ("ctrl", "w"))
        if len(view.tabs) == 1:
            done = self._wait(lambda: hwnd not in self.screen.windows(), 4)
        elif view.tabs:
            done = self._wait(lambda: hwnd in self.screen.windows() and len(self._view(hwnd).tabs) == len(view.tabs) - 1, 4)
        else:
            done = self._wait(lambda: hwnd not in self.screen.windows() or self.screen.title(hwnd) != view.title, 3)
        if not done:
            raise ChromeError("The tab did not close. The page may be asking you something.")
        return f"I closed the tab {name}." if name else "The tab is closed."

    def reopen_tab(self):
        hwnd = self._window()
        view = self._view(hwnd)
        windows = len(self.screen.windows())
        self._remember(view)
        self._keys(hwnd, ("ctrl", "shift", "t"))
        if not self._wait(lambda: len(self.screen.windows()) > windows or len(self._view(hwnd).tabs) > len(view.tabs), 5):
            raise ChromeError("Chrome did not bring back a closed tab.")
        return "The closed tab is open again."

    def duplicate_tab(self):
        hwnd = self._window()
        view = self._view(hwnd)
        self._remember(view)
        self._keys(hwnd, ("ctrl", "l"), ("alt", "enter"))
        if not self._more_tabs(hwnd, view):
            raise ChromeError("The tab was not duplicated.")
        return "The tab is duplicated."

    def list_tabs(self):
        hwnd = self._window()
        view = self._view(hwnd)
        if not view.tabs:
            raise ChromeError("I cannot read the tabs of Chrome right now.")
        names = ". ".join(f"{i}: {t.name}" for i, t in enumerate(view.tabs[:15], 1))
        more = f". And {len(view.tabs) - 15} more" if len(view.tabs) > 15 else ""
        return f"{len(view.tabs)} tabs are open. {names}{more}." if len(view.tabs) > 1 else f"One tab is open: {view.tabs[0].name}."

    def current_tab(self):
        view = self._view(self._window())
        if view.active is None:
            return f"You are on {re.sub(r' - Google Chrome.*$', '', view.title)}."
        return f"You are on tab {view.active + 1}: {view.tabs[view.active].name}."

    # -------------------------------------------------- loading
    def refresh(self, which=None):
        if which is None:
            hwnd = self._window()
            view = self._view(hwnd)
        else:
            hwnd, view, index = self._find(which)
            self._remember(view)
            view = self._go_to(hwnd, view, index)
        seen = self._reload(hwnd, view)
        name = view.tabs[view.active].name if view.active is not None else "the page"
        return f"I refreshed {name}." if seen else f"I pressed refresh for {name}, but I could not see it load again."

    def _reload(self, hwnd, view):
        """Press refresh once. True when the page was seen loading again."""
        if view.loading:                            # let the first loading end, so that the new one can be seen
            self._wait(lambda: not self._loading(hwnd, view), 5, 0.1)
        idle = not self._loading(hwnd, view)
        page = self.screen.page_id(view.page) if view.page is not None else None
        self._keys(hwnd, ("ctrl", "r"))
        if idle and self._wait(lambda: self._loading(hwnd, view), 3, 0.02):
            return True
        if not page:
            return False
        now = self._view(hwnd)
        return now.page is not None and self.screen.page_id(now.page) not in (None, page)

    def _loading(self, hwnd, view):
        """Quick: looks only at the reload button."""
        try:
            return self.screen.is_loading(view.reload) if view.reload is not None else self._view(hwnd).loading
        except Exception:
            return self._view(hwnd).loading

    def refresh_all(self):
        hwnd = self._window()
        view = self._view(hwnd)
        if not view.tabs:
            raise ChromeError("I cannot read the tabs of Chrome right now.")
        start, count = view.active, len(view.tabs)
        for index in range(count):
            view = self._go_to(hwnd, self._view(hwnd), index)
            self._keys(hwnd, ("ctrl", "r"))
            self.sleep(0.3)
        if start is not None:
            self._go_to(hwnd, self._view(hwnd), start)
        return f"I refreshed all {count} tabs." if count > 1 else "I refreshed the only open tab."

    def stop(self):
        hwnd = self._window()
        self._keys(hwnd, "esc")
        if not self._wait(lambda: not self._view(hwnd).loading, 2):
            raise ChromeError("The page is still loading.")
        return "Loading is stopped."

    def wait(self, seconds=30):
        hwnd = self._window()
        if not self._wait(lambda: not self._view(hwnd).loading, seconds, 0.4):
            raise ChromeError("The page is still loading after 30 seconds.")
        return "The page is loaded."

    # -------------------------------------------------- addresses and searches
    @staticmethod
    def address_of(site):
        """(name to speak, address) of "youtube", "example dot com" or "https://..."  """
        text = re.sub(r"\s+dot\s+", ".", site.lower().strip(" .")).replace(" slash ", "/")
        known = SITES.get(re.sub(r"^(?:the |my )|(?: website| site| page|\.com)$", "", text).strip()) or SITES.get(text.replace(" ", ""))
        if known:
            return known
        text = re.sub(r"^https?://", "", re.sub(r"\s+", "", re.sub(r"(?: website| site)$", "", text)))
        if not re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)*(?:/[\w\-./?=&%]*)?", text):
            raise ChromeError("That is not a website name that I can open.")
        if "." not in text.split("/")[0]:
            text += ".com"
        return text.split("/")[0], "https://" + text

    def go(self, name, url, tab="auto"):
        """Open an address. tab: "new", "current", or "auto" (a new tab, unless the current one is empty)."""
        if not self.is_open():
            self.open(url)
            hwnd = self._window()
            before = View(title="New Tab")
        else:
            hwnd = self._window()
            before = self._view(hwnd)
            self._remember(before)
            if tab == "new" or tab == "auto" and not self._blank(before):
                self._keys(hwnd, ("ctrl", "t"))
                if not self._more_tabs(hwnd, before):
                    raise ChromeError("Chrome did not open a new tab, so I did not open the page.")
                before = self._view(hwnd)
            self._keys(hwnd, ("ctrl", "l"))
            self.screen.paste(url)
            self._keys(hwnd, "enter")
        host = urllib.parse.urlsplit(url).hostname.removeprefix("www.")
        seen = []

        def arrived():
            """The title of the page is there. While Chrome still looks for the page, the tab shows the address."""
            now = self._view(hwnd)
            seen.append(now)
            if now.title != before.title and self._real_title(now.title):
                return now
            return now if len(seen) > 8 and not now.loading and host in now.address else None
        now = self._wait(arrived, 15, 0.3)
        if not now:
            raise ChromeError(f"{name} is still loading." if seen and seen[-1].loading else f"I could not confirm that {name} opened.")
        if now.active is not None:
            self.opened = [*self.opened, now.tabs[now.active].name][-10:]
        return now

    def open_site(self, site, tab="auto"):
        name, url = self.address_of(site)
        fresh = tab == "new"
        self.go(name, url, tab)
        return f"{name} is open in a new tab." if fresh else f"{name} is open."

    def search(self, query, where="google", tab="current"):
        base = "https://www.youtube.com/results?search_query=" if where == "youtube" else "https://www.google.com/search?q="
        self.go("the search", base + urllib.parse.quote_plus(query), tab)
        return f"Here are the {'YouTube' if where == 'youtube' else 'Google'} results for {query}."

    def move(self, direction):
        hwnd = self._window()
        view = self._view(hwnd)
        back = direction == "back"
        if (view.can_back if back else view.can_forward) is False:
            raise ChromeError("There is no page before this one." if back else "There is no page after this one.")
        self._keys(hwnd, ("alt", "left" if back else "right"))
        if not self._wait(lambda: (lambda v: v.loading or v.title != view.title or v.address != view.address)(self._view(hwnd)), 4):
            raise ChromeError("The page did not change.")
        return "I went back." if back else "I went forward."

    def home(self):
        hwnd = self._window()
        view = self._view(hwnd)
        self._keys(hwnd, ("alt", "home"))
        if not self._wait(lambda: (lambda v: v.title != view.title or v.address != view.address)(self._view(hwnd)), 4):
            if self._blank(view):
                return "This is the home page."
            raise ChromeError("The home page did not open.")
        return "This is the home page."

    # -------------------------------------------------- the page
    def scroll(self, direction, slow=False):
        hwnd = self._window()
        view = self._view(hwnd)
        if view.loading:                            # a page that is being built does not move yet
            self._wait(lambda: not self._loading(hwnd, view), 5, 0.1)
            view = self._view(hwnd)
        page = view.page
        was = self.screen.position(page) if page is not None else None
        if direction in ("top", "bottom"):
            self._focus(hwnd, page)
            self._keys(hwnd, ("ctrl", "home") if direction == "top" else ("ctrl", "end"))
            done = {"top": "This is the top of the page.", "bottom": "This is the bottom of the page."}[direction]
            target = {"top": 0, "bottom": 100}[direction]
            if was is not None and not self._wait(lambda: abs((self.screen.position(page) or 0) - target) < 2, 2):
                for _ in range(40):                 # the keys went elsewhere: use the wheel
                    self.screen.wheel(hwnd, page, 2000 if direction == "top" else -2000)
                    if abs((self.screen.position(page) or 0) - target) < 2:
                        return done
                raise ChromeError("The page did not scroll to the end.")
            return done
        sign = 1 if direction == "up" else -1
        for attempt in range(2):
            for _ in range(8 if slow else 1):
                self.screen.wheel(hwnd, page, sign * (100 if slow else 500))
                if slow:
                    self.sleep(0.45)
            if was is None or self._wait(lambda: self.screen.position(page) != was, 1.2, 0.1):
                break
            if direction == "down" and was >= 99 or direction == "up" and was <= 1:
                return "This is the end of the page." if direction == "down" else "This is the top of the page."
            page = self._view(hwnd).page or page    # the page was built again in the meantime
            was = self.screen.position(page)
        else:
            raise ChromeError("I turned the wheel, but I could not see the page move.")
        return "Scrolling down." if direction == "down" else "Scrolling up."

    def _page(self, needed=True):
        hwnd = self._window()
        view = self._view(hwnd)
        if view.page is None:
            view.page = self._wait(lambda: self.screen.find_page(hwnd) or self._view(hwnd).page, 6, 0.5)
        if view.page is None and needed:
            raise ChromeError("I cannot read this page.")
        return hwnd, view

    def click(self, name):
        hwnd, view = self._page()
        wanted = re.findall(r"\w+", name.lower())
        best = []
        for kind, label, control in self.screen.items(view.page):
            words = re.findall(r"\w+", label.lower())
            if not words or not all(w in words or any(x.startswith(w) and len(w) > 3 for x in words) for w in wanted):
                continue
            best.append((words != wanted, kind in ("ListItem", "Edit"), len(words), kind, label, control))
        if not best:
            raise ChromeError(f"I cannot see {name} on this page.")
        best.sort(key=lambda x: x[:3])
        _, _, _, kind, label, control = best[0]
        return self._click(hwnd, view, label or name, control)

    def _click(self, hwnd, view, label, control):
        label = re.sub(r"\s+", " ", label).strip()[:80]
        if _RISKY.search(label) and not self.confirm(f"Shall I click {label}?"):
            return "Okay, I did not click it."
        self.screen.click(control)
        self._wait(lambda: (lambda v: v.loading or v.title != view.title or len(v.tabs) != len(view.tabs))(self._view(hwnd)), 1.5)
        return f"I clicked {label}."

    def click_result(self, number=1):
        hwnd, view = self._page()
        youtube = "youtube." in view.address or "youtube" in view.title.lower()
        found = self._wait(lambda: search_results(self.screen.links(view.page), youtube, self.screen.automation_id), 4, 0.5)
        if not found:
            raise ChromeError("I cannot see search results on this page.")
        if number == -1:
            number = len(found)
        if not 1 <= number <= len(found):
            raise ChromeError(f"I can see only {len(found)} results.")
        label, control = found[number - 1]
        label = re.split(r"\s+(?:https?://|\S+ › )", label)[0]
        self.screen.click(control)                  # a search result: opening it changes nothing
        if not self._wait(lambda: (lambda v: v.loading or v.title != view.title or len(v.tabs) != len(view.tabs))(self._view(hwnd)), 6):
            raise ChromeError("I clicked the result, but no page opened.")
        return f"I opened {label[:80]}."

    def type_text(self, text, enter=False):
        hwnd, view = self._page()
        fields = [(label, c) for kind, label, c in self.screen.items(view.page, ("Edit", "ComboBox"))]
        if not fields:
            raise ChromeError("I cannot see a text box on this page.")
        fields.sort(key=lambda x: not re.search(r"search", x[0], re.I))
        control = fields[0][1]
        if self.screen.is_password(control):
            raise ChromeError("That is a password box. Please type it yourself.")
        self.screen.focus(control)
        self._keys(hwnd, ("ctrl", "a"))
        self.screen.paste(text)
        if enter:
            self._keys(hwnd, "enter")
        return f"I entered {text}."

    def edit(self, what):
        hwnd = self._window()
        if what == "select":
            self._focus(hwnd, self._view(hwnd).page)
            self._keys(hwnd, ("ctrl", "a"))
            return "I selected everything on the page."
        if what == "paste":
            if not (self.screen.clipboard() or "").strip():
                raise ChromeError("The clipboard is empty.")
            self._keys(hwnd, ("ctrl", "v"))
            return "I pasted the text."
        before = self.screen.clipboard()
        self.screen.clipboard("")
        self._keys(hwnd, ("ctrl", "c"))
        if not self._wait(lambda: self.screen.clipboard(), 1.5):
            self.screen.clipboard(before)
            raise ChromeError("No text is selected.")
        return "The text is copied."

    def zoom(self, how):
        self._keys(self._window(), ("ctrl", {"in": "=", "out": "-", "reset": "0"}[how]))
        return {"in": "Zooming in.", "out": "Zooming out.", "reset": "The zoom is back to normal."}[how]

    def find(self, text):
        hwnd = self._window()
        self._keys(hwnd, ("ctrl", "f"))
        self.sleep(0.3)
        self._keys(hwnd, ("ctrl", "a"))
        self.screen.paste(text)
        self._keys(hwnd, "enter")
        self._find_box = True
        count = self._wait(lambda: self._view(hwnd).found or self.screen.find_count(hwnd), 4)
        if not count:
            return f"I searched the page for {text}. Please look at the number at the top."
        total = int(count.split("/")[1])
        if not total:
            raise ChromeError(f"The page does not contain {text}.")
        return f"I found {text} {total} times on this page." if total > 1 else f"I found {text} once on this page."

    def read(self):
        """The visible text. Sera only reads it aloud."""
        hwnd, view = self._page(needed=False)
        text = re.sub(r"[\u200b-\u200f\ufffc]+", "", self.screen.text(view.page)) if view.page is not None else ""
        text = re.sub(r"\s+", " ", re.sub(r"\[Highlight (?:start|end)\]", " ", text)).strip()
        if len(text) < 20:                          # no accessibility: copy the text as you would do it
            before = self.screen.clipboard()
            self.screen.clipboard("")
            self._focus(hwnd, view.page)
            self._keys(hwnd, ("ctrl", "a"), ("ctrl", "c"))
            self._wait(lambda: self.screen.clipboard(), 2)
            text = re.sub(r"\s+", " ", self.screen.clipboard() or "").strip()
            self.screen.clipboard(before)
        if len(text) < 20:
            raise ChromeError("I cannot read the text of this page.")
        return text
