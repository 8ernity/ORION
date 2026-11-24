"""Sandbox management and filesystem service for interactive workspaces."""

import asyncio
import shlex
import tempfile
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast
from uuid import uuid4

from orion_api.config import get_settings
from orion_worker.sandbox import SandboxAdapter, get_default_sandbox_adapter

if TYPE_CHECKING:
    from orion_api.services.repository_source import RepositorySource

_adapter: SandboxAdapter | None = None


def get_sandbox_adapter() -> SandboxAdapter:
    """Returns the deployment-appropriate sandbox adapter (production fails closed)."""
    global _adapter
    if _adapter is None:
        _adapter = get_default_sandbox_adapter()
    return _adapter


class SandboxService:
    """High-level service connecting interactive workspace UI with sandboxes."""

    def __init__(self, adapter: SandboxAdapter | None = None) -> None:
        self.adapter = adapter or get_sandbox_adapter()
        self._sessions: dict[str, str] = {}
        self._source_bindings: dict[str, tuple[str, str]] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    async def ensure_repository_sandbox(self, session_id: str, source: "RepositorySource") -> str:
        """Restore a repository session from its authorized immutable snapshot."""
        from orion_api.services.repository_source import RepositorySourceError

        await source.tree()
        binding = (source.repo.id, str(source.sha))
        async with self._locks.setdefault(session_id, asyncio.Lock()):
            sandbox_id = self._sessions.get(session_id)
            root = self.adapter.active_sandboxes.get(sandbox_id or "")
            if (
                sandbox_id and root and root.is_dir()
                and self._source_bindings.get(session_id) == binding
                and any(p.is_file() and ".git" not in p.relative_to(root).parts for p in root.rglob("*"))
            ):
                return sandbox_id
            with tempfile.TemporaryDirectory(prefix="orion-src-") as download_dir:
                snapshot = Path(await source.snapshot(base_dir=download_dir))
                if not snapshot.is_dir() or not any(p.is_file() for p in snapshot.rglob("*")):
                    raise RepositorySourceError("SOURCE_EMPTY", "Downloaded snapshot contains no source files.", 502)
                # A restart must not destroy an older sandbox and its unsaved edits.
                sandbox_id = await self.adapter.create(
                    f"{session_id}-{uuid4().hex[:12]}", get_settings().sandbox_image_digest, {}
                )
                try:
                    await self.adapter.checkout(sandbox_id, str(snapshot), str(source.sha))
                except Exception as exc:
                    await self.adapter.destroy(sandbox_id)
                    raise RepositorySourceError("SANDBOX_PREPARATION_FAILED", str(exc), 503, repo_id=source.repo.id, commit_sha=source.sha) from exc
                except BaseException:
                    await self.adapter.destroy(sandbox_id)
                    raise
            self._sessions[session_id] = sandbox_id
            self._source_bindings[session_id] = binding
            return str(sandbox_id)

    async def ensure_session_sandbox(self, session_id: str, repo_ref: str | Path | None = None) -> str:
        """Ensures an isolated sandbox exists for the session and is populated."""
        sandbox_id = self._sessions.get(session_id)
        if sandbox_id and sandbox_id in self.adapter.active_sandboxes:
            return sandbox_id
        sandbox_id = await self.adapter.create(session_id, get_settings().sandbox_image_digest, {})
        try:
            if repo_ref is None:
                await self.adapter.edit(sandbox_id, "README.md", f"# Workspace Session {session_id}\n")
            await self.adapter.checkout(sandbox_id, str(repo_ref) if repo_ref else "", "head-baseline")
        except BaseException:
            await self.adapter.destroy(sandbox_id)
            raise
        self._sessions[session_id] = sandbox_id
        return str(sandbox_id)

    def get_sandbox_root(self, sandbox_id: str) -> Path:
        """Returns safe Path to active sandbox."""
        if sandbox_id in self.adapter.active_sandboxes:
            return Path(self.adapter.active_sandboxes[sandbox_id])
        raise KeyError(f"Sandbox {sandbox_id} does not exist")

    def get_file_tree(self, sandbox_id: str) -> list[dict[str, Any]]:
        """Constructs recursive file tree of the sandbox directory."""
        root = self.get_sandbox_root(sandbox_id)
        ignored_names = {".git", "__pycache__", "node_modules", ".pytest_cache", ".venv", ".mypy_cache"}

        def build_node(current_path: Path) -> dict[str, Any]:
            rel = current_path.relative_to(root).as_posix()
            if current_path.is_dir():
                children = []
                try:
                    for child in sorted(
                        current_path.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())
                    ):
                        if child.name in ignored_names or child.is_symlink():
                            continue
                        children.append(build_node(child))
                except PermissionError:
                    pass
                return {
                    "name": current_path.name or "root",
                    "path": rel if rel != "." else "",
                    "type": "directory",
                    "children": children,
                }
            else:
                stat = current_path.stat()
                return {
                    "name": current_path.name,
                    "path": rel,
                    "type": "file",
                    "size": stat.st_size,
                    "modified": False,
                }

        root_node = build_node(root)
        return cast(list[dict[str, Any]], root_node.get("children", []))

    async def read_file(self, sandbox_id: str, rel_path: str) -> dict[str, Any]:
        """Safely reads file content from sandbox."""
        self.get_sandbox_root(sandbox_id)
        safe_path = self.adapter._resolve_safe_path(sandbox_id, rel_path)
        if not safe_path.exists() or not safe_path.is_file():
            raise FileNotFoundError(f"File not found: {rel_path}")

        try:
            content = safe_path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            content = safe_path.read_text(encoding="utf-8", errors="replace")

        return {
            "path": rel_path,
            "content": content,
            "size": len(content),
        }

    async def write_file(self, sandbox_id: str, rel_path: str, content: str) -> dict[str, Any]:
        """Safely writes file content into sandbox."""
        await self.adapter.edit(sandbox_id, rel_path, content)
        return {"path": rel_path, "success": True}

    async def get_diff(self, sandbox_id: str) -> str:
        """Computes git diff of sandbox changes."""
        return str(await self.adapter.diff(sandbox_id))

    async def exec_command(
        self, sandbox_id: str, command: str, cwd: str = "", timeout_s: int = 60
    ) -> dict[str, Any]:
        """Executes terminal command inside sandbox."""
        start_time = time.perf_counter()
        # Parse command safely into argv list
        try:
            argv = shlex.split(command, posix=True)
        except Exception:
            argv = command.strip().split()

        if not argv:
            return {"exit_code": 0, "stdout": "", "stderr": "", "duration_ms": 0}

        res = await self.adapter.exec(sandbox_id, argv, cwd=cwd, timeout_s=timeout_s)
        duration_ms = int((time.perf_counter() - start_time) * 1000)
        res_dict = dict(res)
        res_dict["duration_ms"] = duration_ms
        return res_dict


_service_instance: SandboxService | None = None


def get_sandbox_service() -> SandboxService:
    global _service_instance
    if _service_instance is None:
        _service_instance = SandboxService()
    return _service_instance
