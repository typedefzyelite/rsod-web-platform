@echo off
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\docker-start.ps1"
if errorlevel 1 (
  echo.
  echo Startup failed. Please keep the complete error message above.
)
echo.
pause
