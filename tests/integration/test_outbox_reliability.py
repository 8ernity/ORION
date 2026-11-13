"""Reliability regressions for the transactional outbox."""

from datetime import datetime, timedelta
from uuid import uuid4

import pytest
from orion_api.db.models import OutboxEvent
from orion_api.outbox import (
    MAX_RETRIES,
    dispatch_pending_outbox_events,
    reap_stuck_outbox_events,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


def _event(*, status: str = "PENDING", retry_count: int = 0, **kwargs: object) -> OutboxEvent:
    available_at = kwargs.pop("available_at", datetime.utcnow())
    return OutboxEvent(
        id=str(uuid4()),
        event_type="task.dispatched",
        aggregate_type="task",
        aggregate_id=str(uuid4()),
        payload_json={"task_id": str(uuid4()), "run_id": str(uuid4())},
        status=status,
        retry_count=retry_count,
        created_at=datetime.utcnow(),
        available_at=available_at,
        **kwargs,
    )


@pytest.mark.asyncio
async def test_broker_failure_is_retried_not_dispatched(test_session: AsyncSession) -> None:
    """A broker error must leave the event PENDING with backoff, never DISPATCHED."""
    event = _event()
    test_session.add(event)
    await test_session.commit()

    async def failing_broker(event_type: str, payload: dict[str, object]) -> None:
        raise ConnectionError("redis unavailable")

    dispatched = await dispatch_pending_outbox_events(
        test_session, broker_callable=failing_broker
    )
    assert dispatched == 0

    await test_session.refresh(event)
    assert event.status == "PENDING"
    assert event.retry_count == 1
    assert event.dispatched_at is None
    assert event.locked_at is None
    assert event.available_at > datetime.utcnow()
    assert "redis unavailable" in (event.error or "")


@pytest.mark.asyncio
async def test_event_is_dispatched_only_after_broker_ack(test_session: AsyncSession) -> None:
    """DISPATCHED is written only after the broker callable returns successfully."""
    event = _event()
    test_session.add(event)
    await test_session.commit()

    observed: list[str] = []

    async def acking_broker(event_type: str, payload: dict[str, object]) -> None:
        observed.append(event_type)
        # The event must still be PROCESSING while the broker call is in flight.
        row = (
            await test_session.execute(
                select(OutboxEvent).where(OutboxEvent.id == event.id)
            )
        ).scalar_one()
        assert row.status == "PROCESSING"

    dispatched = await dispatch_pending_outbox_events(
        test_session, broker_callable=acking_broker
    )
    assert dispatched == 1
    assert observed == ["task.dispatched"]

    await test_session.refresh(event)
    assert event.status == "DISPATCHED"
    assert event.dispatched_at is not None
    assert event.locked_at is None


@pytest.mark.asyncio
async def test_backoff_event_is_not_redelivered_early(test_session: AsyncSession) -> None:
    """An event inside its backoff window is skipped until available_at elapses."""
    event = _event(available_at=datetime.utcnow() + timedelta(minutes=5))
    test_session.add(event)
    await test_session.commit()

    called = 0

    async def broker(event_type: str, payload: dict[str, object]) -> None:
        nonlocal called
        called += 1

    assert await dispatch_pending_outbox_events(test_session, broker_callable=broker) == 0
    assert called == 0

    event.available_at = datetime.utcnow() - timedelta(seconds=1)
    await test_session.commit()
    assert await dispatch_pending_outbox_events(test_session, broker_callable=broker) == 1
    assert called == 1


@pytest.mark.asyncio
async def test_retry_budget_exhaustion_marks_failed(test_session: AsyncSession) -> None:
    """The final retry transitions the event to FAILED instead of looping forever."""
    event = _event(retry_count=MAX_RETRIES - 1)
    test_session.add(event)
    await test_session.commit()

    async def failing_broker(event_type: str, payload: dict[str, object]) -> None:
        raise TimeoutError("broker timeout")

    assert await dispatch_pending_outbox_events(
        test_session, broker_callable=failing_broker
    ) == 0

    await test_session.refresh(event)
    assert event.retry_count == MAX_RETRIES
    assert event.status == "FAILED"


@pytest.mark.asyncio
async def test_reaper_recovers_stale_processing_claim(test_session: AsyncSession) -> None:
    """A worker crash must not strand an event in PROCESSING forever."""
    event = _event(
        status="PROCESSING",
        locked_at=datetime.utcnow() - timedelta(minutes=30),
        locked_by="crashed-worker",
    )
    test_session.add(event)
    await test_session.commit()

    recovered = await reap_stuck_outbox_events(test_session, timeout_seconds=300)
    assert recovered == 1

    await test_session.refresh(event)
    assert event.status == "PENDING"
    assert event.locked_at is None
    assert event.locked_by is None
    assert event.retry_count == 1


@pytest.mark.asyncio
async def test_reaper_ignores_fresh_processing_claim(test_session: AsyncSession) -> None:
    """A live in-flight claim is not stolen from another worker."""
    event = _event(
        status="PROCESSING",
        locked_at=datetime.utcnow() - timedelta(seconds=10),
        locked_by="healthy-worker",
    )
    test_session.add(event)
    await test_session.commit()

    assert await reap_stuck_outbox_events(test_session, timeout_seconds=300) == 0
    await test_session.refresh(event)
    assert event.status == "PROCESSING"
    assert event.locked_by == "healthy-worker"


@pytest.mark.asyncio
async def test_second_dispatcher_cannot_reclaim_processing_event(
    test_session: AsyncSession,
) -> None:
    """Concurrent dispatchers only claim PENDING rows, preventing double-send."""
    event = _event(
        status="PROCESSING",
        locked_at=datetime.utcnow(),
        locked_by="active-worker",
    )
    test_session.add(event)
    await test_session.commit()

    calls = 0

    async def broker(event_type: str, payload: dict[str, object]) -> None:
        nonlocal calls
        calls += 1

    assert await dispatch_pending_outbox_events(test_session, broker_callable=broker) == 0
    assert calls == 0
