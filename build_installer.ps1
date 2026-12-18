# Makes the installer SERA_AI_Setup_1.0.0.exe.
# Run in the backend folder:   powershell -ExecutionPolicy Bypass -File .\build_installer.ps1
# It needs the internet, about 3 GB of free space, and Inno Setup (winget install JRSoftware.InnoSetup).
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$env:PYTHONNOUSERSITE = '1'
function Step($text) { Write-Host "`n=== $text" -ForegroundColor Cyan }

Step '1. Looking for Python and Inno Setup'
$base = (& python -c "import sys; print(sys.base_prefix)").Trim()
$bits = (& python -c "import sys, struct; print('%d.%d %d' % (*sys.version_info[:2], struct.calcsize('P') * 8))").Trim()
Write-Host "Python $bits in $base"
if ($base -like '*WindowsApps*') { throw 'This Python comes from the Microsoft Store and cannot be packed. Install Python 3.12 from python.org.' }
if ($bits -notlike '* 64') { throw 'A 64-bit Python is needed.' }
$iscc = @("$env:LOCALAPPDATA\Programs", ${env:ProgramFiles(x86)}, $env:ProgramFiles) | ForEach-Object { if ($_) { Get-ChildItem "$_\Inno Setup *\ISCC.exe" -ErrorAction SilentlyContinue } } | Select-Object -First 1
if (-not $iscc) { throw 'Inno Setup was not found. Run:  winget install JRSoftware.InnoSetup   and then this script again.' }

Step '2. Copying the program files (never keys, sign-ins or conversations)'
$stage = Join-Path $PSScriptRoot 'build\stage'
if (Test-Path $stage) { Remove-Item $stage -Recurse -Force }
New-Item $stage -ItemType Directory | Out-Null
$files = 'sera_desktop.py','sera_windows.py','sera_settings.py','sera_launcher.py','app.py','model.py','audio_processing.py','sera_assistant.py','sera_browser.py','sera_whatsapp.py','sera_stocks.py','sera_calculator.py','sera_chrome.py','sera_commands.py','sera_language.py','test_market.py','MARKET_GUIDE.md',
         'sera_icon.ico','test_gmail.py','test_email_chat.py','test_voice.py','test_whatsapp.py','test_commands.py','GMAIL_GUIDE.md','WHATSAPP_GUIDE.md','DESKTOP_GUIDE.md','CALCULATOR_CHROME_LANGUAGES_GUIDE.md','..\requirements.txt'
foreach ($f in $files) { if (Test-Path $f) { Copy-Item $f $stage } else { Write-Host "  not found, left out: $f" -ForegroundColor Yellow } }
foreach ($d in 'sera_gmail','sera_whatsapp_desktop','sera_market') { New-Item "$stage\$d" -ItemType Directory | Out-Null; Copy-Item "$d\*.py" "$stage\$d" }
Copy-Item 'sera_market\market.html','sera_market\nifty50.txt' "$stage\sera_market"
Copy-Item '..\frontend' "$stage\frontend" -Recurse          # the dashboard (index.html, style.css, script.js, logo)
Copy-Item '..\frontend\sera_logo_new.png' $stage
foreach ($v in '..\models\vosk-model-small-en-in-0.4','vosk-model-small-en-in-0.4') { if (Test-Path $v) { Copy-Item $v $stage -Recurse; break } }

Step '3. Copying Python itself'
robocopy $base "$stage\runtime" /E /XD site-packages Doc __pycache__ test tests Scripts /NFL /NDL /NJH /NJS /NP | Out-Null
if ($LASTEXITCODE -ge 8) { throw "Copying Python failed ($LASTEXITCODE)." }
$python = "$stage\runtime\python.exe"

Step '4. Installing the packages. This takes several minutes'
& $python -m ensurepip | Out-Null
& $python -m pip install --no-warn-script-location --disable-pip-version-check -r ..\requirements.txt
if ($LASTEXITCODE -ne 0) { throw 'A package could not be installed. The reason stands above.' }

Step '5. Checking the packed program'
& $python -c "import webview, pystray, PIL, flask, requests, psutil, dotenv, groq, speech_recognition, pyaudio, win32com.client, comtypes, pywinauto, pyautogui, pyperclip, pycaw, edge_tts, gtts, playwright, yt_dlp, googleapiclient, google_auth_oauthlib; print('All packages can be loaded.')"
if ($LASTEXITCODE -ne 0) { throw 'A package is missing in the packed Python.' }

Step '6. Making sure that nothing private is inside'
$own = Get-ChildItem $stage -Recurse -File | Where-Object { $_.FullName -notlike "$stage\runtime\*" }
$private = $own | Where-Object { $_.Name -match '^(\.env.*|credentials\.json|token\.json|sera_memory\.json|sera_conversation\.json|sera_.*contacts\.json|sera_settings\.json)$' }
$secret = $own | Where-Object { $_.Length -lt 5MB } | Select-String -Pattern 'gsk_[A-Za-z0-9]{20,}|GOCSPX-[A-Za-z0-9_-]{10,}|ya29\.[A-Za-z0-9_-]{20,}' -List
if ($private -or $secret) { $private | ForEach-Object { $_.FullName }; $secret | ForEach-Object { $_.Path }; throw 'STOPPED: these files contain private data.' }
Write-Host 'Nothing private found.'

Step '7. Making the installer'
& $iscc.FullName 'sera_ai.iss' /Q
if ($LASTEXITCODE -ne 0) { throw 'Inno Setup reported an error.' }
Get-ChildItem 'build\installer\*.exe' | ForEach-Object { Write-Host ("`nREADY: {0}  ({1:N0} MB)" -f $_.FullName, ($_.Length / 1MB)) -ForegroundColor Green }
