"""Verified GitHub comment command dispatcher (Deliverable WF-08)."""

import logging
from typing import Any
from uuid import UUID, uuid4

from orion_contracts.models import RunStatus, UserRole, WorkflowType
from orion_contracts.policy import RepoPolicySpec
from orion_contracts.skills import CommentCommand
from sqlalchemy.ext.asyncio import AsyncSession

from orion_api.db.models import Run, Task

logger = logging.getLogger(__name__)

# Valid /orion subcommands mapped to workflow types and required minimum roles
ALLOWED_COMMANDS: dict[str, tuple[WorkflowType, UserRole]] = {
    "fix": (WorkflowType.ISSUE_TO_PR, UserRole.MAINTAINER),
    "triage": (WorkflowType.ISSUE_TO_PR, UserRole.MAINTAINER),
    "review": (WorkflowType.PR_REVIEW, UserRole.VIEWER),
    "security": (WorkflowType.SECURITY_REMEDIATION, UserRole.MAINTAINER),
    "audit": (WorkflowType.PR_REVIEW, UserRole.ADMIN),
    "help": (WorkflowType.PR_REVIEW, UserRole.VIEWER),
}


class CommentCommandDispatcher:
    """Parses and authorizes /orion slash commands from verified human GitHub comments."""

    def parse_command(
        self,
        raw_comment: str,
        repo_id: UUID,
        issue_or_pr_number: int,
        actor_login: str,
        actor_role: str,
        origin_comment_id: int,
    ) -> CommentCommand | None:
        """Parses start-of-line /orion commands; ignores bot comments and invalid prefixes."""
        lines = raw_comment.strip().splitlines()
        if not lines:
            return None

        first_line = lines[0].strip()
        if not first_line.startswith("/orion"):
            return None

        parts = first_line.split()
        if len(parts) < 2:
            return None

        subcommand = parts[1].lower()
        args = parts[2:]

        is_bot = actor_login.endswith("[bot]") or "orion" in actor_login.lower()

        return CommentCommand(
            repo_id=repo_id,
            issue_or_pr_number=issue_or_pr_number,
            actor_login=actor_login,
            actor_role=actor_role,
            command=subcommand,
            args=args,
            raw_comment=raw_comment,
            origin_comment_id=origin_comment_id,
            is_bot_echo=is_bot,
        )

    async def dispatch(
        self,
        command: CommentCommand,
        policy: RepoPolicySpec,
        db: AsyncSession,
    ) -> dict[str, Any]:
        """Validates command authorization and enqueues task asynchronously."""
        # 1. Bot echo suppression
        if command.is_bot_echo:
            logger.warning(
                "Ignored /orion command from bot actor to prevent recursive loops",
                extra={"actor": command.actor_login, "comment_id": command.origin_comment_id},
            )
            return {"status": "ignored", "reason": "bot_echo_suppressed"}

        # 2. Check if command is recognized
        if command.command not in ALLOWED_COMMANDS:
            logger.warning(
                "Rejected unknown or prohibited /orion command",
                extra={"command": command.command, "actor": command.actor_login},
            )
            return {"status": "denied", "reason": f"unknown_command: {command.command}"}

        workflow_type, required_role = ALLOWED_COMMANDS[command.command]

        # 3. Role hierarchy authorization check
        role_hierarchy = {
            UserRole.VIEWER.value: 1,
            UserRole.MAINTAINER.value: 2,
            UserRole.ADMIN.value: 3,
            UserRole.OWNER.value: 4,
        }
        actor_level = role_hierarchy.get(command.actor_role, 0)
        required_level = role_hierarchy.get(required_role.value, 99)

        if actor_level < required_level:
            logger.warning(
                "Actor lacks sufficient role for /orion command",
                extra={
                    "actor": command.actor_login,
                    "role": command.actor_role,
                    "required": required_role.value,
                },
            )
            return {
                "status": "denied",
                "reason": f"insufficient_role: requires {required_role.value}, have {command.actor_role}",
            }

        # 4. Check repository policy
        if not policy.enabled and workflow_type != WorkflowType.PR_REVIEW:
            return {"status": "blocked", "reason": "repository_automation_disabled"}

        # 5. Enqueue Task in DB
        task_id = str(uuid4())
        run_id = str(uuid4())
        semantic_key = f"cmd:{command.command}:{command.issue_or_pr_number}:{command.origin_comment_id}"

        new_task = Task(
            id=task_id,
            workspace_id=str(command.repo_id),
            repo_id=str(command.repo_id),
            workflow_type=workflow_type.value,
            source_kind="comment_command",
            source_id=str(command.origin_comment_id),
            semantic_key=semantic_key,
            objective=f"Execute /orion {command.command} from comment #{command.origin_comment_id}",
            status=RunStatus.QUEUED.value,
            created_by=command.actor_login,
        )
        db.add(new_task)

        new_run = Run(
            id=run_id,
            task_id=task_id,
            attempt=1,
            status=RunStatus.QUEUED.value,
            base_commit_sha="0" * 40,
        )
        db.add(new_run)
        await db.commit()

        logger.info(
            "Enqueued task from comment command",
            extra={"task_id": task_id, "command": command.command, "actor": command.actor_login},
        )
        return {
            "status": "enqueued",
            "task_id": task_id,
            "run_id": run_id,
            "workflow_type": workflow_type.value,
        }
