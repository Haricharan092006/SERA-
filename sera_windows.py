"""Windows functions for the desktop window: one copy only, global shortcut, shortcuts in the Start menu, start with Windows."""
import ctypes
import logging
import os
import subprocess
import sys
import threading
from pathlib import Path

from sera_settings import parse_hotkey

log = logging.getLogger("sera.desktop")
APP = "SERA AI"
FOLDER = Path(__file__).resolve().parent
MUTEX, SHOW_EVENT = "SERA_AI_DESKTOP", "SERA_AI_SHOW"       # the installer also looks for this mutex
NO_WINDOW = 0x08000000
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def _api():
    return ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("kernel32", use_last_error=True)


# ------------------------------------------------------------ one copy only
class OneCopy:
    """The first SERA keeps a named lock. A second start only tells the first one to show its window."""
    def __init__(self):
        user32, kernel32 = _api()
        kernel32.CreateMutexW.restype = kernel32.CreateEventW.restype = ctypes.c_void_p
        kernel32.SetEvent.argtypes = [ctypes.c_void_p]
        kernel32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        self._kernel32 = kernel32
        self._mutex = kernel32.CreateMutexW(None, False, MUTEX)
        self.first = ctypes.get_last_error() != 183             # 183: it exists already
        self._event = kernel32.CreateEventW(None, False, False, SHOW_EVENT)
        self._closing = False
        if not self.first:
            user32.AllowSetForegroundWindow(0xFFFFFFFF)         # the first copy may come to the front
            kernel32.SetEvent(self._event)

    def when_started_again(self, show):
        def wait():
            while not self._closing:
                if self._kernel32.WaitForSingleObject(self._event, 500) == 0:
                    show()
        threading.Thread(target=wait, name="SeraShow", daemon=True).start()

    def close(self):
        self._closing = True


# ------------------------------------------------------------ the global shortcut while SERA runs
class Hotkey:
    """RegisterHotKey of Windows. It works in every program, because Windows itself watches the keys."""
    def __init__(self, pressed):
        self.pressed = pressed
        self._thread, self._thread_id = None, 0

    def start(self, hotkey):
        """True when Windows gave us the keys. False when another program has them."""
        self.stop()
        _, modifiers, code = parse_hotkey(hotkey)
        ready, result = threading.Event(), []

        def loop():
            from ctypes import wintypes
            user32, kernel32 = _api()
            self._thread_id = kernel32.GetCurrentThreadId()
            ok = bool(user32.RegisterHotKey(None, 1, modifiers | 0x4000, code))     # 0x4000: no repeats while the keys are held
            result.append(ok)
            ready.set()
            message = wintypes.MSG()
            while ok and user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
                if message.message == 0x0312:
                    try:
                        self.pressed()
                    except Exception:
                        log.exception("shortcut")
            if ok:
                user32.UnregisterHotKey(None, 1)
        self._thread = threading.Thread(target=loop, name="SeraHotkey", daemon=True)
        self._thread.start()
        ready.wait(5)
        if not (result and result[0]):
            self._thread = None
            return False
        return True

    @property
    def running(self):
        return self._thread is not None and self._thread.is_alive()

    def stop(self):
        if self.running:
            _api()[0].PostThreadMessageW(self._thread_id, 0x0012, 0, 0)     # quit the loop
            self._thread.join(3)
        self._thread = None


def keys_are_free(hotkey):
    """Can the keys be registered now?"""
    test = Hotkey(lambda: None)
    free = test.start(hotkey)
    test.stop()
    return free


# ------------------------------------------------------------ Start menu, desktop, start with Windows
def _powershell(script, **values):
    """Values travel as environment variables and can therefore never become commands."""
    return subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True, text=True, timeout=30,
                          creationflags=NO_WINDOW, env={**os.environ, **values}).stdout.strip()


def program():
    """pythonw.exe starts SERA without a black window."""
    window = Path(sys.executable).with_name("pythonw.exe")
    return str(window if window.is_file() else sys.executable)


def make_shortcuts(hotkey):
    """Start menu and desktop icons. A desktop icon that the user deleted does not come back. The Start menu icon carries the keys, so Windows can start SERA when she is closed."""
    keys = parse_hotkey(hotkey)[0].upper()
    script = ("$shell = New-Object -ComObject WScript.Shell; $places = @([Environment]::GetFolderPath('Programs')); $desk = [Environment]::GetFolderPath('Desktop'); "
              "if (-not (Test-Path (Join-Path $places[0] 'SERA AI.lnk')) -or (Test-Path (Join-Path $desk 'SERA AI.lnk'))) { $places += $desk }; "
              "foreach ($p in $places) { $s = $shell.CreateShortcut((Join-Path $p 'SERA AI.lnk')); $s.TargetPath = $env:S_EXE; $s.Arguments = $env:S_ARG; $s.WorkingDirectory = $env:S_DIR; "
              "$s.Description = 'SERA AI'; if (Test-Path $env:S_ICO) { $s.IconLocation = $env:S_ICO }; if ($p -eq $places[0]) { $s.Hotkey = $env:S_KEY } else { $s.Hotkey = '' }; $s.Save() }; "
              "$shell.CreateShortcut((Join-Path $places[0] 'SERA AI.lnk')).Hotkey")
    saved = _powershell(script, S_EXE=program(), S_ARG=f'"{FOLDER / "sera_desktop.py"}"', S_DIR=str(FOLDER), S_ICO=str(FOLDER / "sera_icon.ico"), S_KEY=keys)
    return bool(saved)


def starts_with_windows():
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            return "sera_desktop.py" in winreg.QueryValueEx(key, APP)[0]
    except OSError:
        return False


def start_with_windows(on):
    """Returns the state that is really stored now."""
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if on:
            winreg.SetValueEx(key, APP, 0, winreg.REG_SZ, f'"{program()}" "{FOLDER / "sera_desktop.py"}" --background')
        else:
            try:
                winreg.DeleteValue(key, APP)
            except FileNotFoundError:
                pass
    return starts_with_windows()


def shutting_down():
    """Windows is shutting down, or the user signs out."""
    return bool(ctypes.windll.user32.GetSystemMetrics(0x2000))


# ------------------------------------------------------------ the window
def use_own_icon():
    """Before the window opens: SERA gets her own place in the taskbar, not the one of Python."""
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("SERA.AI.Desktop")
    except Exception:
        pass


def set_icon(hwnd):
    user32, _ = _api()
    user32.LoadImageW.restype = ctypes.c_void_p
    user32.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_void_p]
    for which, size in ((0, 16), (1, 48)):
        icon = user32.LoadImageW(None, str(FOLDER / "sera_icon.ico"), 1, size, size, 0x10)
        if icon:
            user32.SendMessageW(hwnd, 0x0080, which, icon)


def to_front(hwnd):
    """Restore the window and put it before all others. Returns whether it is really in front."""
    user32, _ = _api()
    user32.GetForegroundWindow.restype = ctypes.c_void_p
    for name in ("IsIconic", "SetForegroundWindow"):
        getattr(user32, name).argtypes = [ctypes.c_void_p]
    user32.ShowWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
    user32.ShowWindow(hwnd, 9 if user32.IsIconic(hwnd) else 5)
    if not user32.SetForegroundWindow(hwnd) or user32.GetForegroundWindow() != hwnd:
        user32.keybd_event(0x12, 0, 0, 0)               # Windows allows the change right after a key
        user32.keybd_event(0x12, 0, 2, 0)
        user32.SetForegroundWindow(hwnd)
    return user32.GetForegroundWindow() == hwnd
