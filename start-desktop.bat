@echo off
setlocal
cd /d "%~dp0"

title ORION Desktop App Launcher

echo =====================================================================
echo       ORION - Autonomous Security Monitoring Desktop App
echo =====================================================================
echo.

:: 1. Start monitoring services or fall back to embedded worker mode
set "UV_RUN=uv run"
if exist ".venv\Scripts\python.exe" (
    set "UV_RUN=uv run --no-sync"
)
set "USE_EMBEDDED_WORKER=false"
echo [*] Starting ORION monitoring services...
call %UV_RUN% python scripts/start_monitoring.py
if errorlevel 1 (
    echo   [INFO] Redis/Celery unavailable; falling back to embedded worker mode.
    set "USE_EMBEDDED_WORKER=true"
)

:: 2. Check if backend API server is running
echo [*] Resolving ORION API Server port...
for /f "tokens=1,2 delims=:" %%a in ('%UV_RUN% python scripts/detect_ports.py --api-only') do (
    set "ORION_API_PORT=%%a"
    set "API_STATUS=%%b"
)

echo [*] Checking ORION API Server on http://127.0.0.1:%ORION_API_PORT% ...
if "%API_STATUS%"=="active" (
    echo   [+] ORION API Server is active on http://127.0.0.1:%ORION_API_PORT%.
) else (
    echo   [*] Launching ORION API Server on http://127.0.0.1:%ORION_API_PORT%...
    if "%USE_EMBEDDED_WORKER%"=="true" (
        start "ORION API Server" cmd /k "title ORION API Server && set ORION_EMBEDDED_WORKER=true&& %UV_RUN% uvicorn orion_api.main:app --host 127.0.0.1 --port %ORION_API_PORT%"
    ) else (
        start "ORION API Server" cmd /k "title ORION API Server && %UV_RUN% uvicorn orion_api.main:app --host 127.0.0.1 --port %ORION_API_PORT%"
    )
    echo   [*] Waiting for API Server to become ready...
    powershell -NoProfile -Command "for ($i=0; $i -lt 20; $i++) { try { $r = Invoke-WebRequest -Uri 'http://127.0.0.1:%ORION_API_PORT%/health/live' -UseBasicParsing -TimeoutSec 1; if ($r.StatusCode -eq 200) { break } } catch { Start-Sleep -Seconds 1 } }"
)

:: 3. Launch the desktop executable

set "EXE_PATH=apps\desktop\src-tauri\target\release\orion-desktop.exe"
if not exist "%EXE_PATH%" (
    set "EXE_PATH=orion-desktop.exe"
)
if not exist "%EXE_PATH%" (
    set "EXE_PATH=apps\desktop\src-tauri\target\debug\orion-desktop.exe"
)

if exist "%EXE_PATH%" (
    echo.
    echo [+] Launching ORION Desktop Application...
    start "" "%EXE_PATH%"
    echo.
    echo =====================================================================
    echo   ORION Desktop App is running!
    echo   - Executable: %EXE_PATH%
    echo   - Connected API: http://127.0.0.1:%ORION_API_PORT%
    echo =====================================================================
    timeout /t 3 /nobreak >nul
    exit /b 0
) else (
    echo [ERROR] Could not find orion-desktop.exe.
    echo Please build it first with: npm run desktop:build ^&^& cargo build --release --manifest-path apps\desktop\src-tauri\Cargo.toml --features custom-protocol
    pause
    exit /b 1
)
