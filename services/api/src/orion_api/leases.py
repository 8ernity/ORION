"""Durable run-level leases.

A lease guarantees that at most one worker executes a given
``(task_id, run_id, attempt)`` at a time, even when the broker delivers the same
message multiple times or two workers race on a stale queue entry. Delivery is
at-least-once, so consumers must always acquire the lease before doing work.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import and_, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from orion_api.db.models import RunLease

logger = logging.getLogger(__name__)

DEFAULT_LEASE_SECONDS = 120
LEASE_HEARTBEAT_SECONDS = 30


def _utcnow() -> datetime:
    return datetime.utcnow()


def _affected_rows(result: Any) -> int:
    """Returns ``rowcount`` for an UPDATE result in a typed-safe way."""
    return int(getattr(result, "rowcount", 0) or 0)


async def acquire_run_lease(
    db: AsyncSession,
    *,
    task_id: str,
    run_id: str,
    attempt: int,
    owner: str,
    ttl_seconds: int = DEFAULT_LEASE_SECONDS,
) -> bool:
    """Attempts to acquire the single lease for a run attempt.

    Returns ``True`` only when this caller owns the lease. An expired or
    released lease may be re-acquired; a live lease owned by someone else is
    never stolen.
    """
    now = _utcnow()
    expires = now + timedelta(seconds=ttl_seconds)

    reclaim = (
        update(RunLease)
        .where(
            RunLease.task_id == task_id,
            RunLease.run_id == run_id,
            RunLease.attempt == attempt,
            or_(
                RunLease.released_at.is_not(None),
                RunLease.expires_at <= now,
            ),
        )
        .values(
            owner=owner,
            acquired_at=now,
            heartbeat_at=now,
            expires_at=expires,
            released_at=None,
        )
    )
    result = await db.execute(reclaim)
    if _affected_rows(result):
        await db.commit()
        return True

    db.add(
        RunLease(
            task_id=task_id,
            run_id=run_id,
            attempt=attempt,
            owner=owner,
            acquired_at=now,
            heartbeat_at=now,
            expires_at=expires,
        )
    )
    try:
        await db.commit()
        return True
    except IntegrityError:
        # Another worker inserted the lease first. Never steal a live lease.
        await db.rollback()
        return False


async def heartbeat_run_lease(
    db: AsyncSession,
    *,
    task_id: str,
    run_id: str,
    attempt: int,
    owner: str,
    ttl_seconds: int = DEFAULT_LEASE_SECONDS,
) -> bool:
    """Extends a lease only when the caller still owns it."""
    now = _utcnow()
    stmt = (
        update(RunLease)
        .where(
            RunLease.task_id == task_id,
            RunLease.run_id == run_id,
            RunLease.attempt == attempt,
            RunLease.owner == owner,
            RunLease.released_at.is_(None),
            RunLease.expires_at > now,
        )
        .values(heartbeat_at=now, expires_at=now + timedelta(seconds=ttl_seconds))
    )
    result = await db.execute(stmt)
    await db.commit()
    return bool(_affected_rows(result))


async def verify_run_lease(
    db: AsyncSession,
    *,
    task_id: str,
    run_id: str,
    attempt: int,
    owner: str,
) -> bool:
    """Returns whether ``owner`` currently holds a live lease for the attempt."""
    now = _utcnow()
    stmt = select(RunLease.id).where(
        RunLease.task_id == task_id,
        RunLease.run_id == run_id,
        RunLease.attempt == attempt,
        RunLease.owner == owner,
        RunLease.released_at.is_(None),
        RunLease.expires_at > now,
    )
    result = await db.execute(stmt)
    return result.scalar_one_or_none() is not None


async def release_run_lease(
    db: AsyncSession,
    *,
    task_id: str,
    run_id: str,
    attempt: int,
    owner: str,
) -> bool:
    """Releases the lease if and only if the caller owns it."""
    stmt = (
        update(RunLease)
        .where(
            and_(
                RunLease.task_id == task_id,
                RunLease.run_id == run_id,
                RunLease.attempt == attempt,
                RunLease.owner == owner,
                RunLease.released_at.is_(None),
            )
        )
        .values(released_at=_utcnow())
    )
    result = await db.execute(stmt)
    await db.commit()
    return bool(_affected_rows(result))


async def reap_expired_run_leases(db: AsyncSession) -> int:
    """Marks expired leases released so recovery work is observable."""
    now = _utcnow()
    stmt = (
        update(RunLease)
        .where(RunLease.released_at.is_(None), RunLease.expires_at <= now)
        .values(released_at=now)
    )
    result = await db.execute(stmt)
    await db.commit()
    reaped = _affected_rows(result)
    if reaped:
        logger.warning("Reaped %s expired run leases", reaped)
    return reaped
