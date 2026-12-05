@echo off
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0run_chain.ps1" -Frames IMG_4144
echo.
echo Finished. You can close this window.
pause
