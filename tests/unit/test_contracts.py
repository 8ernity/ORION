"""Unit tests for ORION domain contracts and serialization."""

from uuid import uuid4

from orion_contracts.models import (
    RunStatus,
    WorkflowType,
)
from orion_contracts.policy import ActionProposal, compute_argument_hash
from orion_contracts.tasks import ExecutionPlan, TaskCreateRequest, TaskSource


def test_run_status_terminal_states() -> None:
    """Verifies that terminal statuses are correctly recognized."""
    assert RunStatus.SUCCEEDED.is_terminal is True
    assert RunStatus.FAILED.is_terminal is True
    assert RunStatus.BLOCKED.is_terminal is True
    assert RunStatus.CANCELLED.is_terminal is True
    assert RunStatus.TIMED_OUT.is_terminal is True

    assert RunStatus.PLANNING.is_terminal is False
    assert RunStatus.EXECUTING.is_terminal is False
    assert RunStatus.VERIFYING.is_terminal is False
    assert RunStatus.AWAITING_APPROVAL.is_terminal is False


def test_argument_hash_determinism() -> None:
    """Verifies that arguments serialize to identical hashes regardless of dict key order."""
    dict1 = {"branch": "orion/fix-1", "timeout": 120, "nested": {"b": 2, "a": 1}}
    dict2 = {"timeout": 120, "nested": {"a": 1, "b": 2}, "branch": "orion/fix-1"}

    hash1 = compute_argument_hash(dict1)
    hash2 = compute_argument_hash(dict2)

    assert hash1 == hash2
    assert len(hash1) == 64


def test_action_proposal_auto_hashes() -> None:
    """ActionProposal calculates argument hash upon creation."""
    proposal = ActionProposal(
        run_id=uuid4(),
        tool="sandbox.exec",
        arguments={"argv": ["pytest"]},
        target_repo_id=uuid4(),
    )
    assert proposal.argument_hash is not None
    assert len(proposal.argument_hash) == 64


def test_execution_plan_validation() -> None:
    """ExecutionPlan validates required fields."""
    plan = ExecutionPlan(
        objective="Fix build failure",
        base_commit_sha="a" * 40,
        allowed_paths=["src/**", "tests/**"],
        required_checks=["unit", "lint"],
    )
    assert plan.target_output == "draft_pull_request"
    assert plan.max_repair_cycles == 3


def test_task_create_request() -> None:
    """TaskCreateRequest properly parses source variants."""
    req = TaskCreateRequest(
        repo_id=uuid4(),
        workflow_type=WorkflowType.CI_REPAIR,
        source=TaskSource(kind="workflow_run", github_id=987654),
        objective="Repair broken pytest build",
    )
    assert req.workflow_type == WorkflowType.CI_REPAIR
    assert req.source.kind == "workflow_run"
    assert req.source.github_id == 987654
