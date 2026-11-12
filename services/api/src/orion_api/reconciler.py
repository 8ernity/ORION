"""Task queue reconciler and crash recovery manager (Deliverable P1-05)."""

import logging
from datetime import datetime, timedelta

from orion_contracts.models import RunStatus
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from orion_api.db.models import Run, Task

logger = logging.getLogger(__name__)


async def reconcile_orphan_tasks(
    db: AsyncSession,
    queued_timeout_seconds: int = 300,
    stale_run_timeout_seconds: int = 1800,
) -> dict[str, list[str]]:
    """Identifies and reconciles orphan, unqueued, or stale running tasks after worker restarts."""
    now = datetime.utcnow()
    queued_threshold = now - timedelta(seconds=queued_timeout_seconds)
    stale_run_threshold = now - timedelta(seconds=stale_run_timeout_seconds)

    reconciled_queued: list[str] = []
    reconciled_stale: list[str] = []

    # 1. Check for tasks stuck in QUEUED without active execution
    queued_stmt = select(Task).where(
        Task.status == RunStatus.QUEUED.value,
        Task.created_at <= queued_threshold,
    )
    queued_res = await db.execute(queued_stmt)
    stuck_tasks = queued_res.scalars().all()

    for task in stuck_tasks:
        logger.warning(
            "Reconciler found orphan queued task; re-enqueuing",
            extra={"task_id": task.id, "created_at": task.created_at.isoformat()},
        )
        # Touch updated_at to refresh lease
        task.updated_at = now
        reconciled_queued.append(task.id)

        # Attempt re-dispatch to Celery queue if worker is reachable
        try:
            from orion_worker.tasks import execute_task

            r_stmt = select(Run.id).where(Run.task_id == task.id).order_by(Run.attempt.desc())
            r_res = await db.execute(r_stmt)
            latest_run_id = r_res.scalar_one_or_none()
            if latest_run_id:
                execute_task.delay(task.id, latest_run_id)
        except Exception as exc:
            logger.debug("Celery re-dispatch failed during reconciliation: %s", exc)

    # 2. Check for active runs that exceeded stale timeout without progress
    stale_stmt = select(Run).where(
        Run.status.in_([RunStatus.PLANNING.value, RunStatus.EXECUTING.value, RunStatus.VERIFYING.value]),
        Run.started_at <= stale_run_threshold,
        Run.finished_at.is_(None),
    )
    stale_res = await db.execute(stale_stmt)
    stale_runs = stale_res.scalars().all()

    for run in stale_runs:
        logger.warning(
            "Reconciler found stale uncompleted run; marking TIMED_OUT",
            extra={"run_id": run.id, "task_id": run.task_id},
        )
        run.status = RunStatus.TIMED_OUT.value
        run.finished_at = now
        reconciled_stale.append(run.id)

        # Update parent task status as well
        task_stmt = select(Task).where(Task.id == run.task_id)
        task_res = await db.execute(task_stmt)
        parent_task = task_res.scalar_one_or_none()
        if parent_task and not RunStatus(parent_task.status).is_terminal:
            parent_task.status = RunStatus.TIMED_OUT.value
            parent_task.updated_at = now

    await db.commit()

    return {
        "re_enqueued_tasks": reconciled_queued,
        "timed_out_runs": reconciled_stale,
    }
