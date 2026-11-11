"""Canonical enumeration types for ORION data model and state machine."""

from enum import Enum


class WorkflowType(str, Enum):
    """Supported autonomous engineering workflows."""

    ISSUE_TO_PR = "ISSUE_TO_PR"
    CI_REPAIR = "CI_REPAIR"
    PR_REVIEW = "PR_REVIEW"
    DEPENDENCY_UPDATE = "DEPENDENCY_UPDATE"
    SECURITY_REMEDIATION = "SECURITY_REMEDIATION"


class RunStatus(str, Enum):
    """Canonical run states matching Architecture specification."""

    RECEIVED = "RECEIVED"
    VALIDATING = "VALIDATING"
    QUEUED = "QUEUED"
    PLANNING = "PLANNING"
    EXECUTING = "EXECUTING"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    VERIFYING = "VERIFYING"
    REVIEWING = "REVIEWING"
    DELIVERING = "DELIVERING"
    SUCCEEDED = "SUCCEEDED"
    BLOCKED = "BLOCKED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    TIMED_OUT = "TIMED_OUT"

    @property
    def is_terminal(self) -> bool:
        return self in (
            RunStatus.SUCCEEDED,
            RunStatus.BLOCKED,
            RunStatus.FAILED,
            RunStatus.CANCELLED,
            RunStatus.TIMED_OUT,
        )


class ApprovalStatus(str, Enum):
    """Status of human approval gates."""

    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXPIRED = "expired"
    REVOKED = "revoked"
    CONSUMED = "consumed"


class ToolActionStatus(str, Enum):
    """Lifecycle status of a scoped tool invocation."""

    PLANNED = "planned"
    ALLOWED = "allowed"
    DENIED = "denied"
    NEEDS_APPROVAL = "needs_approval"
    EXECUTING = "executing"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    UNKNOWN = "unknown"


class ArtifactKind(str, Enum):
    """Kinds of stored verification evidence and run outputs."""

    PLAN = "plan"
    PATCH = "patch"
    CHECK_LOG = "check_log"
    TEST_REPORT = "test_report"
    SECURITY_REPORT = "security_report"
    REVIEW_REPORT = "review_report"
    PR_REFERENCE = "pr_reference"
    AUDIT_EXPORT = "audit_export"


class CheckStatus(str, Enum):
    """Independent check execution status."""

    PENDING = "pending"
    RUNNING = "running"
    PASSED = "passed"
    FAILED = "failed"
    NOT_RUN = "not_run"
    TIMED_OUT = "timed_out"


class RiskClass(str, Enum):
    """Security risk classification from R0 to R4."""

    R0_READ_ONLY = "R0"
    R1_SANDBOX_LOCAL = "R1"
    R2_EXTERNAL_REVERSIBLE = "R2"
    R3_SENSITIVE_HIGH_IMPACT = "R3"
    R4_PROHIBITED = "R4"


class UserRole(str, Enum):
    """ORION workspace roles."""

    OWNER = "owner"
    ADMIN = "admin"
    MAINTAINER = "maintainer"
    VIEWER = "viewer"
