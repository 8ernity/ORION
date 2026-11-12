"""Repository enrollment, enablement, and emergency disable controls."""

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from orion_api.auth.dependencies import (
    get_current_user,
    get_user_workspace_ids,
    require_role,
)
from orion_api.db.models import Approval, AuditEvent, Repository, Run, Task, User
from orion_api.db.session import get_db
from orion_contracts.models import ApprovalStatus, RunStatus, UserRole
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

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
