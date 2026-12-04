"""Persistent interactive PTY terminal manager with ticket-authenticated WebSocket transport."""

from __future__ import annotations

import asyncio
import base64
import contextlib
import hashlib
import hmac
import logging
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import time
from collections import deque
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from orion_api.config import get_settings
from orion_api.db.models import TerminalSessionRecord
from orion_worker.sandbox import DockerIsolatedSandboxAdapter, SandboxAdapter, validate_runner_image_digest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger("orion.terminal_service")

MAX_TERMINAL_SESSIONS_PER_USER = 5
MAX_SCROLLBACK_CHARS = 65536
TICKET_TTL_SECONDS = 60.0
DEFAULT_IDLE_TIMEOUT_SECONDS = 1800.0
_WIN_SUBPROCESS_KWARGS: dict[str, Any] = (
    {
        "creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)
        | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    }
    if sys.platform == "win32"
    else {}
)


class TerminalUnavailableError(Exception):
    """Raised when interactive execution is unavailable or prohibited by policy."""

    def __init__(self, message: str, code: str = "EXECUTION_UNAVAILABLE") -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _sanitized_shell_env(sandbox_root: Path) -> dict[str, str]:
    base_env: dict[str, str] = {
        "PATH": os.environ.get("PATH", "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"),
        "TERM": "xterm-256color",
        "COLORTERM": "truecolor",
        "HOME": str(sandbox_root),
        "TEMP": str(sandbox_root),
        "TMP": str(sandbox_root),
        "PYTHONUNBUFFERED": "1",
    }
    if sys.platform == "win32":
        for key in ("SYSTEMROOT", "COMSPEC", "WINDIR", "PATHEXT"):
            if key in os.environ:
                base_env[key] = os.environ[key]
    return base_env


@dataclass
class TicketPayload:
    jti: str
    terminal_id: str
    workspace_id: str
    user_id: str
    expires_at: float
    consumed: bool = False


class TerminalSessionHandle:
    """Manages one persistent interactive shell or PTY process inside an isolated sandbox."""

    def __init__(
        self,
        *,
        terminal_id: str,
        workspace_id: str,
        session_id: str,
        repo_id: str | None,
        user_id: str,
        sandbox_id: str,
        sandbox_root: Path,
        shell_name: str,
        cols: int = 120,
        rows: int = 32,
        mode: str = "local",
        docker_cmd: list[str] | None = None,
    ) -> None:
        self.terminal_id = terminal_id
        self.workspace_id = workspace_id
        self.session_id = session_id
        self.repo_id = repo_id
        self.user_id = user_id
        self.sandbox_id = sandbox_id
        self.sandbox_root = sandbox_root.resolve()
        self.shell_name = shell_name
        self.cols = cols
        self.rows = rows
        self.mode = mode  # "pty_unix" | "docker_exec" | "win_pipe"
        self.docker_cmd = docker_cmd

        self.status = "active"
        self.cwd = "."
        self.exit_code: int | None = None
        self.created_at = time.time()
        self.last_activity_at = time.time()

        self._scrollback: deque[str] = deque()
        self._scrollback_len = 0
        self._subscribers: set[asyncio.Queue[dict[str, Any]]] = set()

        self._proc: subprocess.Popen[bytes] | None = None
        self._master_fd: int | None = None
        self._reader_task: asyncio.Task[None] | None = None
        self._win_line_buffer: str = ""

    async def start(self) -> None:
        env = _sanitized_shell_env(self.sandbox_root)
        if sys.platform != "win32" and self.mode in ("pty_unix", "docker_exec"):
            import fcntl
            import pty
            import struct
            import termios

            master_fd, slave_fd = pty.openpty()
            winsize = struct.pack("HHHH", self.rows, self.cols, 0, 0)
            fcntl.ioctl(slave_fd, termios.TIOCSWINSZ, winsize)
            cmd = self.docker_cmd if (self.mode == "docker_exec" and self.docker_cmd) else [
                shutil.which("bash") or "/bin/sh",
                "-i",
            ]
            self._proc = subprocess.Popen(
                cmd,
                stdin=slave_fd,
                stdout=slave_fd,
                stderr=slave_fd,
                cwd=str(self.sandbox_root),
                env=env,
                start_new_session=True,
                close_fds=True,
            )
            os.close(slave_fd)
            os.set_blocking(master_fd, False)
            self._master_fd = master_fd
            self._reader_task = asyncio.create_task(self._read_posix_pty_loop())
            return

        if self.mode == "docker_exec" and self.docker_cmd:
            cmd = self.docker_cmd
        else:
            pwsh = shutil.which("powershell.exe") or shutil.which("pwsh")
            if pwsh:
                repl_script = (
                    '$ProgressPreference = "SilentlyContinue"; '
                    'while ($null -ne ($line = [Console]::In.ReadLine())) { '
                    '$t = $line.Trim(); '
                    'if ($t -eq "exit") { break }; '
                    'if ($t) { '
                    'try { '
                    'Invoke-Expression $line *>&1 | Out-String -Stream | ForEach-Object { [Console]::Out.WriteLine($_); [Console]::Out.Flush() } '
                    '} catch { [Console]::Out.WriteLine($_.Exception.Message); [Console]::Out.Flush() } '
                    '}; '
                    '[Console]::Out.Write("`r`nPS " + (Get-Location).Path + "> "); '
                    '[Console]::Out.Flush() '
                    '}'
                )
                encoded = base64.b64encode(repl_script.encode("utf-16-le")).decode("ascii")
                cmd = [pwsh, "-NoLogo", "-NoProfile", "-EncodedCommand", encoded]
            else:
                cmd = [os.environ.get("COMSPEC", "cmd.exe"), "/Q"]

        self._proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            cwd=str(self.sandbox_root),
            env=env,
            **_WIN_SUBPROCESS_KWARGS,
        )
        self._reader_task = asyncio.create_task(self._read_pipe_loop())
        self._append_output(f"\x1b[36mORION Sandbox Shell\x1b[0m ({self.sandbox_root.name})\r\nPS {self.sandbox_root}> ")

    def _append_output(self, text: str) -> None:
        if not text:
            return
        self.last_activity_at = time.time()
        self._scrollback.append(text)
        self._scrollback_len += len(text)
        while self._scrollback_len > MAX_SCROLLBACK_CHARS and self._scrollback:
            removed = self._scrollback.popleft()
            self._scrollback_len -= len(removed)
        event = {"type": "output", "data": text}
        for q in list(self._subscribers):
            q.put_nowait(event)

    def _emit_exit(self, code: int) -> None:
        self.status = "exited"
        self.exit_code = code
        event = {"type": "exit", "exit_code": code}
        for q in list(self._subscribers):
            q.put_nowait(event)

    def snapshot_scrollback(self) -> str:
        return "".join(self._scrollback)

    def subscribe(self) -> asyncio.Queue[dict[str, Any]]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self._subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue[dict[str, Any]]) -> None:
        self._subscribers.discard(q)

    async def _read_posix_pty_loop(self) -> None:
        assert self._master_fd is not None
        loop = asyncio.get_running_loop()
        fd = self._master_fd
        while True:
            try:
                data = await loop.run_in_executor(None, self._read_fd_chunk, fd)
                if data is None:
                    break
                if data:
                    self._append_output(data.decode("utf-8", errors="replace"))
                else:
                    await asyncio.sleep(0.01)
            except asyncio.CancelledError:
                break
            except OSError:
                break
        code = self._poll_returncode()
        self._emit_exit(code)

    @staticmethod
    def _read_fd_chunk(fd: int) -> bytes | None:
        import select as pyselect

        readable, _, _ = pyselect.select([fd], [], [], 0.1)
        if not readable:
            return b""
        try:
            chunk = os.read(fd, 4096)
            return chunk if chunk else None
        except BlockingIOError:
            return b""
        except OSError:
            return None

    async def _read_pipe_loop(self) -> None:
        assert self._proc is not None and self._proc.stdout is not None
        loop = asyncio.get_running_loop()
        stdout = self._proc.stdout
        read_fn = getattr(stdout, "read1", stdout.read)
        while True:
            try:
                chunk = await loop.run_in_executor(None, read_fn, 4096)
                if not chunk:
                    break
                text = chunk.decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\n", "\r\n")
                self._append_output(text)
            except asyncio.CancelledError:
                break
            except Exception:
                break
        code = self._poll_returncode()
        self._emit_exit(code)

    def _poll_returncode(self) -> int:
        if not self._proc:
            return 0
        rc = self._proc.poll()
        if rc is None:
            try:
                rc = self._proc.wait(timeout=0.5)
            except Exception:
                rc = 0
        return int(rc or 0)

    async def write_input(self, data: str) -> None:
        if self.status != "active" or not self._proc:
            return
        self.last_activity_at = time.time()
        if self._master_fd is not None:
            os.write(self._master_fd, data.encode("utf-8", errors="replace"))
            return
        if not self._proc.stdin:
            return

        # Windows/pipe interactive line discipline: echo typed keys & submit completed lines cleanly.
        if "\n" in data or "\r" in data:
            normalized = data.replace("\r\n", "\n").replace("\r", "\n")
            if self._win_line_buffer:
                combined = self._win_line_buffer + normalized
                self._win_line_buffer = ""
                if len(data) <= 2:
                    self._append_output("\r\n")
            else:
                combined = normalized
            if combined.endswith("\n"):
                self._proc.stdin.write(combined.encode("utf-8", errors="replace"))
                self._proc.stdin.flush()
            else:
                lines = combined.split("\n")
                ready = "\n".join(lines[:-1]) + "\n"
                self._win_line_buffer = lines[-1]
                self._proc.stdin.write(ready.encode("utf-8", errors="replace"))
                self._proc.stdin.flush()
        else:
            if data == "\x03":
                await self.interrupt()
                self._win_line_buffer = ""
                return
            if data in ("\x7f", "\b"):
                if self._win_line_buffer:
                    self._win_line_buffer = self._win_line_buffer[:-1]
                    self._append_output("\b \b")
                return
            self._win_line_buffer += data
            self._append_output(data)

    async def resize(self, cols: int, rows: int) -> None:
        self.cols = max(20, min(400, int(cols)))
        self.rows = max(5, min(120, int(rows)))
        if self._master_fd is not None and sys.platform != "win32":
            import fcntl
            import struct
            import termios

            winsize = struct.pack("HHHH", self.rows, self.cols, 0, 0)
            fcntl.ioctl(self._master_fd, termios.TIOCSWINSZ, winsize)

    async def interrupt(self) -> None:
        if not self._proc or self.status != "active":
            return
        self.last_activity_at = time.time()
        if self._master_fd is not None:
            os.write(self._master_fd, b"\x03")
            return
        if sys.platform == "win32":
            with contextlib.suppress(Exception):
                self._proc.send_signal(signal.CTRL_BREAK_EVENT)
            self._append_output("^C\r\n> ")
        else:
            with contextlib.suppress(Exception):
                os.killpg(os.getpgid(self._proc.pid), signal.SIGINT)

    async def close(self) -> None:
        if self._proc and self._proc.poll() is None:
            try:
                if sys.platform == "win32":
                    subprocess.run(
                        ["taskkill", "/F", "/T", "/PID", str(self._proc.pid)],
                        capture_output=True,
                        **_WIN_SUBPROCESS_KWARGS,
                    )
                else:
                    os.killpg(os.getpgid(self._proc.pid), signal.SIGTERM)
                    await asyncio.sleep(0.05)
                    if self._proc.poll() is None:
                        os.killpg(os.getpgid(self._proc.pid), signal.SIGKILL)
            except Exception:
                self._proc.kill()
        if self._proc and self._proc.stdin is not None:
            with contextlib.suppress(OSError):
                self._proc.stdin.close()
        if self._master_fd is not None:
            with contextlib.suppress(OSError):
                os.close(self._master_fd)
            self._master_fd = None
        if self._reader_task and not self._reader_task.done():
            self._reader_task.cancel()
        if self.status == "active":
            self._emit_exit(self._poll_returncode())


class TerminalService:
    """Orchestrates authorized sandbox PTY sessions and single-use WebSocket tickets."""

    def __init__(self) -> None:
        self._handles: dict[str, TerminalSessionHandle] = {}
        self._tickets: dict[str, TicketPayload] = {}

    def check_execution_policy(self, adapter: SandboxAdapter) -> tuple[bool, str]:
        settings = get_settings()
        if not settings.enable_sandbox_execution:
            return False, "Interactive terminal unavailable: sandbox execution is disabled by policy."
        if settings.app_env == "production" and not isinstance(adapter, DockerIsolatedSandboxAdapter):
            return False, "Interactive terminal unavailable in production without container sandbox."
        if (
            not isinstance(adapter, DockerIsolatedSandboxAdapter)
            and settings.app_env != "test"
            and not settings.sandbox_allow_local
        ):
            return False, "Execution Unavailable: enable Docker runtime or SANDBOX_ALLOW_LOCAL for local dev."
        if isinstance(adapter, DockerIsolatedSandboxAdapter) and not shutil.which("docker"):
            return False, "Execution Unavailable: Docker runtime is not installed or reachable."
        return True, ""

    async def create_session(
        self,
        db: AsyncSession,
        *,
        workspace_id: str,
        session_id: str,
        repo_id: str | None,
        user_id: str,
        sandbox_id: str,
        adapter: SandboxAdapter,
        cols: int = 120,
        rows: int = 32,
    ) -> TerminalSessionHandle:
        await self.reap_idle_sessions()

        allowed, reason = self.check_execution_policy(adapter)
        if not allowed:
            raise TerminalUnavailableError(reason)

        user_active = [
            h for h in self._handles.values() if h.user_id == user_id and h.status == "active"
        ]
        if len(user_active) >= MAX_TERMINAL_SESSIONS_PER_USER:
            raise TerminalUnavailableError(
                f"Maximum concurrent terminal sessions ({MAX_TERMINAL_SESSIONS_PER_USER}) reached.",
                code="TERMINAL_LIMIT_REACHED",
            )

        if sandbox_id not in adapter.active_sandboxes:
            raise TerminalUnavailableError("Sandbox workspace root is unavailable.", code="SANDBOX_UNAVAILABLE")

        sandbox_root = Path(adapter.active_sandboxes[sandbox_id])
        if not sandbox_root.is_dir():
            raise TerminalUnavailableError("Sandbox workspace directory does not exist.", code="SANDBOX_UNAVAILABLE")

        terminal_id = str(uuid4())
        settings = get_settings()
        docker_cmd: list[str] | None = None
        if isinstance(adapter, DockerIsolatedSandboxAdapter):
            docker_exe = shutil.which("docker")
            if not docker_exe:
                raise TerminalUnavailableError("Docker runtime unavailable.")
            image = validate_runner_image_digest(
                adapter.sandbox_images.get(sandbox_id) or settings.sandbox_image_digest
            )
            safe_name = "orion-pty-" + re.sub(r"[^A-Za-z0-9_.-]", "-", terminal_id)[:40]
            docker_cmd = [
                docker_exe,
                "run",
                "--rm",
                "-i",
                "--name",
                safe_name,
                "--network",
                "none",
                "--security-opt=no-new-privileges:true",
                "--cap-drop=ALL",
                "--pids-limit",
                "64",
                "--memory",
                "512m",
                "-v",
                f"{sandbox_root}:/workspace:rw",
                "-w",
                "/workspace",
                image,
                "/bin/sh",
                "-i",
            ]
            mode = "docker_exec"
            shell_name = "sh"
        elif sys.platform != "win32":
            mode = "pty_unix"
            shell_name = Path(shutil.which("bash") or "/bin/sh").name
        else:
            mode = "win_pipe"
            shell_name = "powershell" if (shutil.which("powershell.exe") or shutil.which("pwsh")) else "cmd"

        handle = TerminalSessionHandle(
            terminal_id=terminal_id,
            workspace_id=workspace_id,
            session_id=session_id,
            repo_id=repo_id,
            user_id=user_id,
            sandbox_id=sandbox_id,
            sandbox_root=sandbox_root,
            shell_name=shell_name,
            cols=cols,
            rows=rows,
            mode=mode,
            docker_cmd=docker_cmd,
        )
        await handle.start()
        self._handles[terminal_id] = handle

        db.add(
            TerminalSessionRecord(
                id=terminal_id,
                workspace_id=workspace_id,
                session_id=session_id,
                repo_id=repo_id,
                user_id=user_id,
                sandbox_id=sandbox_id,
                status="active",
                shell=shell_name,
                cwd=".",
                cols=cols,
                rows=rows,
            )
        )
        await db.commit()
        return handle

    def get_handle(self, terminal_id: str) -> TerminalSessionHandle | None:
        return self._handles.get(terminal_id)

    def list_for_workspace(self, workspace_id: str) -> list[TerminalSessionHandle]:
        return [h for h in self._handles.values() if h.workspace_id == workspace_id]

    def issue_ticket(self, *, terminal_id: str, workspace_id: str, user_id: str) -> str:
        settings = get_settings()
        jti = secrets.token_urlsafe(16)
        expires_at = time.time() + TICKET_TTL_SECONDS
        self._tickets[jti] = TicketPayload(
            jti=jti,
            terminal_id=terminal_id,
            workspace_id=workspace_id,
            user_id=user_id,
            expires_at=expires_at,
        )
        body = f"{jti}:{terminal_id}:{workspace_id}:{user_id}:{int(expires_at)}"
        sig = hmac.new(settings.session_secret.encode("utf-8"), body.encode("utf-8"), hashlib.sha256).hexdigest()
        token = base64.urlsafe_b64encode(f"{body}:{sig}".encode("utf-8")).decode("ascii")
        return token

    def consume_ticket(self, token: str, expected_workspace_id: str) -> TicketPayload | None:
        if not token:
            return None
        try:
            decoded = base64.urlsafe_b64decode(token.encode("ascii")).decode("utf-8")
            jti, terminal_id, workspace_id, user_id, exp_str, sig = decoded.split(":", 5)
            body = f"{jti}:{terminal_id}:{workspace_id}:{user_id}:{exp_str}"
            expected_sig = hmac.new(
                get_settings().session_secret.encode("utf-8"), body.encode("utf-8"), hashlib.sha256
            ).hexdigest()
            if not hmac.compare_digest(sig, expected_sig):
                return None
            if workspace_id != expected_workspace_id:
                return None
            if time.time() > float(exp_str):
                self._tickets.pop(jti, None)
                return None
            ticket = self._tickets.get(jti)
            if not ticket or ticket.consumed or ticket.terminal_id != terminal_id:
                return None
            ticket.consumed = True
            return ticket
        except Exception:
            return None

    async def close_session(self, terminal_id: str, db: AsyncSession | None = None) -> None:
        handle = self._handles.pop(terminal_id, None)
        if handle:
            await handle.close()
        if db is not None:
            rec = await db.scalar(
                select(TerminalSessionRecord).where(TerminalSessionRecord.id == terminal_id)
            )
            if rec:
                rec.status = "closed"
                rec.exit_code = handle.exit_code if handle else rec.exit_code
                rec.closed_at = datetime.utcnow()
                await db.commit()

    async def reap_idle_sessions(self, idle_seconds: float = DEFAULT_IDLE_TIMEOUT_SECONDS) -> int:
        now = time.time()
        stale = [
            tid
            for tid, h in self._handles.items()
            if (now - h.last_activity_at) > idle_seconds or (h.status == "exited" and (now - h.last_activity_at) > 300)
        ]
        for tid in stale:
            handle = self._handles.pop(tid, None)
            if handle:
                await handle.close()
        return len(stale)


_terminal_service: TerminalService | None = None


def get_terminal_service() -> TerminalService:
    global _terminal_service
    if _terminal_service is None:
        _terminal_service = TerminalService()
    return _terminal_service
