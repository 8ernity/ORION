"""Unit tests for task queue reconciler and crash recovery (Deliverable P1-05)."""

from datetime import datetime, timedelta
from uuid import uuid4

import pytest
from orion_api.db.models import Installation, Repository, Run, Task, Workspace
from orion_api.reconciler import reconcile_orphan_tasks
from orion_contracts.models import RunStatus
from sqlalchemy.ext.asyncio import AsyncSession


@pytest.mark.asyncio
async def test_reconciler_re_enqueues_orphan_queued_tasks(test_session: AsyncSession) -> None:
    """Verifies that orphan QUEUED tasks older than threshold are refreshed and re-enqueued."""
    ws = Workspace(id=str(uuid4()), name="Reconciler Org")
    test_session.add(ws)
    inst = Installation(id=str(uuid4()), workspace_id=ws.id, github_installation_id=123, active=True)
    test_session.add(inst)
    await test_session.flush()
    repo = Repository(
        id=str(uuid4()),
        workspace_id=ws.id,
        installation_id=inst.id,
        github_repo_id=456,
        full_name="org/repo",
        enabled=True,
    )
    test_session.add(repo)
    await test_session.flush()

    now = datetime.utcnow()
    old_time = now - timedelta(minutes=10)
    recent_time = now - timedelta(seconds=30)

    # Orphan task stuck in QUEUED
    orphan_task = Task(
        id=str(uuid4()),
        workspace_id=ws.id,
        repo_id=repo.id,
        workflow_type="CI_REPAIR",
        source_kind="workflow_run",
        semantic_key="orphan-1",
        objective="Fix build",
        status=RunStatus.QUEUED.value,
        created_at=old_time,
        updated_at=old_time,
    )
    # Fresh task recently queued
    fresh_task = Task(
        id=str(uuid4()),
        workspace_id=ws.id,
        repo_id=repo.id,
        workflow_type="CI_REPAIR",
        source_kind="workflow_run",
        semantic_key="fresh-1",
        objective="Fix build",
        status=RunStatus.QUEUED.value,
        created_at=recent_time,
        updated_at=recent_time,
    )
    test_session.add(orphan_task)
    test_session.add(fresh_task)
    await test_session.commit()

    outcome = await reconcile_orphan_tasks(test_session, queued_timeout_seconds=300)
    assert orphan_task.id in outcome["re_enqueued_tasks"]
    assert fresh_task.id not in outcome["re_enqueued_tasks"]


@pytest.mark.asyncio
async def test_reconciler_times_out_stale_active_runs(test_session: AsyncSession) -> None:
    """Verifies that runs exceeding stale execution thresholds are finalized as TIMED_OUT."""
    ws = Workspace(id=str(uuid4()), name="Reconciler Org 2")
    test_session.add(ws)
    inst = Installation(id=str(uuid4()), workspace_id=ws.id, github_installation_id=234, active=True)
    test_session.add(inst)
    await test_session.flush()
    repo = Repository(
        id=str(uuid4()),
        workspace_id=ws.id,
        installation_id=inst.id,
        github_repo_id=567,
        full_name="org/repo2",
        enabled=True,
    )
    test_session.add(repo)
    await test_session.flush()

    old_start = datetime.utcnow() - timedelta(minutes=45)

    task = Task(
        id=str(uuid4()),
        workspace_id=ws.id,
        repo_id=repo.id,
        workflow_type="CI_REPAIR",
        source_kind="workflow_run",
        semantic_key="stale-task-1",
        objective="Repair build",
        status=RunStatus.EXECUTING.value,
    )
    stale_run = Run(
        id=str(uuid4()),
        task_id=task.id,
        attempt=1,
        status=RunStatus.EXECUTING.value,
        base_commit_sha="a" * 40,
        started_at=old_start,
    )
    test_session.add(task)
    test_session.add(stale_run)
    await test_session.commit()

    outcome = await reconcile_orphan_tasks(test_session, stale_run_timeout_seconds=1800)
    assert stale_run.id in outcome["timed_out_runs"]

    await test_session.refresh(stale_run)
    assert stale_run.status == RunStatus.TIMED_OUT.value
    assert stale_run.finished_at is not None

    await test_session.refresh(task)
    assert task.status == RunStatus.TIMED_OUT.value
