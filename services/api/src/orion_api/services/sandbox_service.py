"""Sandbox management, Explorer CRUD, Git status, and persistent runtime tracking."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast
from uuid import uuid4

from orion_api.config import get_settings
from orion_api.db.models import SandboxRuntime
from orion_worker.sandbox import SandboxAdapter, _git_environment, get_default_sandbox_adapter
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

if TYPE_CHECKING:
    from orion_api.services.repository_source import RepositorySource

logger = logging.getLogger("orion.sandbox_service")

_adapter: SandboxAdapter | None = None
_IGNORED_TREE_NAMES = {
    ".git",
    "__pycache__",
    "node_modules",
    "node-compile-cache",
    ".npm",
    ".pytest_cache",
    ".venv",
    ".mypy_cache",
}
_WIN_SUBPROCESS_KWARGS: dict[str, Any] = (
    {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)} if sys.platform == "win32" else {}
)


class FileConflictError(Exception):
    """Raised when optimistic concurrency version check detects an external modification."""

    def __init__(self, path: str, expected_sha256: str, current_sha256: str) -> None:
        super().__init__(f"File '{path}' changed on disk since last read.")
        self.path = path
        self.expected_sha256 = expected_sha256
        self.current_sha256 = current_sha256


def get_sandbox_adapter() -> SandboxAdapter:
    """Returns the deployment-appropriate sandbox adapter (production fails closed)."""
    global _adapter
    if _adapter is None:
        _adapter = get_default_sandbox_adapter()
    return _adapter


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _has_non_git_files(root: Path) -> bool:
    """Returns True when sandbox directory exists and contains at least one non-.git file."""
    return root.is_dir() and any(
        p.is_file() and ".git" not in p.relative_to(root).parts for p in root.rglob("*")
    )


class SandboxService:
    """High-level service connecting interactive workspace UI with sandboxes."""

    def __init__(self, adapter: SandboxAdapter | None = None) -> None:
        self.adapter = adapter or get_sandbox_adapter()
        self._sessions: dict[str, str] = {}
        self._source_bindings: dict[str, tuple[str, str]] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    def rehydrate_runtime(
        self,
        session_id: str,
        sandbox_id: str,
        workspace_path: str,
        *,
        repo_id: str | None = None,
        pinned_commit_sha: str | None = None,
    ) -> bool:
        """Re-attaches a persisted on-disk sandbox directory after server restart."""
        if not sandbox_id or not workspace_path or not re.fullmatch(r"sbx-[A-Za-z0-9_-]+", sandbox_id):
            return False
        base = Path(self.adapter.base_dir).resolve()
        candidate = Path(workspace_path).resolve()
        try:
            candidate.relative_to(base)
        except ValueError:
            logger.warning("Refusing sandbox rehydration outside base_dir: %s", candidate)
            return False
        if candidate == base or candidate.name != sandbox_id or not _has_non_git_files(candidate):
            return False

        self.adapter.active_sandboxes[sandbox_id] = candidate
        self._sessions[session_id] = sandbox_id
        if repo_id and pinned_commit_sha:
            self._source_bindings[session_id] = (repo_id, str(pinned_commit_sha))
        return True

    async def ensure_repository_sandbox(self, session_id: str, source: "RepositorySource") -> str:
        """Restore a repository session from its authorized immutable snapshot."""
        from orion_api.services.repository_source import RepositorySourceError

        await source.tree()
        binding = (source.repo.id, str(source.sha))
        async with self._locks.setdefault(session_id, asyncio.Lock()):
            sandbox_id = self._sessions.get(session_id)
            root = self.adapter.active_sandboxes.get(sandbox_id or "")
            if (
                sandbox_id
                and root
                and self._source_bindings.get(session_id) == binding
                and _has_non_git_files(root)
            ):
                return sandbox_id
            with tempfile.TemporaryDirectory(prefix="orion-src-") as download_dir:
                snapshot = Path(await source.snapshot(base_dir=download_dir))
                if not snapshot.is_dir() or not any(p.is_file() for p in snapshot.rglob("*")):
                    raise RepositorySourceError(
                        "SOURCE_EMPTY", "Downloaded snapshot contains no source files.", 502
                    )
                sandbox_id = await self.adapter.create(
                    f"{session_id}-{uuid4().hex[:12]}", get_settings().sandbox_image_digest, {}
                )
                try:
                    await self.adapter.checkout(sandbox_id, str(snapshot), str(source.sha))
                except Exception as exc:
                    await self.adapter.destroy(sandbox_id)
                    raise RepositorySourceError(
                        "SANDBOX_PREPARATION_FAILED",
                        str(exc),
                        503,
                        repo_id=source.repo.id,
                        commit_sha=source.sha,
                    ) from exc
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
            root = Path(self.adapter.active_sandboxes[sandbox_id])
            if root.is_dir():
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

    async def record_runtime_state(
        self,
        db: AsyncSession,
        *,
        session_id: str,
        workspace_id: str,
        repo_id: str | None,
        sandbox_id: str,
        status: str = "ready",
        branch: str | None = None,
        pinned_commit_sha: str | None = None,
        last_error: str | None = None,
    ) -> SandboxRuntime:
        """Persists or updates SandboxRuntime metadata in PostgreSQL/SQLite."""
        settings = get_settings()
        runtime_type = (
            "docker"
            if settings.sandbox_adapter == "docker"
            else ("local_isolated" if settings.enable_sandbox_execution else "unavailable")
        )
        root_path = self.adapter.active_sandboxes.get(sandbox_id)
        existing = await db.scalar(
            select(SandboxRuntime).where(SandboxRuntime.session_id == session_id)
        )
        now = datetime.utcnow()
        if existing:
            existing.sandbox_id = sandbox_id
            existing.workspace_id = workspace_id
            existing.repo_id = repo_id
            existing.runtime_type = runtime_type
            existing.status = status
            existing.workspace_path = str(root_path) if root_path else existing.workspace_path
            existing.branch = branch or existing.branch
            existing.pinned_commit_sha = pinned_commit_sha or existing.pinned_commit_sha
            existing.last_error = last_error
            existing.last_heartbeat_at = now
            existing.updated_at = now
            return existing

        rec = SandboxRuntime(
            session_id=session_id,
            workspace_id=workspace_id,
            repo_id=repo_id,
            sandbox_id=sandbox_id,
            runtime_type=runtime_type,
            status=status,
            workspace_path=str(root_path) if root_path else None,
            branch=branch,
            pinned_commit_sha=pinned_commit_sha,
            last_error=last_error,
            last_heartbeat_at=now,
        )
        db.add(rec)
        return rec

    def get_sandbox_root(self, sandbox_id: str) -> Path:
        """Returns safe Path to active sandbox."""
        if sandbox_id in self.adapter.active_sandboxes:
            return Path(self.adapter.active_sandboxes[sandbox_id])
        raise KeyError(f"Sandbox {sandbox_id} does not exist")

    def _assert_safe_mutable_path(self, sandbox_id: str, rel_path: str) -> Path:
        clean = rel_path.replace("\\", "/").strip("/")
        if not clean or clean == ".":
            raise PermissionError("Path must refer to a file or directory inside the sandbox.")
        parts = [p for p in clean.split("/") if p]
        if ".git" in parts:
            raise PermissionError("Modifying internal .git metadata is prohibited.")
        safe_path = self.adapter._resolve_safe_path(sandbox_id, clean)
        if safe_path.is_symlink():
            raise PermissionError("Symbolic links inside the sandbox cannot be mutated.")
        return safe_path

    def get_git_status_map(self, sandbox_id: str) -> dict[str, str]:
        """Returns map of relative path -> git status badge ('M', 'A', 'D', 'U')."""
        root = self.get_sandbox_root(sandbox_id)
        if not (root / ".git").exists():
            return {}
        try:
            res = subprocess.run(
                ["git", "status", "--porcelain", "-uall"],
                cwd=str(root),
                env=_git_environment(),
                capture_output=True,
                text=True,
                timeout=10,
                **_WIN_SUBPROCESS_KWARGS,
            )
            if res.returncode != 0:
                return {}
            status_map: dict[str, str] = {}
            for raw_line in res.stdout.splitlines():
                if len(raw_line) < 4:
                    continue
                xy = raw_line[:2]
                file_path = raw_line[3:].strip().strip('"')
                if " -> " in file_path:
                    file_path = file_path.split(" -> ", 1)[1].strip()
                norm_path = file_path.replace("\\", "/").strip("/")
                if not norm_path or set(norm_path.split("/")) & _IGNORED_TREE_NAMES:
                    continue
                if xy == "??":
                    badge = "U"
                elif "A" in xy:
                    badge = "A"
                elif "D" in xy:
                    badge = "D"
                else:
                    badge = "M"
                status_map[norm_path] = badge
            return status_map
        except Exception as exc:
            logger.debug("git status check failed in %s: %s", sandbox_id, exc)
            return {}

    def get_file_tree(self, sandbox_id: str) -> list[dict[str, Any]]:
        """Constructs recursive file tree of the sandbox directory with Git status badges."""
        root = self.get_sandbox_root(sandbox_id)
        git_statuses = self.get_git_status_map(sandbox_id)

        def build_node(current_path: Path) -> dict[str, Any]:
            rel = current_path.relative_to(root).as_posix()
            if current_path.is_dir():
                children = []
                try:
                    for child in sorted(
                        current_path.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())
                    ):
                        if child.name in _IGNORED_TREE_NAMES or child.is_symlink():
                            continue
                        children.append(build_node(child))
                except PermissionError:
                    pass
                dir_modified = any(
                    rel_item == rel or rel_item.startswith(f"{rel}/") for rel_item in git_statuses
                )
                return {
                    "name": current_path.name or "root",
                    "path": rel if rel != "." else "",
                    "type": "directory",
                    "modified": dir_modified,
                    "git_status": "M" if dir_modified and rel != "." else None,
                    "children": children,
                }
            stat = current_path.stat()
            badge = git_statuses.get(rel)
            return {
                "name": current_path.name,
                "path": rel,
                "type": "file",
                "size": stat.st_size,
                "modified": badge is not None,
                "git_status": badge,
            }

        root_node = build_node(root)
        return cast(list[dict[str, Any]], root_node.get("children", []))

    async def read_file(self, sandbox_id: str, rel_path: str) -> dict[str, Any]:
        """Safely reads file content and SHA-256 hash from sandbox."""
        self.get_sandbox_root(sandbox_id)
        safe_path = self.adapter._resolve_safe_path(sandbox_id, rel_path)
        if not safe_path.exists() or not safe_path.is_file():
            raise FileNotFoundError(f"File not found: {rel_path}")

        raw_bytes = safe_path.read_bytes()
        is_binary = b"\x00" in raw_bytes[:8192]
        if is_binary:
            return {
                "path": rel_path,
                "content": "",
                "size": len(raw_bytes),
                "sha256": _sha256_bytes(raw_bytes),
                "is_binary": True,
            }

        try:
            content = raw_bytes.decode("utf-8")
        except UnicodeDecodeError:
            content = raw_bytes.decode("utf-8", errors="replace")

        return {
            "path": rel_path,
            "content": content,
            "size": len(content),
            "sha256": _sha256_bytes(raw_bytes),
            "is_binary": False,
        }

    async def write_file(
        self,
        sandbox_id: str,
        rel_path: str,
        content: str,
        expected_sha256: str | None = None,
    ) -> dict[str, Any]:
        """Safely writes file content into sandbox with optional conflict check."""
        safe_path = self._assert_safe_mutable_path(sandbox_id, rel_path)
        if expected_sha256 is not None and safe_path.exists() and safe_path.is_file():
            current_hash = _sha256_bytes(safe_path.read_bytes())
            if current_hash != expected_sha256:
                raise FileConflictError(rel_path, expected_sha256, current_hash)

        await self.adapter.edit(sandbox_id, rel_path, content)
        new_hash = _sha256_bytes(safe_path.read_bytes())
        return {"path": rel_path, "success": True, "sha256": new_hash}

    async def create_entry(
        self, sandbox_id: str, rel_path: str, entry_type: str = "file", content: str = ""
    ) -> dict[str, Any]:
        """Creates a new file or directory inside sandbox."""
        safe_path = self._assert_safe_mutable_path(sandbox_id, rel_path)
        if safe_path.exists():
            raise FileExistsError(f"Path already exists: {rel_path}")
        if entry_type == "directory":
            safe_path.mkdir(parents=True, exist_ok=False)
            return {"path": rel_path, "type": "directory", "created": True}
        safe_path.parent.mkdir(parents=True, exist_ok=True)
        await self.adapter.edit(sandbox_id, rel_path, content)
        return {
            "path": rel_path,
            "type": "file",
            "created": True,
            "sha256": _sha256_bytes(safe_path.read_bytes()),
        }

    async def rename_entry(self, sandbox_id: str, old_path: str, new_path: str) -> dict[str, Any]:
        """Renames or moves a file or directory within sandbox boundaries."""
        src = self._assert_safe_mutable_path(sandbox_id, old_path)
        dst = self._assert_safe_mutable_path(sandbox_id, new_path)
        if not src.exists():
            raise FileNotFoundError(f"Path not found: {old_path}")
        if dst.exists():
            raise FileExistsError(f"Target path already exists: {new_path}")
        dst.parent.mkdir(parents=True, exist_ok=True)
        src.rename(dst)
        return {"old_path": old_path, "new_path": new_path, "renamed": True}

    async def delete_entry(self, sandbox_id: str, rel_path: str) -> dict[str, Any]:
        """Deletes a file or directory recursively inside sandbox."""
        target = self._assert_safe_mutable_path(sandbox_id, rel_path)
        if not target.exists():
            raise FileNotFoundError(f"Path not found: {rel_path}")
        if target.is_dir():
            shutil.rmtree(target)
        else:
            target.unlink()
        return {"path": rel_path, "deleted": True}

    async def duplicate_entry(
        self, sandbox_id: str, source_path: str, target_path: str
    ) -> dict[str, Any]:
        """Duplicates a file or directory safely within sandbox."""
        src = self._assert_safe_mutable_path(sandbox_id, source_path)
        dst = self._assert_safe_mutable_path(sandbox_id, target_path)
        if not src.exists():
            raise FileNotFoundError(f"Source path not found: {source_path}")
        if dst.exists():
            raise FileExistsError(f"Target path already exists: {target_path}")
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.is_dir():
            shutil.copytree(src, dst)
        else:
            shutil.copy2(src, dst)
        return {"source_path": source_path, "target_path": target_path, "duplicated": True}

    def search_files(self, sandbox_id: str, query: str, max_results: int = 50) -> list[dict[str, Any]]:
        """Case-insensitive substring search across text files in the sandbox."""
        root = self.get_sandbox_root(sandbox_id)
        needle = query.strip().lower()
        if not needle:
            return []
        matches: list[dict[str, Any]] = []
        for path in sorted(root.rglob("*")):
            if len(matches) >= max_results:
                break
            if path.is_dir() or path.is_symlink():
                continue
            rel_parts = path.relative_to(root).parts
            if any(part in _IGNORED_TREE_NAMES for part in rel_parts):
                continue
            try:
                raw = path.read_bytes()
                if b"\x00" in raw[:4096]:
                    continue
                text = raw.decode("utf-8", errors="replace")
            except OSError:
                continue
            rel = path.relative_to(root).as_posix()
            for idx, line in enumerate(text.splitlines(), start=1):
                if needle in line.lower():
                    matches.append({"path": rel, "line": idx, "text": line[:240]})
                    if len(matches) >= max_results:
                        break
        return matches

    async def get_diff(self, sandbox_id: str) -> str:
        """Computes git diff of sandbox changes."""
        return str(await self.adapter.diff(sandbox_id))

    async def collect_git_changes(self, sandbox_id: str) -> dict[str, Any]:
        """Collects unified diff plus full text contents of changed/deleted sandbox files."""
        diff_text = await self.get_diff(sandbox_id)
        status_map = self.get_git_status_map(sandbox_id)
        root = self.get_sandbox_root(sandbox_id).resolve()

        changed_files: dict[str, str] = {}
        deleted_files: list[str] = []
        files_meta: list[dict[str, str]] = []

        for rel_path, badge in sorted(status_map.items()):
            norm = rel_path.replace("\\", "/").strip("/")
            if not norm or set(norm.split("/")) & _IGNORED_TREE_NAMES:
                continue
            if badge == "D":
                deleted_files.append(norm)
                files_meta.append({"path": norm, "status": "D"})
                continue
            target = (root / norm).resolve()
            try:
                target.relative_to(root)
            except ValueError:
                continue
            if not target.exists() or not target.is_file() or target.is_symlink():
                continue
            raw_bytes = target.read_bytes()
            if b"\x00" in raw_bytes[:8192]:
                raise ValueError(f"Binary file modification is not supported in Draft PRs: {norm}")
            if len(raw_bytes) > 2 * 1024 * 1024:
                raise ValueError(f"Changed file exceeds 2 MB Draft PR limit: {norm}")
            changed_files[norm] = raw_bytes.decode("utf-8", errors="replace")
            files_meta.append({"path": norm, "status": badge})

        return {
            "changed_files": changed_files,
            "deleted_files": deleted_files,
            "files": files_meta,
            "diff": diff_text,
        }

    async def exec_command(
        self, sandbox_id: str, command: str, cwd: str = "", timeout_s: int = 60
    ) -> dict[str, Any]:
        """Executes terminal command inside sandbox."""
        start_time = time.perf_counter()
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
