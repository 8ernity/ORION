"""Policy domain models, rules, and decision structures."""

import hashlib
import json
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, Field

from orion_contracts.models import ApprovalStatus, RiskClass, ToolActionStatus


def compute_argument_hash(arguments: dict[str, Any]) -> str:
    """Computes a deterministic SHA256 hash of tool arguments."""
    normalized = json.dumps(arguments, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


class PolicyDecision(BaseModel):
    """Result of policy evaluation for a proposed tool action."""

    status: ToolActionStatus
    risk_class: RiskClass
    reason: str
    argument_hash: str
    requires_approval: bool = False
    required_role: str | None = None
    policy_snapshot_id: str | None = None


class ActionProposal(BaseModel):
    """Typed proposal for an action requested by the orchestrator or specialist."""

    run_id: UUID
    action_id: UUID = Field(default_factory=uuid4)
    tool: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    argument_hash: str | None = None
    target_repo_id: UUID
    target_branch: str | None = None
    target_paths: list[str] = Field(default_factory=list)
    input_commit_sha: str | None = None

    def model_post_init(self, __context: Any) -> None:
        if not self.argument_hash:
            self.argument_hash = compute_argument_hash(self.arguments)


class PolicyRule(BaseModel):
    """Declarative policy rule."""

    id: str
    name: str
    description: str
    deny_paths: list[str] = Field(default_factory=list)
    allowed_tools: list[str] = Field(default_factory=list)
    denied_tools: list[str] = Field(default_factory=list)
    risk_threshold_requires_approval: RiskClass = RiskClass.R2_EXTERNAL_REVERSIBLE


class RepoPolicySpec(BaseModel):
    """Repository-level policy settings."""

    version: int = 1
    enabled: bool = False
    allowed_workflows: list[str] = Field(
        default_factory=lambda: [
            "CI_REPAIR",
            "ISSUE_TO_PR",
            "PR_REVIEW",
            "DEPENDENCY_UPDATE",
            "SECURITY_REMEDIATION",
        ]
    )
    allowed_branches: list[str] = Field(default_factory=lambda: ["main", "master", "orion/*", "fix/*"])
    protected_branches: list[str] = Field(default_factory=lambda: ["main", "master", "prod", "release/*"])
    allowed_paths: list[str] = Field(default_factory=lambda: ["*"])
    prohibited_paths: list[str] = Field(
        default_factory=lambda: [
            ".github/workflows/**",
            ".github/CODEOWNERS",
            ".env*",
            "infra/prod/**",
            "secrets/**",
        ]
    )
    max_tool_calls: int = 80
    max_repair_cycles: int = 3
    max_runtime_minutes: int = 45
    max_model_cost_usd: float = 5.00
    max_changed_files: int = 20
    require_approval_for_draft_pr: bool = False
    custom_rules: list[PolicyRule] = Field(default_factory=list)


class ApprovalRequest(BaseModel):
    """Pending exact-action human approval."""

    id: UUID = Field(default_factory=uuid4)
    run_id: UUID
    action_id: UUID
    argument_hash: str
    proposed_tool: str
    arguments: dict[str, Any]
    risk_class: RiskClass
    required_role: str
    status: ApprovalStatus = ApprovalStatus.PENDING
    reason: str
    expires_at: datetime
    decided_by: str | None = None
    decided_at: datetime | None = None
