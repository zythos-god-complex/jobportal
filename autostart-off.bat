@echo off
setlocal EnableExtensions
chcp 65001 >nul
set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
powershell -NoProfile -ExecutionPolicy Bypass -File "%ROOT%\scripts\autostart.ps1" -Action off -Root "%ROOT%"
echo.
echo To turn start-at-login on again, run install.bat. The app itself is not stopped; use stop.bat for that.
pause
exit /b 0
