"""Task and execution domain models."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from orion_contracts.models import CheckStatus, RunStatus, WorkflowType


class CheckEvidence(BaseModel):
    """Independent check execution result."""

    name: str
    status: CheckStatus
    exit_code: int | None = None
    duration_ms: int | None = None
    command: list[str] = Field(default_factory=list)
    artifact_id: str | None = None
    reason: str | None = None


class ArtifactEvidence(BaseModel):
    """Immutable, hashed evidence artifact persisted for a run."""

    id: str
    kind: str
    storage_key: str
    sha256: str
    redaction_level: str
    created_at: datetime


class PatchProposal(BaseModel):
    """Structured code patch proposed by a specialist agent."""

    path: str = Field(default="src/feature.py", description="Relative path of file to create or edit")
    content: str = Field(default="", description="Complete modified file contents")
    rationale: str = Field(default="", description="Technical rationale for the modification")


class ExecutionPlan(BaseModel):
    """Structured, reproducible plan produced before executing changes."""

    objective: str
    base_commit_sha: str
    allowed_paths: list[str] = Field(default_factory=list)
    prohibited_paths: list[str] = Field(default_factory=list)
    hypotheses: list[str] = Field(default_factory=list)
    steps: list[str] = Field(default_factory=list)
    required_checks: list[str] = Field(default_factory=list)
    max_repair_cycles: int = 3
    target_output: str = "draft_pull_request"
    stop_conditions: list[str] = Field(
        default_factory=lambda: ["out_of_scope_change", "budget_exhausted", "unsafe_tool_request"]
    )


class TaskSource(BaseModel):
    """Originating trigger context for a task."""

    kind: str  # e.g., 'workflow_run', 'issue', 'pull_request', 'manual', 'routine'
    github_id: int | None = None
    ref: str | None = None
    number: int | None = None


class TaskCreateRequest(BaseModel):
    """Payload to create an engineering task."""

    repo_id: UUID
    workflow_type: WorkflowType
    source: TaskSource
    objective: str
    requested_base_sha: str | None = None


class RunDetail(BaseModel):
    """Details for a specific execution attempt."""

    run_id: UUID
    attempt: int = 1
    status: RunStatus
    base_commit_sha: str
    model_cost_usd: float = 0.0
    tool_calls_used: int = 0
    started_at: datetime
    finished_at: datetime | None = None


class TaskSummary(BaseModel):
    """Compact summary of a task."""

    task_id: UUID
    run_id: UUID | None = None
    repo_id: UUID
    workflow_type: WorkflowType
    status: RunStatus
    objective: str
    created_at: datetime


class TaskDetail(BaseModel):
    """Full detail view of an engineering task."""

    task_id: UUID
    workspace_id: UUID
    repo_id: UUID
    workflow_type: WorkflowType
    status: RunStatus
    objective: str
    run: RunDetail | None = None
    checks: list[CheckEvidence] = Field(default_factory=list)
    artifacts: list[ArtifactEvidence] = Field(default_factory=list)
    plan: ExecutionPlan | None = None
    result: dict[str, Any] | None = None
    created_at: datetime
    updated_at: datetime


class TaskEvent(BaseModel):
    """Monotonic event emitted for timeline streaming via SSE."""

    id: int
    task_id: UUID
    run_id: UUID
    event_type: str
    redacted_data: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=datetime.utcnow)
