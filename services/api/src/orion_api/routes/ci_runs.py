"""CI Workflow Runs and Manual Repair Trigger API endpoints."""

from __future__ import annotations

import logging
import re
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, status
from orion_api.auth.dependencies import (
    get_current_user,
    verify_workspace_access,
)
from orion_api.db.models import Installation, OutboxEvent, Repository, Run, Task, User
from orion_api.db.session import get_db
from orion_contracts.models import RunStatus, UserRole, WorkflowType
from orion_contracts.tasks import TaskSummary
from orion_worker.github_broker import get_github_broker_for_installation
from pydantic import BaseModel
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

router = APIRouter(tags=["ci-runs"])

_SHA_RE = re.compile(r"^[0-9a-f]{40}$")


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
    # Distinguishes a real GitHub Actions run from an ORION task row. They must
    # never be presented as the same kind of status.
    source: str = "github"


class TriggerRepairRequest(BaseModel):
    head_sha: str | None = None
    objective: str | None = None


async def _authorized_installation_broker(
    db: AsyncSession,
    repo: Repository,
) -> Any:
    """Returns a short-lived, installation-scoped broker for this repository."""
    inst_stmt = select(Installation).where(
        Installation.id == repo.installation_id,
        Installation.workspace_id == repo.workspace_id,
    )
    inst_res = await db.execute(inst_stmt)
    installation = inst_res.scalar_one_or_none()
    if not installation or not installation.active or installation.suspended_at:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="INSTALLATION_INACTIVE: GitHub App installation is missing, suspended, or deleted.",
        )
    broker = get_github_broker_for_installation(int(installation.github_installation_id))
    await broker.authenticate_as_installation(int(installation.github_installation_id))
    return broker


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

    # 1. Fetch live GitHub Actions workflow runs through the repository's own
    #    installation token. Never use a global PAT/default broker for tenant data.
    try:
        broker = await _authorized_installation_broker(db, repo)
        gh_runs = await broker.get_workflow_runs(repo.full_name)
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001 - report unavailability honestly
        logger.warning("Could not list GitHub workflow runs: %s", type(exc).__name__)
        gh_runs = []

    results: list[CIRunSummary] = []
    if gh_runs:
        for r in gh_runs[:limit]:
            conclusion = r.get("conclusion")
            results.append(
                CIRunSummary(
                    id=str(r.get("id")),
                    repo_id=str(repo.id),
                    github_run_id=r.get("id"),
                    name=r.get("name", "CI Workflow"),
                    head_sha=r.get("head_sha", ""),
                    status=r.get("status", "completed"),
                    conclusion=conclusion,
                    html_url=r.get("html_url"),
                    created_at=datetime.utcnow(),
                    can_repair=(
                        repo.enable_repair
                        and repo.enable_monitoring
                        and conclusion in ("failure", "timed_out")
                    ),
                    source="github",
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
        # An ORION task is not a GitHub workflow result. Preserve its actual
        # status and leave `conclusion` unset instead of inventing success/failure.
        task_status = str(task.status)
        results.append(
            CIRunSummary(
                id=task.id,
                repo_id=str(repo.id),
                github_run_id=run.github_run_id,
                name=task.objective,
                head_sha=run.base_commit_sha,
                status=task_status,
                conclusion=None,
                html_url=None,
                created_at=task.created_at,
                can_repair=(
                    repo.enable_repair and repo.enable_monitoring and task_status in ("FAILED", "BLOCKED")
                ),
                source="orion",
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

    # Same consent gates as webhook ingestion. A manual call must not bypass them.
    if not repo.enabled or not repo.enable_monitoring or not repo.enable_diagnosis:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="CONSENT_REQUIRED: CI monitoring and diagnosis must be enabled for this repository.",
        )
    if not repo.enable_repair:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="REPAIR_NOT_CONSENTED: Repair is disabled for this repository.",
        )
    allowed_workflows = [str(item) for item in (repo.allowed_workflows_json or [])]
    if allowed_workflows and WorkflowType.CI_REPAIR.value not in allowed_workflows:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="WORKFLOW_NOT_ALLOWED: CI_REPAIR is not in the repository workflow allowlist.",
        )

    if not str(run_id).isdigit():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="INVALID_RUN_ID: A numeric GitHub workflow run ID is required.",
        )
    github_run_id = int(run_id)

    # Resolve the true failure server-side. The client cannot supply an arbitrary SHA.
    try:
        broker = await _authorized_installation_broker(db, repo)
        workflow_run = await broker.get_workflow_run(repo.full_name, github_run_id)
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.warning("Could not verify workflow run %s: %s", github_run_id, type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="GITHUB_RUN_LOOKUP_FAILED: Could not verify the workflow run with GitHub.",
        ) from exc

    if not workflow_run:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="RUN_NOT_FOUND: GitHub has no workflow run with that ID for this repository.",
        )
    if str(workflow_run.get("repository", {}).get("full_name") or repo.full_name) != repo.full_name:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="RUN_REPOSITORY_MISMATCH: Workflow run does not belong to this repository.",
        )
    if workflow_run.get("conclusion") not in ("failure", "timed_out"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="RUN_NOT_FAILING: Only genuinely failing or timed-out workflow runs can be repaired.",
        )

    head_sha = str(workflow_run.get("head_sha") or "")
    if not _SHA_RE.match(head_sha) or set(head_sha) == {"0"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="INVALID_HEAD_SHA: GitHub did not return a valid failed-commit SHA.",
        )
    if body and body.head_sha and body.head_sha.lower() != head_sha:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="SHA_MISMATCH: Repair must target the exact failed workflow commit.",
        )

    head_branch = str(workflow_run.get("head_branch") or "")
    if repo.allowed_branches_json and head_branch:
        allowed_branches = [str(item) for item in repo.allowed_branches_json]
        if allowed_branches and not any(
            re.fullmatch(
                pattern.replace("*", ".*"),
                head_branch,
            )
            for pattern in allowed_branches
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="BRANCH_NOT_ALLOWED: The failed branch is not in the repository allowlist.",
            )

    task_id = str(uuid4())
    execution_run_id = str(uuid4())
    workflow_name = str(workflow_run.get("name") or "CI workflow")
    objective = (body and body.objective) or (f"Repair failing workflow '{workflow_name}' at {head_sha[:12]}")
    semantic_key = f"manual_ci_repair:{repo.id}:{github_run_id}:{head_sha}"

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
