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
call uv run python -c "from orion_api.config import get_settings; from redis import Redis; broker = Redis.from_url(get_settings().redis_url, socket_connect_timeout=2, socket_timeout=2); raise SystemExit(0 if broker.ping() else 1)" 2>nul
if errorlevel 1 (
    echo   [INFO] The configured Redis broker did not answer PING.
    echo          Monitoring jobs will wait. After Redis is available, relaunch ORION to start the worker and scheduler.
) else (
    echo   [+] Redis detected! Launching Celery background worker...
    start "ORION Celery Worker" cmd /k "title ORION Celery Worker && uv run celery -A orion_worker.tasks worker --loglevel=INFO -P solo"
    start "ORION Outbox Scheduler" cmd /k "title ORION Outbox Scheduler && uv run celery -A orion_worker.tasks beat --loglevel=INFO"
)

echo.
echo [*] Resolving ORION service ports...
for /f "tokens=1-4 delims=:" %%a in ('uv run python scripts/detect_ports.py') do (
    set "ORION_API_PORT=%%a"
    set "API_STATUS=%%b"
    set "ORION_PORT=%%c"
    set "PORT_STATUS=%%d"
)

echo.
echo [*] Checking ORION API Server on http://127.0.0.1:%ORION_API_PORT% ...
if "%API_STATUS%"=="active" (
    echo   [+] ORION API Server is already active on http://127.0.0.1:%ORION_API_PORT%.
) else (
    if not "%ORION_API_PORT%"=="8000" (
        echo   [!] Port 8000 is occupied by another application.
        echo   [*] Launching ORION API Server on http://127.0.0.1:%ORION_API_PORT% instead...
    ) else (
        echo   [*] Launching ORION API Server on http://127.0.0.1:%ORION_API_PORT%...
    )
    start "ORION API Server" cmd /k "title ORION API Server && uv run uvicorn orion_api.main:app --host 127.0.0.1 --port %ORION_API_PORT% --reload"
)

echo.
echo [*] Checking ORION Web Dashboard on http://localhost:%ORION_PORT% ...
if "%PORT_STATUS%"=="active" (
    echo   [+] ORION Web Dashboard is already active on http://localhost:%ORION_PORT%.
) else (
    if "%PORT_STATUS%"=="conflict" (
        echo   [!] Port 3000 is in use by another application.
        echo   [*] Launching ORION Web Dashboard on http://localhost:%ORION_PORT% instead...
    ) else (
        echo   [*] Launching ORION Web Dashboard on http://localhost:%ORION_PORT%...
    )
    start "ORION Web Dashboard" cmd /k "title ORION Web Dashboard && cd apps\web && set NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:%ORION_API_PORT%&& set BACKEND_INTERNAL_URL=http://127.0.0.1:%ORION_API_PORT%&& npm run dev -- -p %ORION_PORT%"
)

echo.
echo =====================================================================
echo   ORION is now running!
echo =====================================================================
echo   - Web Dashboard:     http://localhost:%ORION_PORT%
echo   - Desktop App:       Run .\start-desktop.bat
echo   - API Health:        http://127.0.0.1:%ORION_API_PORT%/health/live
echo   - API Swagger Docs:  http://127.0.0.1:%ORION_API_PORT%/docs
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

:: Wait for API Server to become ready
echo [*] Waiting for API Server to become ready on http://127.0.0.1:%ORION_API_PORT% ...
powershell -NoProfile -Command "$ready = $false; for ($i=0; $i -lt 20; $i++) { try { $res = Invoke-WebRequest -Uri 'http://127.0.0.1:%ORION_API_PORT%/health/live' -UseBasicParsing -TimeoutSec 1; if ($res.StatusCode -eq 200) { $ready = $true; break } } catch { Start-Sleep -Seconds 1 } }; if ($ready) { Write-Host '  [+] API Server is ready!' } else { Write-Host '  [!] API Server starting up...' }"

:: Wait for Web Dashboard to be ready before opening browser
echo [*] Waiting for Web Dashboard to compile and become ready on http://localhost:%ORION_PORT% ...
powershell -NoProfile -Command "$ready = $false; for ($i=0; $i -lt 45; $i++) { try { $res = Invoke-WebRequest -Uri 'http://localhost:%ORION_PORT%' -UseBasicParsing -TimeoutSec 2; if ($res.StatusCode -eq 200) { $ready = $true; break } } catch { Start-Sleep -Seconds 1 } }; if ($ready) { Write-Host '  [+] Web Dashboard is compiled and ready!' } else { Write-Host '  [!] Server taking longer to compile; opening browser...' }"
start http://localhost:%ORION_PORT%
exit /b 0

:failed
echo [ERROR] ORION startup failed. Resolve the error above before launching services.
exit /b 1
