@echo off
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
  echo Python was not found. Please install Python 3.12 and tick "Add python.exe to PATH".
  pause
  exit /b 1
)
where pythonw >nul 2>nul
if errorlevel 1 (
  python sera_desktop.py
) else (
  start "" pythonw sera_desktop.py
)
