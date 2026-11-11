"""Task endpoints for listing, details, cancellation, and event streaming."""

import json
from collections.abc import AsyncGenerator
from datetime import datetime
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from orion_api.auth.dependencies import get_current_user
from orion_api.db.models import Repository, Run, Task, TaskEvent, User, WorkspaceMember
from orion_api.db.session import get_db
from orion_contracts.models import RunStatus, WorkflowType
from orion_contracts.tasks import (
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
    db: AsyncSession = Depends(get_db),
) -> list[TaskSummary]:
    """Lists engineering tasks with optional filters."""
    stmt = select(Task).order_by(desc(Task.created_at)).limit(limit)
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
    semantic_key = idempotency_key or str(uuid4())

    # Check for existing task with same repo_id and semantic_key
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

    # Verify repository exists
    repo_stmt = select(Repository).where(Repository.id == str(request.repo_id))
    repo_res = await db.execute(repo_stmt)
    repo = repo_res.scalar_one_or_none()
    if not repo:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Repository not found")

    # Verify user has membership in workspace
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
async def get_task_detail(task_id: UUID, db: AsyncSession = Depends(get_db)) -> TaskDetail:
    """Fetches full task detail including current run and checks."""
    stmt = select(Task).where(Task.id == str(task_id))
    result = await db.execute(stmt)
    task = result.scalar_one_or_none()

    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")

    # Get latest run
    run_stmt = select(Run).where(Run.task_id == str(task_id)).order_by(desc(Run.attempt)).limit(1)
    run_res = await db.execute(run_stmt)
    run = run_res.scalar_one_or_none()

    run_detail = None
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

    return TaskDetail(
        task_id=UUID(task.id),
        workspace_id=UUID(task.workspace_id),
        repo_id=UUID(task.repo_id),
        workflow_type=WorkflowType(task.workflow_type),
        status=RunStatus(task.status),
        objective=task.objective,
        run=run_detail,
        checks=[],
        created_at=task.created_at,
        updated_at=task.updated_at,
    )


@router.post("/{task_id}/cancel", status_code=status.HTTP_200_OK)
async def cancel_task(
    task_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    """Marks task and its active run as CANCELLED."""
    stmt = select(Task).where(Task.id == str(task_id))
    result = await db.execute(stmt)
    task = result.scalar_one_or_none()

    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")

    # Authorize cancellation: creator or workspace member
    if task.created_by and task.created_by != current_user.id:
        mem_stmt = select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == task.workspace_id,
            WorkspaceMember.user_id == current_user.id,
        )
        mem_res = await db.execute(mem_stmt)
        if not mem_res.scalar_one_or_none():
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to cancel this task",
            )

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
    last_event_id: int | None = Header(None, alias="Last-Event-ID"),
    db: AsyncSession = Depends(get_db),
) -> StreamingResponse:
    """Streams task execution events via Server-Sent Events (SSE)."""

    async def event_generator() -> AsyncGenerator[str, None]:
        # Initial query for historical events
        cursor = last_event_id or 0
        stmt = (
            select(TaskEvent)
            .where(TaskEvent.task_id == str(task_id), TaskEvent.id > cursor)
            .order_by(TaskEvent.id)
        )
        result = await db.execute(stmt)
        events = result.scalars().all()

        for ev in events:
            payload = {
                "id": ev.id,
                "task_id": ev.task_id,
                "event_type": ev.event_type,
                "data": ev.redacted_data_json,
                "created_at": ev.created_at.isoformat(),
            }
            yield f"id: {ev.id}\nevent: {ev.event_type}\ndata: {json.dumps(payload)}\n\n"

        # Heartbeat ping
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
