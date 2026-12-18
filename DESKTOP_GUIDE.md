# SERA AI as a Windows desktop application

## 1. What was added
SERA has her own window now. Your voice assistant, Gmail, WhatsApp, automation and dashboard are the same programs as before.

```
SERA AI window, tray icon, Ctrl+Alt+S     sera_desktop.py + sera_windows.py   (new)
        | starts, watches and ends
app.py    Flask, only on 127.0.0.1 (port 5000, or the next free one up to 5020)
        | serves                          | starts
frontend/index.html    the page           sera_assistant.py    voice, AI, Gmail, WhatsApp, automation
```

Why PyWebView: SERA is written in Python with one HTML page. PyWebView shows that page in a real Windows window and uses the Edge engine that Windows 11 already has. Electron would add Node.js and a second browser. Tauri would need Rust.

| File | Purpose |
|---|---|
| `sera_desktop.py` | window, loading and error screen, tray, start and end of the other programs |
| `sera_windows.py` | one copy only, global shortcut, icons, start with Windows |
| `sera_settings.py` | reads and saves `sera_settings.json` |
| `Start_Sera.bat` | starts the desktop window |
| `Start_Sera_In_Browser.bat` | the old way, in Chrome |
| `build_installer.ps1`, `sera_ai.iss`, `requirements.txt` | make the installer |

## 2. Install and start
1. Press the power button in the dashboard, so that SERA is off. Close VS Code terminals that run SERA.
2. Make a copy of your folder `Sera_VSCode_Upgrade_4_Email`. This is your backup.
3. Open PowerShell and run these lines one after the other:

```powershell
cd "$HOME\Downloads\Sera_VSCode_Upgrade_4_Email"
Expand-Archive "$HOME\Downloads\Sera_Upgrade_17.zip" -DestinationPath . -Force
python -m pip install pywebview pystray pillow edge-tts gTTS
```

4. Double-click `Start_Sera.bat`.
5. SERA asks once whether she may listen as soon as she starts. **Yes** turns the microphone on at every start. **No** leaves it off until you press the microphone button.

The first start makes a Start menu icon and a desktop icon with the name SERA AI. From then on use these.

## 3. The shortcut Ctrl + Alt + S
It opens SERA, brings back the minimized window, or puts the window in front of other programs. It never opens a second SERA.

- While SERA runs, SERA herself watches the keys.
- While SERA is closed, Windows watches the keys through the Start menu icon. **If that does not work right away, sign out of Windows and in again once.** Windows may take a few seconds to start her.

**Change the keys:** ⚙ Settings, click the box "Shortcut to open SERA", press the new keys. Two of Ctrl, Alt and Shift are needed plus one key. If another program has the keys, SERA says so and keeps the old ones.

## 4. Tray icon and closing
Windows 11 may hide the icon behind the small arrow ^ next to the clock. Right-click it for: Open SERA, Start listening, Stop listening, Settings, Exit SERA.

- **X** hides the window and SERA keeps running. You can change this in the settings.
- **Minimize** goes to the taskbar, or to the tray if you choose that.
- **Exit SERA** ends the window, the server and the assistant.

## 5. Settings
Shortcut, start with Windows, X and minimize, listen at start, microphone, voice, language, state of SERA, Restart, Exit, and "Copy keys from a folder". Everything is kept in `sera_settings.json`. It contains no keys.

## 6. Languages
English, Telugu, Kannada and Hindi, with answers in the same language. Change it in the settings or say "Sera, switch to Telugu". See `CALCULATOR_CHROME_LANGUAGES_GUIDE.md`.

## 7. Make the installer
This is needed only if you want a setup file, for example for another computer. It needs the internet and about 3 GB of free space.

```powershell
winget install JRSoftware.InnoSetup
cd "$HOME\Downloads\Sera_VSCode_Upgrade_4_Email"
powershell -ExecutionPolicy Bypass -File .\build_installer.ps1
```

The result is `build\installer\SERA_AI_Setup_1.0.0.exe`. It contains Python and all packages. It makes the icons, has an uninstaller, and can start SERA with Windows.

- Your `.env`, `credentials.json`, `token.json`, contacts and conversations are **not** in it. The script checks this and stops if it finds a key.
- After installing, open ⚙ Settings, "Copy keys from a folder", and choose your old SERA folder. Then press Restart SERA.
- Windows may show "Windows protected your PC", because the file has no paid signature. Choose More info, Run anyway.
- WhatsApp Desktop, Chrome and Edge WebView2 are not part of the installer. Windows 11 already has WebView2.
- Exit SERA before you start the installed version. Only one SERA can run.

## 8. Tests
SERA was tested on a Linux computer with stand-ins for the Windows window, tray and keys. The server, the processes, the ports and the page were real.

| Test | Result |
|---|---|
| Start, loading screen, page connected, Exit ends all processes | passed |
| Microphone stays off without your permission; tray Start and Stop listening | passed |
| X to the tray, minimize, bring back, X that ends SERA | passed (logic) |
| Second start shows the first window | passed (logic) |
| Shortcut: save, change, refuse keys that are in use | passed (logic) |
| Port 5000 in use: SERA takes 5001; a running SERA is used again | passed |
| Server dies: error screen, then Restart works | passed |
| Settings page: every choice is saved; other websites are refused | passed |
| Hindi, Telugu, Kannada: translation and yes / no | passed with typed sentences, not with a real voice |
| Voice, automation, Gmail, WhatsApp, dashboard tests from before | passed |
| **Real window, tray, Ctrl + Alt + S, start with Windows on Windows 11** | **not tested yet** |
| **Building and running the installer** | **not tested yet** |

Your own check on Windows:
1. Start with `Start_Sera.bat`. The window shows the dashboard.
2. Open Chrome in front of it and press Ctrl + Alt + S. SERA comes to the front.
3. Minimize SERA and press the keys again.
4. Press X and then the keys.
5. Start the desktop icon while SERA runs. There is still one window.
6. Say "Hey Sera, open Notepad". Then try one Gmail and one WhatsApp command.
7. Tray icon, Exit SERA. Press Ctrl + Alt + S: SERA starts again.

## 9. If something does not work
| What you see | What to do |
|---|---|
| SERA opens in the browser | Run `python -m pip install pywebview pystray pillow` |
| "SERA could not start" | The reason stands below. Press Restart SERA |
| The shortcut does nothing | Look in the settings: the line under the box tells who has the keys |
| No window at all | Open `sera_desktop.log` in the folder |
| You want the old way back | Double-click `Start_Sera_In_Browser.bat` |

## 10. Do not hand in or share
`.env`, `credentials.json`, `token.json`, `sera_chrome_profile`, `.desktop_data`, `sera_memory.json`, `sera_conversation.json`, the contacts files, `sera_settings.json` and all `.log` files.
