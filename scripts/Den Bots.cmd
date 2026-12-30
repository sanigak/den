@echo off
setlocal
title Den Bots
set "botpython=%LOCALAPPDATA%\DenBots\venv\Scripts\python.exe"
if not exist "%botpython%" (
  echo Set up the desktop Bluetooth environment first. See docs\den_bots.md.
  pause
  exit /b 1
)
:menu
echo.
echo Den Bots   /   Bluetooth status only
echo [1] Listen for Bots    [2] Register one    [3] Check saved Bots    [4] Exit
choice /c 1234 /n /m "Choose 1-4 > "
if errorlevel 4 exit /b 0
if errorlevel 3 (
  "%botpython%" -B "%~dp0den_bots.py" --check
) else if errorlevel 2 (
  "%botpython%" -B "%~dp0den_bots.py"
) else (
  "%botpython%" -B "%~dp0den_bots.py" --scan
)
goto menu
