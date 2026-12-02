"""The embedded worker runs ORION's scheduled jobs inside the API process (no Redis/Celery)."""

import asyncio
import time
from contextlib import asynccontextmanager
from datetime import datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest
from orion_api.config import get_settings
from orion_api.db.models import (
    Installation,
    OutboxEvent,
    Repository,
    User,
    Workspace,
    WorkspaceMember,
)
from orion_api.services import monitoring
from orion_api.services.monitoring import enqueue_scan, monitoring_health
from orion_worker import embedded, tasks
from orion_worker.embedded import EmbeddedWorker
from sqlalchemy import select


@pytest.fixture
def embedded_mode(monkeypatch):
    monkeypatch.setenv("ORION_EMBEDDED_WORKER", "true")
    get_settings.cache_clear()
    monitoring._local_heartbeats.clear()
    yield
    monitoring._local_heartbeats.clear()
    monkeypatch.delenv("ORION_EMBEDDED_WORKER", raising=False)
    get_settings.cache_clear()


@pytest.fixture
def shared_session(test_session, monkeypatch):
    @asynccontextmanager
    async def database():
        yield test_session

    monkeypatch.setattr(embedded, "get_db_context", database)
    return test_session


async def make_repo(db):
    user = (await db.execute(select(User))).scalars().first()
    workspace = Workspace(id=str(uuid4()), name="Embedded worker")
    installation = Installation(
        id=str(uuid4()),
        workspace_id=workspace.id,
        github_installation_id=777,
        active=True,
        verified_at=datetime.utcnow(),
    )
    repo = Repository(
        id=str(uuid4()),
        workspace_id=workspace.id,
        installation_id=installation.id,
        github_repo_id=321,
        full_name="owner/local",
        default_branch="main",
        enabled=True,
        enable_monitoring=True,
        monitoring_config_json={"scan_frequency": "daily", "monitored_branches": ["main"]},
    )
    db.add_all(
        [workspace, installation, repo, WorkspaceMember(workspace_id=workspace.id, user_id=user.id, role="admin")]
    )
    await db.commit()
    return repo


@pytest.mark.asyncio
async def test_dispatch_runs_queued_scan_in_process(auth_client, shared_session, monkeypatch):
    repo = await make_repo(shared_session)
    scan = await enqueue_scan(shared_session, repo, "main", "scheduled")
    await shared_session.commit()
    calls = []

    async def fake_scan(*args):
        calls.append(args)
        return {"status": "completed"}

    monkeypatch.setattr(tasks, "run_security_scan_async", fake_scan)
    worker = EmbeddedWorker()
    assert await worker.dispatch_once() == 1
    await asyncio.gather(*worker._jobs)

    assert calls == [(repo.id, "scheduled", None, None, "main", scan.id)]
    event = await shared_session.get(OutboxEvent, scan.id)
    await shared_session.refresh(event)
    assert event.status == "DISPATCHED"
    assert await worker.dispatch_once() == 0


@pytest.mark.asyncio
async def test_failed_job_is_retried_then_succeeds(monkeypatch):
    monkeypatch.setattr(embedded, "retry_delay_seconds", lambda attempt: 0)
    attempts = []

    async def flaky(*args):
        attempts.append(args)
        if len(attempts) < 3:
            raise RuntimeError("GitHub HTTP 503")

    monkeypatch.setattr(tasks, "run_security_scan_async", flaky)
    await EmbeddedWorker()._execute_scan("repo-1", "scheduled", None, None, "main", "scan-1")
    assert len(attempts) == embedded.JOB_ATTEMPTS


@pytest.mark.asyncio
async def test_job_gives_up_after_attempt_limit_without_raising(monkeypatch):
    monkeypatch.setattr(embedded, "retry_delay_seconds", lambda attempt: 0)
    attempts = []

    async def always_fails(*args):
        attempts.append(args)
        raise RuntimeError("boom")

    monkeypatch.setattr(tasks, "run_security_scan_async", always_fails)
    await EmbeddedWorker()._execute_scan("repo-1", "scheduled", None, None, "main", "scan-1")
    assert len(attempts) == embedded.JOB_ATTEMPTS


@pytest.mark.asyncio
async def test_task_dispatch_runs_workflow_run_in_process(monkeypatch):
    calls = []

    async def fake_run(task_id, run_id):
        calls.append((task_id, run_id))

    monkeypatch.setattr(tasks, "run_task_async", fake_run)
    worker = EmbeddedWorker()
    await worker._publish("task.dispatched", {"task_id": "t1", "run_id": "r1"})
    await asyncio.gather(*worker._jobs)
    assert calls == [("t1", "r1")]


@pytest.mark.asyncio
async def test_unknown_or_malformed_events_are_rejected():
    worker = EmbeddedWorker()
    with pytest.raises(ValueError, match="UNKNOWN_OUTBOX_EVENT"):
        await worker._publish("something.else", {})
    with pytest.raises(ValueError, match="missing"):
        await worker._publish("task.dispatched", {"task_id": "only"})
    with pytest.raises(ValueError, match="missing"):
        await worker._publish("security_scan.dispatched", {})


@pytest.mark.asyncio
async def test_startup_reconcile_queues_missed_scans_and_reports_healthy(
    auth_client, shared_session, embedded_mode, monkeypatch
):
    repo = await make_repo(shared_session)
    monkeypatch.setattr("orion_worker.sandbox.repair_runner_diagnostic", lambda: "Docker not needed here")
    worker = EmbeddedWorker()

    assert await worker.reconcile_once() == 1  # catches up the scan missed while the PC was off
    assert await worker.reconcile_once() == 0  # and does not queue a duplicate
    await worker.heartbeat_once()

    health = monitoring_health()
    assert health["operational"] is True and health["broker_ready"] is True
    assert health["repair_runner_message"] == "Docker not needed here"
    assert health["github_writes_enabled"] is False
    queued = (await shared_session.execute(select(OutboxEvent))).scalars().all()
    assert [e.payload_json["repo_id"] for e in queued] == [repo.id]


def test_local_heartbeats_expire(embedded_mode):
    monitoring.record_monitor_heartbeat("worker")
    monitoring.record_monitor_heartbeat("scheduler", {"runner": "r", "writes": False})
    assert monitoring_health()["operational"] is True
    worker_expiry, value = monitoring._local_heartbeats["worker"]
    monitoring._local_heartbeats["worker"] = (time.monotonic() - 1, value)
    health = monitoring_health()
    assert health["operational"] is False and health["worker_ready"] is False


@pytest.mark.asyncio
async def test_lifespan_starts_and_stops_worker_only_in_embedded_mode(embedded_mode, monkeypatch):
    from orion_api import main

    events = []

    class FakeWorker:
        async def start(self):
            events.append("start")

        async def stop(self):
            events.append("stop")

    monkeypatch.setattr(embedded, "EmbeddedWorker", FakeWorker)
    app = main.create_app()
    async with main.lifespan(app):
        assert events == ["start"]
    assert events == ["start", "stop"]


@pytest.mark.asyncio
async def test_background_mode_does_not_open_the_dashboard_redirect_port(monkeypatch):
    from orion_api import main

    forwarders = []

    async def fake_forwarder(target):
        forwarders.append(target)
        return []

    async def no_db():
        return None

    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setattr(main, "_start_port_forwarder", fake_forwarder)
    monkeypatch.setattr(main, "init_db", no_db)
    monkeypatch.setattr(embedded, "EmbeddedWorker", lambda: SimpleNamespace(start=no_db, stop=no_db))
    try:
        monkeypatch.setenv("ORION_EMBEDDED_WORKER", "true")
        get_settings.cache_clear()
        async with main.lifespan(main.create_app()):
            pass
        assert forwarders == []

        monkeypatch.setenv("ORION_EMBEDDED_WORKER", "false")
        get_settings.cache_clear()
        async with main.lifespan(main.create_app()):
            pass
        assert len(forwarders) == 1
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()
