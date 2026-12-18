@echo off
setlocal EnableExtensions
cd /d "%~dp0"
if not defined ARIA_PORT set "ARIA_PORT=8080"
title AutoTAM - Active IQ Risk Intelligence Advisor
echo ===================================================
echo   AutoTAM - Active IQ Risk Intelligence Advisor
echo ===================================================
echo.

:: ---------------------------------------------------------------------------
:: 1. Find a Python. The folder runtime\win-x64\python ships with AutoTAM, so a fresh copy needs nothing installed.
::    Only when that folder is missing is a Python from this PC used (and installed with winget if there is none).
:: ---------------------------------------------------------------------------
set "PY="
set "BUNDLED=0"
if exist "runtime\win-x64\python\python.exe" (
    set "PY=%~dp0runtime\win-x64\python\python.exe"
    set "BUNDLED=1"
)
if not defined PY call :find_system_python
if not defined PY (
    echo Python 3.9 or newer was not found on this PC.
    where winget >nul 2>&1
    if not errorlevel 1 (
        echo Installing Python 3.12 with winget ^(one time, needs internet^)...
        winget install --id Python.Python.3.12 -e --scope user --silent --accept-package-agreements --accept-source-agreements
        call :find_system_python
        if not defined PY (
            :: a new install is not on this window's PATH yet: look in the usual place
            for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*") do if exist "%%~D\python.exe" set "PY=%%~D\python.exe"
        )
    )
)
if not defined PY (
    echo.
    echo AutoTAM could not find or install Python. Install Python 3.9 or newer from https://www.python.org/downloads/
    echo ^(tick "Add python.exe to PATH"^), then start this file again.
    pause
    exit /b 1
)

:: ---------------------------------------------------------------------------
:: 2. A Python from this PC: keep the optional packages (cryptography, py7zr) in a private .venv so nothing else on the PC is touched.
::    The bundled Python already has them.
:: ---------------------------------------------------------------------------
if "%BUNDLED%"=="0" call :make_venv

:: ---------------------------------------------------------------------------
:: 3. Stop an older AutoTAM server on the port, then start this one
:: ---------------------------------------------------------------------------
echo Checking for existing server processes...
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":%ARIA_PORT% " ^| findstr "LISTENING" 2^>nul') do (
    echo   Stopping old server process PID %%a...
    taskkill /F /PID %%a >nul 2>&1
)
timeout /t 1 /nobreak >nul

echo.
echo Starting server on http://localhost:%ARIA_PORT% ...
echo Keep this window open while using the dashboard.
echo Press Ctrl+C to stop the server.
echo.

start "" /min cmd /c "timeout /t 3 /nobreak >nul & start http://localhost:%ARIA_PORT%"

:: The server colours its own window and keeps a plain copy in data\server_console.log (appended across restarts,
:: with a [START] marker, so a crash's last lines are still there to read). A deliberate stop (Ctrl+C) exits
:: server.py with code 0 and ends this loop; any other exit code is a crash, so the server is restarted automatically.
set "ARIA_CRASH_COUNT=0"
:run_server
"%PY%" server.py
if "%ERRORLEVEL%"=="0" goto server_stopped
set /a ARIA_CRASH_COUNT+=1
echo.
echo *** AutoTAM stopped unexpectedly (exit code %ERRORLEVEL%) - restarting (attempt %ARIA_CRASH_COUNT%) ***
if %ARIA_CRASH_COUNT% GEQ 5 (
    echo Too many crashes in a row - not restarting again. Check data\server_console.log for the traceback.
    goto server_stopped
)
timeout /t 5 /nobreak >nul
goto run_server

:server_stopped
pause
exit /b 0

:find_system_python
for %%C in (python py) do (
    if not defined PY (
        %%C -c "import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)" >nul 2>&1
        if not errorlevel 1 (
            if /i "%%C"=="py" (
                for /f "delims=" %%P in ('py -c "import sys; print(sys.executable)"') do set "PY=%%P"
            ) else (
                for /f "delims=" %%P in ('python -c "import sys; print(sys.executable)"') do set "PY=%%P"
            )
        )
    )
)
exit /b 0

:make_venv
:: runs outside any bracketed block, so %PY% is read after it has been changed
if not exist ".venv\Scripts\python.exe" (
    echo First start: creating .venv ...
    "%PY%" -m venv .venv
)
if not exist ".venv\Scripts\python.exe" exit /b 0
set "PY=%~dp0.venv\Scripts\python.exe"
if exist ".venv\.requirements.stamp" exit /b 0
echo Installing the packages in requirements.txt ^(one time^)...
findstr /v /b /i "pywebview" requirements.txt > ".venv\.requirements.run"
"%PY%" -m pip install --quiet --disable-pip-version-check -r ".venv\.requirements.run"
if errorlevel 1 (
    echo Some optional packages could not be installed ^(offline?^). AutoTAM still starts; Pure1 collection and .7z imports need them.
) else (
    echo done> ".venv\.requirements.stamp"
)
exit /b 0
