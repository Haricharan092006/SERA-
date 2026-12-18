"""Download attachments and find your own files to attach. Downloaded files are never run."""
import base64
import difflib
import os
import re
import time

from .gmail_utils import GmailError

# These open in a viewer. Everything else, above all programs and scripts, stays closed.
SAFE_TO_OPEN = {".pdf", ".docx", ".xlsx", ".pptx", ".txt", ".csv", ".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".mp3", ".mp4", ".wav", ".odt", ".ods", ".odp"}
DANGEROUS = {".exe", ".msi", ".bat", ".cmd", ".ps1", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".scr", ".com", ".pif", ".jar", ".lnk", ".hta", ".reg", ".iso", ".img"}
_SKIP = {"node_modules", "venv", ".venv", "__pycache__", "site-packages", "sera_chrome_profile", "AppData"}
_PRIVATE = {"token.json", "credentials.json", ".env", "sera_memory.json"}
_WORDS = {"pdf": {".pdf"}, "word": {".docx", ".doc"}, "document": {".docx", ".doc", ".pdf", ".txt", ".odt"}, "excel": {".xlsx", ".xls", ".csv"},
          "spreadsheet": {".xlsx", ".xls", ".csv"}, "presentation": {".pptx", ".ppt"}, "powerpoint": {".pptx", ".ppt"}, "ppt": {".pptx", ".ppt"},
          "photo": {".jpg", ".jpeg", ".png"}, "image": {".jpg", ".jpeg", ".png"}, "picture": {".jpg", ".jpeg", ".png"}, "screenshot": {".png", ".jpg"}}


def home():
    return os.getenv("SERA_HOME") or os.path.expanduser("~")


def known_folder(name):
    """Desktop and Documents are often inside OneDrive on Windows 11."""
    name = {"download": "Downloads", "document": "Documents", "picture": "Pictures", "photo": "Pictures"}.get(name.lower().rstrip("s"), name.capitalize())
    for base in (os.path.join(home(), "OneDrive"), home()):
        path = os.path.join(base, name)
        if os.path.isdir(path):
            return path
    return os.path.join(home(), name)


def walk(root, depth):
    start = root.rstrip("\\/").count(os.sep)
    for here, folders, files in os.walk(root):
        if here.count(os.sep) - start >= depth:
            folders[:] = []
        folders[:] = [f for f in folders if f not in _SKIP and not f.startswith(".")]
        yield here, folders, files


def find_folder(spoken):
    name = re.sub(r"^(?:my|the)\s+|\s+folder$", "", spoken.lower().strip()).strip()
    if name.rstrip("s") in ("download", "document", "desktop", "picture"):
        return known_folder(name)
    for base in ("Desktop", "Documents", "Downloads"):
        root = known_folder(base)
        for here, folders, _ in walk(root, 3) if os.path.isdir(root) else ():
            for folder in folders:
                if folder.lower() == name:
                    return os.path.join(here, folder)
    raise GmailError(f"I could not find a folder called {name}.", "missing")


def find_files(spoken, limit=5):
    """Your files that fit a spoken name: best first, newest first among equals."""
    text = re.sub(r"\b(?:my|the|a|file|called|named|latest|newest|this)\b", " ", spoken.lower())
    kinds = set().union(*(_WORDS[w] for w in _WORDS if re.search(rf"\b{w}s?\b", text)), set())
    words = [w for w in re.findall(r"[a-z0-9]+", text) if w not in _WORDS and w.rstrip("s") not in _WORDS]
    found = []
    for base in ("Desktop", "Documents", "Downloads", "Pictures"):
        root = known_folder(base)
        for here, _, files in walk(root, 4) if os.path.isdir(root) else ():
            for file in files:
                stem, ext = os.path.splitext(file.lower())
                if file.startswith(("~$", ".")) or file.lower() in _PRIVATE or ext in DANGEROUS or (kinds and ext not in kinds and not words):
                    continue
                parts = re.findall(r"[a-z]+|\d+", stem)
                hits = sum(any(w == p or len(w) > 3 and difflib.SequenceMatcher(None, w, p).ratio() > 0.84 for p in parts) or w in stem for w in words)
                if words and hits < len(words):
                    continue
                path = os.path.join(here, file)
                score = (ext in kinds if kinds else 0) + (len(parts) == len(words))
                try:
                    found.append((score, os.path.getmtime(path), path))
                except OSError:
                    continue
    found.sort(reverse=True)
    return [path for _, _, path in found[:limit]]


def safe_name(name):
    """A name from an email must not choose another folder or a Windows device."""
    name = os.path.basename(name.replace("\\", "/"))
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f\u202a-\u202e\u2066-\u2069]', " ", name)
    name = re.sub(r"\s+", " ", name).strip(" .")[:140]
    if not name or name.split(".")[0].upper() in {"CON", "PRN", "AUX", "NUL", "COM1", "COM2", "LPT1"}:
        name = "attachment " + name
    return name


def fetch(client, email, attachment):
    if attachment.attachment_id:
        data = client.attachment(email.id, attachment.attachment_id)
    else:
        data = base64.urlsafe_b64decode(attachment.data + "=" * (-len(attachment.data) % 4))
    if not data or attachment.size and abs(len(data) - attachment.size) > 4:
        raise GmailError(f"The download of {attachment.name} is incomplete.", "network")
    return data


def choose(email, spoken=""):
    """The attachments that the user means: all of them, one kind, or one name."""
    words = spoken.lower()
    for kind, exts in _WORDS.items():
        if re.search(rf"\b{kind}s?\b", words):
            found = [a for a in email.attachments if os.path.splitext(a.name.lower())[1] in exts]
            if found:
                return found
    names = [w for w in re.findall(r"[a-z0-9]{3,}", words) if w not in ("the", "all", "attachment", "attachments", "file", "files", "this", "that", "email", "latest")]
    found = [a for a in email.attachments if names and all(w in a.name.lower() for w in names)]
    return found or list(email.attachments)


def download(client, email, attachments, folder):
    """Save, check the size on disk and return (saved paths, names that were refused)."""
    os.makedirs(folder, exist_ok=True)
    saved, refused = [], []
    for a in attachments:
        name = safe_name(a.name)
        if os.path.splitext(name.lower())[1] in DANGEROUS:
            refused.append(name)
            continue
        data = fetch(client, email, a)
        stem, ext = os.path.splitext(name)
        path, n = os.path.join(folder, name), 2
        while os.path.exists(path):
            path, n = os.path.join(folder, f"{stem} ({n}){ext}"), n + 1
        temporary = f"{path}.{int(time.time())}.part"
        with open(temporary, "wb") as file:
            file.write(data)
        os.replace(temporary, path)
        if os.path.getsize(path) != len(data):
            raise GmailError(f"The file {name} was not saved completely.", "api")
        saved.append(path)
    return saved, refused


def open_file(path):
    if os.path.splitext(path.lower())[1] not in SAFE_TO_OPEN:
        raise GmailError(f"I do not open files like {os.path.basename(path)}, because they could be unsafe.", "permission")
    if not os.path.isfile(path):
        raise GmailError("That file is no longer there.", "missing")
    os.startfile(path)
