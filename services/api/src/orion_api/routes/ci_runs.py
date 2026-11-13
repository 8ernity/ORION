"""CI Workflow Runs and Manual Repair Trigger API endpoints."""

from __future__ import annotations

import logging
from datetime import datetime
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, status
from orion_api.auth.dependencies import (
    get_current_user,
    verify_workspace_access,
)
from orion_api.db.models import OutboxEvent, Repository, Run, Task, User
from orion_api.db.session import get_db
from orion_contracts.models import RunStatus, UserRole, WorkflowType
from orion_contracts.tasks import TaskSummary
from orion_worker.github_broker import get_default_github_broker
from pydantic import BaseModel
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

router = APIRouter(tags=["ci-runs"])


class CIRunSummary(BaseModel):
    id: str
    repo_id: str
    github_run_id: int | None = None
    name: str
    head_sha: str
    status: str
    conclusion: str | None = None
    html_url: str | None = None
    created_at: datetime
    can_repair: bool = True


class TriggerRepairRequest(BaseModel):
    head_sha: str | None = None
    objective: str | None = None


@router.get("/api/v1/repos/{repo_id}/ci-runs", response_model=list[CIRunSummary])
async def list_repo_ci_runs(
    repo_id: UUID,
    limit: int = Query(20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[CIRunSummary]:
    """Lists recent CI workflow runs for the specified repository."""
    stmt = select(Repository).where(Repository.id == str(repo_id))
    result = await db.execute(stmt)
    repo = result.scalar_one_or_none()
    if not repo:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Repository not found")

    await verify_workspace_access(repo.workspace_id, current_user, db, min_role=UserRole.VIEWER)

    # 1. Fetch any live GitHub Actions workflow runs via broker
    broker = get_default_github_broker()
    gh_runs = await broker.get_workflow_runs(repo.full_name)

    results: list[CIRunSummary] = []
    if gh_runs:
        for r in gh_runs[:limit]:
            results.append(
                CIRunSummary(
                    id=str(r.get("id")),
                    repo_id=str(repo.id),
                    github_run_id=r.get("id"),
                    name=r.get("name", "CI Workflow"),
                    head_sha=r.get("head_sha", "unknown"),
                    status=r.get("status", "completed"),
                    conclusion=r.get("conclusion"),
                    html_url=r.get("html_url"),
                    created_at=datetime.utcnow(),
                    can_repair=r.get("conclusion") in ("failure", "timed_out"),
                )
            )

    # 2. Augment with local tasks / runs for this repo
    tasks_stmt = (
        select(Task, Run)
        .join(Run, Task.id == Run.task_id)
        .where(Task.repo_id == str(repo_id), Task.workflow_type == WorkflowType.CI_REPAIR.value)
        .order_by(desc(Task.created_at))
        .limit(limit)
    )
    tasks_res = await db.execute(tasks_stmt)
    for task, run in tasks_res.all():
        results.append(
            CIRunSummary(
                id=task.id,
                repo_id=str(repo.id),
                github_run_id=None,
                name=task.objective,
                head_sha=run.base_commit_sha,
                status=task.status,
                conclusion="failure" if task.status == "FAILED" else "success",
                html_url=None,
                created_at=task.created_at,
                can_repair=task.status in ("FAILED", "BLOCKED"),
            )
        )

    return results[:limit]


@router.post(
    "/api/v1/repos/{repo_id}/ci-runs/{run_id}/repair",
    response_model=TaskSummary,
    status_code=status.HTTP_202_ACCEPTED,
)
async def trigger_ci_run_repair(
    repo_id: UUID,
    run_id: str,
    body: TriggerRepairRequest | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> TaskSummary:
    """Manually triggers an autonomous CI repair pipeline for a failed CI run (Maintainer+)."""
    stmt = select(Repository).where(Repository.id == str(repo_id))
    result = await db.execute(stmt)
    repo = result.scalar_one_or_none()
    if not repo:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Repository not found")

    await verify_workspace_access(repo.workspace_id, current_user, db, min_role=UserRole.MAINTAINER)

    task_id = str(uuid4())
    execution_run_id = str(uuid4())
    head_sha = (body and body.head_sha) or "HEAD"
    objective = (body and body.objective) or f"Manual CI failure repair for workflow run {run_id}"
    semantic_key = f"manual_ci_repair:{repo.id}:{run_id}:{head_sha[:8]}"

    new_task = Task(
        id=task_id,
        workspace_id=repo.workspace_id,
        repo_id=repo.id,
        workflow_type=WorkflowType.CI_REPAIR.value,
        source_kind="manual_trigger",
        source_id=run_id,
        semantic_key=semantic_key,
        objective=objective,
        status=RunStatus.QUEUED.value,
        created_by=current_user.id,
    )
    db.add(new_task)

    new_run = Run(
        id=execution_run_id,
        task_id=task_id,
        attempt=1,
        status=RunStatus.PLANNING.value,
        base_commit_sha=head_sha,
        started_at=datetime.utcnow(),
    )
    db.add(new_run)

    outbox_event = OutboxEvent(
        id=str(uuid4()),
        event_type="task.dispatched",
        aggregate_type="task",
        aggregate_id=task_id,
        payload_json={
            "task_id": task_id,
            "run_id": execution_run_id,
            "repo_id": repo.id,
            "workspace_id": repo.workspace_id,
            "workflow_type": WorkflowType.CI_REPAIR.value,
            "base_commit_sha": head_sha,
            "source_kind": "manual_trigger",
            "source_id": run_id,
            "objective": objective,
        },
        status="PENDING",
    )
    db.add(outbox_event)
    await db.commit()

    return TaskSummary(
        task_id=UUID(task_id),
        repo_id=UUID(repo.id),
        workflow_type=WorkflowType.CI_REPAIR,
        status=RunStatus.QUEUED,
        objective=objective,
        created_at=new_task.created_at,
    )
