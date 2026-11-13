"""Integration tests for autonomous DEPENDENCY_UPDATE and security remediation (Deliverable P3-04)."""

import sys
from typing import Any
from uuid import uuid4

import pytest
from orion_api.db.models import Installation, Repository, Run, Task, Workspace
from orion_contracts.models import RunStatus, WorkflowType
from orion_contracts.policy import RepoPolicySpec
from orion_orchestrator.engine import OrchestrationEngine
from orion_orchestrator.gateway import MockModelGateway
from orion_orchestrator.state import GraphState
from orion_policy.broker import ToolBroker
from orion_worker.github_broker import MockGitHubBroker
from orion_worker.sandbox import LocalIsolatedSandboxAdapter
from sqlalchemy.ext.asyncio import AsyncSession


@pytest.fixture
async def setup_dep_env(test_session: AsyncSession) -> dict[str, Any]:
    """Sets up workspace and repo for dependency update tests."""
    ws = Workspace(id=str(uuid4()), name="Dependency Test Workspace")
    test_session.add(ws)

    inst = Installation(
        id=str(uuid4()),
        workspace_id=ws.id,
        github_installation_id=88822,
        active=True,
        permissions_json={"contents": "write", "pull_requests": "write"},
    )
    test_session.add(inst)
    await test_session.flush()

    repo = Repository(
        id=str(uuid4()),
        workspace_id=ws.id,
        installation_id=inst.id,
        github_repo_id=99922,
        full_name="test-org/dep-repo",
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
        workflow_type=WorkflowType.DEPENDENCY_UPDATE.value,
        source_kind="advisory",
        source_id="GHSA-xxxx-yyyy",
        semantic_key="dep_update:test-org/dep-repo:GHSA-xxxx-yyyy",
        objective="Remediate CVE in dependency",
        status=RunStatus.QUEUED.value,
    )
    test_session.add(task)
    await test_session.flush()

    run = Run(
        id=str(uuid4()),
        task_id=task.id,
        attempt=1,
        status=RunStatus.PLANNING.value,
        base_commit_sha="d" * 40,
    )
    test_session.add(run)
    await test_session.commit()

    return {
        "repo_id": repo.id,
        "task_id": task.id,
        "run_id": run.id,
    }


@pytest.mark.asyncio
async def test_dependency_update_blocks_dangerous_major_upgrade(
    setup_dep_env: dict[str, Any],
    test_session: AsyncSession,
) -> None:
    """Unapproved major version breaking upgrade terminates with BLOCKED."""
    engine = OrchestrationEngine(
        gateway=MockModelGateway(),
        broker=ToolBroker(),
        sandbox=LocalIsolatedSandboxAdapter(),
        github=MockGitHubBroker(),
    )
    policy = RepoPolicySpec(enabled=True)

    state = GraphState(
        task_id=setup_dep_env["task_id"],
        run_id=setup_dep_env["run_id"],
        repo_id=setup_dep_env["repo_id"],
        workflow_type=WorkflowType.DEPENDENCY_UPDATE,
        status=RunStatus.PLANNING,
        base_commit_sha="d" * 40,
        untrusted_input={
            "advisory": {
                "package": "cryptography",
                "fixed_version": "43.0.0",
                "is_breaking_major": True,
            }
        },
    )

    final_state = await engine.run_workflow(state, policy, test_session)
    assert final_state.status == RunStatus.BLOCKED
    assert "Blocked dangerous major dependency upgrade" in (final_state.error or "")


@pytest.mark.asyncio
async def test_dependency_update_blocks_when_candidate_fails_regression_test(
    setup_dep_env: dict[str, Any],
    test_session: AsyncSession,
) -> None:
    """Candidate version bump that breaks unit tests is blocked from delivery."""
    engine = OrchestrationEngine(
        gateway=MockModelGateway(),
        broker=ToolBroker(),
        sandbox=LocalIsolatedSandboxAdapter(),
        github=MockGitHubBroker(),
    )
    policy = RepoPolicySpec(enabled=True)

    # test_cmd deliberately exits with failure to simulate test incompatibility
    failing_cmd = [sys.executable, "-c", "import sys; print('test failed'); sys.exit(1)"]
    state = GraphState(
        task_id=setup_dep_env["task_id"],
        run_id=setup_dep_env["run_id"],
        repo_id=setup_dep_env["repo_id"],
        workflow_type=WorkflowType.DEPENDENCY_UPDATE,
        status=RunStatus.PLANNING,
        base_commit_sha="d" * 40,
        untrusted_input={
            "advisory": {
                "package": "urllib3",
                "fixed_version": "2.0.7",
                "is_breaking_major": False,
            },
            "test_cmd": failing_cmd,
        },
    )

    final_state = await engine.run_workflow(state, policy, test_session)
    assert final_state.status == RunStatus.BLOCKED
    assert "introduced test regression or incompatibility" in (final_state.error or "")


@pytest.mark.asyncio
async def test_dependency_update_safe_bump_produces_verified_draft_pr(
    setup_dep_env: dict[str, Any],
    test_session: AsyncSession,
    enable_github_writes: None,
) -> None:
    """Safe patch bump that passes regression checks produces a verified Draft PR."""
    github = MockGitHubBroker()
    engine = OrchestrationEngine(
        gateway=MockModelGateway(),
        broker=ToolBroker(),
        sandbox=LocalIsolatedSandboxAdapter(),
        github=github,
    )
    policy = RepoPolicySpec(enabled=True)

    passing_cmd = [sys.executable, "-c", "import sys; print('deps ok'); sys.exit(0)"]
    state = GraphState(
        task_id=setup_dep_env["task_id"],
        run_id=setup_dep_env["run_id"],
        repo_id=setup_dep_env["repo_id"],
        workflow_type=WorkflowType.DEPENDENCY_UPDATE,
        status=RunStatus.PLANNING,
        base_commit_sha="d" * 40,
        untrusted_input={
            "advisory": {
                "package": "certifi",
                "fixed_version": "2024.7.4",
                "is_breaking_major": False,
            },
            "test_cmd": passing_cmd,
        },
    )

    final_state = await engine.run_workflow(state, policy, test_session)
    assert final_state.status == RunStatus.SUCCEEDED, final_state.error
    assert final_state.error is None

    prs = github.pull_requests.get("test-org/dep-repo", [])
    assert len(prs) == 1
    assert prs[0]["draft"] is True
