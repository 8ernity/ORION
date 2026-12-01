# ORION Interactive PTY Terminal Architecture

## Overview

ORION replaces one-shot simulated terminal output with persistent interactive shell/PTY sessions isolated inside workspace sandboxes, backed by [terminal_service.py](file:///D:/Projects/ORION/services/api/src/orion_api/services/terminal_service.py) and WebSocket routes in [workspaces.py](file:///D:/Projects/ORION/services/api/src/orion_api/routes/workspaces.py).

## Transport & Authentication Flow

```text
1. Client POST /api/v1/workspaces/{id}/terminal/sessions
     -> Verifies workspace role >= MAINTAINER, non-read-only session mode, active sandbox policy
     -> Spawns isolated PTY / shell handle inside sandbox root
     -> Records TerminalSessionRecord in database (max 5 active sessions/user)
2. Client POST /api/v1/workspaces/{id}/terminal/sessions/{terminal_id}/ticket
     -> Verifies workspace & user ownership of terminal_id
     -> Issues short-lived (60s), single-use HMAC-SHA256 signed ticket with unique jti
3. Client connects WS /api/v1/workspaces/{id}/terminal/ws?ticket=...
     -> Checks Origin header against settings.allowed_origins / localhost / tauri.localhost
     -> Atomically consumes single-use ticket (replay attempts close with 4001)
     -> Replays bounded scrollback ring buffer (64 KiB) and streams bidirectional JSON frames:
        - Client -> Server: input, resize (cols/rows), interrupt, ping
        - Server -> Client: status, output, exit, pong
```

## Execution Backends & Fail-Closed Security

- **Docker Isolated Mode (`DockerIsolatedSandboxAdapter`):** Runs `/bin/sh -i` inside an ephemeral container (`--network none`, `--cap-drop=ALL`, `--security-opt=no-new-privileges:true`, `--pids-limit 64`, `--memory 512m`) mounting only the session sandbox directory at `/workspace`.
- **POSIX Local Isolated Mode (dev/test):** Allocates real OS pseudo-terminals via `pty.openpty()` with `TIOCSWINSZ` resize and process-group `SIGINT` support.
- **Windows Isolated Mode (dev/test):** Launches a dedicated hidden interactive PowerShell REPL loop (`CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP`) inside the sandbox directory with sanitized environment variables (stripping cloud, API, database, and GitHub secrets) so `cd`, environment variables, and streamed command output persist across commands.
- **Fail-Closed Policy:** When `ENABLE_SANDBOX_EXECUTION=false`, Docker is unavailable in container mode, or `APP_ENV=production` lacks Docker isolation, `GET /{id}/runtime` reports `terminal_available: false`, `POST /terminal/sessions` returns HTTP `503 EXECUTION_UNAVAILABLE`, and the UI displays an explicit `Execution Unavailable` notice.
