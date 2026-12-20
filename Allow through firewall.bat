@echo off
title Phone Speaker - firewall
net session >nul 2>&1
if errorlevel 1 (
  echo Asking for administrator permission...
  powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
  exit /b
)
netsh advfirewall firewall delete rule name="Phone Speaker" >nul 2>&1
netsh advfirewall firewall add rule name="Phone Speaker" dir=in action=allow protocol=TCP localport=8765 profile=any
if errorlevel 1 (
  echo Something went wrong adding the firewall rule.
) else (
  echo Done. Phones on your Wi-Fi can now reach Phone Speaker on port 8765.
  echo To undo later:  netsh advfirewall firewall delete rule name="Phone Speaker"
)
pause
