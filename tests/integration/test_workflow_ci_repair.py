"""Integration tests for autonomous CI_REPAIR workflow on synthetic broken fixture (Deliverable P3-01)."""

import sys
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from orion_api.db.models import AuditEvent, Installation, Repository, Run, Task, Workspace
from orion_contracts.models import CheckStatus, RunStatus, WorkflowType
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
async def setup_ci_env(test_session: AsyncSession) -> dict[str, Any]:
    """Prepares workspace, repository, and task records for CI_REPAIR testing."""
    ws = Workspace(id=str(uuid4()), name="CI Test Workspace")
    test_session.add(ws)

    inst = Installation(
        id=str(uuid4()),
        workspace_id=ws.id,
        github_installation_id=55555,
        active=True,
        permissions_json={"contents": "write", "pull_requests": "write"},
    )
    test_session.add(inst)
    await test_session.flush()

    repo = Repository(
        id=str(uuid4()),
        workspace_id=ws.id,
        installation_id=inst.id,
        github_repo_id=99999,
        full_name="test-org/broken-calc",
        enabled=True,
        enable_repair=True,
        enable_draft_pr=True,
    )
    test_session.add(repo)
    await test_session.flush()

    task = Task(
        id=str(uuid4()),
        workspace_id=ws.id,
        repo_id=repo.id,
        workflow_type=WorkflowType.CI_REPAIR.value,
        source_kind="workflow_run",
        source_id="gh_run_888",
        semantic_key="ci_repair:test-org/broken-calc:gh_run_888",
        objective="Repair broken calculator test in CI",
        status=RunStatus.QUEUED.value,
    )
    test_session.add(task)
    await test_session.flush()

    run = Run(
        id=str(uuid4()),
        task_id=task.id,
        attempt=1,
        status=RunStatus.PLANNING.value,
        base_commit_sha="a" * 40,
    )
    test_session.add(run)
    await test_session.commit()

    return {
        "repo_id": repo.id,
        "task_id": task.id,
        "run_id": run.id,
    }


@pytest.mark.asyncio
async def test_ci_repair_full_vertical_slice_succeeds(
    setup_ci_env: dict[str, Any],
    test_session: AsyncSession,
    enable_github_writes: None,
) -> None:
    """Verifies that CI failure on fixture is reproduced, repaired, verified green, and delivered as Draft PR."""
    fixture_dir = Path(__file__).parent.parent / "fixtures" / "py-broken-test"
    assert fixture_dir.exists(), f"Fixture directory not found: {fixture_dir}"

    gateway = MockModelGateway(cost_per_call=0.15)
    broker = ToolBroker()
    sandbox = LocalIsolatedSandboxAdapter()
    github = MockGitHubBroker()

    engine = OrchestrationEngine(
        gateway=gateway,
        broker=broker,
        sandbox=sandbox,
        github=github,
    )

    policy = RepoPolicySpec(enabled=True)

    # Configure state with test execution command targeting current python interpreter and fixture test
    test_script = [sys.executable, "-m", "pytest", "tests/test_calculator.py"]
    state = GraphState(
        task_id=setup_ci_env["task_id"],
        run_id=setup_ci_env["run_id"],
        repo_id=setup_ci_env["repo_id"],
        workflow_type=WorkflowType.CI_REPAIR,
        status=RunStatus.PLANNING,
        base_commit_sha="a" * 40,
        untrusted_input={
            "test_cmd": test_script,
            "check_name": "pytest_calculator",
            "patch_proposal": {
                "path": "calculator.py",
                "content": '"""Fixed calculator module."""\n\ndef add(a: int, b: int) -> int:\n    return a + b\n\ndef divide(a: int, b: int) -> float:\n    if b == 0:\n        raise ZeroDivisionError("division by zero")\n    return float(a / b)\n',
            },
        },
    )

    final_state = await engine.run_workflow(
        state=state,
        policy=policy,
        db=test_session,
        repo_snapshot_path=str(fixture_dir),
    )

    assert final_state.status == RunStatus.SUCCEEDED
    assert final_state.error is None
    assert final_state.tool_calls_count >= 2  # edit + draft PR
    assert len(final_state.executed_checks) == 1
    assert final_state.executed_checks[0].status == CheckStatus.PASSED
    assert final_state.executed_checks[0].exit_code == 0

    # Verify Draft PR created on GitHub
    prs = github.pull_requests.get("test-org/broken-calc", [])
    assert len(prs) == 1
    assert prs[0]["draft"] is True
    assert prs[0]["head"] == final_state.target_branch
    assert "Autonomous fix generated with verified checks" in prs[0]["body"]

    # Verify Task and Run status persisted in DB
    run_stmt = select(Run).where(Run.id == setup_ci_env["run_id"])
    run_res = await test_session.execute(run_stmt)
    run = run_res.scalar_one()
    assert run.status == RunStatus.SUCCEEDED.value
    assert run.cost_usd > 0.0

    # Verify Audit Event recorded
    audit_stmt = select(AuditEvent).where(AuditEvent.run_id == setup_ci_env["run_id"])
    audit_res = await test_session.execute(audit_stmt)
    audit = audit_res.scalar_one_or_none()
    assert audit is not None
    assert audit.action == "task.succeeded"


@pytest.mark.asyncio
async def test_ci_repair_fails_when_patch_does_not_fix_check(
    setup_ci_env: dict[str, Any],
    test_session: AsyncSession,
) -> None:
    """When patch repeatedly fails verification check, run terminates in FAILED status."""
    fixture_dir = Path(__file__).parent.parent / "fixtures" / "py-broken-test"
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

    policy = RepoPolicySpec(enabled=True, max_repair_cycles=1)

    # Patch introduces another broken operation that fails divide test
    state = GraphState(
        task_id=setup_ci_env["task_id"],
        run_id=setup_ci_env["run_id"],
        repo_id=setup_ci_env["repo_id"],
        workflow_type=WorkflowType.CI_REPAIR,
        status=RunStatus.PLANNING,
        base_commit_sha="a" * 40,
        untrusted_input={
            "test_cmd": [sys.executable, "-m", "pytest", "tests/test_calculator.py"],
            "check_name": "pytest_calculator",
            "patch_proposal": {
                "path": "calculator.py",
                "content": '"""Still broken."""\ndef add(a, b): return a + b\ndef divide(a, b): return a - b\n',
            },
        },
    )

    final_state = await engine.run_workflow(
        state=state,
        policy=policy,
        db=test_session,
        repo_snapshot_path=str(fixture_dir),
    )

    assert final_state.status == RunStatus.FAILED
    assert "Required verification checks failed" in (final_state.error or "")
    assert len(github.pull_requests.get("test-org/broken-calc", [])) == 0
