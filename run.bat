@echo off
setlocal EnableExtensions
cd /d "%~dp0"

echo ==========================================================
echo    Urban Heat Island (UHI) Detector - Launcher
echo ==========================================================
echo.

REM ==========================================================
REM  Locate Python 3.10+  (robust against stale/missing PATH)
REM ==========================================================
set "PY_CMD="

REM 1) Official Python launcher
py --version >nul 2>&1 && set "PY_CMD=py"

REM 2) Per-user install folders  (e.g. ...\Programs\Python\Python312)
if not defined PY_CMD (
    for /d %%D in ("%LocalAppData%\Programs\Python\Python3*") do (
        if exist "%%~fD\python.exe" set "PY_CMD=%%~fD\python.exe"
    )
)

REM 3) Machine-wide install folders  (e.g. C:\Program Files\Python312)
if not defined PY_CMD (
    for /d %%D in ("%ProgramFiles%\Python3*") do (
        if exist "%%~fD\python.exe" set "PY_CMD=%%~fD\python.exe"
    )
)

REM 4) Launcher executable fallback
if not defined PY_CMD (
    if exist "%LocalAppData%\Programs\Python\Launcher\py.exe" set "PY_CMD=%LocalAppData%\Programs\Python\Launcher\py.exe"
)

REM 5) Last resort: python already on PATH
if not defined PY_CMD (
    python --version >nul 2>&1 && set "PY_CMD=python"
)

if not defined PY_CMD (
    echo [ERROR] Python 3.10+ was not found.
    echo         Install it from https://www.python.org/downloads/
    echo         and tick "Add Python to PATH" during setup.
    echo.
    pause
    exit /b 1
)
echo [OK] Python found: "%PY_CMD%"

REM ==========================================================
REM  Locate Node.js 18+
REM ==========================================================
where node >nul 2>&1
if errorlevel 1 if exist "%ProgramFiles%\nodejs\node.exe" set "PATH=%ProgramFiles%\nodejs;%PATH%"
where node >nul 2>&1
if errorlevel 1 if exist "%ProgramFiles(x86)%\nodejs\node.exe" set "PATH=%ProgramFiles(x86)%\nodejs;%PATH%"
where node >nul 2>&1
if errorlevel 1 if exist "%LocalAppData%\Programs\nodejs\node.exe" set "PATH=%LocalAppData%\Programs\nodejs;%PATH%"

where node >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Node.js 18+ was not found.
    echo         Install it from https://nodejs.org/
    echo.
    pause
    exit /b 1
)
echo [OK] Node.js found.
echo.

REM ==========================================================
REM  BACKEND  -  Flask API  ->  http://127.0.0.1:5000
REM ==========================================================
cd /d "%~dp0backend"

if not exist "venv\Scripts\python.exe" (
    echo [Backend] Creating virtual environment...
    "%PY_CMD%" -m venv venv
    if errorlevel 1 (
        echo [ERROR] Failed to create the virtual environment.
        pause
        exit /b 1
    )
)

echo [Backend] Ensuring Python dependencies...
"venv\Scripts\python.exe" -m pip install -q --upgrade pip
"venv\Scripts\python.exe" -m pip install -q -r requirements.txt
if errorlevel 1 (
    echo [ERROR] Failed to install backend dependencies.
    pause
    exit /b 1
)

if not exist ".env" (
    echo [WARN] backend\.env not found - copy backend\.env.example to backend\.env
    echo        and set GEE_PROJECT=your_gee_project_id and GEMINI_API_KEY=your_key_here
    echo.
)

echo [Backend] Starting Flask server on http://127.0.0.1:5000 ...
start "UHI Backend (Flask :5000)" cmd /k "venv\Scripts\python.exe app.py"

REM ==========================================================
REM  FRONTEND  -  Vite dev server  ->  http://localhost:5173
REM ==========================================================
cd /d "%~dp0frontend"

if not exist "node_modules" (
    echo [Frontend] Installing npm dependencies ^(first run only^)...
    call npm install
    if errorlevel 1 (
        echo [ERROR] npm install failed.
        pause
        exit /b 1
    )
)

echo [Frontend] Starting Vite dev server on http://localhost:5173 ...
start "UHI Frontend (Vite :5173)" cmd /k "npm run dev"

REM ---------- Open the app in the browser ----------
cd /d "%~dp0"
echo.
echo Waiting for the servers to come up...
timeout /t 6 /nobreak >nul

start "" "http://localhost:5173"

echo.
echo ==========================================================
echo    Servers are starting in two separate windows:
echo      Backend  : http://127.0.0.1:5000
echo      Frontend : http://localhost:5173
echo.
echo    Close those two windows to stop the servers.
echo ==========================================================
echo.
pause
