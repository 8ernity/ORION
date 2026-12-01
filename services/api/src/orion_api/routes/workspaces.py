"""API routes for workspace IDE filesystem, Git status/diff, runtime state, and PTY terminal sessions."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any
from urllib.parse import urlparse
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect, status
from orion_api.auth.dependencies import get_current_user, verify_workspace_access
from orion_api.config import get_settings
from orion_api.db.models import (
    Installation,
    Repository,
    SandboxRuntime,
    Session,
    TerminalCommand,
    User,
    Workspace,
)
from orion_api.db.session import get_db
from orion_api.services.repository_source import RepositorySourceError, session_source
from orion_api.services.sandbox_service import FileConflictError, get_sandbox_service
from orion_api.services.terminal_service import TerminalUnavailableError, get_terminal_service
from orion_contracts.models import UserRole
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/api/v1/workspaces", tags=["workspaces"])
logger = logging.getLogger("orion.workspaces")


class SaveFileRequest(BaseModel):
    path: str = Field(..., min_length=1)
    content: str
    expected_sha256: str | None = None


class CreateFileEntryRequest(BaseModel):
    path: str = Field(..., min_length=1)
    type: str = Field(default="file", pattern="^(file|directory)$")
    content: str = ""


class RenameFileEntryRequest(BaseModel):
    old_path: str = Field(..., min_length=1)
    new_path: str = Field(..., min_length=1)


class DuplicateFileEntryRequest(BaseModel):
    source_path: str = Field(..., min_length=1)
    target_path: str = Field(..., min_length=1)


class ExecCommandRequest(BaseModel):
    command: str = Field(..., min_length=1)
    cwd: str | None = ""
    timeout_seconds: int = Field(default=60, ge=1, le=300)


class CreateTerminalSessionRequest(BaseModel):
    cols: int = Field(default=120, ge=20, le=400)
    rows: int = Field(default=32, ge=5, le=120)


class ResizeTerminalRequest(BaseModel):
    cols: int = Field(..., ge=20, le=400)
    rows: int = Field(..., ge=5, le=120)


class FileContentResponse(BaseModel):
    path: str
    content: str
    size: int
    sha256: str = ""
    is_binary: bool = False


class ExecCommandResponse(BaseModel):
    exit_code: int
    stdout: str
    stderr: str
    duration_ms: int


class SandboxContext:
    def __init__(
        self,
        *,
        sandbox_id: str,
        workspace_id: str,
        session_id: str,
        repo_id: str | None,
        branch: str | None = None,
        pinned_commit_sha: str | None = None,
    ) -> None:
        self.sandbox_id = sandbox_id
        self.workspace_id = workspace_id
        self.session_id = session_id
        self.repo_id = repo_id
        self.branch = branch
        self.pinned_commit_sha = pinned_commit_sha


async def _try_rehydrate_session_sandbox(
    session: Session,
    db: AsyncSession,
    *,
    persist_heartbeat: bool = True,
) -> SandboxContext | None:
    """Re-attaches a previously initialized sandbox after restart once DB/GitHub auth is verified."""
    sandbox_service = get_sandbox_service()
    runtime_row = await db.scalar(
        select(SandboxRuntime).where(SandboxRuntime.session_id == session.id)
    )
    if runtime_row is None:
        return None

    branch: str | None = runtime_row.branch
    pinned_sha: str | None = session.pinned_commit_sha or runtime_row.pinned_commit_sha

    if session.repo_id:
        repo = await db.get(Repository, session.repo_id)
        if repo is None or repo.workspace_id != session.workspace_id:
            return None
        if repo.installation_id:
            inst = await db.get(Installation, repo.installation_id)
            if inst is None:
                return None
        branch = branch or repo.default_branch

        mem_sbx = sandbox_service._sessions.get(session.id)
        mem_root = sandbox_service.adapter.active_sandboxes.get(mem_sbx or "")
        mem_binding = sandbox_service._source_bindings.get(session.id)
        if (
            mem_sbx
            and mem_root
            and mem_root.is_dir()
            and mem_binding
            and mem_binding[0] == repo.id
            and (not session.pinned_commit_sha or mem_binding[1] == str(session.pinned_commit_sha))
        ):
            return SandboxContext(
                sandbox_id=mem_sbx,
                workspace_id=session.workspace_id,
                session_id=session.id,
                repo_id=session.repo_id,
                branch=branch,
                pinned_commit_sha=mem_binding[1],
            )

        if (
            not runtime_row
            or runtime_row.repo_id != repo.id
            or not runtime_row.sandbox_id
            or not runtime_row.workspace_path
        ):
            return None
        if (
            session.pinned_commit_sha
            and runtime_row.pinned_commit_sha
            and runtime_row.pinned_commit_sha != session.pinned_commit_sha
        ):
            return None
        effective_sha = str(runtime_row.pinned_commit_sha or session.pinned_commit_sha or "")
        if not sandbox_service.rehydrate_runtime(
            session.id,
            runtime_row.sandbox_id,
            runtime_row.workspace_path,
            repo_id=repo.id,
            pinned_commit_sha=effective_sha or None,
        ):
            return None
    else:
        mem_sbx = sandbox_service._sessions.get(session.id)
        mem_root = sandbox_service.adapter.active_sandboxes.get(mem_sbx or "")
        if mem_sbx and mem_root and mem_root.is_dir():
            return SandboxContext(
                sandbox_id=mem_sbx,
                workspace_id=session.workspace_id,
                session_id=session.id,
                repo_id=None,
                branch=branch,
                pinned_commit_sha=pinned_sha,
            )
        if (
            not runtime_row
            or runtime_row.repo_id is not None
            or not runtime_row.sandbox_id
            or not runtime_row.workspace_path
            or not sandbox_service.rehydrate_runtime(
                session.id,
                runtime_row.sandbox_id,
                runtime_row.workspace_path,
            )
        ):
            return None

    assert runtime_row is not None
    if persist_heartbeat:
        session.sandbox_id = runtime_row.sandbox_id
        await sandbox_service.record_runtime_state(
            db,
            session_id=session.id,
            workspace_id=session.workspace_id,
            repo_id=session.repo_id,
            sandbox_id=runtime_row.sandbox_id,
            status="ready",
            branch=branch,
            pinned_commit_sha=pinned_sha,
        )
        await db.commit()
    return SandboxContext(
        sandbox_id=runtime_row.sandbox_id,
        workspace_id=session.workspace_id,
        session_id=session.id,
        repo_id=session.repo_id,
        branch=branch,
        pinned_commit_sha=pinned_sha,
    )


async def _resolve_sandbox_context(
    workspace_or_session_id: str,
    user: User,
    db: AsyncSession,
    min_role: UserRole = UserRole.VIEWER,
) -> SandboxContext:
    """Resolves workspace_id or session_id to an authorized sandbox context & records runtime metadata."""
    res = await db.execute(select(Session).where(Session.id == workspace_or_session_id))
    session = res.scalar_one_or_none()
    if session:
        await verify_workspace_access(session.workspace_id, user, db, min_role=min_role)
        if min_role != UserRole.VIEWER and (
            session.mode in ("read_only", "plan_only") or session.permission_profile == "read_only"
        ):
            raise HTTPException(
                status_code=403, detail="Session mode prohibits file writes and command execution"
            )
        rehydrated = await _try_rehydrate_session_sandbox(session, db, persist_heartbeat=True)
        if rehydrated is not None:
            return rehydrated

        sandbox_service = get_sandbox_service()
        branch: str | None = None
        pinned_sha: str | None = session.pinned_commit_sha
        try:
            source = await session_source(session, user, db)
            if source:
                branch = source.repo.default_branch
                pinned_sha = source.sha
                sandbox_id = await sandbox_service.ensure_repository_sandbox(session.id, source)
            else:
                sandbox_id = await sandbox_service.ensure_session_sandbox(session.id)
        except RepositorySourceError as exc:
            await sandbox_service.record_runtime_state(
                db,
                session_id=session.id,
                workspace_id=session.workspace_id,
                repo_id=session.repo_id,
                sandbox_id=session.sandbox_id or f"uninitialized-{session.id[:8]}",
                status="unavailable",
                last_error=str(exc),
            )
            await db.commit()
            raise exc.http_error() from exc

        session.sandbox_id = str(sandbox_id)
        await sandbox_service.record_runtime_state(
            db,
            session_id=session.id,
            workspace_id=session.workspace_id,
            repo_id=session.repo_id,
            sandbox_id=str(sandbox_id),
            status="ready",
            branch=branch,
            pinned_commit_sha=pinned_sha,
        )
        await db.commit()
        return SandboxContext(
            sandbox_id=str(sandbox_id),
            workspace_id=session.workspace_id,
            session_id=session.id,
            repo_id=session.repo_id,
            branch=branch,
            pinned_commit_sha=pinned_sha,
        )

    ws_res = await db.execute(select(Workspace).where(Workspace.id == workspace_or_session_id))
    workspace = ws_res.scalar_one_or_none()
    if workspace:
        await verify_workspace_access(workspace_or_session_id, user, db, min_role=min_role)
        sandbox_service = get_sandbox_service()
        sandbox_id = str(await sandbox_service.ensure_session_sandbox(workspace_or_session_id))
        return SandboxContext(
            sandbox_id=sandbox_id,
            workspace_id=workspace.id,
            session_id=workspace_or_session_id,
            repo_id=None,
        )

    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=f"Workspace or session '{workspace_or_session_id}' not found or access denied.",
    )


async def _resolve_sandbox_id(
    workspace_id: str,
    user: User,
    db: AsyncSession,
    min_role: UserRole = UserRole.VIEWER,
) -> str:
    ctx = await _resolve_sandbox_context(workspace_id, user, db, min_role=min_role)
    return ctx.sandbox_id


@router.get("/{workspace_id}/runtime")
async def get_workspace_runtime_status(
    workspace_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Reports real sandbox & interactive PTY runtime status without fabricating readiness."""
    session = await db.scalar(select(Session).where(Session.id == workspace_id))
    repo_name: str | None = None
    branch: str | None = None
    pinned_sha: str | None = None
    actual_ws_id = workspace_id
    repo_id: str | None = None
    if session:
        await verify_workspace_access(session.workspace_id, user, db, min_role=UserRole.VIEWER)
        actual_ws_id = session.workspace_id
        repo_id = session.repo_id
        pinned_sha = session.pinned_commit_sha
        if repo_id:
            repo = await db.get(Repository, repo_id)
            if repo:
                repo_name = repo.full_name
                branch = repo.default_branch
    else:
        await verify_workspace_access(workspace_id, user, db, min_role=UserRole.VIEWER)

    sandbox_service = get_sandbox_service()
    terminal_service = get_terminal_service()
    policy_ok, policy_reason = terminal_service.check_execution_policy(sandbox_service.adapter)

    if session:
        await _try_rehydrate_session_sandbox(session, db, persist_heartbeat=False)

    runtime_row = await db.scalar(select(SandboxRuntime).where(SandboxRuntime.session_id == workspace_id))
    in_memory_sbx = sandbox_service._sessions.get(workspace_id)
    in_memory_ready = bool(
        in_memory_sbx
        and in_memory_sbx in sandbox_service.adapter.active_sandboxes
        and sandbox_service.adapter.active_sandboxes[in_memory_sbx].is_dir()
    )

    if session and (session.mode in ("read_only", "plan_only") or session.permission_profile == "read_only"):
        terminal_ok = False
        terminal_reason = "Read-only session prohibits interactive execution."
    else:
        terminal_ok = policy_ok
        terminal_reason = policy_reason

    settings = get_settings()
    live_runtime_type = (
        "docker"
        if settings.sandbox_adapter == "docker"
        else ("local_isolated" if settings.enable_sandbox_execution else "unavailable")
    )

    return {
        "session_id": workspace_id,
        "workspace_id": actual_ws_id,
        "repo_id": repo_id,
        "repo_full_name": repo_name,
        "branch": (runtime_row.branch if runtime_row else None) or branch,
        "pinned_commit_sha": (runtime_row.pinned_commit_sha if runtime_row else None) or pinned_sha,
        "sandbox_id": in_memory_sbx or (runtime_row.sandbox_id if runtime_row else None),
        "sandbox_status": "ready" if in_memory_ready else (runtime_row.status if runtime_row else "uninitialized"),
        "runtime_type": live_runtime_type,
        "terminal_available": terminal_ok,
        "terminal_unavailable_reason": terminal_reason,
        "read_only": bool(
            session and (session.mode in ("read_only", "plan_only") or session.permission_profile == "read_only")
        ),
    }


@router.post("/{workspace_id}/runtime/init")
async def init_workspace_runtime(
    workspace_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Explicitly prepares the repository sandbox snapshot for editing/diffing."""
    ctx = await _resolve_sandbox_context(workspace_id, user, db, min_role=UserRole.VIEWER)
    return {
        "sandbox_id": ctx.sandbox_id,
        "workspace_id": ctx.workspace_id,
        "session_id": ctx.session_id,
        "repo_id": ctx.repo_id,
        "branch": ctx.branch,
        "pinned_commit_sha": ctx.pinned_commit_sha,
        "status": "ready",
    }


@router.get("/{workspace_id}/files")
async def get_workspace_files(
    workspace_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[dict[str, Any]]:
    """Returns directory file tree of the workspace sandbox with Git status badges."""
    sandbox_id = await _resolve_sandbox_id(workspace_id, user, db, min_role=UserRole.VIEWER)
    sandbox_service = get_sandbox_service()
    try:
        return list(sandbox_service.get_file_tree(sandbox_id))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to read workspace file tree: {e}") from e


@router.get("/{workspace_id}/files/search")
async def search_workspace_files(
    workspace_id: str,
    q: str = Query(..., min_length=1, max_length=200),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[dict[str, Any]]:
    """Searches text files inside the workspace sandbox."""
    sandbox_id = await _resolve_sandbox_id(workspace_id, user, db, min_role=UserRole.VIEWER)
    return get_sandbox_service().search_files(sandbox_id, q)


@router.get("/{workspace_id}/files/content", response_model=FileContentResponse)
async def read_file_content(
    workspace_id: str,
    path: str = Query(..., min_length=1),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> FileContentResponse:
    """Reads a file's content and version SHA-256 hash from the workspace sandbox."""
    sandbox_id = await _resolve_sandbox_id(workspace_id, user, db, min_role=UserRole.VIEWER)
    sandbox_service = get_sandbox_service()
    try:
        res = await sandbox_service.read_file(sandbox_id, path)
        return FileContentResponse(
            path=res["path"],
            content=res["content"],
            size=res["size"],
            sha256=res.get("sha256", ""),
            is_binary=bool(res.get("is_binary", False)),
        )
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=f"File not found: {path}") from e
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to read file: {e}") from e


@router.put("/{workspace_id}/files/content")
async def save_file_content(
    workspace_id: str,
    body: SaveFileRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Writes a file into the workspace sandbox with optional conflict detection (Maintainer+)."""
    sandbox_id = await _resolve_sandbox_id(workspace_id, user, db, min_role=UserRole.MAINTAINER)
    sandbox_service = get_sandbox_service()
    try:
        return dict(
            await sandbox_service.write_file(
                sandbox_id, body.path, body.content, expected_sha256=body.expected_sha256
            )
        )
    except FileConflictError as e:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "FILE_CONFLICT",
                "path": e.path,
                "expected_sha256": e.expected_sha256,
                "current_sha256": e.current_sha256,
                "message": str(e),
            },
        ) from e
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to write file: {e}") from e


@router.post("/{workspace_id}/files/create")
async def create_workspace_entry(
    workspace_id: str,
    body: CreateFileEntryRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Creates a new file or folder inside the sandbox (Maintainer+)."""
    sandbox_id = await _resolve_sandbox_id(workspace_id, user, db, min_role=UserRole.MAINTAINER)
    try:
        return await get_sandbox_service().create_entry(sandbox_id, body.path, body.type, body.content)
    except FileExistsError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Failed to create entry: {e}") from e


@router.post("/{workspace_id}/files/rename")
async def rename_workspace_entry(
    workspace_id: str,
    body: RenameFileEntryRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Renames or moves a file or folder inside the sandbox (Maintainer+)."""
    sandbox_id = await _resolve_sandbox_id(workspace_id, user, db, min_role=UserRole.MAINTAINER)
    try:
        return await get_sandbox_service().rename_entry(sandbox_id, body.old_path, body.new_path)
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except FileExistsError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Failed to rename entry: {e}") from e


@router.post("/{workspace_id}/files/duplicate")
async def duplicate_workspace_entry(
    workspace_id: str,
    body: DuplicateFileEntryRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Duplicates a file or directory within the sandbox (Maintainer+)."""
    sandbox_id = await _resolve_sandbox_id(workspace_id, user, db, min_role=UserRole.MAINTAINER)
    try:
        return await get_sandbox_service().duplicate_entry(sandbox_id, body.source_path, body.target_path)
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except FileExistsError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e)) from e


@router.delete("/{workspace_id}/files")
async def delete_workspace_entry(
    workspace_id: str,
    path: str = Query(..., min_length=1),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Deletes a file or directory from the sandbox (Maintainer+)."""
    sandbox_id = await _resolve_sandbox_id(workspace_id, user, db, min_role=UserRole.MAINTAINER)
    try:
        return await get_sandbox_service().delete_entry(sandbox_id, path)
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e)) from e


@router.get("/{workspace_id}/git/status")
async def get_workspace_git_status(
    workspace_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, str]:
    """Returns git status badges per modified path."""
    sandbox_id = await _resolve_sandbox_id(workspace_id, user, db, min_role=UserRole.VIEWER)
    return get_sandbox_service().get_git_status_map(sandbox_id)


@router.get("/{workspace_id}/git/diff")
async def get_workspace_diff(
    workspace_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Returns the unified git diff of all modifications inside the sandbox."""
    sandbox_id = await _resolve_sandbox_id(workspace_id, user, db, min_role=UserRole.VIEWER)
    sandbox_service = get_sandbox_service()
    try:
        diff_output = await sandbox_service.get_diff(sandbox_id)
        return {"diff": diff_output}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to calculate diff: {e}") from e


@router.post("/{workspace_id}/terminal/exec", response_model=ExecCommandResponse)
async def exec_terminal_command(
    workspace_id: str,
    body: ExecCommandRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ExecCommandResponse:
    """Executes a single non-interactive command inside the workspace sandbox and logs execution."""
    sandbox_id = await _resolve_sandbox_id(workspace_id, user, db, min_role=UserRole.MAINTAINER)
    sandbox_service = get_sandbox_service()

    try:
        result = await sandbox_service.exec_command(
            sandbox_id=sandbox_id,
            command=body.command,
            cwd=body.cwd or "",
            timeout_s=body.timeout_seconds,
        )

        cmd_record = TerminalCommand(
            id=str(uuid4()),
            session_id=workspace_id,
            command=body.command,
            exit_code=result["exit_code"],
            stdout=result["stdout"][:2000],
            stderr=result["stderr"][:2000],
            duration_ms=result["duration_ms"],
        )
        db.add(cmd_record)
        await db.commit()

        return ExecCommandResponse(
            exit_code=result["exit_code"],
            stdout=result["stdout"],
            stderr=result["stderr"],
            duration_ms=result["duration_ms"],
        )
    except PermissionError as e:
        raise HTTPException(status_code=503, detail={"code": "EXECUTION_UNAVAILABLE", "message": str(e)}) from e
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Terminal execution error: {e}") from e


@router.post("/{workspace_id}/terminal/sessions")
async def create_terminal_session(
    workspace_id: str,
    body: CreateTerminalSessionRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Creates a persistent interactive PTY terminal session inside the workspace sandbox."""
    ctx = await _resolve_sandbox_context(workspace_id, user, db, min_role=UserRole.MAINTAINER)
    sandbox_service = get_sandbox_service()
    terminal_service = get_terminal_service()
    try:
        handle = await terminal_service.create_session(
            db,
            workspace_id=workspace_id,
            session_id=ctx.session_id,
            repo_id=ctx.repo_id,
            user_id=user.id,
            sandbox_id=ctx.sandbox_id,
            adapter=sandbox_service.adapter,
            cols=body.cols,
            rows=body.rows,
        )
        return {
            "terminal_id": handle.terminal_id,
            "workspace_id": workspace_id,
            "session_id": handle.session_id,
            "sandbox_id": handle.sandbox_id,
            "status": handle.status,
            "shell": handle.shell_name,
            "cwd": handle.cwd,
            "cols": handle.cols,
            "rows": handle.rows,
        }
    except TerminalUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": exc.code, "message": exc.message},
        ) from exc


@router.get("/{workspace_id}/terminal/sessions")
async def list_terminal_sessions(
    workspace_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[dict[str, Any]]:
    """Lists interactive terminal sessions bound to this workspace/session."""
    await _resolve_sandbox_context(workspace_id, user, db, min_role=UserRole.VIEWER)
    handles = get_terminal_service().list_for_workspace(workspace_id)
    return [
        {
            "terminal_id": h.terminal_id,
            "workspace_id": h.workspace_id,
            "session_id": h.session_id,
            "status": h.status,
            "shell": h.shell_name,
            "cwd": h.cwd,
            "cols": h.cols,
            "rows": h.rows,
            "exit_code": h.exit_code,
        }
        for h in handles
    ]


@router.post("/{workspace_id}/terminal/sessions/{terminal_id}/ticket")
async def issue_terminal_ws_ticket(
    workspace_id: str,
    terminal_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, str]:
    """Issues a short-lived single-use WebSocket ticket bound to user, workspace, and terminal."""
    await _resolve_sandbox_context(workspace_id, user, db, min_role=UserRole.MAINTAINER)
    terminal_service = get_terminal_service()
    handle = terminal_service.get_handle(terminal_id)
    if not handle or handle.workspace_id != workspace_id or handle.user_id != user.id:
        raise HTTPException(status_code=404, detail="Terminal session not found or access denied")
    ticket = terminal_service.issue_ticket(
        terminal_id=terminal_id,
        workspace_id=workspace_id,
        user_id=user.id,
    )
    return {"ticket": ticket, "terminal_id": terminal_id}


@router.post("/{workspace_id}/terminal/sessions/{terminal_id}/resize")
async def resize_terminal_session(
    workspace_id: str,
    terminal_id: str,
    body: ResizeTerminalRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    await _resolve_sandbox_context(workspace_id, user, db, min_role=UserRole.MAINTAINER)
    handle = get_terminal_service().get_handle(terminal_id)
    if not handle or handle.workspace_id != workspace_id or handle.user_id != user.id:
        raise HTTPException(status_code=404, detail="Terminal session not found or access denied")
    await handle.resize(body.cols, body.rows)
    return {"terminal_id": terminal_id, "cols": handle.cols, "rows": handle.rows}


@router.post("/{workspace_id}/terminal/sessions/{terminal_id}/interrupt")
async def interrupt_terminal_session(
    workspace_id: str,
    terminal_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    await _resolve_sandbox_context(workspace_id, user, db, min_role=UserRole.MAINTAINER)
    handle = get_terminal_service().get_handle(terminal_id)
    if not handle or handle.workspace_id != workspace_id or handle.user_id != user.id:
        raise HTTPException(status_code=404, detail="Terminal session not found or access denied")
    await handle.interrupt()
    return {"terminal_id": terminal_id, "interrupted": True}


@router.get("/{workspace_id}/terminal/sessions/{terminal_id}/status")
async def get_terminal_session_status(
    workspace_id: str,
    terminal_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    await _resolve_sandbox_context(workspace_id, user, db, min_role=UserRole.VIEWER)
    handle = get_terminal_service().get_handle(terminal_id)
    if not handle or handle.workspace_id != workspace_id:
        raise HTTPException(status_code=404, detail="Terminal session not found")
    return {
        "terminal_id": handle.terminal_id,
        "status": handle.status,
        "shell": handle.shell_name,
        "cwd": handle.cwd,
        "cols": handle.cols,
        "rows": handle.rows,
        "exit_code": handle.exit_code,
    }


@router.delete("/{workspace_id}/terminal/sessions/{terminal_id}")
async def close_terminal_session(
    workspace_id: str,
    terminal_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    await _resolve_sandbox_context(workspace_id, user, db, min_role=UserRole.MAINTAINER)
    terminal_service = get_terminal_service()
    handle = terminal_service.get_handle(terminal_id)
    if not handle or handle.workspace_id != workspace_id or handle.user_id != user.id:
        raise HTTPException(status_code=404, detail="Terminal session not found or access denied")
    await terminal_service.close_session(terminal_id, db=db)
    return {"terminal_id": terminal_id, "closed": True}


def _origin_allowed(origin_header: str | None) -> bool:
    if not origin_header:
        return True
    settings = get_settings()
    if origin_header in settings.allowed_origins:
        return True
    parsed = urlparse(origin_header)
    return parsed.hostname in ("localhost", "127.0.0.1", "tauri.localhost")


@router.websocket("/{workspace_id}/terminal/ws")
async def terminal_websocket(
    websocket: WebSocket,
    workspace_id: str,
    ticket: str = Query(default=""),
) -> None:
    """Ticket-authenticated bidirectional WebSocket bridge for an interactive PTY session."""
    origin = websocket.headers.get("origin")
    if not _origin_allowed(origin):
        await websocket.close(code=4003, reason="Origin not allowed")
        return

    terminal_service = get_terminal_service()
    payload = terminal_service.consume_ticket(ticket, workspace_id)
    if payload is None:
        await websocket.close(code=4001, reason="Invalid or expired terminal ticket")
        return

    handle = terminal_service.get_handle(payload.terminal_id)
    if not handle or handle.workspace_id != workspace_id or handle.user_id != payload.user_id:
        await websocket.close(code=4003, reason="Terminal session unauthorized")
        return

    await websocket.accept()
    queue = handle.subscribe()
    try:
        await websocket.send_json(
            {
                "type": "status",
                "status": "connected" if handle.status == "active" else handle.status,
                "terminal_id": handle.terminal_id,
                "shell": handle.shell_name,
                "cwd": handle.cwd,
            }
        )
        scrollback = handle.snapshot_scrollback()
        if scrollback:
            await websocket.send_json({"type": "output", "data": scrollback})

        async def _send_loop() -> None:
            while True:
                msg = await queue.get()
                await websocket.send_json(msg)

        async def _recv_loop() -> None:
            while True:
                raw = await websocket.receive_text()
                try:
                    frame = json.loads(raw)
                except json.JSONDecodeError:
                    await handle.write_input(raw)
                    continue
                if not isinstance(frame, dict):
                    continue
                ftype = frame.get("type")
                if ftype == "input":
                    await handle.write_input(str(frame.get("data") or ""))
                elif ftype == "resize":
                    await handle.resize(int(frame.get("cols") or 120), int(frame.get("rows") or 32))
                elif ftype == "interrupt":
                    await handle.interrupt()
                elif ftype == "ping":
                    await websocket.send_json({"type": "pong"})

        sender = asyncio.create_task(_send_loop())
        receiver = asyncio.create_task(_recv_loop())
        done, pending = await asyncio.wait({sender, receiver}, return_when=asyncio.FIRST_COMPLETED)
        for task in pending:
            task.cancel()
        for task in done:
            exc = task.exception()
            if exc and not isinstance(exc, (WebSocketDisconnect, asyncio.CancelledError)):
                logger.debug("Terminal WebSocket task error: %s", exc)
    except WebSocketDisconnect:
        pass
    finally:
        handle.unsubscribe(queue)
