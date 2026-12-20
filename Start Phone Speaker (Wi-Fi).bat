@echo off
title Phone Speaker (Wi-Fi)
cd /d "%~dp0"

set PY=python
where py >nul 2>nul && set PY=py

%PY% --version >nul 2>nul
if errorlevel 1 (
  echo Python is not installed. Get it from https://www.python.org/downloads/
  echo and tick "Add python.exe to PATH" during install.
  pause
  exit /b
)

echo Checking the audio libraries...
%PY% -m pip install --quiet --disable-pip-version-check pyaudiowpatch lameenc

%PY% phone_speaker.py --lan %*
pause
