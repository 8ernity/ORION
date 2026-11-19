@echo off
setlocal
cd /d "%~dp0"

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
    echo [ERROR] 'npm' is not found in PATH. Please install Node.js v20.9 or newer.
    pause
    exit /b 1
)

echo [*] Checking dependencies...
call uv sync --frozen --extra dev
if errorlevel 1 goto :failed

if not exist "apps\web\node_modules" (
    echo [*] Installing frontend dependencies in apps\web...
    pushd apps\web
    call npm ci
    if errorlevel 1 goto :failed
    popd
)

echo.
echo [*] Initializing local database schema...
call uv run alembic upgrade head
if errorlevel 1 goto :failed

echo.
echo [*] Checking Redis and Celery broker status...
call uv run python -c "import socket; s = socket.socket(); s.settimeout(1); res = s.connect_ex(('127.0.0.1', 6379)); s.close(); exit(0 if res == 0 else 1)"
if errorlevel 1 (
    echo   [INFO] Redis is not running on localhost:6379.
    echo          Background task queuing via Celery will be inactive until Redis is started.
    echo          To enable: run 'docker run -p 6379:6379 redis:7-alpine' or use Docker Compose.
) else (
    echo   [+] Redis detected! Launching Celery background worker...
    start "ORION Celery Worker" cmd /k "title ORION Celery Worker && uv run celery -A orion_worker.tasks worker --loglevel=INFO -P solo"
    start "ORION Outbox Scheduler" cmd /k "title ORION Outbox Scheduler && uv run celery -A orion_worker.tasks beat --loglevel=INFO"
)

echo.
echo [*] Checking ORION API Server on http://127.0.0.1:8000 ...
call uv run python -c "import socket; s = socket.socket(); s.settimeout(1); res = s.connect_ex(('127.0.0.1', 8000)); s.close(); exit(0 if res == 0 else 1)"
if errorlevel 1 (
    echo   [*] Launching ORION API Server...
    start "ORION API Server" cmd /k "title ORION API Server && uv run uvicorn orion_api.main:app --host 127.0.0.1 --port 8000 --reload"
) else (
    echo   [+] ORION API Server is already active on http://127.0.0.1:8000.
)

echo.
echo [*] Checking ORION Web Dashboard on http://localhost:3000 ...
call uv run python -c "import socket; s = socket.socket(); s.settimeout(1); res = s.connect_ex(('127.0.0.1', 3000)); s.close(); exit(0 if res == 0 else 1)"
if errorlevel 1 (
    echo   [*] Launching ORION Web Dashboard...
    start "ORION Web Dashboard" cmd /k "title ORION Web Dashboard && cd apps\web && npm run dev"
) else (
    echo   [+] ORION Web Dashboard is already active on http://localhost:3000.
)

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

:: Wait for Web Dashboard to be ready before opening browser
echo [*] Waiting for Web Dashboard to compile and become ready on http://localhost:3000 ...
powershell -NoProfile -Command "$ready = $false; for ($i=0; $i -lt 45; $i++) { try { $res = Invoke-WebRequest -Uri 'http://localhost:3000' -UseBasicParsing -TimeoutSec 2; if ($res.StatusCode -eq 200) { $ready = $true; break } } catch { Start-Sleep -Seconds 1 } }; if ($ready) { Write-Host '  [+] Web Dashboard is compiled and ready!' } else { Write-Host '  [!] Server taking longer to compile; opening browser...' }"
start http://localhost:3000
exit /b 0

:failed
echo [ERROR] ORION startup failed. Resolve the error above before launching services.
exit /b 1
