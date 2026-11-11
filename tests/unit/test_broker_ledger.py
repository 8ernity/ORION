"""Unit tests for Tool Broker, action ledger idempotency, and approval gates (Deliverables P2-04, P2-06)."""

from uuid import uuid4

import pytest
from orion_api.db.models import Approval, ToolAction
from orion_contracts.models import ApprovalStatus, ToolActionStatus
from orion_contracts.policy import ActionProposal, RepoPolicySpec
from orion_policy.broker import ToolBroker
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


@pytest.mark.asyncio
async def test_tool_broker_executes_and_ledgers_action(test_session: AsyncSession) -> None:
    """Verifies that an allowed action executes and is recorded in tool_actions ledger."""
    broker = ToolBroker()
    policy = RepoPolicySpec(enabled=True)
    run_id = uuid4()
    action_id = uuid4()

    proposal = ActionProposal(
        run_id=run_id,
        action_id=action_id,
        tool="sandbox.exec",
        arguments={"argv": ["pytest"]},
        target_repo_id=uuid4(),
    )

    execution_count = 0

    async def sample_executor() -> str:
        nonlocal execution_count
        execution_count += 1
        return "execution_success"

    # First call: executes tool
    decision, result = await broker.execute_action(
        proposal=proposal,
        policy=policy,
        db=test_session,
        executor_func=sample_executor,
    )

    assert decision.status == ToolActionStatus.ALLOWED
    assert result == "execution_success"
    assert execution_count == 1

    # Verify recorded in ledger
    stmt = select(ToolAction).where(ToolAction.action_id == str(action_id))
    res = await test_session.execute(stmt)
    action_row = res.scalar_one()
    assert action_row.status == ToolActionStatus.SUCCEEDED.value

    # Second call (Replay): should use ledger and NOT re-execute
    decision2, result2 = await broker.execute_action(
        proposal=proposal,
        policy=policy,
        db=test_session,
        executor_func=sample_executor,
    )
    assert decision2.status == ToolActionStatus.SUCCEEDED
    assert "Cached success" in decision2.reason
    assert execution_count == 1  # Executor was NOT called again!


@pytest.mark.asyncio
async def test_tool_broker_denied_action_stops(test_session: AsyncSession) -> None:
    """Verifies that prohibited actions are denied and recorded as denied."""
    broker = ToolBroker()
    policy = RepoPolicySpec(enabled=True)

    proposal = ActionProposal(
        run_id=uuid4(),
        action_id=uuid4(),
        tool="git.merge",  # R3 hard-denied
        arguments={},
        target_repo_id=uuid4(),
    )

    executed = False

    async def forbidden_executor() -> None:
        nonlocal executed
        executed = True

    decision, result = await broker.execute_action(
        proposal=proposal,
        policy=policy,
        db=test_session,
        executor_func=forbidden_executor,
    )

    assert decision.status == ToolActionStatus.DENIED
    assert executed is False
    assert result is None


@pytest.mark.asyncio
async def test_tool_broker_creates_approval_for_draft_pr(test_session: AsyncSession) -> None:
    """Verifies that actions requiring human approval create an Approval record."""
    broker = ToolBroker()
    policy = RepoPolicySpec(enabled=True, require_approval_for_draft_pr=True)
    run_id = uuid4()
    action_id = uuid4()

    proposal = ActionProposal(
        run_id=run_id,
        action_id=action_id,
        tool="pr.create_draft",
        arguments={"branch": "orion/fix-ci"},
        target_repo_id=uuid4(),
        target_branch="orion/fix-ci",
    )

    decision, result = await broker.execute_action(
        proposal=proposal,
        policy=policy,
        db=test_session,
    )

    assert decision.status == ToolActionStatus.NEEDS_APPROVAL
    assert decision.requires_approval is True

    # Verify Approval row in DB
    stmt = select(Approval).where(Approval.action_id == str(action_id))
    res = await test_session.execute(stmt)
    approval = res.scalar_one_or_none()

    assert approval is not None
    assert approval.status == ApprovalStatus.PENDING.value
    assert approval.argument_hash == proposal.argument_hash
