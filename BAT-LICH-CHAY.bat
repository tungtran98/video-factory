@echo off
rem Registers the daily 08:40 production task (double-click to run).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0cai-lich-chay.ps1" -Time 08:40
echo.
schtasks /Query /TN YouTubeFactoryDaily /FO LIST | findstr /I "TaskName Next Status"
echo.
pause
