@echo off
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0run_chain.ps1" -ReportsOnly
echo.
echo Finished. You can close this window.
pause
