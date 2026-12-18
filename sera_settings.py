"""Settings of SERA AI, kept in sera_settings.json. Used by the desktop window, the dashboard server and the assistant.

There are no keys or passwords in this file.
"""
import json
import os
import re
import threading
from pathlib import Path

FILE = Path(__file__).resolve().parent / "sera_settings.json"
LANGUAGES = {"en": "English", "hi": "Hindi", "te": "Telugu", "kn": "Kannada"}
DEFAULTS = {
    "hotkey": "ctrl+alt+s",
    "start_with_windows": False,
    "close_to_tray": True,          # the X hides the window; Sera keeps running next to the clock
    "minimize_to_tray": False,
    "listen_on_start": None,        # None: not decided yet, so the microphone stays off
    "microphone": "",               # empty: the one that Windows uses
    "voice": "",                    # empty: Zira
    "language": "en",
}
_lock = threading.Lock()
_KEYS = {**{f"f{i}": 0x6F + i for i in range(1, 13)}, "space": 0x20, "home": 0x24, "end": 0x23, "insert": 0x2D}
_MODIFIERS = {"ctrl": 2, "alt": 1, "shift": 4}


def parse_hotkey(text):
    """('ctrl+alt+s', modifiers, key code). Raises ValueError with a reason for the user."""
    parts = [p.strip() for p in re.split(r"[+\s]+", str(text).lower().replace("control", "ctrl")) if p.strip()]
    modifiers = [m for m in ("ctrl", "alt", "shift") if m in parts]
    keys = [p for p in parts if p not in _MODIFIERS]
    if len(keys) != 1 or len(parts) != len(set(parts)):
        raise ValueError("Use Ctrl, Alt or Shift together with one letter, number or F key, for example Ctrl + Alt + S.")
    key = keys[0]
    code = _KEYS.get(key) or (ord(key.upper()) if re.fullmatch(r"[a-z0-9]", key) else 0)
    if not code:
        raise ValueError(f"The key '{key}' cannot be used. Choose a letter, a number or F1 to F12.")
    if len(modifiers) < 2 or "ctrl" not in modifiers and "alt" not in modifiers:
        raise ValueError("Use two of Ctrl, Alt and Shift, so that the shortcut does not disturb other programs.")
    return "+".join(modifiers + [key]), sum(_MODIFIERS[m] for m in modifiers), code


def _check(name, value):
    if name == "hotkey":
        return parse_hotkey(value)[0]
    if name == "language":
        if value not in LANGUAGES:
            raise ValueError("This language is not available.")
        return value
    if name in ("microphone", "voice"):
        if not isinstance(value, str) or len(value) > 200:
            raise ValueError("This device name is not valid.")
        return value
    if not isinstance(value, bool):
        raise ValueError(f"{name} must be on or off.")
    return value


def load():
    """All settings. A damaged file or value is replaced by the default."""
    out = dict(DEFAULTS)
    try:
        data = json.loads(FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return out
    for name in DEFAULTS:
        if isinstance(data, dict) and data.get(name) is not None:
            try:
                out[name] = _check(name, data[name])
            except (ValueError, TypeError):
                pass
    return out


def save(changes):
    """Check and store some settings. Returns all settings."""
    unknown = [n for n in changes if n not in DEFAULTS]
    if unknown:
        raise ValueError(f"Unknown setting: {unknown[0]}")
    checked = {n: _check(n, v) for n, v in changes.items()}
    with _lock:
        data = {**load(), **checked}
        temporary = FILE.with_suffix(".new")
        temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(temporary, FILE)
    return data


def changed_at():
    """A number that changes with every save, so that others know when to read again."""
    try:
        return FILE.stat().st_mtime_ns
    except OSError:
        return 0
