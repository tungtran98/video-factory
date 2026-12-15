@echo off
chcp 65001 >nul
cd /d "%~dp0"
python -X utf8 cloud\update.py
echo.
pause
