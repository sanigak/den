@echo off
setlocal
title Den Output
python -B "%~dp0den_output.py"
if errorlevel 1 pause
