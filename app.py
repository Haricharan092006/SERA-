"""SERA AI web server (Flask, 127.0.0.1 only): serves the dashboard in ../frontend, starts the assistant
and passes status and commands between them. Started by sera_desktop.py, or directly: python app.py
"""
from flask import Flask, jsonify, request, send_from_directory
from threading import Lock
from pathlib import Path
import subprocess
import psutil
import re
import sys
import time
import os

import sera_settings

app = Flask(__name__)

try:                                    # the market page; the dashboard works without it
    from sera_market.market_dashboard import bp as market_pages
    app.register_blueprint(market_pages)
except Exception as error:
    print("[Dashboard] Market page not available:", repr(error)[:150])
BASE_DIR = Path(__file__).resolve().parent
ASSISTANT_FILE = BASE_DIR / "sera_assistant.py"
# The dashboard files: ../frontend in the GitHub layout, ./frontend in the installed program
FRONTEND = next((p for p in (BASE_DIR.parent / "frontend", BASE_DIR / "frontend") if (p / "index.html").is_file()), BASE_DIR.parent / "frontend")

data_lock = Lock()
assistant_lock = Lock()
assistant_process = None
switched_off = False            # the power button was used, so a reload must not start Sera again
last_seen = 0.0                 # when Sera last asked for commands
HIDDEN = os.environ.get("SERA_HIDDEN") == "1"       # started with the desktop icon, without a terminal
LOG_FILE = BASE_DIR / "sera_run.log"
PORT = int(os.environ.get("SERA_PORT") or 5000)     # the desktop window chooses another one when 5000 is taken
devices = {"microphones": [], "voices": []}          # reported by Sera when she starts

# Switched by the dashboard and read by sera_assistant.py
control_data = {"listening_enabled": os.environ.get("SERA_LISTEN") != "0", "commands": [], "stop": False}
wifi_cache = {"value": "UNAVAILABLE", "at": 0.0}

dashboard_data = {
    "status": "WAITING FOR WAKE WORD",
    "command": "Say: Hey Sera",
    "response": "Sera is ready when you are.",
    "updated_at": time.time(),
}

def sera_processes():
    """[(process, folder)] of every sera_assistant.py that is running, also when it was started in a terminal."""
    found = []
    for proc in psutil.process_iter(["pid", "cmdline"]):
        try:
            for arg in (proc.info.get("cmdline") or [])[1:3]:
                if os.path.basename(arg).lower() == "sera_assistant.py":
                    found.append((proc, Path(arg if os.path.isabs(arg) else os.path.join(proc.cwd(), arg)).resolve().parent))
        except (psutil.Error, OSError):
            continue
    return found

def say(status, response):
    with data_lock:
        dashboard_data.update(status=status, response=response, updated_at=time.time())

def start_assistant():
    """Launch Sera once. Without a terminal window, her output goes to sera_run.log."""
    global assistant_process, switched_off
    with assistant_lock:
        switched_off = False
        with data_lock:
            control_data["stop"] = False
        if assistant_process is not None and assistant_process.poll() is None:
            return
        running = sera_processes()
        if running:
            folder = running[0][1]
            if folder != BASE_DIR:
                say("ERROR: ANOTHER COPY", f"Another copy of Sera is running from {folder}. Close it, then press the power button.")
            print(f"[Dashboard] Sera is already running from {folder}; not launching another copy.")
            return
        if not ASSISTANT_FILE.is_file():
            say("ERROR: FILE NOT FOUND", f"I could not find sera_assistant.py in {BASE_DIR}.")
            return
        try:
            options = {}
            if HIDDEN:
                options = {"stdout": open(LOG_FILE, "w", encoding="utf-8"), "stderr": subprocess.STDOUT, "stdin": subprocess.DEVNULL,
                           "creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
            assistant_process = subprocess.Popen(
                [sys.executable, str(ASSISTANT_FILE)], cwd=str(BASE_DIR),
                env={**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"}, **options)
            say("STARTING", "Sera is starting. This takes a few seconds.")
            print(f"[Dashboard] Sera started (PID {assistant_process.pid}).")
        except Exception as error:
            print("[Dashboard Error] Could not start Sera:", repr(error))
            say("ERROR: START FAILED", f"Could not start Sera: {error}")

def stop_assistant():
    """Ask Sera to finish. If she does not, end only the process that this dashboard started."""
    global switched_off
    with assistant_lock:
        switched_off = True
        with data_lock:
            control_data["stop"] = True
            control_data["commands"].clear()
        end = time.time() + 12
        while time.time() < end and sera_state() != "off":
            time.sleep(0.2)
        if assistant_process is not None and assistant_process.poll() is None:
            assistant_process.terminate()
            try:
                assistant_process.wait(5)
            except subprocess.TimeoutExpired:
                assistant_process.kill()
        if sera_state() == "off":
            with data_lock:
                control_data["stop"] = False        # so that a later start is not stopped at once
        say("OFF", "Sera is off. Press the power button to start her.")

def sera_state():
    """on: she asks this server for commands. starting: the program runs, but is still loading."""
    alive = assistant_process is not None and assistant_process.poll() is None
    if alive or assistant_process is None:
        if time.time() - last_seen < 4:
            return "on"
    return "starting" if alive else "off"

def last_error():
    """The last line that Sera printed before she stopped by herself."""
    try:
        lines = [x.strip() for x in LOG_FILE.read_text(encoding="utf-8", errors="ignore").splitlines() if x.strip()]
        return lines[-1][:300] if lines else ""
    except OSError:
        return ""

def setup_check():
    """Which files are there. Only yes or no, never what is inside."""
    key = False
    for name in (".env", ".env.txt", "env", "env.txt"):
        try:
            raw = (BASE_DIR / name).read_bytes()
            key = key or b"gsk_" in raw.replace(b"\0", b"")
        except OSError:
            pass
    return {"folder": BASE_DIR.name, "path": str(BASE_DIR), "groq": key, "credentials": (BASE_DIR / "credentials.json").is_file(),
            "token": (BASE_DIR / "token.json").is_file()}

@app.before_request
def only_this_computer():
    """Other websites that are open in your browser must not control Sera."""
    if request.host not in (f"127.0.0.1:{PORT}", f"localhost:{PORT}"):
        return jsonify({"error": "Wrong address"}), 403
    origin = request.headers.get("Origin")
    if origin and origin not in (f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}"):
        return jsonify({"error": "Not allowed"}), 403

@app.after_request
def no_cache(response):
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return response

@app.route("/")
def home():
    # Opening the dashboard starts Sera if she is not already running.
    if not switched_off:
        start_assistant()
    return send_from_directory(str(FRONTEND), "index.html")

@app.route("/<any('style.css', 'script.js', 'sera_logo_new.png'):name>")
def frontend_file(name):
    return send_from_directory(str(FRONTEND), name)

@app.route("/api/update", methods=["POST"])
def update():
    payload = request.get_json(silent=True) or {}
    with data_lock:
        for key in ("status", "command", "response"):
            if key in payload:
                dashboard_data[key] = str(payload[key])
        dashboard_data["updated_at"] = time.time()
    return jsonify({"success": True})

@app.route("/api/command", methods=["POST"])
def command():
    """A command typed in the dashboard."""
    payload = request.get_json(silent=True) or {}
    text = str(payload.get("text", "")).strip()[:500]
    if not text:
        return jsonify({"error": "Empty command"}), 400
    with data_lock:
        control_data["commands"].append(text)
        del control_data["commands"][:-10]
    return jsonify({"success": True})

@app.route("/api/health")
def health():
    return jsonify({"app": "sera-dashboard", "path": str(BASE_DIR)})

@app.route("/api/power", methods=["POST"])
def power():
    """The power button: {"on": true} or {"on": false}."""
    payload = request.get_json(silent=True) or {}
    if payload.get("on") is True:
        start_assistant()
    elif payload.get("on") is False:
        stop_assistant()
    else:
        return jsonify({"error": "Say on: true or false"}), 400
    return jsonify({"success": True, "sera": sera_state()})

@app.route("/api/devices", methods=["POST"])
def report_devices():
    """Sera tells which microphones and voices Windows has."""
    payload = request.get_json(silent=True) or {}
    for name in devices:
        if isinstance(payload.get(name), list):
            devices[name] = [str(x)[:200] for x in payload[name]][:60]
    return jsonify({"success": True})

@app.route("/api/settings", methods=["GET", "POST"])
def settings():
    if request.method == "POST":
        payload = request.get_json(silent=True)
        # The shortcut and the start with Windows belong to the desktop window, which can check them.
        if not isinstance(payload, dict) or {"hotkey", "start_with_windows"} & set(payload):
            return jsonify({"error": "These settings can only be changed in the SERA AI window."}), 400
        try:
            sera_settings.save(payload)
        except (ValueError, OSError) as error:
            return jsonify({"error": str(error)}), 400
    return jsonify({"settings": sera_settings.load(), "devices": devices, "languages": sera_settings.LANGUAGES})

@app.route("/api/listening", methods=["POST"])
def listening():
    payload = request.get_json(silent=True) or {}
    with data_lock:
        control_data["listening_enabled"] = payload.get("enabled") is not False
    return jsonify({"success": True})

@app.route("/api/control", methods=["GET"])
def control():
    """Sera asks here for typed commands and for the microphone switch."""
    global last_seen
    last_seen = time.time()
    with data_lock:
        result = {"listening_enabled": control_data["listening_enabled"], "commands": control_data["commands"][:], "stop": control_data["stop"],
                  "settings": sera_settings.changed_at()}
        control_data["commands"].clear()
    return jsonify(result)

def get_wifi():
    """Asking Windows takes time, so do it every 10 seconds and not with every refresh."""
    if time.time() - wifi_cache["at"] < 10:
        return wifi_cache["value"]
    wifi = "UNAVAILABLE"
    try:
        result = subprocess.run(
            ["netsh", "wlan", "show", "interfaces"],
            capture_output=True, text=True, timeout=3,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
        )
        txt = result.stdout.lower()
        wifi = "CONNECTED" if re.search(r"^\s*state\s*:\s*connected", txt, re.M) else "DISCONNECTED"
    except Exception:
        pass
    wifi_cache.update(value=wifi, at=time.time())
    return wifi

def get_system_information():
    battery = psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None

    return {
        "cpu": round(psutil.cpu_percent(interval=None), 1),
        "ram": round(psutil.virtual_memory().percent, 1),
        "battery": round(battery.percent, 1) if battery else None,
        "charging": bool(battery.power_plugged) if battery else None,
        "wifi": get_wifi()
    }

@app.route("/api/status", methods=["GET"])
def status():
    with data_lock:
        result = dict(dashboard_data)
        result["listening_enabled"] = control_data["listening_enabled"]
    result["system"] = get_system_information()
    result["setup"] = setup_check()
    result["sera"] = sera_state()
    result["language"] = sera_settings.load()["language"]
    if result["sera"] == "off" and not switched_off and assistant_process is not None:
        result["status"] = "ERROR: SERA STOPPED"
        result["problem"] = last_error() if HIDDEN else "Look at the terminal for the reason."
    return jsonify(result)

if __name__ == "__main__":
    print("=" * 44)
    print("          SERA AI DASHBOARD")
    print(f"   Open http://127.0.0.1:{PORT}")
    print("   Sera starts when the dashboard opens")
    print("=" * 44)
    app.run(host="127.0.0.1", port=PORT, debug=False, use_reloader=False, threaded=True)
