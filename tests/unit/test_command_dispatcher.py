"""Unit tests for GitHub comment slash command dispatcher (Deliverable WF-08)."""

from uuid import uuid4

import pytest
from orion_api.commands.dispatcher import CommentCommandDispatcher
from orion_api.db.models import Task
from orion_contracts.models import RunStatus, UserRole
from orion_contracts.policy import RepoPolicySpec
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


@pytest.mark.asyncio
async def test_command_parser_recognizes_valid_commands() -> None:
    """Verifies parsing of valid /orion commands."""
    dispatcher = CommentCommandDispatcher()
    repo_id = uuid4()

    cmd = dispatcher.parse_command(
        raw_comment="/orion fix bug in auth",
        repo_id=repo_id,
        issue_or_pr_number=10,
        actor_login="lead_dev",
        actor_role="maintainer",
        origin_comment_id=12345,
    )

    assert cmd is not None
    assert cmd.command == "fix"
    assert cmd.args == ["bug", "in", "auth"]
    assert cmd.is_bot_echo is False


@pytest.mark.asyncio
async def test_command_parser_suppresses_bot_echo() -> None:
    """Comments from bot accounts are flagged as bot_echo."""
    dispatcher = CommentCommandDispatcher()
    repo_id = uuid4()

    cmd = dispatcher.parse_command(
        raw_comment="/orion review",
        repo_id=repo_id,
        issue_or_pr_number=15,
        actor_login="orion-bot[bot]",
        actor_role="maintainer",
        origin_comment_id=99999,
    )

    assert cmd is not None
    assert cmd.is_bot_echo is True


@pytest.mark.asyncio
async def test_dispatch_rejects_insufficient_permissions(test_session: AsyncSession) -> None:
    """A viewer attempting /orion fix is rejected due to role hierarchy."""
    dispatcher = CommentCommandDispatcher()
    policy = RepoPolicySpec(enabled=True)
    repo_id = uuid4()

    cmd = dispatcher.parse_command(
        raw_comment="/orion fix",
        repo_id=repo_id,
        issue_or_pr_number=20,
        actor_login="guest_user",
        actor_role=UserRole.VIEWER.value,
        origin_comment_id=55555,
    )
    assert cmd is not None

    res = await dispatcher.dispatch(cmd, policy, test_session)
    assert res["status"] == "denied"
    assert "insufficient_role" in res["reason"]


@pytest.mark.asyncio
async def test_dispatch_authorized_command_enqueues_task(test_session: AsyncSession) -> None:
    """Authorized maintainer issuing /orion fix enqueues a new task."""
    dispatcher = CommentCommandDispatcher()
    policy = RepoPolicySpec(enabled=True)
    repo_id = uuid4()

    cmd = dispatcher.parse_command(
        raw_comment="/orion fix calculator error",
        repo_id=repo_id,
        issue_or_pr_number=25,
        actor_login="maintainer_bob",
        actor_role=UserRole.MAINTAINER.value,
        origin_comment_id=77777,
    )
    assert cmd is not None

    res = await dispatcher.dispatch(cmd, policy, test_session)
    assert res["status"] == "enqueued"
    assert "task_id" in res

    # Verify task in DB
    stmt = select(Task).where(Task.id == res["task_id"])
    t_res = await test_session.execute(stmt)
    task = t_res.scalar_one()
    assert task.status == RunStatus.QUEUED.value
    assert task.created_by == "maintainer_bob"
