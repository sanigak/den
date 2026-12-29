@echo off
setlocal
echo Den Camera - use Start preview in the window to turn on the camera.
echo Closing the window stops capture. No photos or video are saved.
python -B "%~dp0camera_listener.py"
if errorlevel 1 (
    echo Check that Python, Tk, NumPy and FFmpeg are available on this PC.
    pause
)
