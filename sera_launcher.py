"""Starts Sera without VS Code and without a terminal, and opens the dashboard.

Start_Sera.bat and the desktop icon "SERA AI" use this file. You do not need to open it.
"""
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import json
import webbrowser
from pathlib import Path

FOLDER = Path(__file__).resolve().parent
URL = "http://127.0.0.1:5000"
PRIVATE = ("credentials.json", "token.json", ".env")


def message(text, question=False):
    """A small Windows window. Returns True for Yes."""
    try:
        import ctypes
        return ctypes.windll.user32.MessageBoxW(0, text, "SERA AI", (0x24 if question else 0x40) | 0x10000) == 6
    except (ImportError, AttributeError):
        print(text)
        return False


def dashboard_folder():
    """The folder of the dashboard that is running. '' when nothing runs, '?' for an older dashboard or another program."""
    try:
        with urllib.request.urlopen(URL + "/api/health", timeout=3) as answer:
            data = json.load(answer)
            return data["path"] if data.get("app") == "sera-dashboard" else "?"
    except urllib.error.HTTPError:
        return "?"
    except (urllib.error.URLError, OSError):
        return ""
    except (ValueError, KeyError, TypeError):
        return "?"


def other_copies():
    """Sera programs that run from another folder, or in a terminal."""
    import psutil
    found = []
    for proc in psutil.process_iter(["pid", "cmdline"]):
        try:
            for arg in (proc.info.get("cmdline") or [])[1:3]:
                name = os.path.basename(arg).lower()
                if name in ("sera_assistant.py", "dashboard_server.py", "app.py") and proc.pid != os.getpid():
                    folder = Path(arg if os.path.isabs(arg) else os.path.join(proc.cwd(), arg)).resolve().parent
                    if name == "app.py" and not (folder / "sera_assistant.py").is_file():
                        continue                    # another program that is also called app.py
                    found.append((proc, folder))
        except (psutil.Error, OSError):
            continue
    return found


def stop(processes):
    import psutil
    for proc, _ in processes:
        try:
            proc.terminate()
        except psutil.Error:
            pass
    psutil.wait_procs([p for p, _ in processes], timeout=8)


PERSONAL = PRIVATE + ("sera_memory.json", "sera_conversation.json", "sera_email_contacts.json", "sera_whatsapp_contacts.json")


def copy_private_files(source):
    """Copy what is missing here from another Sera folder. Returns the names. Nothing is overwritten."""
    copied = []
    for name in PERSONAL:
        if (source / name).is_file() and not (FOLDER / name).is_file():
            shutil.copy2(source / name, FOLDER / name)
            copied.append(name)
    return copied


def bring_private_files():
    """Offer to copy the Groq key and the Google files from the Sera folder that was used last."""
    missing = [n for n in PRIVATE if not (FOLDER / n).is_file()]
    if "credentials.json" not in missing and ".env" not in missing:
        return
    best = None
    places = [FOLDER.parent] + [Path.home() / n for n in ("Downloads", "Documents", "Desktop")]
    folders = []
    for place in dict.fromkeys(places):
        try:
            folders += [f for f in place.iterdir() if f.is_dir()]
        except OSError:
            continue
    for folder in folders:
        try:
            if folder == FOLDER or not (folder / "sera_assistant.py").is_file():
                continue
            have = [n for n in missing if (folder / n).is_file()]
            used = max(((folder / n).stat().st_mtime for n in PRIVATE if (folder / n).is_file()), default=0)
            if have and (best is None or (len(have), used) > best[0]):
                best = ((len(have), used), folder, have)
        except OSError:
            continue
    if best and message(f"These files are missing here:\n{', '.join(best[2])}\n\nI found them in your folder\n{best[1].name}\n\nCopy them into this folder?", question=True):
        copy_private_files(best[1])


def python_program():
    """python.exe, also when this file was started with pythonw.exe."""
    program = Path(sys.executable)
    console = program.with_name("python.exe")
    return str(console if program.name.lower() == "pythonw.exe" and console.is_file() else program)


def desktop_icon():
    """Put the icon 'SERA AI' on the desktop, once for this folder."""
    if os.name != "nt":
        return
    icon = FOLDER / "sera_icon.ico"
    try:
        from PIL import Image
        if not icon.is_file():
            Image.open(FOLDER / "sera_logo_new.png").convert("RGBA").resize((256, 256)).save(icon)
    except Exception:
        pass                                            # without the picture, Windows shows the Python icon
    window = Path(sys.executable).with_name("pythonw.exe")
    values = {"SERA_T": str(window if window.is_file() else sys.executable), "SERA_A": f'"{FOLDER / "sera_launcher.py"}"', "SERA_D": str(FOLDER),
              "SERA_I": str(icon) if icon.is_file() else ""}
    script = ("$p = Join-Path ([Environment]::GetFolderPath('Desktop')) 'SERA AI.lnk'; $s = (New-Object -ComObject WScript.Shell).CreateShortcut($p); "
              "$s.TargetPath = $env:SERA_T; $s.Arguments = $env:SERA_A; $s.WorkingDirectory = $env:SERA_D; if ($env:SERA_I) { $s.IconLocation = $env:SERA_I }; $s.Save()")
    subprocess.run(["powershell", "-NoProfile", "-Command", script], env={**os.environ, **values}, creationflags=0x08000000, timeout=30, check=False)


def start_dashboard():
    with open(FOLDER / "sera_dashboard.log", "w", encoding="utf-8") as log:
        return subprocess.Popen([python_program(), str(FOLDER / "app.py")], cwd=str(FOLDER), stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                env={**os.environ, "SERA_HIDDEN": "1", "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"},
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def main():
    running = dashboard_folder()
    if running and running != "?" and Path(running) == FOLDER:
        webbrowser.open(URL)                            # already on: only show the dashboard
        return
    others = other_copies()
    if others:
        folders = "\n".join(sorted({str(f) for _, f in others}))
        if not message(f"Sera is already running from:\n{folders}\n\nTwo copies would both listen to you. Close it and start this one?", question=True):
            return
        stop(others)
    elif running == "?":
        message("Another program on this computer uses port 5000, so the dashboard cannot start. Close that program or restart the computer.")
        return
    bring_private_files()
    server = start_dashboard()
    for _ in range(60):
        if dashboard_folder():
            webbrowser.open(URL)                        # opening the page starts Sera
            break
        if server.poll() is not None:
            lines = (FOLDER / "sera_dashboard.log").read_text(encoding="utf-8", errors="ignore").strip().splitlines()
            message("The dashboard could not start.\n\n" + (lines[-1] if lines else "See sera_dashboard.log."))
            return
        time.sleep(0.5)
    else:
        message("The dashboard did not answer. Please try again, or look at sera_dashboard.log.")
        return
    try:
        desktop_icon()
    except Exception:
        pass


if __name__ == "__main__":
    try:
        main()
    except Exception as problem:
        message(f"Sera could not start.\n\n{type(problem).__name__}: {problem}")
