"""Durable security scan enrollment and schedule reconciliation."""

from __future__ import annotations

import fnmatch
import json
import threading
import time
from datetime import UTC, datetime, timedelta
from uuid import NAMESPACE_URL, uuid4, uuid5

from orion_api.db.models import OutboxEvent, Repository, SecurityScan
from orion_api.outbox import MAX_RETRIES
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

SCANNERS = {"sast", "sca", "secrets", "workflows"}
INTERVALS = {"hourly": 3600, "daily": 86400, "weekly": 604800}


# Heartbeats for the embedded (single-process) worker: kind -> (monotonic expiry, value).
# The Redis path below is used whenever a separate Celery worker and beat are deployed.
_local_heartbeats: dict[str, tuple[float, str]] = {}
_local_heartbeats_lock = threading.Lock()


def _heartbeat_ttl_seconds(kind: str) -> int:
    return 30 if kind == "worker" else 660


def _read_local_heartbeat(kind: str) -> str | None:
    with _local_heartbeats_lock:
        entry = _local_heartbeats.get(kind)
    if entry is None or entry[0] <= time.monotonic():
        return None
    return entry[1]


def record_monitor_heartbeat(kind: str, repair_worker: dict[str, object] | None = None) -> None:
    from orion_api.config import get_settings
    from redis import Redis

    try:
        settings = get_settings()
        value = json.dumps(repair_worker) if repair_worker is not None else str(time.time())
        if settings.embedded_worker:
            with _local_heartbeats_lock:
                _local_heartbeats[kind] = (time.monotonic() + _heartbeat_ttl_seconds(kind), value)
            return
        with Redis.from_url(settings.redis_url, socket_connect_timeout=1, socket_timeout=1) as redis:
            redis.setex(f"orion:monitor:{kind}", _heartbeat_ttl_seconds(kind), value)
    except Exception:
        # Health telemetry must never turn successful work into a retry.
        return


def monitoring_health() -> dict[str, object]:
    from orion_api.config import get_settings
    from redis import Redis

    if get_settings().embedded_worker:
        # Jobs run inside this process, so there is no external broker to probe.
        worker = _read_local_heartbeat("worker") is not None
        local_report = _read_local_heartbeat("scheduler")
        scheduler = local_report is not None
        try:
            diagnostic = json.loads(local_report) if local_report and worker else None
        except (ValueError, TypeError):
            diagnostic = None
        diagnostic = diagnostic if isinstance(diagnostic, dict) else {}
        ready = worker and scheduler
        return {
            "broker_ready": True,
            "worker_ready": worker,
            "scheduler_ready": scheduler,
            "operational": ready,
            "repair_runner_message": diagnostic.get("runner"),
            "github_writes_enabled": diagnostic.get("writes"),
            "message": "Background services recently reported healthy."
            if ready
            else "Monitoring is not operational: the built-in worker or scheduler has no recent heartbeat.",
        }

    try:
        with Redis.from_url(get_settings().redis_url, socket_connect_timeout=1, socket_timeout=1) as redis:
            broker = bool(redis.ping())
            worker = bool(redis.get("orion:monitor:worker"))
            report = redis.get("orion:monitor:scheduler")
            scheduler = bool(report)
        # Older workers record just a timestamp. Its presence still proves liveness.
        try:
            diagnostic = json.loads(report) if report and worker else None
        except (ValueError, TypeError):
            diagnostic = None
        diagnostic = diagnostic if isinstance(diagnostic, dict) else {}
        ready = broker and worker and scheduler
        return {
            "broker_ready": broker,
            "worker_ready": worker,
            "scheduler_ready": scheduler,
            "operational": ready,
            "repair_runner_message": diagnostic.get("runner"),
            "github_writes_enabled": diagnostic.get("writes"),
            "message": "Background services recently reported healthy."
            if ready
            else "Monitoring is not operational: the worker or scheduler has no recent heartbeat. Queued scans will wait for background services.",
        }
    except Exception:
        return {
            "broker_ready": False,
            "worker_ready": False,
            "scheduler_ready": False,
            "operational": False,
            "message": "Monitoring is not operational: the background queue is unreachable. Keep Redis, the worker and scheduler running to process scans.",
        }


def monitored_branches(repo: Repository) -> list[str]:
    configured = (repo.monitoring_config_json or {}).get("monitored_branches") or [
        repo.default_branch or "main"
    ]
    allowed = repo.allowed_branches_json or []
    return [b for b in configured if not allowed or any(fnmatch.fnmatchcase(b, rule) for rule in allowed)]


def monitoring_allows(repo: Repository, branch: str) -> bool:
    enrolled = repo.enabled or (repo.monitoring_config_json or {}).get("read_only_enrollment") is True
    return bool(enrolled and repo.enable_monitoring and branch in monitored_branches(repo))


async def enqueue_scan(
    db: AsyncSession,
    repo: Repository,
    branch: str,
    scan_type: str,
    *,
    commit_sha: str | None = None,
    key: str | None = None,
) -> SecurityScan:
    job_id = str(uuid5(NAMESPACE_URL, key)) if key else str(uuid4())
    existing = await db.get(SecurityScan, job_id)
    if existing:
        return existing
    now = datetime.utcnow()
    scan = SecurityScan(
        id=job_id,
        repo_id=repo.id,
        workspace_id=repo.workspace_id,
        branch=branch,
        commit_sha=commit_sha or "",
        scan_type=scan_type,
        status="queued",
        scanners_executed=[],
        findings_count=0,
        critical_count=0,
        high_count=0,
        medium_count=0,
        low_count=0,
        duration_seconds=0,
        created_at=now,
    )
    event = OutboxEvent(
        id=job_id,
        event_type="security_scan.dispatched",
        aggregate_type="security_scan",
        aggregate_id=job_id,
        status="PENDING",
        retry_count=0,
        payload_json={
            "repo_id": repo.id,
            "scan_type": scan_type,
            "commit_sha": commit_sha,
            "branch": branch,
            "scan_id": job_id,
        },
    )
    try:
        async with db.begin_nested():
            db.add_all([scan, event])
            await db.flush()
    except IntegrityError:
        existing = await db.get(SecurityScan, job_id)
        if existing is None:
            raise
        return existing
    return scan


async def reconcile_schedules(db: AsyncSession, now: datetime | None = None) -> int:
    now = now or datetime.utcnow()
    if now.tzinfo is not None:
        now = now.astimezone(UTC).replace(tzinfo=None)
    # Recover acknowledged jobs whose worker died after claiming them. Retries
    # remain bounded; a dead-lettered outbox must not look like an active scan.
    outstanding = (
        await db.execute(
            select(SecurityScan, OutboxEvent)
            .join(OutboxEvent, OutboxEvent.id == SecurityScan.id)
            .where(SecurityScan.status.in_(["queued", "running"]))
        )
    ).all()
    for scan, event in outstanding:
        if event.status == "FAILED":
            scan.status = "failed"
            scan.error_message = "Background queue delivery exhausted its retry budget."
        elif (
            scan.status == "queued"
            and event.status == "DISPATCHED"
            and event.dispatched_at is not None
            and event.dispatched_at < now - timedelta(minutes=30)
        ):
            # A broker can acknowledge publication and lose the message before
            # a worker claims it. Republish the same idempotent job.
            if event.retry_count < MAX_RETRIES:
                event.status = "PENDING"
                event.retry_count += 1
                event.available_at = now
            else:
                event.status = "FAILED"
                event.error = "No worker claimed the scan after repeated deliveries."
                # Reconciliation below sees FAILED on the next pass. A worker
                # may already have claimed or finished this job in the meantime.
        elif (
            scan.status == "running"
            and scan.created_at < now - timedelta(minutes=30)
            and event.status == "DISPATCHED"
        ):
            scan.status = "failed"
            scan.error_message = "Worker lease expired before scan completion."
            if event.retry_count < MAX_RETRIES:
                event.status = "PENDING"
                event.retry_count += 1
                event.available_at = now
    repos = (
        (await db.execute(select(Repository).where(Repository.enable_monitoring.is_(True)))).scalars().all()
    )
    queued = 0
    for repo in repos:
        config = repo.monitoring_config_json or {}
        frequency = config.get("scan_frequency", "daily")
        interval = INTERVALS.get(frequency)
        if interval is None:  # Push-only enrollment is serviced by signed webhooks.
            continue
        for branch in monitored_branches(repo):
            if not monitoring_allows(repo, branch):
                continue
            recent = (
                await db.execute(
                    select(SecurityScan)
                    .where(SecurityScan.repo_id == repo.id, SecurityScan.branch == branch)
                    .order_by(SecurityScan.created_at.desc())
                    .limit(1)
                )
            ).scalar_one_or_none()
            if recent:
                if recent.status == "queued":
                    continue
                if recent.status == "running" and recent.created_at > now - timedelta(minutes=30):
                    continue
                if (
                    recent.status in ("completed", "partial")
                    and recent.completed_at
                    and recent.completed_at > now - timedelta(seconds=interval)
                ):
                    continue
            bucket = int(now.replace(tzinfo=UTC).timestamp()) // interval
            key = f"security:{repo.id}:{branch}:{json.dumps(config, sort_keys=True)}:{bucket}"
            job_id = str(uuid5(NAMESPACE_URL, key))
            if await db.get(SecurityScan, job_id):
                continue
            await enqueue_scan(db, repo, branch, "scheduled", key=key)
            queued += 1
    await db.commit()
    return queued
