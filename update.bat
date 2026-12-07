@echo off
setlocal EnableExtensions
chcp 65001 >nul
set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
cd /d "%ROOT%" || (echo Cannot open the folder "%ROOT%". & pause & exit /b 1)

where git >nul 2>nul
if errorlevel 1 (
    echo Git is not installed. Install it with:   winget install --id=Git.Git -e
    pause
    exit /b 1
)
where uv >nul 2>nul
if errorlevel 1 (
    echo uv is not installed. Install it with:   winget install --id=astral-sh.uv -e
    pause
    exit /b 1
)

echo [1/5] Stopping the app...
call "%ROOT%\stop.bat" nopause

echo.
echo [2/5] Getting the latest version...
git pull --ff-only
if errorlevel 1 (
    echo.
    echo The update failed. A common cause: you changed a tracked file ^(for example config\companies.csv^)
    echo and the new version changes it too. Nothing was overwritten. Ask for help, or copy your edited
    echo file somewhere safe and ask how to reset it.
    echo The app was NOT restarted. You can still start the old version with start.bat.
    pause
    exit /b 1
)

echo.
echo [3/5] Updating libraries...
uv sync
if errorlevel 1 (
    echo uv sync failed. Check your internet connection and run update.bat again.
    pause
    exit /b 1
)

echo.
echo [4/5] Updating the database...
"%ROOT%\.venv\Scripts\python.exe" -m jobportal migrate
if errorlevel 1 (
    echo The database update failed. The app was NOT restarted. Send data\logs\jobportal.log to get help.
    pause
    exit /b 1
)

echo.
echo [5/5] Starting the app...
call "%ROOT%\start.bat" nopause
echo.
echo Update finished.
pause
exit /b 0
