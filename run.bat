@echo off
setlocal EnableExtensions
title Urban Heat Island (UHI) Intelligence v2.0 - Control Console

REM Initialize ANSI escape character safely (without EnableDelayedExpansion)
set "ESC="
for /f "delims=" %%E in ('echo prompt $E^| cmd') do set "ESC=%%E"
if defined ESC (
    set "C_RESET=%ESC%[0m"
    set "C_BOLD=%ESC%[1m"
    set "C_CYAN=%ESC%[96m"
    set "C_GREEN=%ESC%[92m"
    set "C_YELLOW=%ESC%[93m"
    set "C_RED=%ESC%[91m"
    set "C_DIM=%ESC%[90m"
) else (
    set "C_RESET="
    set "C_BOLD="
    set "C_CYAN="
    set "C_GREEN="
    set "C_YELLOW="
    set "C_RED="
    set "C_DIM="
)

set "ROOT_DIR=%~dp0"
if "%ROOT_DIR:~-1%"=="\" set "ROOT_DIR=%ROOT_DIR:~0,-1%"
set "RUN_DIR=%ROOT_DIR%\.run"
set "BACKEND_PID_FILE=%RUN_DIR%\backend.pid"
set "FRONTEND_PID_FILE=%RUN_DIR%\frontend.pid"
cd /d "%ROOT_DIR%"

REM ==========================================================
REM  Parse CLI arguments & flags
REM ==========================================================
set "ACTION="
set "HAS_FLAGS=0"
set "NO_BROWSER=0"
set "NO_PAUSE=0"
set "RELOAD=0"
set "FORCE_INSTALL=0"

:parse_args
if "%~1"=="" goto :args_done
set "_ARG=%~1"
if /I "%_ARG%"=="--no-browser" (
    set "NO_BROWSER=1"
    set "HAS_FLAGS=1"
    shift
    goto :parse_args
)
if /I "%_ARG%"=="--no-pause" (
    set "NO_PAUSE=1"
    set "HAS_FLAGS=1"
    shift
    goto :parse_args
)
if /I "%_ARG%"=="--reload" (
    set "RELOAD=1"
    set "HAS_FLAGS=1"
    shift
    goto :parse_args
)
if /I "%_ARG%"=="--force-install" (
    set "FORCE_INSTALL=1"
    set "HAS_FLAGS=1"
    shift
    goto :parse_args
)
if /I "%_ARG%"=="-h" (
    set "ACTION=help"
    shift
    goto :parse_args
)
if /I "%_ARG%"=="--help" (
    set "ACTION=help"
    shift
    goto :parse_args
)
if "%_ARG%"=="/?" (
    set "ACTION=help"
    shift
    goto :parse_args
)
if "%_ARG:~0,1%"=="-" (
    echo %C_RED%[ERROR]%C_RESET% Unknown option: %_ARG%
    echo.
    call :show_help
    exit /b 1
)
if not defined ACTION (
    set "ACTION=%_ARG%"
    shift
    goto :parse_args
)
echo %C_RED%[ERROR]%C_RESET% Unexpected extra argument: %_ARG%
echo.
call :show_help
exit /b 1

:args_done
if not defined ACTION (
    if "%HAS_FLAGS%"=="1" (
        set "ACTION=start"
    ) else (
        set "ACTION=menu"
    )
)

if /I "%ACTION%"=="start" goto :cmd_start
if /I "%ACTION%"=="stop" goto :cmd_stop
if /I "%ACTION%"=="toggle" goto :cmd_toggle
if /I "%ACTION%"=="restart" goto :cmd_restart
if /I "%ACTION%"=="status" goto :cmd_status
if /I "%ACTION%"=="test" goto :cmd_test
if /I "%ACTION%"=="install" goto :cmd_install
if /I "%ACTION%"=="menu" goto :cmd_menu
if /I "%ACTION%"=="help" (
    call :show_help
    exit /b 0
)

echo %C_RED%[ERROR]%C_RESET% Unknown command: %ACTION%
echo.
call :show_help
exit /b 1

REM ==========================================================
REM  CLI Command Handlers
REM ==========================================================
:cmd_start
call :print_banner "Start Project"
call :do_start
if errorlevel 1 goto :fail
if "%NO_PAUSE%"=="0" pause
exit /b 0

:cmd_stop
call :print_banner "Stop Project"
call :do_stop
if errorlevel 1 goto :fail
if "%NO_PAUSE%"=="0" pause
exit /b 0

:cmd_toggle
set "BE_UP=0"
set "BE_INFO="
set "FE_UP=0"
set "FE_INFO="
call :check_port_state 5000 BE_UP BE_INFO
call :check_port_state 5173 FE_UP FE_INFO
if "%BE_UP%"=="1" goto :cmd_toggle_stop
if "%FE_UP%"=="1" goto :cmd_toggle_stop
call :print_banner "Toggle: Start Project"
call :do_start
if errorlevel 1 goto :fail
if "%NO_PAUSE%"=="0" pause
exit /b 0

:cmd_toggle_stop
call :print_banner "Toggle: Stop Project"
call :do_stop
if errorlevel 1 goto :fail
if "%NO_PAUSE%"=="0" pause
exit /b 0

:cmd_restart
call :print_banner "Restart Project"
call :do_stop
if errorlevel 1 goto :fail
echo.
call :do_start
if errorlevel 1 goto :fail
if "%NO_PAUSE%"=="0" pause
exit /b 0

:cmd_status
call :print_banner "Live Project Status"
call :do_status
if "%NO_PAUSE%"=="0" pause
exit /b 0

:cmd_test
call :print_banner "Automated Test Suite"
call :do_test
if errorlevel 1 goto :fail
if "%NO_PAUSE%"=="0" pause
exit /b 0

:cmd_install
call :print_banner "Sync / Reinstall Dependencies"
set "FORCE_INSTALL=1"
call :locate_prereqs
if errorlevel 1 goto :fail
call :ensure_backend_env
if errorlevel 1 goto :fail
call :ensure_frontend_deps
if errorlevel 1 goto :fail
echo.
echo %C_GREEN%[OK]%C_RESET% All backend and frontend dependencies are synced.
if "%NO_PAUSE%"=="0" pause
exit /b 0

REM ==========================================================
REM  Interactive Control Console (Default on double-click)
REM ==========================================================
:cmd_menu
cls
call :print_banner "Control Console"
call :do_status_brief
echo.
echo   %C_BOLD%[1]%C_RESET% Start Project          %C_DIM%(Backend :5000 + Frontend :5173 + Browser)%C_RESET%
echo   %C_BOLD%[2]%C_RESET% Stop Project           %C_DIM%(Cleanly stop all UHI servers ^& windows)%C_RESET%
echo   %C_BOLD%[3]%C_RESET% Restart Project        %C_DIM%(Stop running servers, then start fresh)%C_RESET%
echo   %C_BOLD%[4]%C_RESET% Status ^& Health Check  %C_DIM%(Inspect ports, PIDs, GEE ^& Gemini status)%C_RESET%
echo   %C_BOLD%[5]%C_RESET% Run Automated Tests    %C_DIM%(Backend pytest + Frontend lint ^& Vitest)%C_RESET%
echo   %C_BOLD%[6]%C_RESET% Open App ^& API Keys    %C_DIM%(http://localhost:5173/#api-keys)%C_RESET%
echo   %C_BOLD%[7]%C_RESET% Reinstall Dependencies %C_DIM%(Sync pip requirements ^& npm packages)%C_RESET%
echo   %C_BOLD%[0]%C_RESET% Exit
echo.
choice /C 12345670 /N /M "Select an option [0-7]: "
set "_CHOICE=%ERRORLEVEL%"
echo.

if "%_CHOICE%"=="1" (
    call :do_start
    echo.
    pause
    goto :cmd_menu
)
if "%_CHOICE%"=="2" (
    call :do_stop
    echo.
    pause
    goto :cmd_menu
)
if "%_CHOICE%"=="3" (
    call :do_stop
    echo.
    call :do_start
    echo.
    pause
    goto :cmd_menu
)
if "%_CHOICE%"=="4" (
    call :do_status
    echo.
    pause
    goto :cmd_menu
)
if "%_CHOICE%"=="5" (
    call :do_test
    echo.
    pause
    goto :cmd_menu
)
if "%_CHOICE%"=="6" (
    start "" "http://localhost:5173/#api-keys"
    goto :cmd_menu
)
if "%_CHOICE%"=="7" (
    set "FORCE_INSTALL=1"
    call :locate_prereqs
    if not errorlevel 1 call :ensure_backend_env
    if not errorlevel 1 call :ensure_frontend_deps
    set "FORCE_INSTALL=0"
    echo.
    pause
    goto :cmd_menu
)
if "%_CHOICE%"=="8" (
    exit /b 0
)
goto :cmd_menu

REM ==========================================================
REM  Core Workflows
REM ==========================================================
:do_start
call :locate_prereqs
if errorlevel 1 exit /b 1

echo %C_CYAN%[Step 1/5]%C_RESET% Clearing any stale UHI processes on ports 5000 and 5173...
call :stop_services silent
if errorlevel 1 exit /b 1

echo %C_CYAN%[Step 2/5]%C_RESET% Verifying Backend environment ^& dependencies...
call :ensure_backend_env
if errorlevel 1 exit /b 1

echo %C_CYAN%[Step 3/5]%C_RESET% Verifying Frontend dependencies...
call :ensure_frontend_deps
if errorlevel 1 exit /b 1

if not exist "%RUN_DIR%" mkdir "%RUN_DIR%"

echo %C_CYAN%[Step 4/5]%C_RESET% Launching Backend (:5000) and waiting for health...
set "UVICORN_ARGS=venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 5000"
if "%RELOAD%"=="1" set "UVICORN_ARGS=%UVICORN_ARGS% --reload"

set "UHI_BACKEND_DIR=%ROOT_DIR%\backend"
set "UHI_BACKEND_PID_FILE=%BACKEND_PID_FILE%"
set "UHI_BACKEND_CMD=title UHI Backend (FastAPI :5000) && %UVICORN_ARGS%"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$p = Start-Process -FilePath 'cmd.exe' -ArgumentList '/k', $env:UHI_BACKEND_CMD -WorkingDirectory $env:UHI_BACKEND_DIR -PassThru; Set-Content -Path $env:UHI_BACKEND_PID_FILE -Value $p.Id -Encoding ascii"
if errorlevel 1 (
    echo %C_RED%[ERROR]%C_RESET% Failed to launch Backend server window.
    exit /b 1
)

echo [INFO] Waiting for Backend API (http://127.0.0.1:5000/api/health)...
call :wait_url "http://127.0.0.1:5000/api/health" 30 "Backend"
if errorlevel 1 (
    echo %C_RED%[ERROR]%C_RESET% Backend did not become ready within 30 seconds.
    echo         Check the "UHI Backend (FastAPI :5000)" window for details.
    exit /b 1
)
echo %C_GREEN%[OK]%C_RESET% Backend API is healthy.

echo %C_CYAN%[Step 5/5]%C_RESET% Launching Frontend (:5173)...
set "UHI_FRONTEND_DIR=%ROOT_DIR%\frontend"
set "UHI_FRONTEND_PID_FILE=%FRONTEND_PID_FILE%"
set "UHI_FRONTEND_CMD=title UHI Frontend (Vite :5173) && npm run dev -- --port 5173 --strictPort"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$p = Start-Process -FilePath 'cmd.exe' -ArgumentList '/k', $env:UHI_FRONTEND_CMD -WorkingDirectory $env:UHI_FRONTEND_DIR -PassThru; Set-Content -Path $env:UHI_FRONTEND_PID_FILE -Value $p.Id -Encoding ascii"
if errorlevel 1 (
    echo %C_RED%[ERROR]%C_RESET% Failed to launch Frontend server window.
    exit /b 1
)

echo [INFO] Waiting for Frontend App (http://localhost:5173)...
call :wait_url "http://localhost:5173" 30 "Frontend"
if errorlevel 1 (
    echo %C_RED%[ERROR]%C_RESET% Frontend did not become ready within 30 seconds.
    echo         Check the "UHI Frontend (Vite :5173)" window for details.
    exit /b 1
)
echo %C_GREEN%[OK]%C_RESET% Frontend App is ready.

if "%NO_BROWSER%"=="0" (
    start "" "http://localhost:5173"
)

echo.
echo ==========================================================
echo    %C_GREEN%Urban Heat Island (UHI) Intelligence v2.0 is RUNNING%C_RESET%
echo.
echo      Frontend App : http://localhost:5173
echo      API Keys UI  : http://localhost:5173/#api-keys
echo      Backend API  : http://127.0.0.1:5000/api/health
echo      API Docs     : http://127.0.0.1:5000/api/docs
echo.
call :print_health_summary
echo.
echo    Stop anytime via: %C_BOLD%run.bat stop%C_RESET%  or  double-click %C_BOLD%run.bat%C_RESET% ^(Option 2^)
echo ==========================================================
exit /b 0

:do_stop
call :stop_services verbose
if errorlevel 1 exit /b 1
exit /b 0

:stop_services
set "_MODE=%~1"
set "STOPPED_ANY=0"

REM Layer 1: Kill tracked launcher process trees (Frontend first so Vite stops proxying before Backend exits)
call :kill_pid_file "%FRONTEND_PID_FILE%" "Frontend"
call :kill_pid_file "%BACKEND_PID_FILE%" "Backend"

REM Layer 2: Kill any titled UHI console windows if PID files were missing
for /f "tokens=1,2 delims=|" %%A in ('powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-Process -Name cmd -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowTitle -match '^UHI (Backend|Frontend) \(' } | ForEach-Object { Write-Output ($_.Id.ToString() + '|' + $_.MainWindowTitle) }" 2^>nul') do (
    taskkill /PID %%A /T /F >nul 2>&1
    if not errorlevel 1 (
        echo %C_GREEN%[OK]%C_RESET% Closed window "%%B" ^(PID %%A^).
        set "STOPPED_ANY=1"
    )
)

REM Layer 3: Free TCP ports 5173 then 5000 for project processes only
set "KILLED_ANY=0"
set "PORT_CONFLICT=0"
call :free_port 5173 "Frontend"
call :free_port 5000 "Backend"
if "%KILLED_ANY%"=="1" set "STOPPED_ANY=1"

if "%STOPPED_ANY%"=="1" (
    ping -n 2 127.0.0.1 >nul
) else if /I "%_MODE%"=="verbose" (
    echo [INFO] No running UrbanHeat servers were found.
)

REM Layer 4: Verify ports are clear
set "STILL_BOUND=0"
call :verify_port_free 5000 "Backend"
call :verify_port_free 5173 "Frontend"
if "%STILL_BOUND%"=="1" (
    echo %C_RED%[ERROR]%C_RESET% One or more ports could not be freed cleanly.
    exit /b 1
)

if "%PORT_CONFLICT%"=="1" (
    echo %C_YELLOW%[WARN]%C_RESET% An unrelated process is using port 5000 or 5173.
    if /I "%_MODE%"=="silent" exit /b 1
)

if /I "%_MODE%"=="verbose" (
    echo %C_GREEN%[OK]%C_RESET% UrbanHeat project stopped cleanly ^(ports 5000 ^& 5173 free^).
)
exit /b 0

:do_status
call :do_status_brief
echo.
call :print_health_summary
exit /b 0

:do_status_brief
set "BE_UP=0"
set "BE_INFO="
set "FE_UP=0"
set "FE_INFO="
call :check_port_state 5000 BE_UP BE_INFO
call :check_port_state 5173 FE_UP FE_INFO

if "%BE_UP%"=="1" (
    echo   Backend  ^(127.0.0.1:5000^) : %C_GREEN%RUNNING%C_RESET% %C_DIM%[%BE_INFO%]%C_RESET%
) else (
    echo   Backend  ^(127.0.0.1:5000^) : %C_YELLOW%STOPPED%C_RESET%
)

if "%FE_UP%"=="1" (
    echo   Frontend ^(localhost:5173^) : %C_GREEN%RUNNING%C_RESET% %C_DIM%[%FE_INFO%]%C_RESET%
) else (
    echo   Frontend ^(localhost:5173^) : %C_YELLOW%STOPPED%C_RESET%
)
exit /b 0

:do_test
call :locate_prereqs
if errorlevel 1 exit /b 1
call :ensure_backend_env
if errorlevel 1 exit /b 1
call :ensure_frontend_deps
if errorlevel 1 exit /b 1

echo.
echo %C_CYAN%[1/3]%C_RESET% Running Backend pytest suite...
"%ROOT_DIR%\backend\venv\Scripts\python.exe" -m pytest "%ROOT_DIR%\backend\tests" -v
if errorlevel 1 (
    echo %C_RED%[ERROR]%C_RESET% Backend tests failed.
    exit /b 1
)

echo.
echo %C_CYAN%[2/3]%C_RESET% Running Frontend ESLint...
pushd "%ROOT_DIR%\frontend"
call npm run lint
if errorlevel 1 (
    popd
    echo %C_RED%[ERROR]%C_RESET% Frontend lint failed.
    exit /b 1
)

echo.
echo %C_CYAN%[3/3]%C_RESET% Running Frontend Vitest suite...
call npm test
if errorlevel 1 (
    popd
    echo %C_RED%[ERROR]%C_RESET% Frontend tests failed.
    exit /b 1
)
popd

echo.
echo %C_GREEN%[OK]%C_RESET% All backend and frontend checks passed!
exit /b 0

REM ==========================================================
REM  Prerequisite & Dependency Setup Helpers
REM ==========================================================
:locate_prereqs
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
            if not errorlevel 1 if not defined PY_EXE set "PY_EXE=%%~fD\python.exe"
        )
    )
)
if not defined PY_EXE (
    for /d %%D in ("%ProgramFiles%\Python3*") do (
        if exist "%%~fD\python.exe" (
            "%%~fD\python.exe" -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
            if not errorlevel 1 if not defined PY_EXE set "PY_EXE=%%~fD\python.exe"
        )
    )
)
if not defined PY_EXE (
    echo %C_RED%[ERROR]%C_RESET% Python 3.10+ was not found.
    echo         Install Python 3.10+ from https://www.python.org/downloads/
    exit /b 1
)
for /f "delims=" %%V in ('"%PY_EXE%" --version 2^>^&1') do echo %C_GREEN%[OK]%C_RESET% %%V ^(%PY_EXE%^)

where node >nul 2>&1
if errorlevel 1 if exist "%ProgramFiles%\nodejs\node.exe" set "PATH=%ProgramFiles%\nodejs;%PATH%"
where node >nul 2>&1
if errorlevel 1 if exist "%ProgramFiles(x86)%\nodejs\node.exe" set "PATH=%ProgramFiles(x86)%\nodejs;%PATH%"
where node >nul 2>&1
if errorlevel 1 if exist "%LocalAppData%\Programs\nodejs\node.exe" set "PATH=%LocalAppData%\Programs\nodejs;%PATH%"

where node >nul 2>&1
if errorlevel 1 (
    echo %C_RED%[ERROR]%C_RESET% Node.js 18+ was not found.
    echo         Install Node.js LTS from https://nodejs.org/
    exit /b 1
)
node -e "process.exit(parseInt(process.versions.node, 10) >= 18 ? 0 : 1)" >nul 2>&1
if errorlevel 1 (
    echo %C_RED%[ERROR]%C_RESET% Node.js 18+ is required. Current version is too old.
    node --version
    exit /b 1
)
where npm >nul 2>&1
if errorlevel 1 (
    echo %C_RED%[ERROR]%C_RESET% npm was not found on PATH.
    exit /b 1
)
for /f "delims=" %%V in ('node --version 2^>^&1') do echo %C_GREEN%[OK]%C_RESET% Node.js %%V
exit /b 0

:ensure_backend_env
if not exist "%ROOT_DIR%\backend" (
    echo %C_RED%[ERROR]%C_RESET% backend directory not found at "%ROOT_DIR%\backend".
    exit /b 1
)
set "VENV_PY=%ROOT_DIR%\backend\venv\Scripts\python.exe"
if exist "%VENV_PY%" (
    "%VENV_PY%" --version >nul 2>&1
    if errorlevel 1 (
        echo %C_YELLOW%[WARN]%C_RESET% Existing virtual environment is invalid. Recreating...
        rmdir /s /q "%ROOT_DIR%\backend\venv" >nul 2>&1
    )
)
if not exist "%VENV_PY%" (
    echo [Backend] Creating Python virtual environment...
    "%PY_EXE%" -m venv "%ROOT_DIR%\backend\venv"
    if errorlevel 1 (
        echo %C_RED%[ERROR]%C_RESET% Failed to create backend virtual environment.
        exit /b 1
    )
)

set "_NEED_PIP=0"
if "%FORCE_INSTALL%"=="1" set "_NEED_PIP=1"
if "%_NEED_PIP%"=="0" (
    "%VENV_PY%" -c "import fastapi, uvicorn, pydantic, pydantic_settings, httpx, ee, geopy, numpy, scipy, google.genai, dotenv, slowapi, reportlab, PIL" >nul 2>&1
    if errorlevel 1 set "_NEED_PIP=1"
)
if "%_NEED_PIP%"=="1" (
    echo [Backend] Installing Python dependencies from requirements.txt...
    "%VENV_PY%" -m pip install --upgrade pip >nul 2>&1
    "%VENV_PY%" -m pip install -r "%ROOT_DIR%\backend\requirements.txt"
    if errorlevel 1 (
        echo %C_RED%[ERROR]%C_RESET% Failed to install backend dependencies.
        exit /b 1
    )
) else (
    echo %C_GREEN%[OK]%C_RESET% Backend Python dependencies verified.
)

if not exist "%ROOT_DIR%\backend\.env" (
    if exist "%ROOT_DIR%\backend\.env.example" (
        echo [INFO] Creating backend\.env from backend\.env.example ...
        copy /Y "%ROOT_DIR%\backend\.env.example" "%ROOT_DIR%\backend\.env" >nul
    )
)
exit /b 0

:ensure_frontend_deps
if not exist "%ROOT_DIR%\frontend" (
    echo %C_RED%[ERROR]%C_RESET% frontend directory not found at "%ROOT_DIR%\frontend".
    exit /b 1
)
set "_NEED_NPM=0"
if "%FORCE_INSTALL%"=="1" set "_NEED_NPM=1"
if not exist "%ROOT_DIR%\frontend\node_modules\.bin\vite.cmd" set "_NEED_NPM=1"

if "%_NEED_NPM%"=="1" (
    echo [Frontend] Installing npm dependencies...
    pushd "%ROOT_DIR%\frontend"
    call npm install
    if errorlevel 1 (
        popd
        echo %C_RED%[ERROR]%C_RESET% npm install failed.
        exit /b 1
    )
    popd
) else (
    echo %C_GREEN%[OK]%C_RESET% Frontend npm dependencies verified.
)
exit /b 0

REM ==========================================================
REM  Low-Level Process & Network Helpers
REM ==========================================================
:kill_pid_file
set "_PID_FILE=%~1"
set "_LABEL=%~2"
if not exist "%_PID_FILE%" exit /b 0
set "_TRACKED_PID="
set /p _TRACKED_PID=<"%_PID_FILE%"
del /f /q "%_PID_FILE%" >nul 2>&1
if not defined _TRACKED_PID exit /b 0

for /f "delims=" %%R in ('powershell -NoProfile -ExecutionPolicy Bypass -Command "$pidInt = 0; if ([int]::TryParse('%_TRACKED_PID%', [ref]$pidInt)) { $p = Get-Process -Id $pidInt -ErrorAction SilentlyContinue; if ($p -and $p.ProcessName -match '^(cmd|python|uvicorn|node)$') { Write-Output 'MATCH' } }" 2^>nul') do (
    if "%%R"=="MATCH" (
        taskkill /PID %_TRACKED_PID% /T /F >nul 2>&1
        if not errorlevel 1 (
            echo %C_GREEN%[OK]%C_RESET% Stopped %_LABEL% process tree ^(PID %_TRACKED_PID%^).
            set "STOPPED_ANY=1"
        )
    )
)
exit /b 0

:free_port
set "_PORT=%~1"
set "_LABEL=%~2"
for /f "tokens=1,2 delims=|" %%A in ('powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-NetTCPConnection -LocalPort %_PORT% -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique | ForEach-Object { $p = Get-Process -Id $_ -ErrorAction SilentlyContinue; if ($p -and $p.ProcessName -match '^(python|uvicorn|node)$') { Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue; Write-Output ('KILLED|' + $p.Id) } elseif ($p) { Write-Output ('SKIP|' + $p.ProcessName + ':' + $p.Id) } }" 2^>nul') do (
    if "%%A"=="KILLED" (
        echo %C_GREEN%[OK]%C_RESET% Stopped %_LABEL% process on port %_PORT% ^(PID %%B^).
        set "KILLED_ANY=1"
    ) else if "%%A"=="SKIP" (
        echo %C_YELLOW%[WARN]%C_RESET% Port %_PORT% is held by non-app process %%B; leaving it running.
        set "PORT_CONFLICT=1"
    )
)
exit /b 0

:verify_port_free
set "_PORT=%~1"
set "_LABEL=%~2"
for /f "delims=" %%R in ('powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-NetTCPConnection -LocalPort %_PORT% -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique | ForEach-Object { $p = Get-Process -Id $_ -ErrorAction SilentlyContinue; if ($p -and $p.ProcessName -match '^(python|uvicorn|node)$') { Write-Output ($p.ProcessName + ':' + $p.Id) } }" 2^>nul') do (
    echo %C_RED%[ERROR]%C_RESET% %_LABEL% port %_PORT% is still bound by %%R.
    set "STILL_BOUND=1"
)
exit /b 0

:check_port_state
set "_PORT=%~1"
set "_OUT_UP=%~2"
set "_OUT_INFO=%~3"
set "%_OUT_UP%=0"
set "%_OUT_INFO%="
for /f "delims=" %%R in ('powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-NetTCPConnection -LocalPort %_PORT% -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique | Select-Object -First 1 | ForEach-Object { $p = Get-Process -Id $_ -ErrorAction SilentlyContinue; if ($p) { Write-Output ($p.ProcessName + ' PID ' + $p.Id) } else { Write-Output ('PID ' + $_) } }" 2^>nul') do (
    set "%_OUT_UP%=1"
    set "%_OUT_INFO%=%%R"
)
exit /b 0

:print_health_summary
for /f "delims=" %%H in ('powershell -NoProfile -ExecutionPolicy Bypass -Command "try { $h = Invoke-RestMethod -Uri 'http://127.0.0.1:5000/api/health' -TimeoutSec 2; $gem = if ($h.gemini_configured) { 'READY (' + $h.gemini_model + ')' } else { 'RULE FALLBACK' }; Write-Output ('  API Health   : ' + $h.status.ToUpper() + ' | Mode: ' + $h.data_mode + ' | Gemini: ' + $gem + ' | Cache: ' + $h.cache.entries + ' entries') } catch { Write-Output '  API Health   : Backend not reachable on 127.0.0.1:5000' }" 2^>nul') do (
    echo %%H
)
exit /b 0

:wait_url
set "_URL=%~1"
set "_MAX=%~2"
set "_NAME=%~3"
set /a "_TRIES=0"
set "_HAS_CURL=0"
where curl.exe >nul 2>&1
if not errorlevel 1 set "_HAS_CURL=1"

:wait_loop
set /a "_TRIES+=1"
if "%_HAS_CURL%"=="1" (
    curl.exe -sf --max-time 2 "%_URL%" >nul 2>&1
) else (
    powershell -NoProfile -ExecutionPolicy Bypass -Command "try { $r = Invoke-WebRequest -UseBasicParsing -Uri '%_URL%' -TimeoutSec 2; if ($r.StatusCode -ge 200 -and $r.StatusCode -lt 400) { exit 0 } else { exit 1 } } catch { exit 1 }" >nul 2>&1
)
if not errorlevel 1 exit /b 0
if %_TRIES% GEQ %_MAX% exit /b 1
ping -n 2 127.0.0.1 >nul
goto :wait_loop

:print_banner
echo ==========================================================
echo    %C_CYAN%Urban Heat Island (UHI) Intelligence v2.0%C_RESET% - %~1
echo ==========================================================
echo.
exit /b 0

:show_help
call :print_banner "Usage and Commands"
echo   run.bat                         Open interactive Control Console (Start/Stop/Status/Test)
echo   run.bat start [options]         Start Backend (:5000) and Frontend (:5173)
echo   run.bat stop [--no-pause]       Stop all running UrbanHeat servers ^& console windows
echo   run.bat toggle [options]        Auto-start if stopped, or stop if running
echo   run.bat restart [options]       Stop running servers, then start fresh
echo   run.bat status [--no-pause]     Show Backend/Frontend port status ^& live /api/health
echo   run.bat test [--no-pause]       Run full Backend pytest ^& Frontend lint/Vitest suite
echo   run.bat install [--no-pause]    Sync/reinstall Python ^& npm dependencies
echo.
echo   Options:
echo     --no-browser    Do not open http://localhost:5173 automatically after start
echo     --no-pause      Exit without waiting for a keypress
echo     --reload        Enable Uvicorn --reload auto-restart on backend code changes
echo     --force-install Force reinstalling pip ^& npm packages before running
echo.
exit /b 0

:fail
echo.
echo %C_RED%[FAILED]%C_RESET% Operation aborted due to an error above.
if "%NO_PAUSE%"=="0" pause
exit /b 1
