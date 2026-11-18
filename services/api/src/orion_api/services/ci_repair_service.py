"""CI Repair task creation service ensuring unified metadata for webhook and manual execution."""

from __future__ import annotations

import hashlib
import re
from datetime import datetime
from typing import Any
from uuid import uuid4

from fastapi import HTTPException, status
from orion_api.db.models import OutboxEvent, Repository, Run, Task
from orion_contracts.models import RunStatus, WorkflowType
from sqlalchemy.ext.asyncio import AsyncSession

_SHA_RE = re.compile(r"^[0-9a-fA-F]{40}$")


def compute_event_semantic_key(
    repo_id: str,
    workflow_type: str,
    source_kind: str,
    source_id: str,
    head_sha: str,
) -> str:
    """Computes a deterministic semantic identity hash for a task."""
    raw = f"{repo_id}:{workflow_type}:{source_kind}:{source_id}:{head_sha.lower()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


async def create_ci_repair_task(
    db: AsyncSession,
    *,
    repo: Repository,
    workflow_run: dict[str, Any],
    head_sha: str,
    source_kind: str,
    source_id: str,
    semantic_key: str | None = None,
    created_by_user_id: str | None = None,
    objective: str | None = None,
    github_delivery_id: str | None = None,
) -> tuple[Task, Run, OutboxEvent]:
    """Creates a validated CI repair Task, initial Run, and OutboxEvent transactionally.

    Persists all metadata required by the worker:
    - github_run_id
    - head_branch
    - workflow_name
    - conclusion
    - original html_url
    - failure_context
    - semantic idempotency key
    """
    clean_sha = head_sha.strip().lower()
    if not _SHA_RE.match(clean_sha) or set(clean_sha) == {"0"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="INVALID_HEAD_SHA: Genuine 40-character hexadecimal commit SHA is required.",
        )

    github_run_id = int(workflow_run.get("id") or 0)
    if not github_run_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="MISSING_GITHUB_RUN_ID: Workflow run must have a positive integer GitHub run ID.",
        )

    conclusion = str(workflow_run.get("conclusion") or "").lower()
    if conclusion not in ("failure", "timed_out"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"INVALID_CONCLUSION: Only failed or timed-out CI runs can be repaired; got '{conclusion}'.",
        )

    head_branch = str(workflow_run.get("head_branch") or "")
    workflow_name = str(workflow_run.get("name") or "CI workflow")
    html_url = str(workflow_run.get("html_url") or "")
    run_attempt = workflow_run.get("run_attempt")
    event = workflow_run.get("event")

    task_id = str(uuid4())
    run_id = str(uuid4())

    task_objective = objective or f"Diagnose and repair failing CI check '{workflow_name}' on {clean_sha[:7]}"
    task_semantic_key = semantic_key or compute_event_semantic_key(
        repo.id,
        WorkflowType.CI_REPAIR.value,
        source_kind,
        source_id,
        clean_sha,
    )

    failure_context: dict[str, Any] = {
        "workflow_run_id": github_run_id,
        "workflow_name": workflow_name,
        "head_sha": clean_sha,
        "head_branch": head_branch,
        "html_url": html_url,
        "conclusion": conclusion,
        "event": event,
        "run_attempt": run_attempt,
        "repository_full_name": repo.full_name,
        "source_kind": source_kind,
        "source_id": source_id,
    }
    if github_delivery_id:
        failure_context["github_delivery_id"] = github_delivery_id

    new_task = Task(
        id=task_id,
        workspace_id=repo.workspace_id,
        repo_id=repo.id,
        workflow_type=WorkflowType.CI_REPAIR.value,
        source_kind=source_kind,
        source_id=source_id,
        semantic_key=task_semantic_key,
        objective=task_objective,
        status=RunStatus.QUEUED.value,
        created_by=created_by_user_id,
    )
    db.add(new_task)

    new_run = Run(
        id=run_id,
        task_id=task_id,
        attempt=1,
        status=RunStatus.PLANNING.value,
        base_commit_sha=clean_sha,
        started_at=datetime.utcnow(),
        github_run_id=github_run_id,
        head_branch=head_branch,
        workflow_name=workflow_name,
        failure_context_json=failure_context,
    )
    db.add(new_run)

    outbox_event = OutboxEvent(
        id=str(uuid4()),
        event_type="task.dispatched",
        aggregate_type="task",
        aggregate_id=task_id,
        payload_json={
            "task_id": task_id,
            "run_id": run_id,
            "repo_id": repo.id,
            "workspace_id": repo.workspace_id,
            "workflow_type": WorkflowType.CI_REPAIR.value,
            "base_commit_sha": clean_sha,
            "source_kind": source_kind,
            "source_id": source_id,
            "objective": task_objective,
            "failure_context": failure_context,
        },
        status="PENDING",
    )
    db.add(outbox_event)

    return new_task, new_run, outbox_event
