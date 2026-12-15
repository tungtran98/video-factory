@echo off
rem Daily production entry point used by Windows Task Scheduler.
rem Relaunches itself in a hidden window so closing a console cannot kill the run.
cd /d "%~dp0"
if /I not "%~1"=="hidden" (
  powershell -NoProfile -WindowStyle Hidden -Command "Start-Process -FilePath cmd.exe -ArgumentList '/c %~f0 hidden %~2' -WindowStyle Hidden"
  exit /b 0
)
if "%~2"=="" (
  python -X utf8 -m yf daily >> "data\logs\scheduler.log" 2>&1
) else (
  python -X utf8 -m yf daily --run-date %~2 >> "data\logs\scheduler.log" 2>&1
)
