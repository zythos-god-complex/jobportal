@echo off
setlocal EnableExtensions
chcp 65001 >nul
set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
cd /d "%ROOT%" || (echo Cannot open the folder "%ROOT%". & pause & exit /b 1)

echo ============================================================
echo  Job portal - install
echo ============================================================
echo.

where uv >nul 2>nul
if errorlevel 1 (
    echo The tool "uv" is not installed yet. It installs Python and the libraries for you.
    echo.
    echo Open a new Command Prompt or PowerShell window and run exactly this:
    echo.
    echo     winget install --id=astral-sh.uv -e
    echo.
    echo Then close that window and double-click install.bat again.
    echo.
    pause
    exit /b 1
)

echo [1/4] Installing Python and libraries ^(this can take a few minutes the first time^)...
uv sync
if errorlevel 1 (
    echo.
    echo uv sync failed. Check your internet connection and try again.
    echo If it keeps failing, send the lines above to whoever helps you.
    pause
    exit /b 1
)

echo.
echo [2/4] Creating folders and settings file...
if not exist "%ROOT%\data" mkdir "%ROOT%\data"
if not exist "%ROOT%\data\logs" mkdir "%ROOT%\data\logs"
if not exist "%ROOT%\reports" mkdir "%ROOT%\reports"
if not exist "%ROOT%\.env" (
    if exist "%ROOT%\.env.example" (
        copy "%ROOT%\.env.example" "%ROOT%\.env" >nul
        echo Created .env from .env.example
    ) else (
        > "%ROOT%\.env" echo GROQ_API_KEY=
        echo Created an empty .env
    )
) else (
    echo .env already exists - left as it is.
)

echo.
echo [3/4] Preparing the database...
"%ROOT%\.venv\Scripts\python.exe" -m jobportal migrate
if errorlevel 1 (
    echo The database could not be prepared. See the message above.
    pause
    exit /b 1
)

echo.
echo [4/4] Setting the app to start when you log in ^(no window, no admin rights^)...
powershell -NoProfile -ExecutionPolicy Bypass -File "%ROOT%\scripts\autostart.ps1" -Action on -Root "%ROOT%"
if errorlevel 1 (
    echo Could not create the start-at-login shortcut. The app still works; start it with start.bat.
)

echo.
echo ============================================================
echo  Done. Next steps
echo ============================================================
echo  1. Optional but recommended: open the file  %ROOT%\.env  in Notepad and
echo     put your Groq key after the equals sign, like this:   GROQ_API_KEY=gsk_...
echo     ^(Create a free key at https://console.groq.com . Without it the app still
echo     works, using fixed rules only.^)
echo  2. Double-click start.bat. The dashboard opens at http://127.0.0.1:8765
echo  3. Look at README.md for stop, update and settings.
echo.
pause
exit /b 0
