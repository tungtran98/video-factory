@echo off
rem Creates a long-lived Claude token and stores it in .env (double-click to run).
cd /d "%~dp0"
echo Buoc 1: trinh duyet se mo trang Claude. Dang nhap tai khoan Claude Max, bam Authorize.
echo Sau do cua so nay se in ra mot token bat dau bang sk-ant-oat...
echo.
call claude setup-token
echo.
echo Buoc 2: boi den token vua in o tren (keo chuot), chuot phai de copy.
python -X utf8 -m yf.save_token
echo.
pause
