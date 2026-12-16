@echo off
setlocal EnableExtensions
cd /d "%~dp0"

echo ==========================================================
echo    Urban Heat Island (UHI) Intelligence v2.0 - Launcher
echo ==========================================================
echo.

REM ==========================================================
REM  Locate Python 3.10+
REM ==========================================================
set "PY_CMD="
py --version >nul 2>&1 && set "PY_CMD=py"
if not defined PY_CMD (
    for /d %%D in ("%LocalAppData%\Programs\Python\Python3*") do (
        if exist "%%~fD\python.exe" set "PY_CMD=%%~fD\python.exe"
    )
)
if not defined PY_CMD (
    for /d %%D in ("%ProgramFiles%\Python3*") do (
        if exist "%%~fD\python.exe" set "PY_CMD=%%~fD\python.exe"
    )
)
if not defined PY_CMD (
    python --version >nul 2>&1 && set "PY_CMD=python"
)

if not defined PY_CMD (
    echo [ERROR] Python 3.10+ was not found.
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
if errorlevel 1 if exist "%LocalAppData%\Programs\nodejs\node.exe" set "PATH=%LocalAppData%\Programs\nodejs;%PATH%"
where node >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Node.js 18+ was not found.
    pause
    exit /b 1
)
echo [OK] Node.js found.
echo.

REM ==========================================================
REM  BACKEND - FastAPI + Uvicorn -> http://127.0.0.1:5000
REM ==========================================================
cd /d "%~dp0backend"

if not exist "venv\Scripts\python.exe" (
    echo [Backend] Creating virtual environment...
    "%PY_CMD%" -m venv venv
    if errorlevel 1 (
        echo [ERROR] Failed to create virtual environment.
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
    echo [INFO] Copying backend\.env.example to backend\.env ...
    copy /Y ".env.example" ".env" >nul
)

echo [Backend] Starting FastAPI Uvicorn server on http://127.0.0.1:5000 ...
start "UHI Backend (FastAPI :5000)" cmd /k "venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 5000"

REM ==========================================================
REM  FRONTEND - Vite dev server -> http://localhost:5173
REM ==========================================================
cd /d "%~dp0frontend"
if not exist "node_modules" (
    echo [Frontend] Installing npm dependencies...
    call npm install
    if errorlevel 1 (
        echo [ERROR] npm install failed.
        pause
        exit /b 1
    )
)

echo [Frontend] Starting Vite dev server on http://localhost:5173 ...
start "UHI Frontend (Vite :5173)" cmd /k "npm run dev"

cd /d "%~dp0"
echo.
echo Waiting for servers to come up...
timeout /t 5 /nobreak >nul
start "" "http://localhost:5173"

echo.
echo ==========================================================
echo    Backend API  : http://127.0.0.1:5000/api/docs
echo    Frontend App : http://localhost:5173
echo ==========================================================
echo.
pause
