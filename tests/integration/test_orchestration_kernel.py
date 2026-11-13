"""Integration tests for autonomous orchestration engine, verification runner, and approval pauses (Deliverables P2-01, P2-05, P2-06)."""

import sys
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from orion_api.db.models import (
    Approval,
    AuditEvent,
    Installation,
    Repository,
    Run,
    Task,
    TaskEvent,
    Workspace,
)
from orion_contracts.models import ApprovalStatus, CheckStatus, RunStatus, WorkflowType
from orion_contracts.policy import RepoPolicySpec
from orion_orchestrator.engine import OrchestrationEngine
from orion_orchestrator.gateway import MockModelGateway
from orion_orchestrator.state import GraphState
from orion_policy.broker import ToolBroker
from orion_worker.github_broker import MockGitHubBroker
from orion_worker.sandbox import LocalIsolatedSandboxAdapter
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


@pytest.fixture
async def setup_kernel_env(test_session: AsyncSession) -> dict[str, Any]:
    """Creates database entities for an autonomous execution run."""
    ws = Workspace(id=str(uuid4()), name="Kernel Test Workspace")
    test_session.add(ws)

    inst = Installation(
        id=str(uuid4()),
        workspace_id=ws.id,
        github_installation_id=121212,
        active=True,
        permissions_json={"contents": "write", "pull_requests": "write"},
    )
    test_session.add(inst)
    await test_session.flush()

    repo = Repository(
        id=str(uuid4()),
        workspace_id=ws.id,
        installation_id=inst.id,
        github_repo_id=343434,
        full_name="kernel-org/kernel-repo",
        enabled=True,
        enable_repair=True,
        enable_draft_pr=True,
    )
    test_session.add(repo)
    await test_session.flush()

    task_id = str(uuid4())
    run_id = str(uuid4())

    task = Task(
        id=task_id,
        workspace_id=ws.id,
        repo_id=repo.id,
        workflow_type="CI_REPAIR",
        source_kind="workflow_run",
        semantic_key="kernel-task-1",
        objective="Repair broken pytest build",
        status=RunStatus.QUEUED.value,
    )
    run = Run(
        id=run_id,
        task_id=task_id,
        attempt=1,
        status=RunStatus.PLANNING.value,
        base_commit_sha="0" * 40,
    )
    test_session.add(task)
    test_session.add(run)
    await test_session.commit()

    return {
        "workspace_id": ws.id,
        "repo_id": repo.id,
        "task_id": task_id,
        "run_id": run_id,
    }


@pytest.mark.asyncio
async def test_orchestration_engine_full_run_succeeds(
    setup_kernel_env: dict[str, Any],
    test_session: AsyncSession,
    enable_github_writes: None,
) -> None:
    """Full execution kernel: Plan -> Execute -> Verify -> Diff -> Deliver Draft PR -> SUCCEEDED."""
    gateway = MockModelGateway(cost_per_call=0.10)
    broker = ToolBroker()
    sandbox = LocalIsolatedSandboxAdapter()
    github = MockGitHubBroker()

    engine = OrchestrationEngine(
        gateway=gateway,
        broker=broker,
        sandbox=sandbox,
        github=github,
    )

    state = GraphState(
        task_id=uuid4(),
        run_id=uuid4(),
        repo_id=uuid4(),
        workflow_type=WorkflowType.CI_REPAIR,
        status=RunStatus.QUEUED,
        base_commit_sha="0" * 40,
        untrusted_input={
            "test_cmd": [sys.executable, "-m", "pytest", "tests/test_calculator.py"],
            "check_name": "pytest_calculator",
        },
    )
    # Bind to seeded DB rows
    state.task_id = uuid4().__class__(setup_kernel_env["task_id"])
    state.run_id = uuid4().__class__(setup_kernel_env["run_id"])
    state.repo_id = uuid4().__class__(setup_kernel_env["repo_id"])

    policy = RepoPolicySpec(enabled=True, require_approval_for_draft_pr=False)

    final_state = await engine.run_workflow(
        state=state,
        policy=policy,
        db=test_session,
        repo_snapshot_path=str(Path(__file__).parent.parent / "fixtures" / "py-broken-test"),
    )

    # 1. Final state is SUCCEEDED
    assert final_state.status == RunStatus.SUCCEEDED
    assert final_state.repair_cycles >= 1
    assert final_state.tool_calls_count >= 2
    assert final_state.estimated_cost_usd > 0
    assert all(c.status == CheckStatus.PASSED for c in final_state.executed_checks)

    # 2. Database state reflects SUCCEEDED
    task_stmt = select(Task).where(Task.id == setup_kernel_env["task_id"])
    task = (await test_session.execute(task_stmt)).scalar_one()
    assert task.status == RunStatus.SUCCEEDED.value

    run_stmt = select(Run).where(Run.id == setup_kernel_env["run_id"])
    run = (await test_session.execute(run_stmt)).scalar_one()
    assert run.status == RunStatus.SUCCEEDED.value
    assert run.finished_at is not None
    # Genuine verification evidence is persisted with the run, not fabricated by the UI.
    assert run.checks_json
    assert all(c["status"] == "passed" for c in run.checks_json)
    assert run.result_json.get("draft") is True

    event_stmt = (
        select(TaskEvent)
        .where(TaskEvent.run_id == setup_kernel_env["run_id"])
        .order_by(TaskEvent.id)
    )
    events = (await test_session.execute(event_stmt)).scalars().all()
    assert any(ev.event_type == "run.status" for ev in events)
    assert events[-1].event_type == "run.finalized"
    assert events[-1].redacted_data_json["status"] == RunStatus.SUCCEEDED.value

    # 3. Draft PR created in GitHub Broker
    prs = github.pull_requests.get("kernel-org/kernel-repo", [])
    assert len(prs) == 1
    assert prs[0]["draft"] is True

    # 4. Audit event recorded
    audit_stmt = select(AuditEvent).where(AuditEvent.run_id == setup_kernel_env["run_id"])
    audit_res = await test_session.execute(audit_stmt)
    audit = audit_res.scalar_one_or_none()
    assert audit is not None
    assert audit.action == "task.succeeded"


@pytest.mark.asyncio
async def test_orchestration_engine_awaits_approval_when_required(
    setup_kernel_env: dict[str, Any],
    test_session: AsyncSession,
) -> None:
    """When policy requires human approval for draft PR, the engine transitions to AWAITING_APPROVAL."""
    gateway = MockModelGateway()
    broker = ToolBroker()
    sandbox = LocalIsolatedSandboxAdapter()
    github = MockGitHubBroker()

    engine = OrchestrationEngine(
        gateway=gateway,
        broker=broker,
        sandbox=sandbox,
        github=github,
    )

    state = GraphState(
        task_id=uuid4().__class__(setup_kernel_env["task_id"]),
        run_id=uuid4().__class__(setup_kernel_env["run_id"]),
        repo_id=uuid4().__class__(setup_kernel_env["repo_id"]),
        workflow_type=WorkflowType.CI_REPAIR,
        status=RunStatus.QUEUED,
        base_commit_sha="0" * 40,
        untrusted_input={
            "test_cmd": [sys.executable, "-m", "pytest", "tests/test_calculator.py"],
            "check_name": "pytest_calculator",
        },
    )

    # Enable human approval gate for draft PR
    policy = RepoPolicySpec(enabled=True, require_approval_for_draft_pr=True)

    final_state = await engine.run_workflow(
        state=state,
        policy=policy,
        db=test_session,
        repo_snapshot_path=str(Path(__file__).parent.parent / "fixtures" / "py-broken-test"),
    )

    assert final_state.status == RunStatus.AWAITING_APPROVAL

    # Verify Approval record in DB
    apprv_stmt = select(Approval).where(Approval.run_id == setup_kernel_env["run_id"])
    apprv_res = await test_session.execute(apprv_stmt)
    approval = apprv_res.scalar_one_or_none()
    assert approval is not None
    assert approval.status == ApprovalStatus.PENDING.value
