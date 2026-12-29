@echo off
setlocal
rem DOC: den_output#bigboard-preview
title Den Bigboard - sample loop
echo This preview uses sample meals and projects.
echo Choose Extend in Windows, then move the browser to the extra display.
echo Press F for full screen, Space to pause, or the arrows to move.
echo Keep this window open. Close the preview tab and this window when done.
if not exist "%~dp0..\..\den-tv\station.py" (
    echo Den TV needs to be in the den-tv folder beside infonet.
    pause
    exit /b 1
)
pushd "%~dp0..\..\den-tv" || exit /b 1
python -B station.py --demo --port 0 --open
set "result=%errorlevel%"
popd
if not "%result%"=="0" (
    echo Check Python and the dependencies in the Den TV README.
    pause
)
exit /b %result%
