"""Sandbox management and filesystem service for interactive workspaces."""

import asyncio
import shlex
import time
from pathlib import Path
from typing import Any, cast

from orion_worker.sandbox import LocalIsolatedSandboxAdapter

_adapter: LocalIsolatedSandboxAdapter | None = None


def get_sandbox_adapter() -> LocalIsolatedSandboxAdapter:
    """Returns singleton LocalIsolatedSandboxAdapter."""
    global _adapter
    if _adapter is None:
        _adapter = LocalIsolatedSandboxAdapter()
    return _adapter


class SandboxService:
    """High-level service connecting interactive workspace UI with sandboxes."""

    def __init__(self, adapter: LocalIsolatedSandboxAdapter | None = None) -> None:
        self.adapter = adapter or get_sandbox_adapter()

    async def ensure_session_sandbox(self, session_id: str, repo_ref: str | Path | None = None) -> str:
        """Ensures an isolated sandbox exists for the session and is populated."""
        sandbox_id = f"sbx-{session_id}"
        sandbox_path = self.adapter.base_dir / sandbox_id

        if sandbox_id not in self.adapter.active_sandboxes:
            if sandbox_path.exists():
                self.adapter.active_sandboxes[sandbox_id] = sandbox_path
            else:
                await self.adapter.create(session_id, "default:latest", {})
                # If repo_ref is provided, or if sample fixture exists, seed it
                source_dir = None
                if repo_ref and Path(repo_ref).exists():
                    source_dir = Path(repo_ref)
                else:
                    fixture_candidate = Path("tests/fixtures/py-broken-test").resolve()
                    if fixture_candidate.exists():
                        source_dir = fixture_candidate

                if source_dir and source_dir.exists():
                    await self.adapter.checkout(sandbox_id, str(source_dir), "head-baseline")
                else:
                    # Initialize an empty git repo with a starter README.md
                    await self.adapter.edit(
                        sandbox_id,
                        "README.md",
                        f"# Workspace Session {session_id}\n\nInitialized by ORION Autonomous Engineering Workspace.\n",
                    )
                    root = self.adapter.active_sandboxes[sandbox_id]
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
                        "Initial commit",
                        cwd=str(root),
                        stdout=asyncio.subprocess.PIPE,
                        stderr=asyncio.subprocess.PIPE,
                    )
                    await proc3.communicate()

        return sandbox_id

    def get_sandbox_root(self, sandbox_id: str) -> Path:
        """Returns safe Path to active sandbox."""
        if sandbox_id in self.adapter.active_sandboxes:
            return self.adapter.active_sandboxes[sandbox_id]
        candidate = self.adapter.base_dir / sandbox_id
        if candidate.exists():
            self.adapter.active_sandboxes[sandbox_id] = candidate
            return candidate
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
                        if child.name in ignored_names:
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
        return await self.adapter.diff(sandbox_id)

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
        res["duration_ms"] = duration_ms
        return res


_service_instance: SandboxService | None = None


def get_sandbox_service() -> SandboxService:
    global _service_instance
    if _service_instance is None:
        _service_instance = SandboxService()
    return _service_instance
