@echo off
setlocal

title ORION Control Plane and Dashboard Launcher

echo =====================================================================
echo       ORION - Orchestrated Repository Intelligence and Operations
echo                       Autonomous Engineering Agent
echo =====================================================================
echo.

:: 1. Verify uv installation
where uv >nul 2>&1
if errorlevel 1 (
    echo [ERROR] 'uv' is not found in PATH. Please install uv.
    pause
    exit /b 1
)

:: 2. Verify Node.js / npm installation
where npm >nul 2>&1
if errorlevel 1 (
    echo [ERROR] 'npm' is not found in PATH. Please install Node.js v18 or newer.
    pause
    exit /b 1
)

echo [*] Checking dependencies...
if not exist ".venv" (
    echo [*] Syncing Python dependencies with uv...
    call uv sync
)

if not exist "apps\web\node_modules" (
    echo [*] Installing frontend dependencies in apps\web...
    pushd apps\web
    call npm install
    popd
)

echo.
echo [*] Initializing local database schema...
call uv run python -c "import asyncio; from orion_api.db.session import init_db; asyncio.run(init_db()); print('  -> Database schema verified (orion.db)')"

echo.
echo [*] Launching ORION API Server on http://localhost:8000 ...
start "ORION API Server" cmd /k "title ORION API Server && uv run uvicorn orion_api.main:app --host 0.0.0.0 --port 8000 --reload"

echo [*] Launching ORION Web Dashboard on http://localhost:3000 ...
start "ORION Web Dashboard" cmd /k "title ORION Web Dashboard && cd apps\web && npm run dev"

echo.
echo =====================================================================
echo   ORION is now running!
echo =====================================================================
echo   - Web Dashboard:     http://localhost:3000
echo   - API Health:        http://localhost:8000/health/live
echo   - API Swagger Docs:  http://localhost:8000/docs
echo.
echo   Useful Commands in another terminal:
echo   - uv run orion status
echo   - uv run orion tasks list
echo   - uv run orion scan .
echo   - uv run python scripts/demo_webhook_ingest.py
echo.
echo   To stop, simply close the opened terminal windows.
echo =====================================================================
echo.

:: Wait 2 seconds and open browser
ping 127.0.0.1 -n 3 >nul
start http://localhost:3000
