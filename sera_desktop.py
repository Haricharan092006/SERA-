"""SERA AI as a Windows program: its own window, the icon next to the clock, and the shortcut Ctrl + Alt + S.

This file is only the shell. The dashboard server (app.py) and the assistant (sera_assistant.py) work as before.
Start: python sera_desktop.py      --background: start without showing the window
"""
import json
import logging
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import sera_launcher as launcher
import sera_settings as settings

FOLDER = Path(__file__).resolve().parent
TITLE = "SERA AI"
VERSION = "1.0.0"
log = logging.getLogger("sera.desktop")

PAGE = """<!doctype html><meta charset="utf-8"><title>SERA AI</title><style>
body{margin:0;height:100vh;display:grid;place-items:center;background:radial-gradient(ellipse at 50% 40%,#28205a88,transparent 45%),#080b18;color:#edf2ff;font:15px/1.6 "Segoe UI",sans-serif;text-align:center}
.ring{width:120px;height:120px;margin:0 auto 26px;border-radius:50%;border:2px solid #8d68ff44;border-top-color:#20d8e8;animation:r 1.1s linear infinite}@keyframes r{to{transform:rotate(360deg)}}
h1{font-size:22px;letter-spacing:4px;margin:0 0 6px}p{color:#8d9ab6;margin:0 auto 20px;max-width:560px;white-space:pre-wrap}
button{font:inherit;font-weight:600;color:#fff;border:0;border-radius:12px;padding:10px 22px;margin:0 5px;background:linear-gradient(135deg,#426fbe,#765ee0);cursor:pointer}button.plain{background:#1a2340}
.error .ring{animation:none;border-color:#ff6f7f}</style>
<div class="__KIND__"><div class="ring"></div><h1>SERA AI</h1><p>__TEXT__</p>__BUTTONS__</div>"""


def page(text, error=False):
    import html
    buttons = ('<button onclick="pywebview.api.restart_backend()">Restart SERA</button><button class="plain" onclick="pywebview.api.exit_app()">Exit</button>' if error else "")
    return PAGE.replace("__KIND__", "error" if error else "").replace("__TEXT__", html.escape(text)).replace("__BUTTONS__", buttons)


# ------------------------------------------------------------ the Python programs behind the window
class Backend:
    """Starts, watches and ends app.py, which in turn runs sera_assistant.py."""
    def __init__(self, folder=FOLDER):
        self.folder, self.port, self.process = Path(folder), 5000, None
        self._lock = threading.Lock()

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}"

    def ask(self, path, data=None, timeout=4):
        request = urllib.request.Request(self.url + path, None if data is None else json.dumps(data).encode(), {"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=timeout) as answer:
            return json.load(answer)

    def healthy(self):
        """Is it our own server, from this folder?"""
        try:
            data = self.ask("/api/health", timeout=3)
            return data.get("app") == "sera-dashboard" and Path(data.get("path", "")) == self.folder
        except (OSError, ValueError, AttributeError):
            return False

    @staticmethod
    def _free(port):
        with socket.socket() as s:
            if os.name != "nt":
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(("127.0.0.1", port))
            except OSError:
                return False
        return True

    @staticmethod
    def _answers(port):
        """A program that listens on all addresses does not block our port, but it would take the page."""
        with socket.socket() as s:
            s.settimeout(0.4)
            return s.connect_ex(("127.0.0.1", port)) == 0

    def start(self, listening):
        """Use the server that runs already, or start one. Raises RuntimeError with a reason for the user."""
        with self._lock:
            for self.port in [p for p in range(5000, 5021) if not self._free(p)]:
                if self.healthy():                      # our server runs already, perhaps on another port
                    return
            self.port = next((p for p in [5000, *range(5001, 5021)] if self._free(p) and not self._answers(p)), 0)
            if not self.port:
                self.port = 5000
                raise RuntimeError("No free port was found between 5000 and 5020.")
            with open(self.folder / "sera_dashboard.log", "w", encoding="utf-8") as output:
                self.process = subprocess.Popen(
                    [launcher.python_program(), str(self.folder / "app.py")], cwd=str(self.folder), stdout=output, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                    env={**os.environ, "SERA_HIDDEN": "1", "SERA_PORT": str(self.port), "SERA_LISTEN": "1" if listening else "0", "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"},
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            end = time.monotonic() + 45
            while time.monotonic() < end:
                if self.healthy():
                    return
                if self.process.poll() is not None:
                    raise RuntimeError("The program behind the window stopped.\n" + self.last_line())
                time.sleep(0.3)
            raise RuntimeError("The program behind the window did not answer.\n" + self.last_line())

    def last_line(self):
        try:
            lines = (self.folder / "sera_dashboard.log").read_text(encoding="utf-8", errors="ignore").strip().splitlines()
            return lines[-1][:300] if lines else ""
        except OSError:
            return ""

    def stop(self):
        """End the assistant first, then the server. Only the processes of this folder."""
        with self._lock:
            try:
                self.ask("/api/power", {"on": False}, timeout=25)
            except (OSError, ValueError):
                pass
            mine = [(p, f) for p, f in launcher.other_copies() if f == self.folder]
            launcher.stop(mine)
            self.process = None


# ------------------------------------------------------------ functions that the page may call
class Api:
    """The page can call exactly these functions. Names with _ are invisible for it."""
    def __init__(self, app):
        self._app = app

    def info(self):
        app = self._app
        return {"version": VERSION, "hotkey": settings.load()["hotkey"], "hotkey_state": app.hotkey_state, "start_with_windows": app.starts_with_windows(), "tray": app.tray is not None}

    def set_hotkey(self, text):
        return self._app.change_hotkey(text)

    def set_start_with_windows(self, on):
        return self._app.change_start(on is True)

    def restart_backend(self):
        threading.Thread(target=self._app.restart, daemon=True).start()

    def exit_app(self):
        threading.Thread(target=self._app.exit, daemon=True).start()

    def import_keys(self):
        return self._app.import_keys()


class App:
    def __init__(self, webview, windows, pystray=None, backend=None):
        self.webview, self.windows, self.pystray = webview, windows, pystray
        self.backend = backend or Backend()
        self.window = self.tray = None
        self.hotkey = windows.Hotkey(self.show) if windows else None
        self.hotkey_state = ""
        self.leaving = False
        self.ready = False
        self._told = False

    # -------------------------------------------------------- the window
    def run(self, background=False):
        self.window = self.webview.create_window(TITLE, html=page("Starting. This takes a few seconds."), js_api=Api(self), width=1366, height=820, min_size=(900, 600),
                                                 background_color="#080B18", text_select=True, hidden=background)
        self.window.events.closing += self.on_closing
        self.window.events.minimized += self.on_minimized
        self.window.events.shown += self.on_shown
        self._make_tray()
        self.webview.start(self.begin, private_mode=False, storage_path=str(FOLDER / ".desktop_data"), icon=str(FOLDER / "sera_icon.ico"))
        if not self.leaving:                            # the window is gone, but nobody chose Exit
            self.leaving = True
            self.backend.stop()
        if self.hotkey:
            self.hotkey.stop()
        if self.tray:
            self.tray.stop()

    def handle(self):
        """The number of the window in Windows."""
        return int(self.window.native.Handle.ToInt64())

    def on_shown(self, *_):
        try:
            self.windows.set_icon(self.handle())
        except Exception as problem:
            log.info("icon: %s", type(problem).__name__)

    def show(self, *_):
        """Show, restore and focus. Used by the shortcut, the tray and a second start."""
        if self.leaving or self.window is None:
            return
        self.window.show()
        try:
            if not self.windows.to_front(self.handle()):
                self.window.on_top = True               # a short moment in front of everything
                time.sleep(0.15)
                self.window.on_top = False
        except Exception as problem:
            log.info("front: %s", type(problem).__name__)
            self.window.restore()

    def on_closing(self, *_):
        """The X. Returning False keeps the window; the work happens in a thread, because the window must stay free."""
        if self.leaving:
            return True
        if self.windows and self.windows.shutting_down():
            self.leaving = True                         # never hold up the shutdown of Windows
            return True
        if settings.load()["close_to_tray"] and self.tray is not None:
            threading.Thread(target=self._hide, daemon=True).start()
        else:
            threading.Thread(target=self.exit, daemon=True).start()
        return False

    def _hide(self):
        self.window.hide()
        if not self._told:
            self._told = True
            try:
                self.tray.notify(f"SERA is still running here. Open her with {settings.load()['hotkey'].replace('+', ' + ').title()}, or choose Exit SERA.", TITLE)
            except Exception:
                pass

    def on_minimized(self, *_):
        if settings.load()["minimize_to_tray"] and self.tray is not None and not self.leaving:
            threading.Thread(target=self._hide, daemon=True).start()

    # -------------------------------------------------------- start and watch
    def begin(self):
        """Runs beside the window after it opened."""
        try:
            self._ask_about_microphone()
            others = [(p, f) for p, f in launcher.other_copies() if f != self.backend.folder]
            if others:
                folders = "\n".join(sorted({str(f) for _, f in others}))
                if launcher.message(f"Another SERA is running from:\n{folders}\n\nTwo would both listen to you. Close it?", question=True):
                    launcher.stop(others)
            launcher.bring_private_files()
        except Exception:
            log.exception("start")
        self.connect()
        threading.Thread(target=self._set_up_shortcuts, daemon=True).start()
        self.watch()

    def _ask_about_microphone(self):
        if settings.load()["listen_on_start"] is None:
            yes = launcher.message("Should SERA listen for \"Hey Sera\" as soon as she starts?\n\nYes: the microphone is on while SERA runs.\nNo: you turn it on yourself with the microphone button.\n\n"
                                   "You can change this in the settings.", question=True)
            settings.save({"listen_on_start": bool(yes)})

    def connect(self):
        self.ready = False
        self.window.load_html(page("Starting. This takes a few seconds."))
        try:
            self.backend.start(bool(settings.load()["listen_on_start"]))
            self.window.load_url(self.backend.url)      # opening the page starts the assistant
            self.ready = True
        except Exception as problem:
            log.warning("backend: %s", problem)
            self.window.load_html(page(f"SERA could not start.\n{problem}", error=True))

    def watch(self, pause=3):
        """Notice when the server dies. The page itself shows when the assistant stopped."""
        missed = 0
        while not self.leaving:
            time.sleep(pause)
            if not self.ready:
                continue
            missed = 0 if self.backend.healthy() else missed + 1
            if missed >= 3 and not self.leaving and self.ready:
                self.ready, missed = False, 0
                self.window.load_html(page("The connection to SERA was lost.\n" + self.backend.last_line(), error=True))

    def restart(self):
        self.ready = False
        self.window.load_html(page("Restarting. This takes a few seconds."))
        self.backend.stop()
        self.connect()

    def exit(self, *_):
        if self.leaving:
            return
        self.leaving = True
        try:
            self.window.load_html(page("Closing SERA."))
        except Exception:
            pass
        self.backend.stop()
        if self.hotkey:
            self.hotkey.stop()
        if self.tray:
            self.tray.stop()
        self.window.destroy()

    # -------------------------------------------------------- the icon next to the clock
    def _make_tray(self):
        if self.pystray is None:
            return
        try:
            from PIL import Image
            item = self.pystray.MenuItem
            menu = self.pystray.Menu(item("Open SERA", self.show, default=True), item("Start listening", lambda *_: self.listen(True)), item("Stop listening", lambda *_: self.listen(False)),
                                     item("Settings", lambda *_: self.open_settings()), self.pystray.Menu.SEPARATOR, item("Exit SERA", lambda *_: threading.Thread(target=self.exit).start()))
            self.tray = self.pystray.Icon("SERA_AI", Image.open(FOLDER / "sera_icon.ico"), TITLE, menu)
            threading.Thread(target=self.tray.run, name="SeraTray", daemon=True).start()
        except Exception:
            log.exception("tray")
            self.tray = None

    def listen(self, on):
        try:
            self.backend.ask("/api/listening", {"enabled": on})
        except (OSError, ValueError):
            launcher.message("SERA is not connected, so the microphone was not changed.")

    def open_settings(self):
        self.show()
        if self.ready:
            self.window.evaluate_js("window.openSettings && window.openSettings()")

    # -------------------------------------------------------- shortcut and start with Windows
    def _set_up_shortcuts(self):
        try:
            self._shortcuts()
        except Exception as problem:
            log.exception("shortcuts")
            self.hotkey_state = f"could not be set up ({type(problem).__name__})"

    def _shortcuts(self):
        hotkey = settings.load()["hotkey"]
        mine = self.hotkey.start(hotkey)                # first: are the keys free at all?
        self.hotkey.stop()
        saved = self.windows.make_shortcuts(hotkey)
        time.sleep(1.0)
        self._activate(hotkey, was_free=mine, saved=saved)

    def _activate(self, hotkey, was_free, saved):
        """Who has the keys now?  SERA herself, Windows through the Start menu icon, or another program."""
        if self.hotkey.start(hotkey):
            self.hotkey_state = "works while SERA runs" + (". After the next sign-in to Windows it also starts SERA when she is closed" if saved else ", but not when she is closed")
        elif saved:
            # The Start menu icon has the keys. Windows starts this program again, and that shows the window.
            self.hotkey_state = "works, also when SERA is closed" if was_free else "is kept by Windows for the SERA icon. If nothing happens, another program uses these keys: choose others"
        else:
            self.hotkey_state = "does not work: another program uses these keys. Please choose others"
        log.info("shortcut %s", self.hotkey_state)

    def change_hotkey(self, text):
        try:
            hotkey = settings.parse_hotkey(text)[0]
        except ValueError as problem:
            return {"ok": False, "message": str(problem)}
        old = settings.load()["hotkey"]
        if hotkey != old:
            self.hotkey.stop()
            if not self.windows.keys_are_free(hotkey):
                self.hotkey.start(old)
                return {"ok": False, "message": "Another program already uses these keys. The old shortcut stays active."}
            settings.save({"hotkey": hotkey})
            saved = self.windows.make_shortcuts(hotkey)
            time.sleep(1.0)
            self._activate(hotkey, was_free=True, saved=saved)
        return {"ok": True, "message": f"{hotkey.replace('+', ' + ').title()} {self.hotkey_state}."}

    def starts_with_windows(self):
        try:
            return self.windows.starts_with_windows()
        except Exception:
            return False

    def change_start(self, on):
        try:
            now = self.windows.start_with_windows(on)
        except OSError as problem:
            return {"ok": False, "message": f"Windows did not store this: {problem}"}
        if now is on:
            settings.save({"start_with_windows": on})
        return {"ok": now is on, "message": ("SERA starts with Windows, in the background." if on else "SERA no longer starts with Windows.") if now is on else "Windows did not store this setting."}

    def import_keys(self):
        """Copy the Groq key and the Google files from a folder that the user chooses."""
        kind = getattr(getattr(self.webview, "FileDialog", None), "FOLDER", None) or getattr(self.webview, "FOLDER_DIALOG", 20)
        chosen = self.window.create_file_dialog(kind)
        if not chosen:
            return {"ok": False, "message": "Nothing was chosen."}
        copied = launcher.copy_private_files(Path(chosen[0]))
        return {"ok": bool(copied), "message": f"Copied: {', '.join(copied)}. Please restart SERA." if copied else "That folder has no .env, credentials.json or token.json."}


def main():
    logging.basicConfig(filename=str(FOLDER / "sera_desktop.log"), filemode="w", level=logging.INFO, format="%(asctime)s %(message)s", encoding="utf-8")
    if os.name != "nt":
        print("The desktop window of SERA AI is made for Windows.")
        return 1
    import sera_windows as windows
    copy = windows.OneCopy()
    if not copy.first:
        return 0                                        # the running SERA shows her window now
    try:
        import webview
    except ImportError:
        launcher.message("The window of SERA needs one more package. Open PowerShell and run:\n\npython -m pip install pywebview pystray pillow\n\nUntil then, SERA opens in the browser.")
        launcher.main()
        return 1
    try:
        import pystray
    except ImportError:
        pystray = None
    windows.use_own_icon()
    app = App(webview, windows, pystray)
    copy.when_started_again(app.show)
    try:
        app.run(background="--background" in sys.argv)
    except Exception as problem:
        log.exception("window")
        launcher.message(f"The window of SERA could not open.\n\n{type(problem).__name__}: {problem}\n\nSERA opens in the browser instead. Details: sera_desktop.log")
        launcher.main()
        return 1
    finally:
        copy.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
