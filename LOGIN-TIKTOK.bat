@echo off
rem Signs the Vietnamese TikTok channel in once (double-click to run).
cd /d "%~dp0"
set YF_PROFILE=tiktok-vi
python -X utf8 -m yf.tiktok
echo.
pause
