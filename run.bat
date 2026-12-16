@echo off
setlocal EnableExtensions
title Urban Heat Island (UHI) Intelligence v2.0 - Launcher

set "ROOT_DIR=%~dp0"
if "%ROOT_DIR:~-1%"=="\" set "ROOT_DIR=%ROOT_DIR:~0,-1%"
cd /d "%ROOT_DIR%"

set "NO_BROWSER=0"
set "NO_PAUSE=0"
for %%A in (%*) do (
    if /I "%%~A"=="--no-browser" set "NO_BROWSER=1"
    if /I "%%~A"=="--no-pause" set "NO_PAUSE=1"
)

echo ==========================================================
echo    Urban Heat Island (UHI) Intelligence v2.0 - Launcher
echo ==========================================================
echo.

REM ==========================================================
REM  1. Locate Python 3.10+
REM ==========================================================
set "PY_EXE="

for /f "delims=" %%I in ('py -3 -c "import sys; print(sys.executable) if sys.version_info >= (3, 10) else sys.exit(1)" 2^>nul') do (
    if not defined PY_EXE set "PY_EXE=%%I"
)

if not defined PY_EXE (
    for /f "delims=" %%I in ('python -c "import sys; print(sys.executable) if sys.version_info >= (3, 10) else sys.exit(1)" 2^>nul') do (
        if not defined PY_EXE set "PY_EXE=%%I"
    )
)

if not defined PY_EXE (
    for /d %%D in ("%LocalAppData%\Programs\Python\Python3*") do (
        if exist "%%~fD\python.exe" (
            "%%~fD\python.exe" -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
            if not errorlevel 1 set "PY_EXE=%%~fD\python.exe"
        )
    )
)

if not defined PY_EXE (
    for /d %%D in ("%ProgramFiles%\Python3*") do (
        if exist "%%~fD\python.exe" (
            "%%~fD\python.exe" -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
            if not errorlevel 1 set "PY_EXE=%%~fD\python.exe"
        )
    )
)

if not defined PY_EXE (
    echo [ERROR] Python 3.10+ was not found.
    echo         Install Python 3.10+ from https://www.python.org/downloads/
    echo         and check "Add Python to PATH" during setup.
    goto :fail
)
for /f "delims=" %%V in ('"%PY_EXE%" --version 2^>^&1') do echo [OK] %%V ^(%PY_EXE%^)

REM ==========================================================
REM  2. Locate Node.js 18+ and npm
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
    echo         Install Node.js LTS from https://nodejs.org/
    goto :fail
)

node -e "process.exit(parseInt(process.versions.node, 10) >= 18 ? 0 : 1)" >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Node.js 18+ is required. Current version is too old.
    node --version
    goto :fail
)

where npm >nul 2>&1
if errorlevel 1 (
    echo [ERROR] npm was not found on PATH.
    goto :fail
)
for /f "delims=" %%V in ('node --version 2^>^&1') do echo [OK] Node.js %%V
echo.

REM ==========================================================
REM  3. Clear stale processes on ports 5000 and 5173
REM ==========================================================
set "KILLED_ANY=0"
call :free_port 5000 "Backend"
call :free_port 5173 "Frontend"
if "%KILLED_ANY%"=="1" (
    ping -n 3 127.0.0.1 >nul
)

REM ==========================================================
REM  4. Setup Backend (FastAPI + Uvicorn -> :5000)
REM ==========================================================
cd /d "%ROOT_DIR%\backend"
if errorlevel 1 (
    echo [ERROR] backend directory not found at "%ROOT_DIR%\backend".
    goto :fail
)

set "VENV_PY=%ROOT_DIR%\backend\venv\Scripts\python.exe"
if exist "%VENV_PY%" (
    "%VENV_PY%" --version >nul 2>&1
    if errorlevel 1 (
        echo [WARN] Existing virtual environment is invalid. Recreating...
        rmdir /s /q "%ROOT_DIR%\backend\venv" >nul 2>&1
    )
)

if not exist "%VENV_PY%" (
    echo [Backend] Creating Python virtual environment...
    "%PY_EXE%" -m venv "%ROOT_DIR%\backend\venv"
    if errorlevel 1 (
        echo [ERROR] Failed to create backend virtual environment.
        goto :fail
    )
)

"%VENV_PY%" -c "import fastapi, uvicorn, pydantic, pydantic_settings, httpx, ee, geopy, numpy, scipy, google.genai, dotenv, slowapi, reportlab, PIL" >nul 2>&1
if errorlevel 1 (
    echo [Backend] Installing Python dependencies from requirements.txt...
    "%VENV_PY%" -m pip install --upgrade pip >nul 2>&1
    "%VENV_PY%" -m pip install -r "%ROOT_DIR%\backend\requirements.txt"
    if errorlevel 1 (
        echo [ERROR] Failed to install backend dependencies.
        goto :fail
    )
) else (
    echo [OK] Backend Python dependencies verified.
)

if not exist "%ROOT_DIR%\backend\.env" (
    if exist "%ROOT_DIR%\backend\.env.example" (
        echo [INFO] Creating backend\.env from backend\.env.example ...
        copy /Y "%ROOT_DIR%\backend\.env.example" "%ROOT_DIR%\backend\.env" >nul
    )
)

echo [Backend] Starting FastAPI Uvicorn server on http://127.0.0.1:5000 ...
start "UHI Backend (FastAPI :5000)" /D "%ROOT_DIR%\backend" cmd /k "venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 5000"

REM ==========================================================
REM  5. Setup Frontend (Vite -> :5173)
REM ==========================================================
cd /d "%ROOT_DIR%\frontend"
if errorlevel 1 (
    echo [ERROR] frontend directory not found at "%ROOT_DIR%\frontend".
    goto :fail
)

if not exist "%ROOT_DIR%\frontend\node_modules\.bin\vite.cmd" (
    echo [Frontend] Installing npm dependencies...
    call npm install
    if errorlevel 1 (
        echo [ERROR] npm install failed.
        goto :fail
    )
) else (
    echo [OK] Frontend npm dependencies verified.
)

echo [Frontend] Starting Vite dev server on http://localhost:5173 ...
start "UHI Frontend (Vite :5173)" /D "%ROOT_DIR%\frontend" cmd /k "npm run dev -- --port 5173 --strictPort"

REM ==========================================================
REM  6. Wait for both servers to become ready
REM ==========================================================
cd /d "%ROOT_DIR%"
echo.
echo [INFO] Waiting for Backend API (http://127.0.0.1:5000/api/health)...
call :wait_url "http://127.0.0.1:5000/api/health" 30 "Backend"
if errorlevel 1 (
    echo [ERROR] Backend did not become ready within 30 seconds.
    echo         Check the "UHI Backend (FastAPI :5000)" window for details.
    goto :fail
)
echo [OK] Backend API is healthy.

echo [INFO] Waiting for Frontend App (http://localhost:5173)...
call :wait_url "http://localhost:5173" 30 "Frontend"
if errorlevel 1 (
    echo [ERROR] Frontend did not become ready within 30 seconds.
    echo         Check the "UHI Frontend (Vite :5173)" window for details.
    goto :fail
)
echo [OK] Frontend App is ready.

if "%NO_BROWSER%"=="0" (
    start "" "http://localhost:5173"
)

echo.
echo ==========================================================
echo    Urban Heat Island (UHI) Intelligence v2.0 is RUNNING
echo.
echo      Frontend App : http://localhost:5173
echo      Backend API  : http://127.0.0.1:5000/api/health
echo      API Docs     : http://127.0.0.1:5000/api/docs
echo.
echo    Close the Backend and Frontend windows to stop them.
echo ==========================================================
echo.
if "%NO_PAUSE%"=="0" pause
exit /b 0

REM ==========================================================
REM  Helper: Free TCP port if already bound
REM ==========================================================
:free_port
set "_PORT=%~1"
set "_LABEL=%~2"
for /f "tokens=1,2 delims=|" %%A in ('powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-NetTCPConnection -LocalPort %_PORT% -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique | ForEach-Object { $p = Get-Process -Id $_ -ErrorAction SilentlyContinue; if ($p -and $p.ProcessName -match '^(python|uvicorn|node)$') { Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue; Write-Output ('KILLED|' + $p.Id) } elseif ($p) { Write-Output ('SKIP|' + $p.ProcessName + ':' + $p.Id) } }" 2^>nul') do (
    if "%%A"=="KILLED" (
        echo [INFO] Stopped existing %_LABEL% process on port %_PORT% ^(PID %%B^).
        set "KILLED_ANY=1"
    ) else if "%%A"=="SKIP" (
        echo [WARN] Port %_PORT% is held by non-app process %%B; leaving it running.
    )
)
exit /b 0

REM ==========================================================
REM  Helper: Poll HTTP URL until HTTP 200 or timeout
REM ==========================================================
:wait_url
set "_URL=%~1"
set "_MAX=%~2"
set "_NAME=%~3"
set /a "_TRIES=0"

:wait_loop
set /a "_TRIES+=1"
curl.exe -sf --max-time 2 "%_URL%" >nul 2>&1
if not errorlevel 1 exit /b 0
if %_TRIES% GEQ %_MAX% exit /b 1
ping -n 2 127.0.0.1 >nul
goto :wait_loop

:fail
echo.
echo [FAILED] Launch aborted due to an error above.
if "%NO_PAUSE%"=="0" pause
exit /b 1
