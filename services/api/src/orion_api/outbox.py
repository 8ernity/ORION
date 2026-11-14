"""Reliable transactional outbox processor.

Delivery contract:
* an event is atomically claimed before any broker call;
* it is marked ``DISPATCHED`` only after the broker acknowledges publication;
* failures are retried with exponential backoff and become ``FAILED`` after the
  retry budget is exhausted;
* stale ``PROCESSING`` claims are recovered by a reaper so a crashed worker does
  not strand events forever.

Consumers must therefore be idempotent: at-least-once delivery is explicit.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any
from uuid import uuid4

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from orion_api.config import get_settings
from orion_api.db.models import OutboxEvent

logger = logging.getLogger(__name__)

MAX_RETRIES = 8
CLAIM_TIMEOUT_SECONDS = 300
BASE_BACKOFF_SECONDS = 5
MAX_BACKOFF_SECONDS = 3600

# Only events with a registered consumer may be acknowledged. Unknown event
# types are retried and eventually dead-lettered instead of silently dropped.
KNOWN_EVENT_TYPES: frozenset[str] = frozenset({"task.dispatched"})


def _utcnow() -> datetime:
    return datetime.utcnow()


def _affected_rows(result: Any) -> int:
    """Returns ``rowcount`` for an UPDATE/DELETE result in a typed-safe way."""
    return int(getattr(result, "rowcount", 0) or 0)


def compute_backoff_seconds(retry_count: int) -> int:
    """Exponential backoff with a hard ceiling."""
    exponent = max(0, retry_count - 1)
    return int(min(MAX_BACKOFF_SECONDS, BASE_BACKOFF_SECONDS * (2**exponent)))


def _new_worker_id() -> str:
    return f"outbox-{uuid4()}"


async def dispatch_pending_outbox_events(
    db: AsyncSession,
    limit: int = 50,
    broker_callable: Any = None,
    worker_id: str | None = None,
) -> int:
    """Claims and dispatches pending events; returns the number acknowledged."""
    now = _utcnow()
    stale_before = now - timedelta(seconds=CLAIM_TIMEOUT_SECONDS)
    claim_owner = worker_id or _new_worker_id()

    stmt = (
        select(OutboxEvent.id)
        .where(
            OutboxEvent.status == "PENDING",
            or_(
                OutboxEvent.available_at.is_(None),
                OutboxEvent.available_at <= now,
            ),
            or_(
                OutboxEvent.locked_at.is_(None),
                OutboxEvent.locked_at < stale_before,
            ),
        )
        .order_by(OutboxEvent.created_at)
        .limit(limit)
    )
    result = await db.execute(stmt)
    candidate_ids = list(result.scalars().all())
    if not candidate_ids:
        return 0

    # Phase 1: compare-and-set claim. Each row is claimed only if it is still
    # PENDING and unlocked, so two concurrent dispatchers cannot both win.
    claimed_ids: list[str] = []
    for event_id in candidate_ids:
        claim = (
            update(OutboxEvent)
            .where(
                OutboxEvent.id == event_id,
                OutboxEvent.status == "PENDING",
                or_(
                    OutboxEvent.locked_at.is_(None),
                    OutboxEvent.locked_at < stale_before,
                ),
            )
            .values(status="PROCESSING", locked_at=now, locked_by=claim_owner)
        )
        claim_result = await db.execute(claim)
        if _affected_rows(claim_result):
            claimed_ids.append(event_id)
    await db.commit()

    if not claimed_ids:
        return 0

    claimed_stmt = select(OutboxEvent).where(
        OutboxEvent.id.in_(claimed_ids),
        OutboxEvent.status == "PROCESSING",
        OutboxEvent.locked_by == claim_owner,
    )
    claimed_result = await db.execute(claimed_stmt)
    pending_events = claimed_result.scalars().all()

    dispatched_count = 0
    for event in pending_events:
        try:
            if event.event_type not in KNOWN_EVENT_TYPES:
                raise RuntimeError(f"UNKNOWN_OUTBOX_EVENT: '{event.event_type}' has no registered consumer.")
            if broker_callable is None:
                if get_settings().app_env == "production":
                    raise RuntimeError(
                        "OUTBOX_BROKER_UNAVAILABLE: No broker acknowledgement callable is configured."
                    )
                # Development/test no-op broker: still treated as an explicit ack.
                logger.debug(
                    "Outbox test broker acknowledged event %s [%s]",
                    event.id,
                    event.event_type,
                )
            else:
                await broker_callable(event.event_type, event.payload_json)

            ack = (
                update(OutboxEvent)
                .where(
                    OutboxEvent.id == event.id,
                    OutboxEvent.status == "PROCESSING",
                    OutboxEvent.locked_by == claim_owner,
                )
                .values(
                    status="DISPATCHED",
                    dispatched_at=_utcnow(),
                    locked_at=None,
                    locked_by=None,
                    error=None,
                )
            )
            ack_result = await db.execute(ack)
            if not _affected_rows(ack_result):
                # Claim ownership was lost (reaper or another worker). Do not
                # report a successful acknowledgement.
                logger.error("Outbox claim ownership lost before ack for event %s", event.id)
                continue
            dispatched_count += 1
        except Exception as exc:  # noqa: BLE001 - broker failures are data
            retry_count = int(event.retry_count or 0) + 1
            error_text = f"{type(exc).__name__}: {exc}"[:2000]
            fail_values: dict[str, Any] = {
                "retry_count": retry_count,
                "error": error_text,
                "locked_at": None,
                "locked_by": None,
            }
            if retry_count >= MAX_RETRIES:
                fail_values["status"] = "FAILED"
                log_level = logger.error
            else:
                fail_values["status"] = "PENDING"
                fail_values["available_at"] = _utcnow() + timedelta(
                    seconds=compute_backoff_seconds(retry_count)
                )
                log_level = logger.warning
            fail = (
                update(OutboxEvent)
                .where(
                    OutboxEvent.id == event.id,
                    OutboxEvent.status == "PROCESSING",
                    OutboxEvent.locked_by == claim_owner,
                )
                .values(**fail_values)
            )
            fail_result = await db.execute(fail)
            if not _affected_rows(fail_result):
                logger.error("Outbox claim ownership lost before failure ack for event %s", event.id)
                continue
            log_level(
                "Outbox event %s dispatch failed (attempt %s): %s",
                event.id,
                retry_count,
                exc,
            )

    await db.commit()
    return dispatched_count


async def reap_stuck_outbox_events(
    db: AsyncSession,
    timeout_seconds: int = CLAIM_TIMEOUT_SECONDS,
) -> int:
    """Returns stale in-flight claims to PENDING so another worker can retry them."""
    cutoff = _utcnow() - timedelta(seconds=timeout_seconds)
    stmt = select(OutboxEvent).where(
        OutboxEvent.status == "PROCESSING",
        OutboxEvent.locked_at.is_not(None),
        OutboxEvent.locked_at < cutoff,
    )
    result = await db.execute(stmt)
    stuck = result.scalars().all()
    if not stuck:
        return 0

    for event in stuck:
        event.retry_count += 1
        event.error = "OUTBOX_CLAIM_TIMEOUT: worker did not acknowledge the claim"
        event.locked_at = None
        event.locked_by = None
        if event.retry_count >= MAX_RETRIES:
            event.status = "FAILED"
        else:
            event.status = "PENDING"
            event.available_at = _utcnow() + timedelta(seconds=compute_backoff_seconds(event.retry_count))

    await db.commit()
    logger.warning("Recovered %s stuck outbox events", len(stuck))
    return len(stuck)
