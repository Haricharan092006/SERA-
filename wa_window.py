"""The WhatsApp Desktop window: find it, start it, read its controls, click and type.

Only this file touches Windows. Before every click and key press it checks that WhatsApp is the window in front,
so nothing is ever typed into another program.
"""
import logging
import os
import subprocess
import time

from .wa_screen import Node, Screen, WhatsAppError

log = logging.getLogger("sera.gmail.whatsapp")
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
STORE_APP = "5319275A.WhatsAppDesktop_cv1g1gvanyjgm!App"
KINDS = {50000: "Button", 50002: "CheckBox", 50003: "ComboBox", 50004: "Edit", 50005: "Hyperlink", 50006: "Image", 50007: "ListItem", 50008: "List", 50009: "Menu", 50010: "MenuBar",
         50011: "MenuItem", 50012: "ProgressBar", 50013: "RadioButton", 50015: "Slider", 50018: "Tab", 50019: "TabItem", 50020: "Text", 50021: "ToolBar", 50023: "Tree", 50024: "TreeItem",
         50025: "Custom", 50026: "Group", 50028: "DataGrid", 50029: "DataItem", 50030: "Document", 50031: "SplitButton", 50032: "Window", 50033: "Pane", 50034: "Header", 50035: "HeaderItem",
         50036: "Table", 50037: "TitleBar"}


def powershell(script, timeout=20, **values):
    """Run a short script. Values travel as environment variables, so a file name can never become a command."""
    result = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True, text=True, encoding="utf-8", errors="ignore",
                            timeout=timeout, creationflags=NO_WINDOW, env={**os.environ, **values})
    return result.stdout.strip()


class WhatsAppWindow:
    def __init__(self):
        self._app_id = None

    # ------------------------------------------------------------ the program
    def app_id(self):
        """The name under which WhatsApp is installed, or '' when it is not installed."""
        if self._app_id is None:
            try:
                found = powershell("(Get-StartApps | Where-Object { $_.Name -eq 'WhatsApp' -or $_.AppID -like '*WhatsAppDesktop*' } | Select-Object -First 1).AppID")
                self._app_id = found.splitlines()[0].strip() if found else ""
            except (OSError, subprocess.SubprocessError) as problem:
                log.warning("could not list the apps: %s", type(problem).__name__)
                return STORE_APP
        return self._app_id

    def version(self):
        try:
            return powershell("(Get-AppxPackage *WhatsAppDesktop*).Version")
        except (OSError, subprocess.SubprocessError):
            return ""

    def launch(self):
        app = self.app_id()
        if not app:
            raise WhatsAppError("WhatsApp Desktop is not installed. Please install WhatsApp from the Microsoft Store.", "setup")
        self._app_id = app
        subprocess.Popen(["explorer.exe", "shell:AppsFolder\\" + app])

    def windows(self):
        """Handles of all visible WhatsApp windows, the main window first."""
        import psutil
        import win32gui
        import win32process
        found = []

        def look(hwnd, _):
            if not win32gui.IsWindowVisible(hwnd):
                return
            try:
                title = win32gui.GetWindowText(hwnd)
                program = psutil.Process(win32process.GetWindowThreadProcessId(hwnd)[1]).name().lower()
            except Exception:
                return
            if "whatsapp" in program or program == "applicationframehost.exe" and title.lower().endswith("whatsapp"):
                left, top, right, bottom = win32gui.GetWindowRect(hwnd)
                if win32gui.IsIconic(hwnd) or (right - left > 60 and bottom - top > 40):
                    found.append((title.lower().endswith("whatsapp"), (right - left) * (bottom - top), hwnd))
        win32gui.EnumWindows(look, None)
        return [hwnd for _, _, hwnd in sorted(found, reverse=True)]

    def running(self):
        return bool(self.windows())

    def focus(self, big=False):
        """Bring WhatsApp to the front, also when it is minimized."""
        import win32con
        import win32gui
        windows = self.windows()
        if not windows:
            raise WhatsAppError("WhatsApp is closed.", "missing")
        main = windows[0]
        if win32gui.IsIconic(main):
            win32gui.ShowWindow(main, win32con.SW_RESTORE)
        if big:
            win32gui.ShowWindow(main, win32con.SW_MAXIMIZE)
        if not self.in_front():
            from pywinauto.controls.hwndwrapper import HwndWrapper
            for _ in range(3):
                try:
                    HwndWrapper(main).set_focus()
                except Exception:
                    pass
                time.sleep(0.2)
                if self.in_front():
                    break
        return self.in_front()

    @staticmethod
    def _raise_window(hwnd):
        from pywinauto.controls.hwndwrapper import HwndWrapper
        try:
            HwndWrapper(hwnd).set_focus()
        except Exception:
            pass
        time.sleep(0.3)

    def in_front(self):
        import win32con
        import win32gui
        front = win32gui.GetForegroundWindow()
        return win32gui.GetAncestor(front, win32con.GA_ROOTOWNER) in self.windows() or front in self.windows()

    def minimize(self):
        import win32con
        import win32gui
        for hwnd in self.windows()[:1]:
            win32gui.ShowWindow(hwnd, win32con.SW_MINIMIZE)

    def close(self):
        import win32con
        import win32gui
        for hwnd in self.windows():
            win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)

    # ------------------------------------------------------------ reading
    def snapshot(self):
        """A copy of everything that WhatsApp shows now."""
        windows = self.windows()
        if not windows:
            raise WhatsAppError("WhatsApp is closed.", "missing")
        roots = [tree for tree in map(self._read, windows) if tree is not None]
        if not any(n.kind in ("Edit", "Button") and n.name and n.parent is not None and self._in_page(n) for r in roots for n in r.walk()):
            # The frame was read, but not the page inside it. Ask the page itself; this also wakes up its accessibility.
            inner = [tree for tree in map(self._read, self._pages(windows[0])) if tree is not None]
            for tree in inner:
                tree.window = windows[0]
            roots += inner
        if not roots:
            raise WhatsAppError(f"I can see the WhatsApp window, but I cannot read it. Please run test_whatsapp.py and send me the report. The reason is: {self.problem or 'unknown'}.", "ui")
        return Screen(roots, self._scale(windows[0]))

    @staticmethod
    def _in_page(node):
        while node is not None:
            if node.kind == "Document":
                return True
            node = node.parent
        return False

    @staticmethod
    def _pages(hwnd):
        """The windows of the browser engine inside the WhatsApp window."""
        import win32gui
        found = []

        def look(child, _):
            if win32gui.GetClassName(child) in ("Chrome_RenderWidgetHostHWND", "Chrome_WidgetWin_1", "Chrome_WidgetWin_0"):
                found.append((win32gui.GetClassName(child) != "Chrome_RenderWidgetHostHWND", child))
            return True
        try:
            win32gui.EnumChildWindows(hwnd, look, None)
        except Exception:
            pass
        return [child for _, child in sorted(found)][:2]

    @staticmethod
    def _scale(hwnd):
        try:
            import ctypes
            return ctypes.windll.user32.GetDpiForWindow(hwnd) / 96
        except Exception:
            return 1.0

    problem = ""                # why the last reading failed, without any content of WhatsApp
    _way = None                 # the way of reading that worked last

    def _read(self, hwnd):
        """Try the fastest way first, and remember the one that works on this computer."""
        ways = [self._read_by_level, self._read_step_by_step, self._read_at_once, self._read_with_pywinauto]
        if self._way in ways:
            ways.insert(0, ways.pop(ways.index(self._way)))
        best = None
        for way in ways:
            try:
                tree = way(hwnd)
                if best is None or tree.children and not best.children:
                    best = tree
                if tree.children and self._has_texts(tree):
                    if way != self._way:
                        log.info("reading WhatsApp with %s", way.__name__)
                        self._way = way
                    tree.window = hwnd
                    return tree
            except Exception as problem:
                self.problem = self.reason(problem)
                log.info("%s failed: %s", way.__name__, self.problem)
        if best is not None:
            self._texts_from_ranges(best)
            best.window = hwnd
        return best

    @staticmethod
    def _has_texts(tree):
        """False when there are messages, but no words in them. Some ways of reading leave the words out."""
        cells = [n for n in tree.walk() if n.kind == "DataItem" and not n.hidden and not n.name and any(c.kind == "Group" and c.name.endswith(":") for c in n.walk())]
        if not cells:
            return True
        return any(c.kind == "Text" for n in cells for c in n.walk())

    def _texts_from_ranges(self, tree):
        """Last resort: ask the page for the text of each message, like a screen reader does."""
        try:
            from pywinauto.uia_defines import IUIA
            library = IUIA().UIA_dll
            page = next(n for n in tree.walk() if n.kind == "Document")
            pattern = page.ref.GetCurrentPattern(10014).QueryInterface(library.IUIAutomationTextPattern)
            for row in [n for n in tree.walk() if n.kind == "DataItem" and not n.name and n.children]:
                if any(c.kind == "Text" for c in row.walk()):
                    continue
                for line in (pattern.RangeFromChild(row.ref).GetText(4000) or "").split("\n"):
                    if line.strip():
                        row.children.append(Node("Text", line.strip(), row.children[0].rect, parent=row))
        except Exception as problem:
            self.problem = self.reason(problem)
            log.info("text ranges failed: %s", self.problem)

    @staticmethod
    def reason(problem):
        """Type and Windows error number. Never the text, because it could hold a name."""
        number = getattr(problem, "hresult", None)
        return type(problem).__name__ + (f" {number & 0xffffffff:#010x}" if isinstance(number, int) else "")

    PROPERTIES = (30001, 30003, 30005, 30010, 30022, 30045)             # rectangle, type, name, enabled, offscreen, value

    def _request(self, scope):
        from pywinauto.uia_defines import IUIA
        iuia = IUIA().iuia
        request = iuia.CreateCacheRequest()
        for number in self.PROPERTIES:
            request.AddProperty(number)
        request.TreeScope = scope
        request.TreeFilter = iuia.RawViewCondition      # the normal view leaves out the words of the messages
        return iuia, request

    @staticmethod
    def _node(element, parent):
        """One control. A property that cannot be read must not lose the whole window."""
        def get(name, default):
            try:
                value = getattr(element, name)
                return default if value is None else value
            except Exception:
                return default
        r = get("CachedBoundingRectangle", None)
        try:
            value = element.GetCachedPropertyValue(30045)
        except Exception:
            value = ""
        return Node(KINDS.get(get("CachedControlType", 0), "Other"), get("CachedName", "") or "", (r.left, r.top, r.right, r.bottom) if r is not None else (0, 0, 0, 0), value if isinstance(value, str) else "",
                    bool(get("CachedIsEnabled", True)), bool(get("CachedIsOffscreen", False)), parent=parent, ref=element)

    def _read_at_once(self, hwnd):
        """All controls in one request."""
        iuia, request = self._request(7)                                # the window and everything in it

        def copy(element, parent, depth):
            node = self._node(element, parent)
            if depth < 90:
                try:
                    below = element.GetCachedChildren()
                    count = below.Length if below else 0
                except Exception:
                    count = 0
                for i in range(count):
                    node.children.append(copy(below.GetElement(i), node, depth + 1))
            return node
        return copy(iuia.ElementFromHandleBuildCache(hwnd, request), None, 0)

    def _read_by_level(self, hwnd, seconds=20):
        """The children of one control after the other. Slower, but one difficult control does not stop the rest."""
        iuia, request = self._request(1)
        everything = iuia.CreateTrueCondition()
        top = self._node(iuia.ElementFromHandleBuildCache(hwnd, request), None)
        waiting, end = [(top, 0)], time.monotonic() + seconds
        while waiting and time.monotonic() < end:
            node, depth = waiting.pop()
            try:
                below = node.ref.FindAllBuildCache(2, everything, request)
                node.children = [self._node(below.GetElement(i), node) for i in range(below.Length if below else 0)]
            except Exception as problem:
                self.problem = self.reason(problem)
                continue
            if depth < 90:
                waiting += [(child, depth + 1) for child in reversed(node.children)]
        return top

    def _read_step_by_step(self, hwnd, seconds=25):
        """From one control to the next in the raw view."""
        iuia, request = self._request(1)
        walker = iuia.RawViewWalker
        total = 0
        top = self._node(iuia.ElementFromHandleBuildCache(hwnd, request), None)
        waiting, end = [(top, 0)], time.monotonic() + seconds
        while waiting and total < 20000 and time.monotonic() < end:
            node, depth = waiting.pop()
            try:
                child = walker.GetFirstChildElementBuildCache(node.ref, request)
                while child and len(node.children) < 2000 and time.monotonic() < end:
                    node.children.append(self._node(child, node))
                    child = walker.GetNextSiblingElementBuildCache(child, request)
            except Exception as problem:            # "no next control" can arrive as an error
                if not node.children:
                    self.problem = self.reason(problem)
            total += len(node.children)
            if depth < 90:
                waiting += [(c, depth + 1) for c in reversed(node.children)]
        return top

    def _read_with_pywinauto(self, hwnd, seconds=40):
        """The way that the first WhatsApp call function of Sera used."""
        from pywinauto.uia_element_info import UIAElementInfo

        def make(info, parent):
            def get(name, default):
                try:
                    value = getattr(info, name)
                    return default if value is None else value
                except Exception:
                    return default
            r = get("rectangle", None)
            node = Node(get("control_type", "Other") or "Other", get("name", "") or "", (r.left, r.top, r.right, r.bottom) if r is not None else (0, 0, 0, 0), "", bool(get("enabled", True)),
                        not get("visible", True), parent=parent, ref=info)
            if node.kind == "Edit":
                try:
                    value = info.element.GetCurrentPropertyValue(30045)
                    node.value = value if isinstance(value, str) else ""
                except Exception:
                    pass
            return node
        top = make(UIAElementInfo(hwnd), None)
        waiting, end = [(top, 0)], time.monotonic() + seconds
        while waiting and time.monotonic() < end:
            node, depth = waiting.pop()
            try:
                node.children = [make(child, node) for child in node.ref.children()]
            except Exception as problem:
                self.problem = self.reason(problem)
                continue
            if depth < 90:
                waiting += [(child, depth + 1) for child in reversed(node.children)]
        return top

    def diagnose(self):
        """Lines for whatsapp_report.txt: windows, and what each way of reading gives. No names and no messages."""
        import win32gui
        import win32process
        import psutil
        lines = []
        for hwnd in self.windows():
            lines.append(f"window {hwnd}: class {win32gui.GetClassName(hwnd)}, program {psutil.Process(win32process.GetWindowThreadProcessId(hwnd)[1]).name()}, {win32gui.GetWindowRect(hwnd)}, "
                         f"minimized {bool(win32gui.IsIconic(hwnd))}, size {self._scale(hwnd):.2f}")
            for child in [hwnd] + self._pages(hwnd):
                for way in (self._read_by_level, self._read_step_by_step, self._read_at_once, self._read_with_pywinauto):
                    start = time.monotonic()
                    self.problem = ""
                    try:
                        tree = way(child)
                        nodes = list(tree.walk())
                        kinds = {}
                        for n in nodes:
                            kinds[n.kind] = kinds.get(n.kind, 0) + 1
                        result = f"{len(nodes)} controls, words in messages: {self._has_texts(tree)}, {kinds}" + (f", last problem {self.problem}" if self.problem else "")
                    except Exception as problem:
                        result = "FAILED " + self.reason(problem)
                    lines.append(f"   {win32gui.GetClassName(child)} {way.__name__}: {result}, {time.monotonic() - start:.1f} s")
        return lines or ["no WhatsApp window found"]

    # ------------------------------------------------------------ doing
    def _ready(self):
        if not self.in_front() and not self.focus():
            raise WhatsAppError("Another window is in front of WhatsApp, so I stopped. Please click on WhatsApp and say it again.", "ui")

    def click(self, node, right=False):
        import win32con
        import win32gui
        from pywinauto import mouse
        if node.hidden:
            raise WhatsAppError("That is not visible in the WhatsApp window right now. Please scroll to it.", "ui")
        self._ready()
        x, y = node.middle
        top = node
        while top.parent is not None:
            top = top.parent

        def covered():
            under = win32gui.WindowFromPoint((x, y))
            found = (win32gui.GetAncestor(under, win32con.GA_ROOT), win32gui.GetAncestor(under, win32con.GA_ROOTOWNER))
            return top.window not in found if top.window else not set(found) & set(self.windows())
        if covered() and top.window:            # for example the call window behind the main window
            self._raise_window(top.window)
        if covered():
            raise WhatsAppError("Something covers WhatsApp at the place where I must click. Please move it away.", "ui")
        mouse.click(button="right" if right else "left", coords=(x, y))
        time.sleep(0.15)

    def scroll_up(self, screen):
        """Turn the mouse wheel over the open chat."""
        from pywinauto import mouse
        self._ready()
        box = screen.composer
        if box is None:
            return
        mouse.scroll(coords=(box.middle[0], box.rect[1] - int(150 * screen.scale)), wheel_dist=10)
        time.sleep(0.2)

    def key(self, *keys):
        import pyautogui
        import win32gui
        self._ready()
        if win32gui.GetWindowText(win32gui.GetForegroundWindow()).lower().endswith(" call"):
            raise WhatsAppError("The call window is in front, so I did not type anything.", "ui")
        pyautogui.hotkey(*keys)
        time.sleep(0.1)

    def paste(self, text):
        """Insert text with the clipboard, which keeps every language and emoji. Your own clipboard text comes back afterwards."""
        import pyperclip
        self._ready()
        try:
            before = pyperclip.paste()
        except Exception:
            before = ""
        pyperclip.copy(text)
        time.sleep(0.1)
        self.key("ctrl", "v")
        time.sleep(0.3)
        pyperclip.copy(before or "")

    def paste_files(self, paths):
        """Put files on the clipboard like 'Copy' in File Explorer, and insert them into the chat."""
        self._ready()
        powershell("Set-Clipboard -LiteralPath ($env:SERA_FILES -split '\\|')", SERA_FILES="|".join(paths))
        self._ready()
        self.key("ctrl", "v")


def device_problem(camera=False):
    """'' when the microphone (and camera) may be used, otherwise the reason in words."""
    try:
        import winreg
    except ImportError:
        return ""
    for name, spoken in (("microphone", "microphone"), ("webcam", "camera")) if camera else (("microphone", "microphone"),):
        for path in ("", "\\NonPackaged"):
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, rf"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\{name}{path}") as entry:
                    if not path and winreg.QueryValueEx(entry, "Value")[0].lower() == "deny":
                        return f"Windows does not allow apps to use the {spoken}. Open Settings, Privacy and security, {spoken.title()}, and turn it on."
            except OSError:
                pass
    if camera:
        try:
            count = powershell("@(Get-PnpDevice -PresentOnly -Status OK -ErrorAction SilentlyContinue | Where-Object { $_.Class -in 'Camera','Image' }).Count", timeout=10)
            if count == "0":
                return "I found no working camera on this computer."
        except (OSError, subprocess.SubprocessError):
            pass
    return ""
