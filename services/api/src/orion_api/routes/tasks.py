"""Task endpoints for listing, details, cancellation, and event streaming."""

import asyncio
import hashlib
import json
from collections.abc import AsyncGenerator
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from orion_api.auth.crypto import decrypt_token
from orion_api.auth.dependencies import (
    get_current_user,
    get_user_workspace_ids,
    verify_workspace_access,
)
from orion_api.db.models import Artifact, OutboxEvent, Repository, Run, Task, TaskEvent, User, WorkspaceMember
from orion_api.db.session import get_db
from orion_contracts.models import RunStatus, UserRole, WorkflowType
from orion_contracts.tasks import (
    ArtifactEvidence,
    CheckEvidence,
    RunDetail,
    TaskCreateRequest,
    TaskDetail,
    TaskSummary,
)
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/api/v1/tasks", tags=["tasks"])


@router.get("", response_model=list[TaskSummary])
async def list_tasks(
    repo_id: UUID | None = Query(None),
    workflow_type: WorkflowType | None = Query(None),
    status_filter: RunStatus | None = Query(None, alias="status"),
    limit: int = Query(50, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[TaskSummary]:
    """Lists engineering tasks accessible to the authenticated user's workspaces."""
    user_ws_ids = await get_user_workspace_ids(current_user.id, db)
    if not user_ws_ids:
        return []

    stmt = select(Task).where(Task.workspace_id.in_(user_ws_ids)).order_by(desc(Task.created_at)).limit(limit)
    if repo_id:
        stmt = stmt.where(Task.repo_id == str(repo_id))
    if workflow_type:
        stmt = stmt.where(Task.workflow_type == workflow_type.value)
    if status_filter:
        stmt = stmt.where(Task.status == status_filter.value)

    result = await db.execute(stmt)
    tasks = result.scalars().all()

    summaries = []
    for t in tasks:
        summaries.append(
            TaskSummary(
                task_id=UUID(t.id),
                repo_id=UUID(t.repo_id),
                workflow_type=WorkflowType(t.workflow_type),
                status=RunStatus(t.status),
                objective=t.objective,
                created_at=t.created_at,
            )
        )
    return summaries


@router.post("", response_model=TaskSummary, status_code=status.HTTP_202_ACCEPTED)
async def create_task(
    request: TaskCreateRequest,
    idempotency_key: str | None = Header(None, alias="Idempotency-Key"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> TaskSummary:
    """Creates a new engineering task with idempotency handling."""
    # 1. Verify repository exists and caller has editor/maintainer access BEFORE idempotency lookup
    repo_stmt = select(Repository).where(Repository.id == str(request.repo_id))
    repo_res = await db.execute(repo_stmt)
    repo = repo_res.scalar_one_or_none()
    if not repo:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Repository not found")

    mem_stmt = select(WorkspaceMember).where(
        WorkspaceMember.workspace_id == repo.workspace_id,
        WorkspaceMember.user_id == current_user.id,
    )
    mem_res = await db.execute(mem_stmt)
    member = mem_res.scalar_one_or_none()
    if not member:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not authorized to create tasks in this repository's workspace",
        )
    if member.role.lower() not in ("editor", "maintainer", "admin", "owner"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Creating engineering tasks requires editor or maintainer role; user has '{member.role}'.",
        )

    # 1.1 Verify repository consent and workflow allowlist
    if not repo.enabled:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="REPOSITORY_DISABLED: Repository is disabled for automation.",
        )
    allowed_workflows = [str(item) for item in (repo.allowed_workflows_json or [])]
    if allowed_workflows and request.workflow_type.value not in allowed_workflows:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"WORKFLOW_NOT_ALLOWED: Workflow '{request.workflow_type.value}' is not in the repository allowlist.",
        )
    if request.workflow_type == WorkflowType.CI_REPAIR and not (
        repo.enable_monitoring and repo.enable_diagnosis and repo.enable_repair
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="CONSENT_REQUIRED: CI monitoring, diagnosis, and repair consent are required.",
        )
    if (
        request.workflow_type
        in (
            WorkflowType.CI_REPAIR,
            WorkflowType.ISSUE_TO_PR,
            WorkflowType.DEPENDENCY_UPDATE,
            WorkflowType.SECURITY_REMEDIATION,
        )
        and not repo.enable_repair
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="REPAIR_NOT_CONSENTED: Repair is disabled for this repository.",
        )

    # 2. Check for existing task with same repo_id and semantic_key (Idempotency)
    semantic_key = idempotency_key or str(uuid4())
    stmt = select(Task).where(
        Task.repo_id == str(request.repo_id),
        Task.semantic_key == semantic_key,
    )
    result = await db.execute(stmt)
    existing_task = result.scalar_one_or_none()

    if existing_task:
        return TaskSummary(
            task_id=UUID(existing_task.id),
            repo_id=UUID(existing_task.repo_id),
            workflow_type=WorkflowType(existing_task.workflow_type),
            status=RunStatus(existing_task.status),
            objective=existing_task.objective,
            created_at=existing_task.created_at,
        )

    task_id = str(uuid4())
    run_id = str(uuid4())

    new_task = Task(
        id=task_id,
        workspace_id=repo.workspace_id,
        repo_id=str(request.repo_id),
        workflow_type=request.workflow_type.value,
        source_kind=request.source.kind,
        source_id=str(request.source.github_id) if request.source.github_id else None,
        semantic_key=semantic_key,
        objective=request.objective,
        status=RunStatus.QUEUED.value,
        created_by=current_user.id,
    )
    db.add(new_task)

    new_run = Run(
        id=run_id,
        task_id=task_id,
        attempt=1,
        status=RunStatus.QUEUED.value,
        base_commit_sha=request.requested_base_sha or "0" * 40,
        started_at=datetime.utcnow(),
    )
    db.add(new_run)
    db.add(
        OutboxEvent(
            event_type="task.dispatched",
            aggregate_type="task",
            aggregate_id=task_id,
            payload_json={
                "task_id": task_id,
                "run_id": run_id,
                "repo_id": str(request.repo_id),
                "workspace_id": repo.workspace_id,
                "workflow_type": request.workflow_type.value,
                "base_commit_sha": request.requested_base_sha or "0" * 40,
                "source_kind": request.source.kind,
                "source_id": str(request.source.github_id) if request.source.github_id else None,
                "objective": request.objective,
            },
        )
    )
    await db.commit()

    return TaskSummary(
        task_id=UUID(task_id),
        run_id=UUID(run_id),
        repo_id=request.repo_id,
        workflow_type=request.workflow_type,
        status=RunStatus.QUEUED,
        objective=request.objective,
        created_at=new_task.created_at,
    )


@router.get("/{task_id}", response_model=TaskDetail)
async def get_task_detail(
    task_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> TaskDetail:
    """Fetches full task detail including current run and checks for authorized workspace members."""
    stmt = select(Task).where(Task.id == str(task_id))
    result = await db.execute(stmt)
    task = result.scalar_one_or_none()

    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")

    await verify_workspace_access(task.workspace_id, current_user, db, min_role=UserRole.VIEWER)

    # Get latest run
    run_stmt = select(Run).where(Run.task_id == str(task_id)).order_by(desc(Run.attempt)).limit(1)
    run_res = await db.execute(run_stmt)
    run = run_res.scalar_one_or_none()

    run_detail = None
    checks: list[CheckEvidence] = []
    artifacts: list[ArtifactEvidence] = []
    delivery_result: dict[str, Any] | None = None
    if run:
        run_detail = RunDetail(
            run_id=UUID(run.id),
            attempt=run.attempt,
            status=RunStatus(run.status),
            base_commit_sha=run.base_commit_sha,
            model_cost_usd=run.cost_usd,
            started_at=run.started_at,
            finished_at=run.finished_at,
        )
        for raw in run.checks_json or []:
            try:
                checks.append(CheckEvidence.model_validate(raw))
            except Exception:  # noqa: BLE001 - tolerate legacy/malformed evidence rows
                continue
        delivery_result = run.result_json or None

        artifact_stmt = (
            select(Artifact).where(Artifact.run_id == run.id).order_by(desc(Artifact.created_at)).limit(200)
        )
        artifact_res = await db.execute(artifact_stmt)
        artifacts = [
            ArtifactEvidence(
                id=a.id,
                kind=a.kind,
                storage_key=a.storage_key,
                sha256=a.sha256,
                redaction_level=a.redaction_level,
                created_at=a.created_at,
            )
            for a in artifact_res.scalars().all()
        ]

    return TaskDetail(
        task_id=UUID(task.id),
        workspace_id=UUID(task.workspace_id),
        repo_id=UUID(task.repo_id),
        workflow_type=WorkflowType(task.workflow_type),
        status=RunStatus(task.status),
        objective=task.objective,
        run=run_detail,
        checks=checks,
        artifacts=artifacts,
        result=delivery_result,
        created_at=task.created_at,
        updated_at=task.updated_at,
    )


@router.get("/{task_id}/artifacts/{artifact_id}")
async def get_task_artifact(
    task_id: UUID,
    artifact_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Returns decrypted, integrity-checked evidence for an authorized workspace member.

    Evidence is only useful when it is retrievable. The stored SHA-256 is
    re-verified against the decrypted bytes so a tampered row cannot be presented
    as authentic evidence.
    """
    task_stmt = select(Task).where(Task.id == str(task_id))
    task_res = await db.execute(task_stmt)
    task = task_res.scalar_one_or_none()
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")

    await verify_workspace_access(task.workspace_id, current_user, db, min_role=UserRole.VIEWER)

    artifact_stmt = (
        select(Artifact, Run)
        .join(Run, Artifact.run_id == Run.id)
        .where(
            Artifact.id == str(artifact_id),
            Artifact.workspace_id == task.workspace_id,
            Run.task_id == task.id,
        )
    )
    artifact_res = await db.execute(artifact_stmt)
    row = artifact_res.first()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Artifact not found")

    artifact, _run = row
    if not artifact.content_encrypted:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="ARTIFACT_CONTENT_UNAVAILABLE: This evidence row has no retrievable content.",
        )
    try:
        content = decrypt_token(artifact.content_encrypted)
    except Exception as exc:  # noqa: BLE001 - never leak ciphertext or key errors
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="ARTIFACT_DECRYPT_FAILED: Evidence content cannot be decrypted.",
        ) from exc

    digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
    if digest != artifact.sha256:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="ARTIFACT_INTEGRITY_FAILURE: Evidence content does not match its recorded hash.",
        )

    return {
        "artifact_id": artifact.id,
        "task_id": task.id,
        "kind": artifact.kind,
        "storage_key": artifact.storage_key,
        "sha256": artifact.sha256,
        "redaction_level": artifact.redaction_level,
        "content": content,
        "created_at": artifact.created_at.isoformat(),
    }


@router.post("/{task_id}/cancel", status_code=status.HTTP_200_OK)
async def cancel_task(
    task_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    """Marks task and its active run as CANCELLED (Requires maintainer role or creator)."""
    stmt = select(Task).where(Task.id == str(task_id))
    result = await db.execute(stmt)
    task = result.scalar_one_or_none()

    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")

    # Authorize cancellation: creator or maintainer+
    if task.created_by != current_user.id:
        await verify_workspace_access(task.workspace_id, current_user, db, min_role=UserRole.MAINTAINER)
    else:
        await verify_workspace_access(task.workspace_id, current_user, db, min_role=UserRole.VIEWER)

    if RunStatus(task.status).is_terminal:
        raise HTTPException(status_code=409, detail="A terminal task cannot be cancelled")

    task.status = RunStatus.CANCELLED.value
    task.updated_at = datetime.utcnow()

    # Cancel active runs
    run_stmt = select(Run).where(Run.task_id == str(task_id), Run.finished_at.is_(None))
    run_res = await db.execute(run_stmt)
    active_runs = run_res.scalars().all()
    for r in active_runs:
        r.status = RunStatus.CANCELLED.value
        r.finished_at = datetime.utcnow()

    await db.commit()
    return {"status": "cancelled", "task_id": str(task_id)}


@router.get("/{task_id}/events")
async def stream_task_events(
    task_id: UUID,
    follow: bool = Query(False, description="Poll for new events until the task reaches a terminal state"),
    last_event_id: int | None = Header(None, alias="Last-Event-ID"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> StreamingResponse:
    """Streams task execution events via Server-Sent Events (SSE) for authorized workspace members."""
    task_stmt = select(Task).where(Task.id == str(task_id))
    task_res = await db.execute(task_stmt)
    task = task_res.scalar_one_or_none()

    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")

    await verify_workspace_access(task.workspace_id, current_user, db, min_role=UserRole.VIEWER)

    async def event_generator() -> AsyncGenerator[str, None]:
        cursor = last_event_id or 0
        # Bound live-follow streams so a disconnected client cannot pin a worker.
        deadline = asyncio.get_running_loop().time() + 600

        while True:
            stmt = (
                select(TaskEvent)
                .where(TaskEvent.task_id == str(task_id), TaskEvent.id > cursor)
                .order_by(TaskEvent.id)
            )
            result = await db.execute(stmt)
            events = result.scalars().all()

            for ev in events:
                cursor = ev.id
                payload = {
                    "id": ev.id,
                    "task_id": ev.task_id,
                    "event_type": ev.event_type,
                    "data": ev.redacted_data_json,
                    "created_at": ev.created_at.isoformat(),
                }
                yield f"id: {ev.id}\nevent: {ev.event_type}\ndata: {json.dumps(payload)}\n\n"

            if not follow:
                break

            # End the read transaction so subsequent polls observe newly committed events.
            await db.commit()
            status_stmt = select(Task.status).where(Task.id == str(task_id))
            status_res = await db.execute(status_stmt)
            current_status = status_res.scalar_one_or_none()
            if current_status is None or RunStatus(current_status).is_terminal:
                # One final drain catches events committed with the terminal status.
                final_res = await db.execute(
                    select(TaskEvent)
                    .where(TaskEvent.task_id == str(task_id), TaskEvent.id > cursor)
                    .order_by(TaskEvent.id)
                )
                for ev in final_res.scalars().all():
                    cursor = ev.id
                    payload = {
                        "id": ev.id,
                        "task_id": ev.task_id,
                        "event_type": ev.event_type,
                        "data": ev.redacted_data_json,
                        "created_at": ev.created_at.isoformat(),
                    }
                    yield f"id: {ev.id}\nevent: {ev.event_type}\ndata: {json.dumps(payload)}\n\n"
                break
            if asyncio.get_running_loop().time() >= deadline:
                break

            # Heartbeat keeps proxies/clients alive while no events are available.
            yield ": ping\n\n"
            await asyncio.sleep(2)

        # Always emit an initial heartbeat so clients can confirm a healthy stream.
        yield ": ping\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
