"""ORION Orchestrator - State machine coordination and specialist agent nodes."""

from typing import Any
from uuid import UUID

from orion_contracts.models import RunStatus, WorkflowType
from orion_contracts.policy import ActionProposal, PolicyDecision
from orion_contracts.tasks import CheckEvidence, ExecutionPlan
from pydantic import BaseModel, Field


class GraphState(BaseModel):
    """Execution state carried across LangGraph specialist nodes."""

    task_id: UUID
    run_id: UUID
    repo_id: UUID
    workflow_type: WorkflowType
    status: RunStatus
    base_commit_sha: str
    target_branch: str | None = None
    plan: ExecutionPlan | None = None
    current_action: ActionProposal | None = None
    action_decision: PolicyDecision | None = None
    executed_checks: list[CheckEvidence] = Field(default_factory=list)
    repair_cycles: int = 0
    tool_calls_count: int = 0
    estimated_cost_usd: float = 0.0
    cancel_requested: bool = False
    error: str | None = None
    untrusted_input: dict[str, Any] = Field(default_factory=dict)
    review_comments: list[dict[str, Any]] = Field(default_factory=list)
    result: dict[str, Any] | None = None
