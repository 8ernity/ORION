"""Domain contracts for Skills, Routines, and Comment Commands (Deliverables WF-08, WF-09, P5-06)."""

from uuid import UUID, uuid4

from pydantic import BaseModel, Field


class SkillManifest(BaseModel):
    """Specification of an autonomous reusable procedure."""

    api_version: str = "orion.dev/v1"
    id: str
    version: int = 1
    trusted_source: str = "server_builtin"  # "server_builtin" or "repo_override"
    description: str
    tool_allowlist: list[str] = Field(default_factory=list)
    max_tool_calls: int = 40
    max_cost_usd: float = 2.0


class RoutineTrigger(BaseModel):
    """Trigger configuration for an automated routine."""

    type: str  # "cron", "manual", "event"
    expr: str | None = None  # e.g., '0 10 * * 1'
    timezone: str = "UTC"


class RoutineManifest(BaseModel):
    """Configuration linking a skill to triggers and execution filters."""

    api_version: str = "orion.dev/v1"
    id: str
    skill_ref: str
    enabled: bool = False
    triggers: list[RoutineTrigger] = Field(default_factory=list)
    branches: list[str] = Field(default_factory=lambda: ["main", "master"])
    only_if_changed: list[str] = Field(default_factory=list)


class CommentCommand(BaseModel):
    """Parsed slash command from an authorized GitHub comment."""

    id: UUID = Field(default_factory=uuid4)
    repo_id: UUID
    issue_or_pr_number: int
    actor_login: str
    actor_role: str  # e.g., "admin", "maintainer", "viewer"
    command: str  # e.g., "fix", "triage", "review", "audit", "help", "run"
    args: list[str] = Field(default_factory=list)
    raw_comment: str
    origin_comment_id: int
    is_bot_echo: bool = False
