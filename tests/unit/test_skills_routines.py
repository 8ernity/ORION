"""Unit tests for Skill registration, routine deduplication, and execution policies (Deliverable WF-09)."""

from uuid import uuid4

import pytest
from orion_api.commands.routines import RoutineScheduler
from orion_contracts.policy import RepoPolicySpec
from orion_contracts.skills import RoutineManifest, RoutineTrigger, SkillManifest
from sqlalchemy.ext.asyncio import AsyncSession


@pytest.mark.asyncio
async def test_routine_registration_and_deduplication(test_session: AsyncSession) -> None:
    """Verifies routine triggers and exactly-once execution keys."""
    scheduler = RoutineScheduler()
    repo_id = uuid4()
    policy = RepoPolicySpec(enabled=True)

    # 1. Register skill
    skill = SkillManifest(
        id="weekly_docs_drift",
        version=1,
        description="Checks documentation against source changes",
        tool_allowlist=["repo.read", "sandbox.edit", "pr.create_draft"],
    )
    scheduler.register_skill(skill)

    # 2. Register routine
    routine = RoutineManifest(
        id="routine_docs",
        skill_ref="weekly_docs_drift@1",
        enabled=True,
        triggers=[RoutineTrigger(type="cron", expr="0 10 * * 1")],
    )
    scheduler.register_routine(routine)

    # 3. First execution trigger
    timestamp = "2026-11-10T10:00:00Z"
    res1 = await scheduler.trigger_routine(
        routine_id="routine_docs",
        occurrence_timestamp=timestamp,
        repo_id=repo_id,
        policy=policy,
        db=test_session,
    )
    assert res1["status"] == "triggered"
    assert "task_id" in res1

    # 4. Repeated trigger with same occurrence timestamp is deduplicated
    res2 = await scheduler.trigger_routine(
        routine_id="routine_docs",
        occurrence_timestamp=timestamp,
        repo_id=repo_id,
        policy=policy,
        db=test_session,
    )
    assert res2["status"] == "duplicate"


@pytest.mark.asyncio
async def test_disabled_routine_is_skipped(test_session: AsyncSession) -> None:
    """Disabled routine does not trigger task creation."""
    scheduler = RoutineScheduler()
    repo_id = uuid4()
    policy = RepoPolicySpec(enabled=True)

    routine = RoutineManifest(
        id="routine_disabled",
        skill_ref="skill@1",
        enabled=False,
    )
    scheduler.register_routine(routine)

    res = await scheduler.trigger_routine(
        routine_id="routine_disabled",
        occurrence_timestamp="2026-11-10T11:00:00Z",
        repo_id=repo_id,
        policy=policy,
        db=test_session,
    )
    assert res["status"] == "skipped"
