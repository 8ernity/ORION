from datetime import datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from orion_api.db.models import (
    Installation,
    OutboxEvent,
    Repository,
    SecurityScan,
    User,
    Workspace,
    WorkspaceMember,
)
from orion_api.services.monitoring import enqueue_scan, reconcile_schedules
from sqlalchemy import select


def test_repair_runner_reports_daemon_and_image_failures(monkeypatch):
    from orion_worker import sandbox

    settings = SimpleNamespace(enable_sandbox_execution=False, sandbox_adapter="docker",
                               sandbox_image_digest="orion/runner@sha256:" + "a" * 64)
    monkeypatch.setattr(sandbox, "get_settings", lambda: settings)
    assert "disabled" in sandbox.repair_runner_diagnostic()
    settings.enable_sandbox_execution = True
    monkeypatch.setattr(sandbox.shutil, "which", lambda name: "docker")
    exit_codes = iter([1, 0, 1, 0, 0])
    monkeypatch.setattr(sandbox.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=next(exit_codes)))
    assert "cannot reach" in sandbox.repair_runner_diagnostic()
    assert "unavailable locally" in sandbox.repair_runner_diagnostic()
    assert "found the pinned" in sandbox.repair_runner_diagnostic()


def test_scheduler_startup_records_heartbeat(monkeypatch: pytest.MonkeyPatch) -> None:
    from orion_worker import tasks

    recorded: list[tuple[str, object]] = []

    def fake_record(kind: str, repair_worker: object = None) -> None:
        recorded.append((kind, repair_worker))

    monkeypatch.setattr("orion_api.services.monitoring.record_monitor_heartbeat", fake_record)
    tasks.monitoring_scheduler_startup()
    assert recorded == [("scheduler", None)]


def test_monitor_health_reads_worker_report_and_legacy_timestamp(monkeypatch):
    from contextlib import nullcontext

    from orion_api.services.monitoring import monitoring_health
    from redis import Redis

    keys = {"orion:monitor:worker": b"1", "orion:monitor:scheduler": b"1750000000.0"}
    monkeypatch.setattr(Redis, "from_url", lambda *a, **k: nullcontext(SimpleNamespace(get=keys.get, ping=lambda: True)))
    assert monitoring_health()["operational"]
    assert monitoring_health()["repair_runner_message"] is None
    keys["orion:monitor:scheduler"] = b'{"runner":"Docker unavailable","writes":false}'
    report = monitoring_health()
    assert report["operational"] and report["repair_runner_message"] == "Docker unavailable"
    assert report["github_writes_enabled"] is False
    del keys["orion:monitor:worker"]
    assert monitoring_health()["repair_runner_message"] is None


async def make_repo(db):
    user = (await db.execute(select(User))).scalars().first()
    workspace = Workspace(id=str(uuid4()), name="Monitoring regressions")
    installation = Installation(
        id=str(uuid4()),
        workspace_id=workspace.id,
        github_installation_id=888,
        active=True,
        verified_at=datetime.utcnow(),
    )
    repo = Repository(
        id=str(uuid4()),
        workspace_id=workspace.id,
        installation_id=installation.id,
        github_repo_id=123,
        full_name="owner/private",
        default_branch="main",
        enabled=True,
        enable_monitoring=True,
        monitoring_config_json={
            "scan_frequency": "daily",
            "monitored_branches": ["main", "release"],
            "active_scanners": ["sast"],
        },
    )
    db.add_all(
        [
            workspace,
            installation,
            repo,
            WorkspaceMember(workspace_id=workspace.id, user_id=user.id, role="admin"),
        ]
    )
    await db.commit()
    return repo


@pytest.mark.asyncio
async def test_signed_push_keeps_branch_commit_and_read_only_enrollment(auth_client, test_session):
    import hashlib
    import hmac
    import json

    from orion_api.config import get_settings

    repo = await make_repo(test_session)
    repo.enabled = False
    repo.monitoring_config_json = {
        "read_only_enrollment": True,
        "scan_frequency": "push",
        "monitored_branches": ["release"],
    }
    await test_session.commit()
    for branch in ("main", "release", "release"):
        body = json.dumps(
            {
                "installation": {"id": 888},
                "repository": {"id": 123, "full_name": repo.full_name},
                "ref": "refs/heads/" + branch,
                "after": "c" * 40,
            }
        ).encode()
        signature = hmac.new(get_settings().github_webhook_secret.encode(), body, hashlib.sha256).hexdigest()
        response = await auth_client.post(
            "/api/v1/webhooks/github",
            content=body,
            headers={
                "Content-Type": "application/json",
                "X-GitHub-Event": "push",
                "X-GitHub-Delivery": str(uuid4()),
                "X-Hub-Signature-256": "sha256=" + signature,
            },
        )
        assert response.status_code == 202, response.text
    scans = (
        (await test_session.execute(select(SecurityScan).where(SecurityScan.repo_id == repo.id)))
        .scalars()
        .all()
    )
    assert [(s.branch, s.commit_sha, s.status) for s in scans] == [("release", "c" * 40, "queued")]


@pytest.mark.asyncio
async def test_daily_schedule_durable_deduplicated_and_branch_scoped(auth_client, test_session):
    repo = await make_repo(test_session)
    now = datetime.utcnow()
    assert await reconcile_schedules(test_session, now) == 2
    assert await reconcile_schedules(test_session, now) == 0
    scans = (
        (await test_session.execute(select(SecurityScan).where(SecurityScan.repo_id == repo.id)))
        .scalars()
        .all()
    )
    assert {s.branch for s in scans} == {"main", "release"}
    assert all(s.status == "queued" and s.commit_sha == "" for s in scans)
    for scan in scans:
        event = await test_session.get(OutboxEvent, scan.id)
        assert event.aggregate_id == scan.id
        assert event.payload_json["branch"] == scan.branch
        scan.status = "partial"
        scan.completed_at = now
    await test_session.commit()
    assert await reconcile_schedules(test_session, now + timedelta(hours=2)) == 0
    assert await reconcile_schedules(test_session, now + timedelta(days=1, seconds=1)) == 2


@pytest.mark.asyncio
async def test_push_only_and_disabled_repos_not_scheduled(auth_client, test_session):
    repo = await make_repo(test_session)
    repo.monitoring_config_json = {**repo.monitoring_config_json, "scan_frequency": "push"}
    await test_session.commit()
    assert await reconcile_schedules(test_session) == 0
    repo.monitoring_config_json = {**repo.monitoring_config_json, "scan_frequency": "hourly"}
    repo.enabled = False
    await test_session.commit()
    assert await reconcile_schedules(test_session) == 0


@pytest.mark.asyncio
async def test_new_enrollment_schedules_default_branch_and_preserves_explicit_push(auth_client, test_session):
    repo = await make_repo(test_session)
    repo.enable_monitoring = False
    repo.default_branch = "trunk"
    repo.monitoring_config_json = {}
    await test_session.commit()
    url = f"/api/v1/repos/{repo.id}/security/enroll"
    result = await auth_client.post(url, json={"enabled": True})
    assert result.status_code == 200, result.text
    assert result.json()["config"]["scan_frequency"] == "hourly"
    assert result.json()["config"]["monitored_branches"] == ["trunk"]
    assert result.json()["baseline_jobs"]
    result = await auth_client.post(url, json={"enabled": True, "scan_frequency": "push"})
    assert result.status_code == 200
    result = await auth_client.post(url, json={"enabled": True})
    assert result.json()["config"]["scan_frequency"] == "push"
    assert result.json()["baseline_jobs"] == []


@pytest.mark.asyncio
async def test_read_only_enrollment_queues_without_turning_on_other_automation(auth_client, test_session):
    repo = await make_repo(test_session)
    repo.enabled = False
    repo.enable_monitoring = False
    await test_session.commit()
    response = await auth_client.post(
        f"/api/v1/repos/{repo.id}/security/enroll",
        json={
            "enabled": True,
            "scan_frequency": "daily",
            "monitored_branches": ["main"],
            "active_scanners": ["sast"],
        },
    )
    assert response.status_code == 200, response.text
    await test_session.refresh(repo)
    assert not repo.enabled and repo.enable_monitoring
    from orion_api.services.monitoring import monitoring_allows

    assert monitoring_allows(repo, "main")
    assert response.json()["baseline_jobs"][0]["status"] == "queued"
    bad = await auth_client.post(
        f"/api/v1/repos/{repo.id}/security/enroll", json={"enabled": True, "scan_frequency": "every_second"}
    )
    assert bad.status_code == 422


@pytest.mark.asyncio
async def test_dispatched_scan_lost_before_worker_claim_is_redelivered(auth_client, test_session):
    repo = await make_repo(test_session)
    scan = await enqueue_scan(test_session, repo, "main", "baseline")
    event = await test_session.get(OutboxEvent, scan.id)
    now = datetime.utcnow()
    event.status = "DISPATCHED"
    event.dispatched_at = now
    await test_session.commit()
    await reconcile_schedules(test_session, now)
    assert event.status == "DISPATCHED"
    await reconcile_schedules(test_session, now + timedelta(minutes=31))
    assert event.status == "PENDING" and event.retry_count == 1
    assert scan.status == "queued"
    await reconcile_schedules(test_session, now + timedelta(minutes=32))
    assert event.retry_count == 1


@pytest.mark.asyncio
async def test_stale_worker_lease_is_requeued(auth_client, test_session):
    repo = await make_repo(test_session)
    scan = await enqueue_scan(test_session, repo, "main", "scheduled", key="stale-test")
    scan.status = "running"
    scan.created_at = datetime.utcnow() - timedelta(hours=1)
    event = await test_session.get(OutboxEvent, scan.id)
    event.status = "DISPATCHED"
    await test_session.commit()
    await reconcile_schedules(test_session)
    await test_session.refresh(event)
    assert event.status == "PENDING" and event.retry_count == 1


@pytest.mark.asyncio
async def test_failed_download_raises_for_worker_retry(auth_client, test_session, monkeypatch):
    from contextlib import asynccontextmanager

    from orion_worker import tasks

    repo = await make_repo(test_session)
    scan = await enqueue_scan(test_session, repo, "main", "scheduled")
    await test_session.commit()

    @asynccontextmanager
    async def database():
        yield test_session

    async def failed(*args, **kwargs):
        return SimpleNamespace(status="failed", error_message="GitHub HTTP 503")

    monkeypatch.setattr(tasks, "get_db_context", database)
    monkeypatch.setattr(
        "orion_api.services.security_service.get_security_service",
        lambda: SimpleNamespace(execute_scan=failed),
    )
    with pytest.raises(RuntimeError, match="GitHub HTTP 503"):
        await tasks.run_security_scan_async(repo.id, branch="main", scan_id=scan.id)


@pytest.mark.asyncio
async def test_alert_pagination_and_failure_are_reported(monkeypatch):
    from orion_worker.security_scanner import SecurityScanningEngine

    requests = []

    def respond(request):
        requests.append(str(request.url))
        if "dependabot" in request.url.path:
            headers = (
                {"Link": '<https://api.github.com/repos/owner/private/dependabot/alerts?page=2>; rel="next"'}
                if request.url.params.get("page") == "1"
                else {}
            )
            return httpx.Response(200, json=[], headers=headers)
        return httpx.Response(403, json={"message": "Unavailable"})

    original = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kw: original(**kw, transport=httpx.MockTransport(respond))
    )
    statuses = {}
    assert (
        await SecurityScanningEngine().ingest_github_alerts(
            "owner/private", "fixture-token", statuses=statuses
        )
        == []
    )
    assert statuses["github_dependabot"]["status"] == "completed"
    assert statuses["github_secret_scanning"]["http_status"] == 403
    assert statuses["github_code_scanning"]["status"] == "unavailable"
    assert any("page=2" in url for url in requests)


@pytest.mark.asyncio
async def test_monitoring_health_degrades_gracefully_on_redis_outage(monkeypatch):
    from orion_api.services.monitoring import monitoring_health
    from redis import Redis, RedisError

    def boom(*args, **kwargs):
        raise RedisError("Connection refused")

    monkeypatch.setattr(Redis, "from_url", boom)
    status = monitoring_health()
    assert status["operational"] is False
    assert status["broker_ready"] is False
    assert status["worker_ready"] is False
    assert status["scheduler_ready"] is False


@pytest.mark.asyncio
async def test_github_rate_limit_preserves_existing_findings(auth_client, test_session, monkeypatch):
    from orion_worker.security_scanner import SecurityScanningEngine

    def respond_rate_limit(_request):
        return httpx.Response(429, headers={"Retry-After": "60"}, json={"message": "rate limit exceeded"})

    original = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kw: original(**kw, transport=httpx.MockTransport(respond_rate_limit))
    )
    statuses = {}
    findings = await SecurityScanningEngine().ingest_github_alerts(
        "owner/private", "fixture-token", statuses=statuses
    )
    assert findings == []
    assert statuses["github_dependabot"]["http_status"] == 429
    assert statuses["github_dependabot"]["status"] == "unavailable"


def test_render_staging_config_normalizes_db_and_decouples_disabled_sandbox():
    from orion_api.config import Settings, normalize_database_url

    assert normalize_database_url("postgres://u:p@host/db") == "postgresql+asyncpg://u:p@host/db"
    assert normalize_database_url("postgresql://u:p@host/db") == "postgresql+asyncpg://u:p@host/db"
    assert normalize_database_url("sqlite+aiosqlite:///./orion.db") == "sqlite+aiosqlite:///./orion.db"

    # Staging API/monitor boots cleanly without Docker when ENABLE_SANDBOX_EXECUTION=false
    st = Settings(
        APP_ENV="staging",
        DATABASE_URL="postgres://orion:pass@dpg-example.oregon-postgres.render.com/orion_db",
        SESSION_SECRET="s" * 40,
        CSRF_SECRET="c" * 40,
        CREDENTIAL_ENCRYPTION_KEY="k" * 40,
        SESSION_COOKIE_SECURE=True,
        ENABLE_SANDBOX_EXECUTION=False,
        SANDBOX_ADAPTER="local_isolated",
    )
    assert st.database_url.startswith("postgresql+asyncpg://")

    # Enabling sandbox execution in staging/production without Docker still fails closed
    with pytest.raises(ValueError, match="SANDBOX_ADAPTER=docker"):
        Settings(
            APP_ENV="staging",
            DATABASE_URL="postgresql://u:p@host/db",
            SESSION_SECRET="s" * 40,
            CSRF_SECRET="c" * 40,
            CREDENTIAL_ENCRYPTION_KEY="k" * 40,
            SESSION_COOKIE_SECURE=True,
            ENABLE_SANDBOX_EXECUTION=True,
            SANDBOX_ADAPTER="local_isolated",
        )
