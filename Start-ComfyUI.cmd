@echo off
setlocal
cd /d "%~dp0" || exit /b 1
python -I scripts\start_comfy.py
if errorlevel 1 (
    echo ComfyUI setup or startup failed. Check the error above.
    pause
    exit /b 1
)
