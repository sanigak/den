@echo off
setlocal
title Den PC
python -B "%~dp0den_agent.py" --menu
if errorlevel 1 (
    echo Check Python, the Den address and listener permissions for this PC.
)
pause
