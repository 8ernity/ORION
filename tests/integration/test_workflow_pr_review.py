"""Integration tests for autonomous PR_REVIEW workflow (Deliverable P3-03)."""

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
async def setup_review_env(test_session: AsyncSession) -> dict[str, Any]:
    """Sets up workspace and repo for PR review tests."""
    ws = Workspace(id=str(uuid4()), name="Review Test Workspace")
    test_session.add(ws)

    inst = Installation(id=str(uuid4()), workspace_id=ws.id, github_installation_id=77711, active=True)
    test_session.add(inst)
    await test_session.flush()

    repo = Repository(
        id=str(uuid4()),
        workspace_id=ws.id,
        installation_id=inst.id,
        github_repo_id=88811,
        full_name="test-org/review-repo",
        enabled=True,
    )
    test_session.add(repo)
    await test_session.flush()

    task = Task(
        id=str(uuid4()),
        workspace_id=ws.id,
        repo_id=repo.id,
        workflow_type=WorkflowType.PR_REVIEW.value,
        source_kind="pull_request",
        source_id="pr_10",
        semantic_key="pr_review:test-org/review-repo:pr_10:head_c",
        objective="Review PR #10 for secrets and prohibited modifications",
        status=RunStatus.QUEUED.value,
    )
    test_session.add(task)
    await test_session.flush()

    run = Run(
        id=str(uuid4()),
        task_id=task.id,
        attempt=1,
        status=RunStatus.PLANNING.value,
        base_commit_sha="c" * 40,
    )
    test_session.add(run)
    await test_session.commit()

    return {
        "repo_id": repo.id,
        "task_id": task.id,
        "run_id": run.id,
    }


@pytest.mark.asyncio
async def test_pr_review_detects_secrets_and_prohibited_paths(
    setup_review_env: dict[str, Any],
    test_session: AsyncSession,
) -> None:
    """PR review detects secrets and prohibited paths in diff and posts line-anchored comments."""
    github = MockGitHubBroker()
    engine = OrchestrationEngine(
        gateway=MockModelGateway(),
        broker=ToolBroker(),
        sandbox=LocalIsolatedSandboxAdapter(),
        github=github,
    )
    policy = RepoPolicySpec(
        enabled=True,
        prohibited_paths=[".github/workflows/**", "secrets/**"],
    )

    simulated_diff = (
        "--- a/src/auth.py\n"
        "+++ b/src/auth.py\n"
        "+# Added configuration with token\n"
        "+GITHUB_API_TOKEN = 'ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789'\n"
        "+# Touching prohibited workflow config\n"
        "+WORKFLOW_PATH = '.github/workflows/deploy.yml'\n"
    )

    state = GraphState(
        task_id=setup_review_env["task_id"],
        run_id=setup_review_env["run_id"],
        repo_id=setup_review_env["repo_id"],
        workflow_type=WorkflowType.PR_REVIEW,
        status=RunStatus.PLANNING,
        base_commit_sha="c" * 40,
        untrusted_input={
            "pull_request": {"number": 10, "head_sha": "c" * 40},
            "simulated_diff": simulated_diff,
        },
    )

    final_state = await engine.run_workflow(state, policy, test_session)
    assert final_state.status == RunStatus.SUCCEEDED
    assert len(final_state.review_comments) >= 2

    # Check that secrets were flagged
    secret_findings = [f for f in final_state.review_comments if f["severity"] == "critical"]
    assert len(secret_findings) >= 1
    assert "credential or secret" in secret_findings[0]["body"]

    # Check that prohibited path was flagged
    prohibited_findings = [f for f in final_state.review_comments if f["severity"] == "high"]
    assert len(prohibited_findings) >= 1
    assert ".github/workflows" in prohibited_findings[0]["body"]

    # Check review published as COMMENT
    reviews = github.reviews.get("test-org/review-repo", [])
    assert len(reviews) == 1
    assert reviews[0]["event"] == "COMMENT"
    assert reviews[0]["pr_number"] == 10


@pytest.mark.asyncio
async def test_pr_review_deduplicates_repeated_comments(
    setup_review_env: dict[str, Any],
    test_session: AsyncSession,
) -> None:
    """Repeated reviews on the same commit SHA deduplicate comments by fingerprint."""
    github = MockGitHubBroker()
    engine = OrchestrationEngine(
        gateway=MockModelGateway(),
        broker=ToolBroker(),
        sandbox=LocalIsolatedSandboxAdapter(),
        github=github,
    )
    policy = RepoPolicySpec(enabled=True)

    simulated_diff = "+++ b/src/auth.py\n+API_KEY = 'ghp_TESTINGTOKEN123456789012345678901234'\n"

    state1 = GraphState(
        task_id=setup_review_env["task_id"],
        run_id=setup_review_env["run_id"],
        repo_id=setup_review_env["repo_id"],
        workflow_type=WorkflowType.PR_REVIEW,
        status=RunStatus.PLANNING,
        base_commit_sha="c" * 40,
        untrusted_input={
            "pull_request": {"number": 10, "head_sha": "c" * 40},
            "simulated_diff": simulated_diff,
        },
    )
    await engine.run_workflow(state1, policy, test_session)

    # Second pass with same diff
    state2 = GraphState(
        task_id=setup_review_env["task_id"],
        run_id=uuid4(),
        repo_id=setup_review_env["repo_id"],
        workflow_type=WorkflowType.PR_REVIEW,
        status=RunStatus.PLANNING,
        base_commit_sha="c" * 40,
        untrusted_input={
            "pull_request": {"number": 10, "head_sha": "c" * 40},
            "simulated_diff": simulated_diff,
        },
    )
    await engine.run_workflow(state2, policy, test_session)

    reviews = github.reviews.get("test-org/review-repo", [])
    assert len(reviews) == 2
    # The first review posted the comment
    assert len(reviews[0]["comments"]) == 1
    # The second review deduplicated and posted 0 duplicate line comments
    assert len(reviews[1]["comments"]) == 0


@pytest.mark.asyncio
async def test_pr_review_forbids_autonomous_approval() -> None:
    """GitHub broker strictly denies event='APPROVE' in V1."""
    github = MockGitHubBroker()
    with pytest.raises(PermissionError, match="forbidden from autonomous review approval"):
        await github.post_pr_review(
            repo_full_name="test-org/repo",
            pr_number=1,
            commit_sha="c" * 40,
            comments=[],
            body="Autonomous approval",
            event="APPROVE",
        )
