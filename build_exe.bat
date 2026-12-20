@echo off
title Build PhoneSpeaker.exe
cd /d "%~dp0"
set PY=python
where py >nul 2>nul && set PY=py

echo Installing build tools...
%PY% -m pip install --quiet --disable-pip-version-check -r requirements.txt pyinstaller || goto :fail

if not exist "platform-tools\adb.exe" (
  echo.
  echo Note: no platform-tools folder found, so adb won't be bundled.
  echo The exe will still work over Wi-Fi. For USB, unzip Google's platform-tools here first.
  echo.
)

%PY% -m PyInstaller --noconfirm PhoneSpeaker.spec || goto :fail
echo.
echo Done: dist\PhoneSpeaker.exe
pause
exit /b

:fail
echo.
echo Build failed - see the messages above.
pause
