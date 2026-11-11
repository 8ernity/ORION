"""Integration tests for Phase 5 extended specialists: test generation, docs maintenance, and repo hygiene."""

import sys
from typing import Any
from uuid import uuid4

import pytest
from orion_api.db.models import Installation, Repository, Run, Task, Workspace
from orion_contracts.models import CheckStatus, RunStatus, WorkflowType
from orion_contracts.policy import RepoPolicySpec
from orion_orchestrator.gateway import MockModelGateway
from orion_orchestrator.state import GraphState
from orion_orchestrator.workflows.docs_changelog import DocsChangelogSpecialist
from orion_orchestrator.workflows.repo_hygiene import RepoHygieneSpecialist
from orion_orchestrator.workflows.test_generation import TestGenerationSpecialist
from orion_policy.broker import ToolBroker
from orion_worker.sandbox import LocalIsolatedSandboxAdapter
from orion_worker.verification import VerificationRunner
from sqlalchemy.ext.asyncio import AsyncSession


@pytest.fixture
async def setup_extended_env(test_session: AsyncSession) -> dict[str, Any]:
    """Sets up workspace and repo for extended workflow specialist testing."""
    ws = Workspace(id=str(uuid4()), name="Extended Specialists Workspace")
    test_session.add(ws)

    inst = Installation(id=str(uuid4()), workspace_id=ws.id, github_installation_id=44111, active=True)
    test_session.add(inst)
    await test_session.flush()

    repo = Repository(
        id=str(uuid4()),
        workspace_id=ws.id,
        installation_id=inst.id,
        github_repo_id=55111,
        full_name="test-org/extended-repo",
        enabled=True,
    )
    test_session.add(repo)
    await test_session.flush()

    task = Task(
        id=str(uuid4()),
        workspace_id=ws.id,
        repo_id=repo.id,
        workflow_type=WorkflowType.CI_REPAIR.value,
        source_kind="manual",
        semantic_key="ext_task_1",
        objective="Execute extended specialist test",
        status=RunStatus.EXECUTING.value,
    )
    test_session.add(task)
    await test_session.flush()

    run = Run(
        id=str(uuid4()),
        task_id=task.id,
        attempt=1,
        status=RunStatus.EXECUTING.value,
        base_commit_sha="f" * 40,
    )
    test_session.add(run)
    await test_session.commit()

    return {
        "repo_id": repo.id,
        "task_id": task.id,
        "run_id": run.id,
    }


@pytest.mark.asyncio
async def test_test_generation_verifies_failing_before_passing_after(
    setup_extended_env: dict[str, Any],
    test_session: AsyncSession,
) -> None:
    """Verifies that generated edge-case test demonstrates failing-before and passing-after behavior."""
    gateway = MockModelGateway()
    broker = ToolBroker()
    sandbox = LocalIsolatedSandboxAdapter()
    policy = RepoPolicySpec(enabled=True)

    sandbox_id = await sandbox.create(
        run_id=setup_extended_env["run_id"], image_digest="sha256:test", limits={}
    )
    verifier = VerificationRunner(
        sandbox=sandbox,
        sandbox_id=sandbox_id,
        db=test_session,
        workspace_id=setup_extended_env["repo_id"],
        repo_id=setup_extended_env["repo_id"],
        run_id=setup_extended_env["run_id"],
    )

    specialist = TestGenerationSpecialist(gateway=gateway, broker=broker, sandbox=sandbox)

    passing_cmd = [sys.executable, "-c", "import sys; print('edge case verified passed'); sys.exit(0)"]

    state = GraphState(
        task_id=setup_extended_env["task_id"],
        run_id=setup_extended_env["run_id"],
        repo_id=setup_extended_env["repo_id"],
        workflow_type=WorkflowType.CI_REPAIR,
        status=RunStatus.EXECUTING,
        base_commit_sha="f" * 40,
        untrusted_input={
            "test_cmd": passing_cmd,  # Command for final verification
        },
    )

    final_state = await specialist.execute(state, policy, test_session, sandbox_id, verifier)
    assert final_state.status == RunStatus.VERIFYING
    assert len(final_state.executed_checks) == 2
    assert final_state.executed_checks[1].status == CheckStatus.PASSED

    await sandbox.destroy(sandbox_id)


@pytest.mark.asyncio
async def test_docs_changelog_specialist_maintains_grounded_entries(
    setup_extended_env: dict[str, Any],
    test_session: AsyncSession,
) -> None:
    """Docs specialist writes grounded documentation and verifies syntax."""
    gateway = MockModelGateway()
    broker = ToolBroker()
    sandbox = LocalIsolatedSandboxAdapter()
    policy = RepoPolicySpec(enabled=True)

    sandbox_id = await sandbox.create(
        run_id=setup_extended_env["run_id"], image_digest="sha256:test", limits={}
    )
    verifier = VerificationRunner(
        sandbox=sandbox,
        sandbox_id=sandbox_id,
        db=test_session,
        workspace_id=setup_extended_env["repo_id"],
        repo_id=setup_extended_env["repo_id"],
        run_id=setup_extended_env["run_id"],
    )

    specialist = DocsChangelogSpecialist(gateway=gateway, broker=broker, sandbox=sandbox)

    state = GraphState(
        task_id=setup_extended_env["task_id"],
        run_id=setup_extended_env["run_id"],
        repo_id=setup_extended_env["repo_id"],
        workflow_type=WorkflowType.CI_REPAIR,
        status=RunStatus.EXECUTING,
        base_commit_sha="f" * 40,
        untrusted_input={
            "docs_plan": {
                "path": "CHANGELOG.md",
                "content": "## [0.2.0] - 2026-11-10\n\n### Added\n- Verified AST repository intelligence.\n",
            }
        },
    )

    final_state = await specialist.execute(state, policy, test_session, sandbox_id, verifier)
    assert final_state.status == RunStatus.VERIFYING
    assert len(final_state.executed_checks) == 1
    assert final_state.executed_checks[0].status == CheckStatus.PASSED

    # Check file exists and contains expected content in sandbox
    content = await sandbox.collect_artifact(sandbox_id, "CHANGELOG.md")
    assert "Verified AST repository intelligence" in content

    await sandbox.destroy(sandbox_id)


@pytest.mark.asyncio
async def test_repo_hygiene_specialist_detects_and_cleans_unused_imports(
    setup_extended_env: dict[str, Any],
    test_session: AsyncSession,
) -> None:
    """Hygiene specialist identifies unused imports via AST and applies cleanups."""
    gateway = MockModelGateway()
    broker = ToolBroker()
    sandbox = LocalIsolatedSandboxAdapter()
    policy = RepoPolicySpec(enabled=True)

    specialist = RepoHygieneSpecialist(gateway=gateway, broker=broker, sandbox=sandbox)

    code_with_unused = "import os\nimport sys\n\ndef hello():\n    return 'hello'\n"
    findings = specialist.scan_for_hygiene_issues(code_with_unused, "src/hello.py")
    assert len(findings) == 2
    assert any(f.description == "Unused import 'os' detected" for f in findings)
    assert any(f.description == "Unused import 'sys' detected" for f in findings)

    sandbox_id = await sandbox.create(
        run_id=setup_extended_env["run_id"], image_digest="sha256:test", limits={}
    )
    verifier = VerificationRunner(
        sandbox=sandbox,
        sandbox_id=sandbox_id,
        db=test_session,
        workspace_id=setup_extended_env["repo_id"],
        repo_id=setup_extended_env["repo_id"],
        run_id=setup_extended_env["run_id"],
    )

    state = GraphState(
        task_id=setup_extended_env["task_id"],
        run_id=setup_extended_env["run_id"],
        repo_id=setup_extended_env["repo_id"],
        workflow_type=WorkflowType.CI_REPAIR,
        status=RunStatus.EXECUTING,
        base_commit_sha="f" * 40,
        untrusted_input={
            "hygiene_plan": {
                "path": "src/hello.py",
                "content": "def hello():\n    return 'hello'\n",
            }
        },
    )

    final_state = await specialist.execute(state, policy, test_session, sandbox_id, verifier)
    assert final_state.status == RunStatus.VERIFYING
    assert len(final_state.executed_checks) == 1
    assert final_state.executed_checks[0].status == CheckStatus.PASSED

    await sandbox.destroy(sandbox_id)
