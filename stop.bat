@echo off
setlocal EnableExtensions EnableDelayedExpansion
chcp 65001 >nul
set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
cd /d "%ROOT%" || (echo Cannot open the folder "%ROOT%". & pause & exit /b 1)

set "PIDFILE=%ROOT%\data\jobportal.pid"
set "STOPFILE=%ROOT%\data\stop.request"
set "PORT=8765"
if exist "%ROOT%\config\app.yaml" (
    for /f "tokens=2" %%a in ('findstr /B /C:"port:" "%ROOT%\config\app.yaml"') do set "PORT=%%a"
)

set "PID="
if exist "%PIDFILE%" set /p PID=<"%PIDFILE%"
if not defined PID goto byport

tasklist /FI "PID eq !PID!" /NH 2>nul | find " !PID! " >nul
if errorlevel 1 (
    echo The pid file is stale - process !PID! is not running.
    del "%PIDFILE%" >nul 2>nul
    goto byport
)

rem A pid file can outlive the app (crash, restart) and Windows reuses PIDs: only a Python process counts.
tasklist /FI "PID eq !PID!" /FO CSV /NH 2>nul | findstr /I /C:"python" >nul
if errorlevel 1 (
    echo The pid file is stale - process !PID! is not this program.
    del "%PIDFILE%" >nul 2>nul
    goto byport
)

echo Asking the job portal (process !PID!) to stop...
> "%STOPFILE%" echo stop
set "TRIES=0"

:waitloop
tasklist /FI "PID eq !PID!" /NH 2>nul | find " !PID! " >nul
if errorlevel 1 goto stopped
set /a TRIES+=1
if !TRIES! GEQ 30 goto force
ping -n 2 127.0.0.1 >nul
goto waitloop

:force
echo It did not stop by itself. Ending the process...
taskkill /PID !PID! /T /F >nul 2>nul
ping -n 2 127.0.0.1 >nul
goto stopped

:byport
rem No usable pid file: look for the program listening on the dashboard port. Only a Python process is ended.
set "FOUND="
for /f "tokens=5" %%p in ('netstat -ano ^| findstr /R /C:":%PORT% .*LISTENING"') do (
    tasklist /FI "PID eq %%p" /FO CSV /NH 2>nul | findstr /I "python" >nul
    if not errorlevel 1 (
        echo Ending the Python process %%p that listens on port %PORT%...
        taskkill /PID %%p /T /F >nul 2>nul
        set "FOUND=1"
    )
)
if not defined FOUND echo The job portal is not running.
goto done

:stopped
echo Stopped.

:done
del "%STOPFILE%" >nul 2>nul
del "%PIDFILE%" >nul 2>nul
if /i not "%~1"=="nopause" pause
exit /b 0
