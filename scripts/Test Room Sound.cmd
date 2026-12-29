@echo off
setlocal
echo Den room sound test - two minutes
echo This uses the running recorder. Only active or quiet is sent to Den.
echo Press Ctrl+C to stop the test. The original recorder keeps running.
python -B "%~dp0room_listener.py" --test-den
echo The test has ended.
pause
