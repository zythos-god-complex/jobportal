@echo off
setlocal EnableExtensions EnableDelayedExpansion
chcp 65001 >nul
set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
cd /d "%ROOT%" || (echo Cannot open the folder "%ROOT%". & pause & exit /b 1)

if not exist "%ROOT%\.venv\Scripts\pythonw.exe" (
    echo The app is not installed yet. Double-click install.bat first.
    if /i not "%~1"=="nopause" pause
    exit /b 1
)

set "PORT=8765"
if exist "%ROOT%\config\app.yaml" (
    for /f "tokens=2" %%a in ('findstr /B /C:"port:" "%ROOT%\config\app.yaml"') do set "PORT=%%a"
)

rem The app starts hidden. If it is already running, the new copy notices, opens the dashboard and exits.
echo Starting the job portal...
wscript.exe //nologo "%ROOT%\start_hidden.vbs"

rem Wait up to 30 seconds for the dashboard port to open.
set "TRIES=0"
:wait
netstat -ano | findstr /R /C:":%PORT% .*LISTENING" >nul
if not errorlevel 1 goto up
set /a TRIES+=1
if !TRIES! GEQ 30 goto failed
ping -n 2 127.0.0.1 >nul
goto wait

:up
echo Running. The dashboard is at http://127.0.0.1:%PORT%/ ^(it opens in your browser^).
if /i not "%~1"=="nopause" timeout /t 3 >nul 2>nul
exit /b 0

:failed
echo.
echo The app did not start within 30 seconds.
echo Look at data\logs\jobportal.log and data\logs\startup_error.log for the reason.
echo If the port %PORT% is used by another program, change "port:" in config\app.yaml.
if /i not "%~1"=="nopause" pause
exit /b 1
