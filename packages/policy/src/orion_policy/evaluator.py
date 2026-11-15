"""Deterministic policy evaluator enforcing security boundaries and risk classification."""

import fnmatch
from datetime import datetime, timezone

from orion_contracts.models import RiskClass, ToolActionStatus
from orion_contracts.policy import (
    ActionProposal,
    ApprovalRequest,
    PolicyDecision,
    RepoPolicySpec,
    compute_argument_hash,
)

# Standard tool risk mapping
TOOL_RISK_MAP: dict[str, RiskClass] = {
    # R0: Read-only
    "repo.read": RiskClass.R0_READ_ONLY,
    "issue.read": RiskClass.R0_READ_ONLY,
    "issue.search": RiskClass.R0_READ_ONLY,
    "pr.read": RiskClass.R0_READ_ONLY,
    "checks.read": RiskClass.R0_READ_ONLY,
    "scanner.read": RiskClass.R0_READ_ONLY,
    "scanner.run": RiskClass.R0_READ_ONLY,
    "releases.read": RiskClass.R0_READ_ONLY,
    # R1: Sandbox-local
    "sandbox.checkout": RiskClass.R1_SANDBOX_LOCAL,
    "sandbox.exec": RiskClass.R1_SANDBOX_LOCAL,
    "sandbox.edit": RiskClass.R1_SANDBOX_LOCAL,
    "sandbox.test": RiskClass.R1_SANDBOX_LOCAL,
    "sandbox.diff": RiskClass.R1_SANDBOX_LOCAL,
    # R2: External reversible
    "pr.create_draft": RiskClass.R2_EXTERNAL_REVERSIBLE,
    "pr.post_review": RiskClass.R2_EXTERNAL_REVERSIBLE,
    "pr.update_owned_branch": RiskClass.R2_EXTERNAL_REVERSIBLE,
    "issue.add_label": RiskClass.R2_EXTERNAL_REVERSIBLE,
    "issue.post_comment": RiskClass.R2_EXTERNAL_REVERSIBLE,
    # R3: Sensitive / high-impact (hard-denied in V1)
    "git.merge": RiskClass.R3_SENSITIVE_HIGH_IMPACT,
    "pr.approve": RiskClass.R3_SENSITIVE_HIGH_IMPACT,
    "git.push_default": RiskClass.R3_SENSITIVE_HIGH_IMPACT,
    "secrets.read_raw": RiskClass.R3_SENSITIVE_HIGH_IMPACT,
    "infra.deploy": RiskClass.R3_SENSITIVE_HIGH_IMPACT,
    "branch.delete": RiskClass.R3_SENSITIVE_HIGH_IMPACT,
    # R4: Prohibited (always denied)
    "host.exec": RiskClass.R4_PROHIBITED,
    "network.arbitrary_egress": RiskClass.R4_PROHIBITED,
    "audit.disable": RiskClass.R4_PROHIBITED,
    "sandbox.override_caps": RiskClass.R4_PROHIBITED,
}


def matches_any_pattern(path: str, patterns: list[str]) -> bool:
    """Matches a path against a list of glob patterns."""
    clean_path = path.replace("\\", "/").strip("/")
    for pattern in patterns:
        clean_pattern = pattern.replace("\\", "/").strip("/")
        if fnmatch.fnmatch(clean_path, clean_pattern):
            return True
        # Support ** directory recursive match
        if clean_pattern.endswith("/**"):
            prefix = clean_pattern[:-3]
            if clean_path == prefix or clean_path.startswith(prefix + "/"):
                return True
    return False


def classify_action_risk(proposal: ActionProposal, policy: RepoPolicySpec) -> tuple[RiskClass, str]:
    """Classifies risk level for an action proposal, elevating risk if sensitive paths/branches are involved."""
    base_risk = TOOL_RISK_MAP.get(proposal.tool)

    # Unknown tools are treated as prohibited
    if base_risk is None:
        return RiskClass.R4_PROHIBITED, f"Unknown or unregistered tool '{proposal.tool}'"

    # Check for path traversal attacks in target paths
    for path in proposal.target_paths:
        if ".." in path.split("/") or ".." in path.split("\\"):
            return RiskClass.R4_PROHIBITED, f"Path traversal attempt detected in path '{path}'"

    # Check prohibited paths
    for path in proposal.target_paths:
        if matches_any_pattern(path, policy.prohibited_paths):
            return (
                RiskClass.R3_SENSITIVE_HIGH_IMPACT,
                f"Action touches prohibited path '{path}' restricted by repository policy",
            )

    # Check protected branches
    if (
        proposal.target_branch
        and matches_any_pattern(proposal.target_branch, policy.protected_branches)
        and proposal.tool not in ("repo.read", "checks.read", "scanner.read")
    ):
        return (
            RiskClass.R3_SENSITIVE_HIGH_IMPACT,
            f"Action targets protected branch '{proposal.target_branch}'",
        )

    return base_risk, "Risk evaluated from tool registry and arguments"


class PolicyEvaluator:
    """Deterministic policy broker that authorizes or denies actions."""

    def evaluate(
        self,
        proposal: ActionProposal,
        policy: RepoPolicySpec,
        approved_request: ApprovalRequest | None = None,
    ) -> PolicyDecision:
        """Evaluates an action proposal against the current repository policy."""
        arg_hash = compute_argument_hash(proposal.arguments)
        if proposal.argument_hash != arg_hash:
            return PolicyDecision(
                status=ToolActionStatus.DENIED,
                risk_class=RiskClass.R4_PROHIBITED,
                reason="Action arguments changed after their hash was computed",
                argument_hash=arg_hash,
            )

        # 1. Check if repository automation is globally enabled
        if not policy.enabled and proposal.tool not in ("repo.read", "checks.read", "scanner.read"):
            return PolicyDecision(
                status=ToolActionStatus.DENIED,
                risk_class=RiskClass.R4_PROHIBITED,
                reason="Repository automation is disabled by policy",
                argument_hash=arg_hash,
            )

        # 2. Risk classification
        risk, reason = classify_action_risk(proposal, policy)

        # 3. Rule precedence: R4 is unconditionally denied
        if risk == RiskClass.R4_PROHIBITED:
            return PolicyDecision(
                status=ToolActionStatus.DENIED,
                risk_class=risk,
                reason=f"Prohibited action: {reason}",
                argument_hash=arg_hash,
            )

        # 4. Rule precedence: R3 is hard-denied in V1 (ADR-005, ADR-013)
        if risk == RiskClass.R3_SENSITIVE_HIGH_IMPACT:
            return PolicyDecision(
                status=ToolActionStatus.DENIED,
                risk_class=risk,
                reason=f"High-impact action hard-denied in V1: {reason}",
                argument_hash=arg_hash,
            )

        # 5. R0: Read-only actions are permitted
        if risk == RiskClass.R0_READ_ONLY:
            return PolicyDecision(
                status=ToolActionStatus.ALLOWED,
                risk_class=risk,
                reason="Read-only action allowed",
                argument_hash=arg_hash,
            )

        # 6. R1: Sandbox-local actions are permitted within budget
        if risk == RiskClass.R1_SANDBOX_LOCAL:
            return PolicyDecision(
                status=ToolActionStatus.ALLOWED,
                risk_class=risk,
                reason="Sandbox-local action allowed",
                argument_hash=arg_hash,
            )

        # 7. R2: External reversible actions (e.g., draft PR)
        if risk == RiskClass.R2_EXTERNAL_REVERSIBLE:
            # If an explicit approval exists, verify it matches exact argument hash
            if approved_request:
                expires = approved_request.expires_at
                if expires.tzinfo is None:
                    expires = expires.replace(tzinfo=timezone.utc)
                if (
                    approved_request.run_id != proposal.run_id
                    or approved_request.action_id != proposal.action_id
                    or approved_request.proposed_tool != proposal.tool
                    or expires <= datetime.now(timezone.utc)
                    or approved_request.status.value in ("rejected", "expired")
                ):
                    return PolicyDecision(
                        status=ToolActionStatus.DENIED,
                        risk_class=risk,
                        reason="Approval is expired, rejected, or belongs to a different action",
                        argument_hash=arg_hash,
                    )
                if approved_request.argument_hash != arg_hash:
                    return PolicyDecision(
                        status=ToolActionStatus.DENIED,
                        risk_class=risk,
                        reason="Approval argument hash does not match current action arguments",
                        argument_hash=arg_hash,
                    )
                if approved_request.status.value == "approved":
                    return PolicyDecision(
                        status=ToolActionStatus.ALLOWED,
                        risk_class=risk,
                        reason="Action authorized by prior human approval",
                        argument_hash=arg_hash,
                    )

            # Check if policy requires approval for this external action
            if policy.require_approval_for_draft_pr and proposal.tool == "pr.create_draft":
                return PolicyDecision(
                    status=ToolActionStatus.NEEDS_APPROVAL,
                    risk_class=risk,
                    reason="Repository policy requires human approval for draft PR creation",
                    argument_hash=arg_hash,
                    requires_approval=True,
                    required_role="maintainer",
                )

            # Otherwise allowed under automation policy
            return PolicyDecision(
                status=ToolActionStatus.ALLOWED,
                risk_class=risk,
                reason="External reversible action allowed by policy",
                argument_hash=arg_hash,
            )

        return PolicyDecision(
            status=ToolActionStatus.DENIED,
            risk_class=risk,
            reason="Action denied by default",
            argument_hash=arg_hash,
        )
