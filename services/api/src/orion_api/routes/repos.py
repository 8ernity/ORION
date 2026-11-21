"""Repository enrollment, enablement, and emergency disable controls."""

import logging
from collections.abc import AsyncGenerator
from datetime import datetime
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from orion_api.auth.dependencies import (
    get_current_user,
    get_user_workspace_ids,
    require_role,
)
from orion_api.config import get_settings
from orion_api.db.models import Approval, AuditEvent, Installation, Repository, Run, Task, User
from orion_api.db.session import get_db
from orion_contracts.models import ApprovalStatus, RunStatus, UserRole
from orion_worker.github_broker import get_installation_access_token
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

router = APIRouter(tags=["repositories"])


class RepoSummary(BaseModel):
    id: str
    workspace_id: str
    installation_id: str
    github_repo_id: int
    full_name: str
    default_branch: str
    enabled: bool


@router.get(
    "/workspaces/{workspace_id}/repos",
    response_model=list[RepoSummary],
    dependencies=[Depends(require_role(UserRole.VIEWER))],
)
@router.get(
    "/api/v1/workspaces/{workspace_id}/repos",
    response_model=list[RepoSummary],
    dependencies=[Depends(require_role(UserRole.VIEWER))],
)
async def list_workspace_repositories(
    workspace_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> list[RepoSummary]:
    """Lists repositories enrolled within a workspace."""
    stmt = select(Repository).where(Repository.workspace_id == str(workspace_id))
    result = await db.execute(stmt)
    records = result.scalars().all()

    return [
        RepoSummary(
            id=r.id,
            workspace_id=r.workspace_id,
            installation_id=r.installation_id,
            github_repo_id=r.github_repo_id,
            full_name=r.full_name,
            default_branch=r.default_branch,
            enabled=r.enabled,
        )
        for r in records
    ]


@router.get(
    "/api/v1/repos",
    response_model=list[RepoSummary],
)
async def list_all_repositories(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[RepoSummary]:
    """Lists enrolled repositories accessible to the authenticated user's workspaces."""
    user_ws_ids = await get_user_workspace_ids(current_user.id, db)
    if not user_ws_ids:
        return []

    stmt = select(Repository).where(Repository.workspace_id.in_(user_ws_ids))
    result = await db.execute(stmt)
    records = result.scalars().all()
    return [
        RepoSummary(
            id=r.id,
            workspace_id=r.workspace_id,
            installation_id=r.installation_id,
            github_repo_id=r.github_repo_id,
            full_name=r.full_name,
            default_branch=r.default_branch,
            enabled=r.enabled,
        )
        for r in records
    ]


@router.post(
    "/repos/{repo_id}/enable",
    response_model=RepoSummary,
    dependencies=[Depends(require_role(UserRole.ADMIN))],
)
@router.post(
    "/api/v1/repos/{repo_id}/enable",
    response_model=RepoSummary,
    dependencies=[Depends(require_role(UserRole.ADMIN))],
)
async def enable_repository(
    repo_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RepoSummary:
    """Enables automation workflows for a repository (Admin+)."""
    stmt = select(Repository).where(Repository.id == str(repo_id))
    result = await db.execute(stmt)
    repo = result.scalar_one_or_none()

    if not repo:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Repository not found")

    repo.enabled = True

    # Record audit event
    audit = AuditEvent(
        workspace_id=repo.workspace_id,
        repo_id=repo.id,
        actor_type="user",
        actor_id=current_user.id,
        action="repo.enable",
        decision="allowed",
        metadata_json={"repo_full_name": repo.full_name},
    )
    db.add(audit)
    await db.commit()

    return RepoSummary(
        id=repo.id,
        workspace_id=repo.workspace_id,
        installation_id=repo.installation_id,
        github_repo_id=repo.github_repo_id,
        full_name=repo.full_name,
        default_branch=repo.default_branch,
        enabled=repo.enabled,
    )


@router.post(
    "/repos/{repo_id}/disable",
    response_model=RepoSummary,
    dependencies=[Depends(require_role(UserRole.ADMIN))],
)
@router.post(
    "/api/v1/repos/{repo_id}/disable",
    response_model=RepoSummary,
    dependencies=[Depends(require_role(UserRole.ADMIN))],
)
async def emergency_disable_repository(
    repo_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RepoSummary:
    """Emergency disables automation for a repository, immediately cancelling active tasks and revoking approvals."""
    stmt = select(Repository).where(Repository.id == str(repo_id))
    result = await db.execute(stmt)
    repo = result.scalar_one_or_none()

    if not repo:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Repository not found")

    repo.enabled = False

    # Cancel all non-terminal tasks for this repo
    tasks_stmt = select(Task).where(
        Task.repo_id == str(repo_id),
        Task.status.not_in(
            [
                RunStatus.SUCCEEDED.value,
                RunStatus.BLOCKED.value,
                RunStatus.FAILED.value,
                RunStatus.CANCELLED.value,
                RunStatus.TIMED_OUT.value,
            ]
        ),
    )
    tasks_res = await db.execute(tasks_stmt)
    active_tasks = tasks_res.scalars().all()

    cancelled_task_ids = []
    for task in active_tasks:
        task.status = RunStatus.CANCELLED.value
        task.updated_at = datetime.utcnow()
        cancelled_task_ids.append(task.id)

    # Cancel active runs belonging to cancelled tasks
    if cancelled_task_ids:
        runs_stmt = select(Run).where(
            Run.task_id.in_(cancelled_task_ids),
            Run.finished_at.is_(None),
        )
        runs_res = await db.execute(runs_stmt)
        for run in runs_res.scalars().all():
            run.status = RunStatus.CANCELLED.value
            run.finished_at = datetime.utcnow()

        # Revoke pending approvals
        approvals_stmt = (
            select(Approval)
            .join(Run, Approval.run_id == Run.id)
            .where(
                Run.task_id.in_(cancelled_task_ids),
                Approval.status == ApprovalStatus.PENDING.value,
            )
        )
        approvals_res = await db.execute(approvals_stmt)
        for apprv in approvals_res.scalars().all():
            apprv.status = ApprovalStatus.REVOKED.value
            apprv.decided_at = datetime.utcnow()
            apprv.decided_by = current_user.id

    # Record audit event
    audit = AuditEvent(
        workspace_id=repo.workspace_id,
        repo_id=repo.id,
        actor_type="user",
        actor_id=current_user.id,
        action="repo.emergency_disable",
        decision="allowed",
        metadata_json={
            "repo_full_name": repo.full_name,
            "cancelled_tasks_count": len(cancelled_task_ids),
        },
    )
    db.add(audit)
    await db.commit()

    return RepoSummary(
        id=repo.id,
        workspace_id=repo.workspace_id,
        installation_id=repo.installation_id,
        github_repo_id=repo.github_repo_id,
        full_name=repo.full_name,
        default_branch=repo.default_branch,
        enabled=repo.enabled,
    )


@router.get("/api/v1/repos/{repo_id}/snapshot")
async def get_repository_snapshot_archive(
    repo_id: str,
    sha: str | None = Query(None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> StreamingResponse:
    """Streams a verified repository tarball archive at a specific commit SHA."""
    stmt = (
        select(Repository, Installation)
        .join(Installation, Repository.installation_id == Installation.id)
        .where(Repository.id == repo_id)
    )
    res = await db.execute(stmt)
    row = res.first()
    if not row:
        raise HTTPException(status_code=404, detail=f"Repository '{repo_id}' not found")

    repo, installation = row
    user_ws_ids = await get_user_workspace_ids(current_user.id, db)
    if repo.workspace_id not in user_ws_ids:
        raise HTTPException(status_code=403, detail="Access denied to this repository's workspace")

    settings = get_settings()
    token = None
    if settings.github_app_private_key and settings.github_app_id:
        try:
            token = await get_installation_access_token(
                app_id=settings.github_app_id,
                private_key_pem=settings.github_app_private_key,
                installation_id=int(installation.github_installation_id),
            )
        except Exception as exc:
            logger.warning("Could not obtain GitHub installation token for %s: %s", repo.full_name, exc)

    target_sha = sha
    if not target_sha:
        branch = repo.default_branch or "main"
        url = f"https://api.github.com/repos/{repo.full_name}/commits/{branch}"
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "ORION-Autonomous-Platform",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"
        async with httpx.AsyncClient(timeout=20.0) as client:
            res_commit = await client.get(url, headers=headers)
            if res_commit.status_code != 200:
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail=f"Failed to resolve commit SHA for branch '{branch}' from GitHub: HTTP {res_commit.status_code}",
                )
            target_sha = res_commit.json().get("sha")

    if not target_sha or len(target_sha) != 40:
        raise HTTPException(status_code=400, detail="Invalid commit SHA for snapshot")

    tar_url = f"https://api.github.com/repos/{repo.full_name}/tarball/{target_sha}"
    req_headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "ORION-Autonomous-Platform",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        req_headers["Authorization"] = f"Bearer {token}"

    client = httpx.AsyncClient(timeout=120.0, follow_redirects=True)
    try:
        gh_req = client.build_request("GET", tar_url, headers=req_headers)
        gh_res = await client.send(gh_req, stream=True)
        if gh_res.status_code != 200:
            await gh_res.aclose()
            await client.aclose()
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"GitHub archive download failed with HTTP {gh_res.status_code}",
            )

        async def stream_body() -> AsyncGenerator[bytes, None]:
            try:
                async for chunk in gh_res.aiter_bytes():
                    yield chunk
            finally:
                await gh_res.aclose()
                await client.aclose()

        headers_out = {
            "Content-Type": "application/gzip",
            "Content-Disposition": f'attachment; filename="{repo.full_name.replace("/", "_")}_{target_sha[:12]}.tar.gz"',
            "X-Commit-SHA": target_sha,
        }
        return StreamingResponse(stream_body(), media_type="application/gzip", headers=headers_out)
    except HTTPException:
        raise
    except Exception as exc:
        await client.aclose()
        logger.error("Failed to stream repository snapshot for %s: %s", repo.full_name, exc)
        raise HTTPException(status_code=502, detail=f"Failed to stream repository snapshot: {exc}") from exc
