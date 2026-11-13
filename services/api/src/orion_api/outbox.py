"""Transactional outbox processor for reliable webhook task dispatching."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from orion_api.db.models import OutboxEvent

logger = logging.getLogger(__name__)


async def dispatch_pending_outbox_events(
    db: AsyncSession,
    limit: int = 50,
    broker_callable: Any = None,
) -> int:
    """Finds pending outbox events, dispatches them, and marks them dispatched atomically."""
    stmt = (
        select(OutboxEvent)
        .where(OutboxEvent.status == "PENDING")
        .order_by(OutboxEvent.created_at)
        .limit(limit)
    )
    result = await db.execute(stmt)
    pending_events = result.scalars().all()

    dispatched_count = 0
    for event in pending_events:
        try:
            if broker_callable:
                await broker_callable(event.event_type, event.payload_json)
            else:
                logger.info(
                    "Dispatched outbox event %s [%s] for %s",
                    event.id,
                    event.event_type,
                    event.aggregate_id,
                )

            event.status = "DISPATCHED"
            event.dispatched_at = datetime.utcnow()
            event.error = None
            dispatched_count += 1
        except Exception as exc:
            logger.error("Failed to dispatch outbox event %s: %s", event.id, exc)
            event.retry_count += 1
            event.error = str(exc)
            if event.retry_count >= 5:
                event.status = "FAILED"

    if pending_events:
        await db.commit()

    return dispatched_count
