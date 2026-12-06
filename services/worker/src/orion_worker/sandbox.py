"""Ephemeral sandbox adapter and lifecycle management (Deliverable P2-03)."""

import asyncio
import contextlib
import logging
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Protocol

from orion_api.config import get_settings

logger = logging.getLogger(__name__)

_WIN_SUBPROCESS_KWARGS: dict[str, Any] = (
    {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)} if sys.platform == "win32" else {}
)


def _git_environment() -> dict[str, str]:
    """No ambient credentials, host hooks, templates, or global Git filters."""
    return {
        "PATH": os.environ.get("PATH", ""),
        "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_COUNT": "3",
        "GIT_CONFIG_KEY_0": "core.hooksPath",
        "GIT_CONFIG_VALUE_0": os.devnull,
        "GIT_CONFIG_KEY_1": "init.templateDir",
        "GIT_CONFIG_VALUE_1": "",
        "GIT_CONFIG_KEY_2": "core.longpaths",
        "GIT_CONFIG_VALUE_2": "true",
        "GIT_TERMINAL_PROMPT": "0",
    }


async def _bounded_communicate(proc: asyncio.subprocess.Process) -> tuple[bytes, bytes]:
    async def drain(stream: asyncio.StreamReader | None) -> bytes:
        if stream is None:
            return b""
        captured = bytearray()
        truncated = False
        while chunk := await stream.read(65536):
            remaining = max(0, 100000 - len(captured))
            captured.extend(chunk[:remaining])
            truncated = truncated or len(chunk) > remaining
        return bytes(captured) + (b"\n[OUTPUT_TRUNCATED]" if truncated else b"")

    stdout, stderr, _ = await asyncio.gather(drain(proc.stdout), drain(proc.stderr), proc.wait())
    return stdout, stderr


async def _safe_run_subprocess(
    *cmd: str,
    cwd: str | None = None,
    env: dict[str, str] | None = None,
    timeout: float | None = None,
) -> tuple[int, bytes, bytes]:
    """Execute a subprocess safely across all event loops (including Windows SelectorEventLoop)."""
    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            cwd=cwd,
            env=env,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            **_WIN_SUBPROCESS_KWARGS,
        )
        if timeout is not None:
            stdout, stderr = await asyncio.wait_for(_bounded_communicate(proc), timeout=timeout)
        else:
            stdout, stderr = await proc.communicate()
        return proc.returncode or 0, stdout, stderr
    except NotImplementedError:
        def _sync_exec() -> tuple[int, bytes, bytes]:
            try:
                res = subprocess.run(
                    list(cmd),
                    cwd=cwd,
                    env=env,
                    capture_output=True,
                    timeout=timeout,
                    **_WIN_SUBPROCESS_KWARGS,
                )
                return res.returncode, res.stdout, res.stderr
            except subprocess.TimeoutExpired as exc:
                raise TimeoutError(f"Subprocess timed out after {timeout}s") from exc

        return await asyncio.to_thread(_sync_exec)


# A production runner image must be content-addressed. Tags like ``latest`` or
# the old ``sha256:dummy`` defaults are rejected outright.
_DIGEST_RE = re.compile(r"^(?:[A-Za-z0-9._-]+(?::[0-9]+)?/)*[A-Za-z0-9._-]+@sha256:[0-9a-f]{64}$")

_EPHEMERAL_CACHE_NAMES = frozenset(
    {
        "node-compile-cache",
        "node_modules",
        "__pycache__",
        ".pytest_cache",
        ".npm",
        ".mypy_cache",
    }
)


def validate_runner_image_digest(image_digest: str) -> str:
    """Returns the pinned image reference or raises when it is not content-addressed."""
    value = (image_digest or "").strip()
    if not _DIGEST_RE.match(value):
        raise SandboxExecutionError(
            "SANDBOX_IMAGE_NOT_PINNED: expected 'registry/image@sha256:<64 hex>' "
            f"but got {value!r}. Tags, dummy digests and 'latest' are prohibited."
        )
    return value


def repair_runner_diagnostic() -> str:
    """Inspect the repair worker without running an image or fetching from a registry."""
    settings = get_settings()
    if not settings.enable_sandbox_execution:
        return "Sandbox execution is disabled on the repair worker."
    if settings.sandbox_adapter != "docker":
        return "The repair worker requires the Docker sandbox adapter."
    try:
        image = validate_runner_image_digest(settings.sandbox_image_digest)
    except SandboxExecutionError:
        return "The repair worker needs a runner image pinned by digest."
    docker = shutil.which("docker")
    if not docker:
        return "The repair worker cannot find the Docker CLI."
    for args, failure in (
        (["version", "--format", "{{.Server.Version}}"], "The repair worker cannot reach its Docker engine."),
        (["image", "inspect", image], "The pinned runner image is unavailable locally on the repair worker."),
    ):
        try:
            result = subprocess.run(
                [docker, *args],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=3,
                check=False,
                **_WIN_SUBPROCESS_KWARGS,
            )
        except (OSError, subprocess.TimeoutExpired):
            return failure
        if result.returncode:
            return failure
    return "The repair worker reached Docker and found the pinned runner image."


def _redact_output(value: str) -> str:
    """Redacts secrets from sandbox output. Fails closed if redaction errors."""
    try:
        from orion_api.logging import redact_string

        return str(redact_string(value))
    except Exception:
        # Never persist/log potentially secret output when redaction is broken.
        return "[REDACTION_FAILED_OUTPUT_WITHHELD]"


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
        if not re.fullmatch(r"[A-Za-z0-9_-]+", run_id):
            raise ValueError("Invalid sandbox run identifier")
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
        if source_path is not None and not source_path.is_dir():
            raise FileNotFoundError("Repository snapshot is unavailable")
        if source_path is not None and source_path.exists() and source_path.is_dir():
            if any(path.is_symlink() for path in source_path.rglob("*")):
                raise PermissionError("Repository snapshots must not contain symlinks")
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
        ret1, _, init_error = await _safe_run_subprocess(
            "git", "init", cwd=str(root), env=_git_environment()
        )
        if ret1 != 0:
            raise SandboxExecutionError(f"Failed to initialize Git baseline: {_redact_output(init_error.decode(errors='replace')[:500])}")

        ret2, _, _ = await _safe_run_subprocess(
            "git", "add", ".", cwd=str(root), env=_git_environment()
        )
        if ret2 != 0:
            raise SandboxExecutionError("Failed to stage Git baseline")

        ret3, _, _ = await _safe_run_subprocess(
            "git",
            "-c",
            "user.name=ORION",
            "-c",
            "user.email=orion@system.local",
            "commit",
            "--allow-empty",
            "-m",
            f"Initial baseline checkout at {sha}",
            cwd=str(root),
            env=_git_environment(),
        )
        if ret3 != 0:
            raise SandboxExecutionError("Failed to commit Git baseline")

    async def exec(
        self, sandbox_id: str, argv: list[str], cwd: str = "", timeout_s: int = 120
    ) -> dict[str, Any]:
        """Executes a command in the sandbox with sanitized environment and timeout."""
        settings = get_settings()
        if settings.app_env != "test" and not settings.enable_sandbox_execution:
            raise PermissionError(
                "SANDBOX_EXECUTION_DISABLED: Ephemeral sandbox execution is disabled by policy."
            )
        if settings.app_env == "production":
            raise PermissionError(
                "HOST_SANDBOX_PROHIBITED: Untrusted repository code must never execute on the host in production."
            )
        if settings.app_env != "test" and not settings.sandbox_allow_local:
            raise PermissionError(
                "LOCAL_SANDBOX_PROHIBITED: Host subprocess execution is restricted to explicitly "
                "trusted test fixtures. Configure SANDBOX_ADAPTER=docker for development/production."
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

        # Sanitize environment: keep TEMP/NPM cache outside the git worktree
        # so tools like Node v26 compile cache do not pollute repository diffs.
        temp_dir = self.base_dir / f".tmp-{sandbox_id}"
        temp_dir.mkdir(parents=True, exist_ok=True)
        npm_cache_dir = self.base_dir / ".npm-cache"
        npm_cache_dir.mkdir(parents=True, exist_ok=True)
        sanitized_env = {
            "PATH": os.environ.get("PATH", ""),
            "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
            "TEMP": str(temp_dir),
            "TMP": str(temp_dir),
            "PYTHONUNBUFFERED": "1",
            "NODE_DISABLE_COMPILE_CACHE": "1",
            "NPM_CONFIG_UPDATE_NOTIFIER": "false",
            "NPM_CONFIG_CACHE": str(npm_cache_dir),
        }

        cmd_exe = shutil.which(argv[0]) or argv[0]
        exec_argv = [cmd_exe] + list(argv[1:])

        proc = None
        try:
            try:
                proc = await asyncio.create_subprocess_exec(
                    *exec_argv,
                    cwd=str(work_dir),
                    env=sanitized_env,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                    start_new_session=sys.platform != "win32",
                    **_WIN_SUBPROCESS_KWARGS,
                )
                stdout_bytes, stderr_bytes = await asyncio.wait_for(
                    _bounded_communicate(proc), timeout=effective_timeout
                )
                exit_code = proc.returncode or 0
            except NotImplementedError:
                # Windows SelectorEventLoop fallback
                def _run_sync() -> subprocess.CompletedProcess[bytes]:
                    try:
                        return subprocess.run(
                            exec_argv,
                            cwd=str(work_dir),
                            env=sanitized_env,
                            capture_output=True,
                            timeout=effective_timeout,
                            **_WIN_SUBPROCESS_KWARGS,
                        )
                    except subprocess.TimeoutExpired as exc:
                        raise TimeoutError(f"Command timed out after {effective_timeout}s") from exc

                sync_res = await asyncio.to_thread(_run_sync)
                exit_code = sync_res.returncode or 0
                stdout_bytes = sync_res.stdout
                stderr_bytes = sync_res.stderr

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
                        subprocess.run(
                            ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                            capture_output=True,
                            **_WIN_SUBPROCESS_KWARGS,
                        )
                    else:
                        os.killpg(proc.pid, signal.SIGKILL)
                    await proc.wait()
            return {
                "exit_code": -1,
                "stdout": "",
                "stderr": f"Command timed out after {int(effective_timeout) if effective_timeout == int(effective_timeout) else effective_timeout}s",
                "timed_out": True,
            }
        except asyncio.CancelledError:
            if proc and proc.returncode is None:
                with contextlib.suppress(ProcessLookupError):
                    if sys.platform == "win32":
                        subprocess.run(
                            ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                            capture_output=True,
                            **_WIN_SUBPROCESS_KWARGS,
                        )
                    else:
                        os.killpg(proc.pid, signal.SIGKILL)
                    await proc.wait()
            raise

    async def edit(self, sandbox_id: str, rel_path: str, content: str) -> None:
        """Writes or modifies a file within the sandbox."""
        safe_path = self._resolve_safe_path(sandbox_id, rel_path)
        safe_path.parent.mkdir(parents=True, exist_ok=True)
        safe_path.write_text(content, encoding="utf-8")

    async def diff(self, sandbox_id: str) -> str:
        """Calculates git diff of sandbox modifications, including new files."""
        root = self.active_sandboxes[sandbox_id]
        env = _git_environment()

        # Stage all un-ignored changes without passing cache directory pathspecs
        # on the command line (negative pathspecs trigger Git exit 128 when a
        # repository's .gitignore also ignores those directories).
        add_status, _, add_stderr = await _safe_run_subprocess(
            "git", "add", "-A", cwd=str(root), env=env
        )
        if add_status:
            diagnostic = _redact_output(add_stderr.decode(errors="replace")[:500])
            raise SandboxExecutionError(f"Sandbox Git add failed: {diagnostic}")

        # Unstage any ephemeral tool cache artifacts (e.g. when a repo lacks .gitignore)
        names_status, names_out, _ = await _safe_run_subprocess(
            "git", "diff", "--cached", "--name-only", "-z", cwd=str(root), env=env
        )
        if names_status == 0 and names_out:
            staged_caches = [
                rel
                for raw in names_out.decode("utf-8", errors="replace").split("\0")
                if (rel := raw.strip())
                and (set(rel.replace("\\", "/").split("/")) & _EPHEMERAL_CACHE_NAMES)
            ]
            if staged_caches:
                await _safe_run_subprocess(
                    "git",
                    "rm",
                    "-q",
                    "--cached",
                    "--ignore-unmatch",
                    "--",
                    *staged_caches,
                    cwd=str(root),
                    env=env,
                )

        diff_status, diff_stdout, diff_stderr = await _safe_run_subprocess(
            "git", "diff", "--cached", "--no-ext-diff", "--no-color", cwd=str(root), env=env
        )
        if diff_status:
            diagnostic = _redact_output(diff_stderr.decode(errors="replace")[:500])
            raise SandboxExecutionError(f"Sandbox Git diff failed: {diagnostic}")
        return diff_stdout.decode("utf-8", errors="replace")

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
        shutil.rmtree(self.base_dir / f".tmp-{sandbox_id}", ignore_errors=True)


class DockerIsolatedSandboxAdapter:
    """Containerized sandbox runner enforcing cgroups, capabilities drop, and deny-by-default egress."""

    def __init__(self, base_dir: Path | None = None) -> None:
        self.base_dir = base_dir or Path(tempfile.gettempdir()) / "orion_docker_sandboxes"
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self.active_sandboxes: dict[str, Path] = {}
        self.sandbox_limits: dict[str, dict[str, Any]] = {}
        self.sandbox_images: dict[str, str] = {}
        self.containers: dict[str, str] = {}
        self.execution_locks: dict[str, asyncio.Lock] = {}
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
        if not re.fullmatch(r"[A-Za-z0-9_-]+", run_id):
            raise ValueError("Invalid sandbox run identifier")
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
        image = validate_runner_image_digest(image_digest or settings.sandbox_image_digest)
        sandbox_path = self.base_dir / sandbox_id
        if sandbox_path.exists():
            shutil.rmtree(sandbox_path, ignore_errors=True)
        sandbox_path.mkdir(parents=True, exist_ok=True)
        self.active_sandboxes[sandbox_id] = sandbox_path
        self.sandbox_limits[sandbox_id] = limits or {}
        self.sandbox_images[sandbox_id] = image
        self._local_fallback.active_sandboxes[sandbox_id] = sandbox_path
        self._local_fallback.sandbox_limits[sandbox_id] = limits or {}
        return sandbox_id

    async def checkout(self, sandbox_id: str, repo_snapshot_ref: str, sha: str) -> None:
        await self._local_fallback.checkout(sandbox_id, repo_snapshot_ref, sha)

    async def exec(
        self, sandbox_id: str, argv: list[str], cwd: str = "", timeout_s: int = 120
    ) -> dict[str, Any]:
        lock = self.execution_locks.setdefault(sandbox_id, asyncio.Lock())
        async with lock:
            return await self._exec(sandbox_id, argv, cwd, timeout_s)

    async def _exec(
        self, sandbox_id: str, argv: list[str], cwd: str = "", timeout_s: int = 120
    ) -> dict[str, Any]:
        settings = get_settings()
        if not settings.enable_sandbox_execution:
            raise PermissionError("SANDBOX_EXECUTION_DISABLED")
        if not argv or not argv[0]:
            raise ValueError("Empty command")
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
        validate_runner_image_digest(image)
        resolved_cwd = self._resolve_safe_path(sandbox_id, cwd or ".")
        container_cwd = "/workspace/" + resolved_cwd.relative_to(work_dir.resolve()).as_posix()
        safe_name = "orion-" + re.sub(r"[^A-Za-z0-9_.-]", "-", sandbox_id)[:55]

        docker_argv = [
            docker_exe,
            "run",
            "--rm",
            "--init",
            "--name",
            safe_name,
            "--label",
            "orion.sandbox=true",
            "--label",
            f"orion.run={safe_name}",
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
            "--tmpfs",
            "/run:rw,noexec,nosuid,size=8m",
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
            self.containers[sandbox_id] = safe_name
            exit_code, stdout_bytes, stderr_bytes = await _safe_run_subprocess(
                *docker_argv, timeout=effective_timeout
            )
            return {
                "exit_code": exit_code,
                "stdout": _redact_output(stdout_bytes.decode("utf-8", errors="replace")[:100000]),
                "stderr": _redact_output(stderr_bytes.decode("utf-8", errors="replace")[:100000]),
                "timed_out": False,
            }
        except TimeoutError:
            # Docker's --rm only fires when the container exits; a hung container
            # must be force-removed so it cannot become an orphan.
            with contextlib.suppress(Exception):
                await _safe_run_subprocess(docker_exe, "rm", "-f", safe_name)
            return {
                "exit_code": -1,
                "stdout": "",
                "stderr": f"Docker container timed out after {effective_timeout}s",
                "timed_out": True,
            }
        except Exception as exc:
            raise SandboxExecutionError(f"Container execution failed: {exc}") from exc
        finally:
            if sandbox_id in self.containers:
                with contextlib.suppress(Exception):
                    await _safe_run_subprocess(docker_exe, "rm", "-f", safe_name, timeout=10)
            self.containers.pop(sandbox_id, None)

    async def edit(self, sandbox_id: str, rel_path: str, content: str) -> None:
        await self._local_fallback.edit(sandbox_id, rel_path, content)

    async def diff(self, sandbox_id: str) -> str:
        # Repository code can modify .git/config and install Git hooks/filters.
        # Never execute Git against a post-execution checkout on the host.
        for argv in (["git", "add", "-A"], ["git", "diff", "--cached", "--no-ext-diff", "--no-color"]):
            result = await self.exec(sandbox_id, argv)
            if result["exit_code"] != 0:
                raise SandboxExecutionError("Sandbox Git diff failed: " + result["stderr"])
        return str(result["stdout"])

    async def collect_artifact(self, sandbox_id: str, rel_path: str) -> str:
        return await self._local_fallback.collect_artifact(sandbox_id, rel_path)

    async def destroy(self, sandbox_id: str) -> None:
        container_name = self.containers.pop(sandbox_id, None)
        if container_name:
            docker_exe = shutil.which("docker")
            if docker_exe:
                with contextlib.suppress(Exception):
                    await _safe_run_subprocess(docker_exe, "rm", "-f", container_name)
        if sandbox_id in self.active_sandboxes:
            path = self.active_sandboxes.pop(sandbox_id)
            shutil.rmtree(path, ignore_errors=True)
        await self._local_fallback.destroy(sandbox_id)

    async def reconcile_orphan_containers(self) -> list[str]:
        """Force-removes labeled containers left behind by a crashed worker."""
        docker_exe = shutil.which("docker")
        if not docker_exe:
            return []
        try:
            _, stdout, _ = await _safe_run_subprocess(
                docker_exe,
                "ps",
                "-aq",
                "--filter",
                "label=orion.sandbox=true",
            )
        except Exception:
            return []
        container_ids = [line.strip() for line in stdout.decode().splitlines() if line.strip()]
        removed: list[str] = []
        for container_id in container_ids:
            with contextlib.suppress(Exception):
                await _safe_run_subprocess(docker_exe, "rm", "-f", container_id)
                removed.append(container_id)
        if removed:
            logger.warning("Reconciled %s orphan sandbox containers", len(removed))
        return removed


def get_default_sandbox_adapter() -> SandboxAdapter:
    """Returns the configured sandbox adapter, failing closed outside tests.

    Production and development refuse the host-local adapter. Untrusted
    repository code must run inside the hardened container adapter or not at all.
    """
    settings = get_settings()
    if settings.sandbox_adapter == "docker":
        return DockerIsolatedSandboxAdapter()

    if settings.app_env in ("test", "development") and (
        settings.sandbox_allow_local or settings.sandbox_adapter in ("local", "local_isolated")
    ):
        return LocalIsolatedSandboxAdapter()

    if settings.sandbox_allow_local:
        logger.warning(
            "Using host-local sandbox because SANDBOX_ALLOW_LOCAL is explicitly enabled. "
            "This is only acceptable for trusted fixtures."
        )
        return LocalIsolatedSandboxAdapter()

    raise RuntimeError(
        "SANDBOX_RUNTIME_REQUIRED: Untrusted code execution requires SANDBOX_ADAPTER=docker "
        "for development and production. Host execution is prohibited unless "
        "SANDBOX_ALLOW_LOCAL is explicitly set for trusted fixtures."
    )
