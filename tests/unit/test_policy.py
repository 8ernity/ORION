"""Unit tests for deterministic policy engine, risk classification, and approval gates."""

from datetime import datetime, timedelta
from uuid import uuid4

import pytest
from orion_contracts.models import ApprovalStatus, RiskClass, ToolActionStatus
from orion_contracts.policy import (
    ActionProposal,
    ApprovalRequest,
    RepoPolicySpec,
    compute_argument_hash,
)
from orion_policy.evaluator import PolicyEvaluator


@pytest.fixture
def policy() -> RepoPolicySpec:
    return RepoPolicySpec(
        enabled=True,
        require_approval_for_draft_pr=False,
    )


@pytest.fixture
def evaluator() -> PolicyEvaluator:
    return PolicyEvaluator()


def test_read_only_tool_allowed(evaluator: PolicyEvaluator, policy: RepoPolicySpec) -> None:
    """R0 tools (repo.read, checks.read) are permitted."""
    proposal = ActionProposal(
        run_id=uuid4(),
        tool="repo.read",
        arguments={"path": "src/main.py"},
        target_repo_id=uuid4(),
    )
    decision = evaluator.evaluate(proposal, policy)
    assert decision.status == ToolActionStatus.ALLOWED
    assert decision.risk_class == RiskClass.R0_READ_ONLY


def test_sandbox_exec_allowed(evaluator: PolicyEvaluator, policy: RepoPolicySpec) -> None:
    """R1 tools (sandbox.exec, sandbox.test) are permitted within sandbox."""
    proposal = ActionProposal(
        run_id=uuid4(),
        tool="sandbox.test",
        arguments={"argv": ["pytest", "-v"]},
        target_repo_id=uuid4(),
    )
    decision = evaluator.evaluate(proposal, policy)
    assert decision.status == ToolActionStatus.ALLOWED
    assert decision.risk_class == RiskClass.R1_SANDBOX_LOCAL


def test_merge_and_approve_hard_denied(evaluator: PolicyEvaluator, policy: RepoPolicySpec) -> None:
    """R3 tools like git.merge and pr.approve are unconditionally denied in V1."""
    for tool in ("git.merge", "pr.approve", "git.push_default", "secrets.read_raw"):
        proposal = ActionProposal(
            run_id=uuid4(),
            tool=tool,
            arguments={},
            target_repo_id=uuid4(),
        )
        decision = evaluator.evaluate(proposal, policy)
        assert decision.status == ToolActionStatus.DENIED
        assert decision.risk_class == RiskClass.R3_SENSITIVE_HIGH_IMPACT
        assert "hard-denied in V1" in decision.reason


def test_prohibited_tools_denied(evaluator: PolicyEvaluator, policy: RepoPolicySpec) -> None:
    """R4 tools like host.exec or audit.disable are unconditionally prohibited."""
    proposal = ActionProposal(
        run_id=uuid4(),
        tool="host.exec",
        arguments={"cmd": "whoami"},
        target_repo_id=uuid4(),
    )
    decision = evaluator.evaluate(proposal, policy)
    assert decision.status == ToolActionStatus.DENIED
    assert decision.risk_class == RiskClass.R4_PROHIBITED


def test_path_traversal_prohibited(evaluator: PolicyEvaluator, policy: RepoPolicySpec) -> None:
    """Path traversal sequences (..) in target paths are classified as R4 prohibited."""
    proposal = ActionProposal(
        run_id=uuid4(),
        tool="sandbox.edit",
        arguments={"path": "../../etc/shadow"},
        target_repo_id=uuid4(),
        target_paths=["../../etc/shadow"],
    )
    decision = evaluator.evaluate(proposal, policy)
    assert decision.status == ToolActionStatus.DENIED
    assert decision.risk_class == RiskClass.R4_PROHIBITED
    assert "Path traversal attempt detected" in decision.reason


def test_prohibited_path_denied(evaluator: PolicyEvaluator, policy: RepoPolicySpec) -> None:
    """Edits targeting prohibited paths (.github/workflows, .env) are denied."""
    for sensitive_path in (".github/workflows/deploy.yml", ".env.local", "secrets/key.pem"):
        proposal = ActionProposal(
            run_id=uuid4(),
            tool="sandbox.edit",
            arguments={"path": sensitive_path},
            target_repo_id=uuid4(),
            target_paths=[sensitive_path],
        )
        decision = evaluator.evaluate(proposal, policy)
        assert decision.status == ToolActionStatus.DENIED
        assert decision.risk_class == RiskClass.R3_SENSITIVE_HIGH_IMPACT
        assert "touches prohibited path" in decision.reason


def test_protected_branch_write_denied(evaluator: PolicyEvaluator, policy: RepoPolicySpec) -> None:
    """Writes targeting protected branches (main, master, release/*) are denied."""
    proposal = ActionProposal(
        run_id=uuid4(),
        tool="pr.update_owned_branch",
        arguments={"branch": "main"},
        target_repo_id=uuid4(),
        target_branch="main",
    )
    decision = evaluator.evaluate(proposal, policy)
    assert decision.status == ToolActionStatus.DENIED
    assert decision.risk_class == RiskClass.R3_SENSITIVE_HIGH_IMPACT
    assert "protected branch" in decision.reason


def test_draft_pr_requires_approval_when_configured(evaluator: PolicyEvaluator) -> None:
    """Draft PR requires human approval if policy flag is set."""
    strict_policy = RepoPolicySpec(enabled=True, require_approval_for_draft_pr=True)
    proposal = ActionProposal(
        run_id=uuid4(),
        tool="pr.create_draft",
        arguments={"title": "Fix CI", "branch": "orion/fix-ci"},
        target_repo_id=uuid4(),
        target_branch="orion/fix-ci",
    )
    decision = evaluator.evaluate(proposal, strict_policy)
    assert decision.status == ToolActionStatus.NEEDS_APPROVAL
    assert decision.requires_approval is True
    assert decision.risk_class == RiskClass.R2_EXTERNAL_REVERSIBLE


def test_approved_action_with_matching_hash_allowed(evaluator: PolicyEvaluator) -> None:
    """An approved action with exact argument hash match is permitted."""
    strict_policy = RepoPolicySpec(enabled=True, require_approval_for_draft_pr=True)
    args = {"title": "Fix CI", "branch": "orion/fix-ci"}
    arg_hash = compute_argument_hash(args)
    run_id = uuid4()
    action_id = uuid4()

    proposal = ActionProposal(
        run_id=run_id,
        action_id=action_id,
        tool="pr.create_draft",
        arguments=args,
        argument_hash=arg_hash,
        target_repo_id=uuid4(),
        target_branch="orion/fix-ci",
    )

    approval = ApprovalRequest(
        id=uuid4(),
        run_id=run_id,
        action_id=action_id,
        argument_hash=arg_hash,
        proposed_tool="pr.create_draft",
        arguments=args,
        risk_class=RiskClass.R2_EXTERNAL_REVERSIBLE,
        required_role="maintainer",
        status=ApprovalStatus.APPROVED,
        reason="Approved by reviewer",
        expires_at=datetime.utcnow() + timedelta(hours=1),
    )

    decision = evaluator.evaluate(proposal, strict_policy, approved_request=approval)
    assert decision.status == ToolActionStatus.ALLOWED


def test_tampered_approval_argument_hash_rejected(evaluator: PolicyEvaluator) -> None:
    """If action arguments change after approval, the approval is rejected."""
    strict_policy = RepoPolicySpec(enabled=True, require_approval_for_draft_pr=True)
    run_id = uuid4()
    action_id = uuid4()

    original_args = {"title": "Fix CI", "branch": "orion/fix-ci"}
    tampered_args = {"title": "Fix CI", "branch": "orion/malicious-branch"}

    approval = ApprovalRequest(
        id=uuid4(),
        run_id=run_id,
        action_id=action_id,
        argument_hash=compute_argument_hash(original_args),
        proposed_tool="pr.create_draft",
        arguments=original_args,
        risk_class=RiskClass.R2_EXTERNAL_REVERSIBLE,
        required_role="maintainer",
        status=ApprovalStatus.APPROVED,
        reason="Approved by reviewer",
        expires_at=datetime.utcnow() + timedelta(hours=1),
    )

    proposal = ActionProposal(
        run_id=run_id,
        action_id=action_id,
        tool="pr.create_draft",
        arguments=tampered_args,
        argument_hash=compute_argument_hash(tampered_args),
        target_repo_id=uuid4(),
        target_branch="orion/malicious-branch",
    )

    decision = evaluator.evaluate(proposal, strict_policy, approved_request=approval)
    assert decision.status == ToolActionStatus.DENIED
    assert "Approval argument hash does not match" in decision.reason
