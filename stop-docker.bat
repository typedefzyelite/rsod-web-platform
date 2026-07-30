@echo off
cd /d "%~dp0"
docker compose down
if errorlevel 1 (
  echo.
  echo Stop failed. Make sure Docker Desktop is running.
) else (
  echo.
  echo Services stopped. Database and uploaded files are preserved.
)
echo.
pause
