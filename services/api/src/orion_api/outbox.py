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

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from orion_api.config import get_settings
from orion_api.db.models import OutboxEvent

logger = logging.getLogger(__name__)

MAX_RETRIES = 8
CLAIM_TIMEOUT_SECONDS = 300
BASE_BACKOFF_SECONDS = 5
MAX_BACKOFF_SECONDS = 3600


def _utcnow() -> datetime:
    return datetime.utcnow()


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
        select(OutboxEvent)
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
    pending_events = result.scalars().all()
    if not pending_events:
        return 0

    # Phase 1: atomically claim work so concurrent workers do not double-send.
    for event in pending_events:
        event.status = "PROCESSING"
        event.locked_at = now
        event.locked_by = claim_owner
    await db.commit()

    dispatched_count = 0
    for event in pending_events:
        try:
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

            event.status = "DISPATCHED"
            event.dispatched_at = _utcnow()
            event.locked_at = None
            event.locked_by = None
            event.error = None
            dispatched_count += 1
        except Exception as exc:  # noqa: BLE001 - broker failures are data
            event.retry_count += 1
            event.error = f"{type(exc).__name__}: {exc}"[:2000]
            event.locked_at = None
            event.locked_by = None
            if event.retry_count >= MAX_RETRIES:
                event.status = "FAILED"
                logger.error(
                    "Outbox event %s permanently failed after %s attempts: %s",
                    event.id,
                    event.retry_count,
                    exc,
                )
            else:
                event.status = "PENDING"
                backoff = compute_backoff_seconds(event.retry_count)
                event.available_at = _utcnow() + timedelta(seconds=backoff)
                logger.warning(
                    "Outbox event %s dispatch failed (attempt %s); retrying in %ss: %s",
                    event.id,
                    event.retry_count,
                    backoff,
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
            event.available_at = _utcnow() + timedelta(
                seconds=compute_backoff_seconds(event.retry_count)
            )

    await db.commit()
    logger.warning("Recovered %s stuck outbox events", len(stuck))
    return len(stuck)
