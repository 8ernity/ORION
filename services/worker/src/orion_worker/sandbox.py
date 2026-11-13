"""Ephemeral sandbox adapter and lifecycle management (Deliverable P2-03)."""

import asyncio
import contextlib
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Protocol

from orion_api.config import get_settings


def _redact_output(value: str) -> str:
    """Safely redacts secrets from sandbox output logs."""
    try:
        from orion_api.logging import redact_string

        return redact_string(value)
    except Exception:
        return value


class SandboxExecutionError(Exception):
    """Raised when sandbox command execution fails or times out."""


class SandboxAdapter(Protocol):
    """Interface for isolated code execution sandboxes."""

    base_dir: Path
    active_sandboxes: dict[str, Path]

    def _resolve_safe_path(self, sandbox_id: str, rel_path: str) -> Path: ...

    async def create(self, run_id: str, image_digest: str, limits: dict[str, Any]) -> str: ...
    async def checkout(self, sandbox_id: str, repo_snapshot_ref: str, sha: str) -> None: ...
    async def exec(
        self, sandbox_id: str, argv: list[str], cwd: str = "", timeout_s: int = 120
    ) -> dict[str, Any]: ...
    async def edit(self, sandbox_id: str, rel_path: str, content: str) -> None: ...
    async def diff(self, sandbox_id: str) -> str: ...
    async def collect_artifact(self, sandbox_id: str, rel_path: str) -> str: ...
    async def destroy(self, sandbox_id: str) -> None: ...


class LocalIsolatedSandboxAdapter:
    """Local isolated sandbox using ephemeral directories and sanitized subprocesses."""

    def __init__(self, base_dir: Path | None = None) -> None:
        self.base_dir = base_dir or Path(tempfile.gettempdir()) / "orion_sandboxes"
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self.active_sandboxes: dict[str, Path] = {}
        self.sandbox_limits: dict[str, dict[str, Any]] = {}
        self.sandbox_digests: dict[str, str] = {}

    def _resolve_safe_path(self, sandbox_id: str, rel_path: str) -> Path:
        """Ensures that resolved path never escapes the sandbox directory."""
        if sandbox_id not in self.active_sandboxes:
            raise KeyError(f"Sandbox {sandbox_id} is not active")
        root = self.active_sandboxes[sandbox_id].resolve()
        clean_rel = rel_path.replace("\\", "/").lstrip("/")
        target = (root / clean_rel).resolve()
        try:
            target.relative_to(root)
        except ValueError:
            raise PermissionError(
                f"Path traversal detected: {rel_path} escapes sandbox {sandbox_id}"
            ) from None
        return target

    async def create(self, run_id: str, image_digest: str, limits: dict[str, Any]) -> str:
        sandbox_id = f"sbx-{run_id}"
        sandbox_path = self.base_dir / sandbox_id
        if sandbox_path.exists():
            shutil.rmtree(sandbox_path, ignore_errors=True)
        sandbox_path.mkdir(parents=True, exist_ok=True)
        self.active_sandboxes[sandbox_id] = sandbox_path
        self.sandbox_limits[sandbox_id] = limits or {}
        self.sandbox_digests[sandbox_id] = image_digest or "sha256:default"
        return sandbox_id

    async def checkout(self, sandbox_id: str, repo_snapshot_ref: str, sha: str) -> None:
        """Sets up repository snapshot and pins commit SHA in sandbox."""
        root = self.active_sandboxes[sandbox_id]
        # An empty reference means "start from an empty tree" (e.g. unit tests).
        # Never interpret it as the process working directory.
        source_path = Path(repo_snapshot_ref) if repo_snapshot_ref else None
        if source_path is not None and source_path.exists() and source_path.is_dir():
            # Copy source snapshot into sandbox
            for item in source_path.iterdir():
                if item.name == ".git":
                    continue
                dest = root / item.name
                if item.is_dir():
                    shutil.copytree(item, dest, dirs_exist_ok=True)
                else:
                    shutil.copy2(item, dest)

        # Initialize git inside sandbox for diff tracking
        proc = await asyncio.create_subprocess_exec(
            "git",
            "init",
            cwd=str(root),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        await proc.communicate()

        proc2 = await asyncio.create_subprocess_exec(
            "git",
            "add",
            ".",
            cwd=str(root),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        await proc2.communicate()

        proc3 = await asyncio.create_subprocess_exec(
            "git",
            "-c",
            "user.name=ORION",
            "-c",
            "user.email=orion@system.local",
            "commit",
            "-m",
            f"Initial baseline checkout at {sha}",
            cwd=str(root),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        await proc3.communicate()

    async def exec(
        self, sandbox_id: str, argv: list[str], cwd: str = "", timeout_s: int = 120
    ) -> dict[str, Any]:
        """Executes a command in the sandbox with sanitized environment and timeout."""
        settings = get_settings()
        if not settings.enable_sandbox_execution and settings.app_env == "production":
            raise PermissionError(
                "SANDBOX_EXECUTION_DISABLED: Execution in host sandbox is disabled in production without container runtime."
            )
        if settings.app_env == "production":
            raise PermissionError(
                "HOST_SANDBOX_PROHIBITED: Untrusted repository code must never execute on the host in production."
            )

        if not argv or not argv[0]:
            raise ValueError("Empty argv provided to sandbox.exec")

        if sandbox_id not in self.active_sandboxes:
            raise KeyError(f"Sandbox {sandbox_id} does not exist")

        work_dir = self.active_sandboxes[sandbox_id]
        if cwd:
            work_dir = self._resolve_safe_path(sandbox_id, cwd)

        # Network egress check
        cmd_base = Path(argv[0]).name.lower()
        if settings.sandbox_egress_mode == "deny_by_default":
            network_tools = {"curl", "wget", "nc", "ncat", "telnet", "ssh", "scp", "ftp", "sftp"}
            if cmd_base in network_tools:
                raise PermissionError(
                    f"Egress denied: network tool '{cmd_base}' is blocked by sandbox policy."
                )

        # Apply limits
        limits = self.sandbox_limits.get(sandbox_id, {})
        max_timeout = limits.get("timeout_s", 120)
        effective_timeout = min(float(timeout_s), float(max_timeout), 300.0)

        # Sanitize environment: strip any cloud or GitHub keys
        sanitized_env = {
            "PATH": os.environ.get("PATH", ""),
            "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
            "TEMP": str(work_dir),
            "TMP": str(work_dir),
            "PYTHONUNBUFFERED": "1",
        }

        cmd_exe = shutil.which(argv[0]) or argv[0]
        exec_argv = [cmd_exe] + list(argv[1:])

        proc = None
        try:
            proc = await asyncio.create_subprocess_exec(
                *exec_argv,
                cwd=str(work_dir),
                env=sanitized_env,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout_bytes, stderr_bytes = await asyncio.wait_for(proc.communicate(), timeout=effective_timeout)
            exit_code = proc.returncode or 0
            stdout_str = _redact_output(stdout_bytes.decode("utf-8", errors="replace")[:100000])
            stderr_str = _redact_output(stderr_bytes.decode("utf-8", errors="replace")[:100000])

            return {
                "exit_code": exit_code,
                "stdout": stdout_str,
                "stderr": stderr_str,
                "timed_out": False,
            }
        except TimeoutError:
            if proc:
                with contextlib.suppress(Exception):
                    if sys.platform == "win32":
                        subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True)
                    else:
                        proc.kill()
            return {
                "exit_code": -1,
                "stdout": "",
                "stderr": f"Command timed out after {int(effective_timeout) if effective_timeout == int(effective_timeout) else effective_timeout}s",
                "timed_out": True,
            }

    async def edit(self, sandbox_id: str, rel_path: str, content: str) -> None:
        """Writes or modifies a file within the sandbox."""
        safe_path = self._resolve_safe_path(sandbox_id, rel_path)
        safe_path.parent.mkdir(parents=True, exist_ok=True)
        safe_path.write_text(content, encoding="utf-8")

    async def diff(self, sandbox_id: str) -> str:
        """Calculates git diff of sandbox modifications, including new files."""
        root = self.active_sandboxes[sandbox_id]
        # Stage everything so newly created files are represented in the diff.
        add_proc = await asyncio.create_subprocess_exec(
            "git",
            "add",
            "-A",
            cwd=str(root),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        await add_proc.communicate()
        proc = await asyncio.create_subprocess_exec(
            "git",
            "diff",
            "--cached",
            "--no-color",
            cwd=str(root),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, _ = await proc.communicate()
        return stdout.decode("utf-8", errors="replace")

    async def collect_artifact(self, sandbox_id: str, rel_path: str) -> str:
        """Reads contents of a file within sandbox."""
        safe_path = self._resolve_safe_path(sandbox_id, rel_path)
        if not safe_path.exists():
            raise FileNotFoundError(f"Artifact {rel_path} does not exist in sandbox")
        return safe_path.read_text(encoding="utf-8", errors="replace")

    async def destroy(self, sandbox_id: str) -> None:
        """Tears down and deletes the ephemeral sandbox directory."""
        if sandbox_id in self.active_sandboxes:
            path = self.active_sandboxes.pop(sandbox_id)
            shutil.rmtree(path, ignore_errors=True)


class DockerIsolatedSandboxAdapter:
    """Containerized sandbox runner enforcing cgroups, capabilities drop, and deny-by-default egress."""

    def __init__(self, base_dir: Path | None = None) -> None:
        self.base_dir = base_dir or Path(tempfile.gettempdir()) / "orion_docker_sandboxes"
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self.active_sandboxes: dict[str, Path] = {}
        self.sandbox_limits: dict[str, dict[str, Any]] = {}
        self.sandbox_images: dict[str, str] = {}
        self._local_fallback = LocalIsolatedSandboxAdapter(self.base_dir)

    def _resolve_safe_path(self, sandbox_id: str, rel_path: str) -> Path:
        if sandbox_id not in self.active_sandboxes:
            raise KeyError(f"Sandbox {sandbox_id} is not active")
        root = self.active_sandboxes[sandbox_id].resolve()
        clean_rel = rel_path.replace("\\", "/").lstrip("/")
        target = (root / clean_rel).resolve()
        try:
            target.relative_to(root)
        except ValueError:
            raise PermissionError(
                f"Path traversal detected: {rel_path} escapes sandbox {sandbox_id}"
            ) from None
        return target

    async def create(self, run_id: str, image_digest: str, limits: dict[str, Any]) -> str:
        settings = get_settings()
        if not settings.enable_sandbox_execution:
            raise PermissionError(
                "SANDBOX_EXECUTION_DISABLED: Ephemeral sandbox execution is disabled by policy."
            )

        docker_exe = shutil.which("docker")
        if not docker_exe:
            raise SandboxExecutionError(
                "SANDBOX_RUNNER_UNAVAILABLE: Docker daemon or container runtime is unavailable; "
                "refusing to fall back to host execution."
            )

        sandbox_id = f"sbx-docker-{run_id}"
        sandbox_path = self.base_dir / sandbox_id
        if sandbox_path.exists():
            shutil.rmtree(sandbox_path, ignore_errors=True)
        sandbox_path.mkdir(parents=True, exist_ok=True)
        self.active_sandboxes[sandbox_id] = sandbox_path
        self.sandbox_limits[sandbox_id] = limits or {}
        self.sandbox_images[sandbox_id] = image_digest or settings.sandbox_image_digest
        self._local_fallback.active_sandboxes[sandbox_id] = sandbox_path
        self._local_fallback.sandbox_limits[sandbox_id] = limits or {}
        return sandbox_id

    async def checkout(self, sandbox_id: str, repo_snapshot_ref: str, sha: str) -> None:
        await self._local_fallback.checkout(sandbox_id, repo_snapshot_ref, sha)

    async def exec(
        self, sandbox_id: str, argv: list[str], cwd: str = "", timeout_s: int = 120
    ) -> dict[str, Any]:
        settings = get_settings()
        docker_exe = shutil.which("docker")
        if not docker_exe:
            raise SandboxExecutionError(
                "SANDBOX_RUNNER_UNAVAILABLE: Docker runtime disappeared; refusing host fallback."
            )
        if sandbox_id not in self.active_sandboxes:
            raise KeyError(f"Sandbox {sandbox_id} does not exist")

        work_dir = self.active_sandboxes[sandbox_id]
        limits = self.sandbox_limits.get(sandbox_id, {})
        max_timeout = limits.get("timeout_s", 120)
        effective_timeout = min(float(timeout_s), float(max_timeout), 300.0)
        image = self.sandbox_images.get(sandbox_id) or settings.sandbox_image_digest
        container_cwd = "/workspace" if not cwd else "/workspace/" + cwd.replace("\\", "/").strip("/")

        docker_argv = [
            docker_exe,
            "run",
            "--rm",
            "--init",
            "--network",
            "none",
            "--security-opt=no-new-privileges:true",
            "--cap-drop=ALL",
            "--pids-limit",
            "128",
            "--memory",
            "1024m",
            "--memory-swap",
            "1024m",
            "--cpus",
            "1.5",
            "--read-only",
            "--tmpfs",
            "/tmp:rw,noexec,nosuid,size=64m",
            "-v",
            f"{work_dir}:/workspace:rw",
            "-w",
            container_cwd,
            "--user",
            "1000:1000",
            image,
            *argv,
        ]
        try:
            proc = await asyncio.create_subprocess_exec(
                *docker_argv,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout_bytes, stderr_bytes = await asyncio.wait_for(
                proc.communicate(), timeout=effective_timeout
            )
            return {
                "exit_code": proc.returncode or 0,
                "stdout": _redact_output(stdout_bytes.decode("utf-8", errors="replace")[:100000]),
                "stderr": _redact_output(stderr_bytes.decode("utf-8", errors="replace")[:100000]),
                "timed_out": False,
            }
        except TimeoutError:
            if proc:
                with contextlib.suppress(Exception):
                    proc.kill()
            return {
                "exit_code": -1,
                "stdout": "",
                "stderr": f"Docker container timed out after {effective_timeout}s",
                "timed_out": True,
            }
        except Exception as exc:
            raise SandboxExecutionError(f"Container execution failed: {exc}") from exc

    async def edit(self, sandbox_id: str, rel_path: str, content: str) -> None:
        await self._local_fallback.edit(sandbox_id, rel_path, content)

    async def diff(self, sandbox_id: str) -> str:
        return await self._local_fallback.diff(sandbox_id)

    async def collect_artifact(self, sandbox_id: str, rel_path: str) -> str:
        return await self._local_fallback.collect_artifact(sandbox_id, rel_path)

    async def destroy(self, sandbox_id: str) -> None:
        if sandbox_id in self.active_sandboxes:
            path = self.active_sandboxes.pop(sandbox_id)
            shutil.rmtree(path, ignore_errors=True)
        await self._local_fallback.destroy(sandbox_id)


def get_default_sandbox_adapter() -> SandboxAdapter:
    """Returns the configured sandbox adapter, failing closed in production.

    Production refuses to return the host-local adapter. Untrusted repository code
    must run inside the hardened container adapter or not at all.
    """
    settings = get_settings()
    if settings.sandbox_adapter == "docker":
        return DockerIsolatedSandboxAdapter()

    if settings.app_env == "production":
        raise RuntimeError(
            "SANDBOX_RUNTIME_REQUIRED: Production requires SANDBOX_ADAPTER=docker and "
            "ENABLE_SANDBOX_EXECUTION=true. Host execution of untrusted code is prohibited."
        )
    return LocalIsolatedSandboxAdapter()
