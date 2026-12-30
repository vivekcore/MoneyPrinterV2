@echo off
setlocal
cd /d "%~dp0" || exit /b 1
python -I scripts\start_local.py
if errorlevel 1 (
    echo Setup or startup failed. Check the error above.
    pause
    exit /b 1
)
