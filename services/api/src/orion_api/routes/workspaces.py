"""API routes for workspace filesystem, git diff, and sandbox terminal execution."""

from typing import Any
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from orion_api.auth.dependencies import get_current_user
from orion_api.db.models import Session, TerminalCommand, User
from orion_api.db.session import get_db
from orion_api.services.sandbox_service import get_sandbox_service
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/api/v1/workspaces", tags=["workspaces"])


class SaveFileRequest(BaseModel):
    path: str = Field(..., min_length=1)
    content: str


class ExecCommandRequest(BaseModel):
    command: str = Field(..., min_length=1)
    cwd: str | None = ""
    timeout_seconds: int = Field(default=60, ge=1, le=300)


class FileContentResponse(BaseModel):
    path: str
    content: str
    size: int


class ExecCommandResponse(BaseModel):
    exit_code: int
    stdout: str
    stderr: str
    duration_ms: int


async def _resolve_sandbox_id(workspace_id: str, db: AsyncSession) -> str:
    """Resolves workspace_id to an active sandbox ID."""
    # Check if workspace_id is a direct session_id
    res = await db.execute(select(Session).where(Session.id == workspace_id))
    session = res.scalar_one_or_none()
    if session and session.sandbox_id:
        return session.sandbox_id

    # Fallback to direct sandbox_id format sbx-{workspace_id}
    sandbox_service = get_sandbox_service()
    return await sandbox_service.ensure_session_sandbox(workspace_id)


@router.get("/{workspace_id}/files")
async def get_workspace_files(
    workspace_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[dict[str, Any]]:
    """Returns directory file tree of the workspace sandbox."""
    sandbox_id = await _resolve_sandbox_id(workspace_id, db)
    sandbox_service = get_sandbox_service()
    try:
        return sandbox_service.get_file_tree(sandbox_id)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to read workspace file tree: {e}") from e


@router.get("/{workspace_id}/files/content", response_model=FileContentResponse)
async def read_file_content(
    workspace_id: str,
    path: str = Query(..., min_length=1),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> FileContentResponse:
    """Reads a file's content from the workspace sandbox."""
    sandbox_id = await _resolve_sandbox_id(workspace_id, db)
    sandbox_service = get_sandbox_service()
    try:
        res = await sandbox_service.read_file(sandbox_id, path)
        return FileContentResponse(
            path=res["path"],
            content=res["content"],
            size=res["size"],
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
    """Writes or saves a file directly into the workspace sandbox."""
    sandbox_id = await _resolve_sandbox_id(workspace_id, db)
    sandbox_service = get_sandbox_service()
    try:
        return await sandbox_service.write_file(sandbox_id, body.path, body.content)
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to write file: {e}") from e


@router.get("/{workspace_id}/git/diff")
async def get_workspace_diff(
    workspace_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Returns the unified git diff of all modifications inside the sandbox."""
    sandbox_id = await _resolve_sandbox_id(workspace_id, db)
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
    """Executes a command inside the workspace sandbox and logs execution."""
    sandbox_id = await _resolve_sandbox_id(workspace_id, db)
    sandbox_service = get_sandbox_service()

    try:
        result = await sandbox_service.exec_command(
            sandbox_id=sandbox_id,
            command=body.command,
            cwd=body.cwd or "",
            timeout_s=body.timeout_seconds,
        )

        # Log command execution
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
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Terminal execution error: {e}") from e
