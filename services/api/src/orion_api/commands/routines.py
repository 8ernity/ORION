"""Automated routine scheduler and skill procedure executor (Deliverable WF-09)."""

import hashlib
import logging
from typing import Any
from uuid import UUID, uuid4

from orion_contracts.models import RunStatus, WorkflowType
from orion_contracts.policy import RepoPolicySpec
from orion_contracts.skills import RoutineManifest, SkillManifest
from sqlalchemy.ext.asyncio import AsyncSession

from orion_api.db.models import Run, Task

logger = logging.getLogger(__name__)


class RoutineScheduler:
    """Schedules, deduplicates, and triggers automated routines."""

    def __init__(self) -> None:
        self.registered_skills: dict[str, SkillManifest] = {}
        self.registered_routines: dict[str, RoutineManifest] = {}
        self.triggered_keys: set[str] = set()

    def register_skill(self, skill: SkillManifest) -> None:
        """Registers a trusted or repository-defined skill."""
        self.registered_skills[f"{skill.id}@{skill.version}"] = skill
        logger.info("Registered skill", extra={"skill_id": skill.id, "version": skill.version})

    def register_routine(self, routine: RoutineManifest) -> None:
        """Registers an automated routine."""
        self.registered_routines[routine.id] = routine
        logger.info("Registered routine", extra={"routine_id": routine.id, "enabled": routine.enabled})

    def compute_invocation_key(
        self,
        routine_id: str,
        occurrence_timestamp: str,
        repo_id: UUID,
        skill_ref: str,
    ) -> str:
        """Computes deterministic idempotent key for a scheduled occurrence."""
        payload = f"{routine_id}:{occurrence_timestamp}:{repo_id}:{skill_ref}"
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    async def trigger_routine(
        self,
        routine_id: str,
        occurrence_timestamp: str,
        repo_id: UUID,
        policy: RepoPolicySpec,
        db: AsyncSession,
    ) -> dict[str, Any]:
        """Triggers a routine occurrence with deduplication and policy intersection."""
        routine = self.registered_routines.get(routine_id)
        if not routine:
            return {"status": "error", "reason": f"routine_not_found: {routine_id}"}

        if not routine.enabled:
            return {"status": "skipped", "reason": "routine_disabled"}

        if not policy.enabled:
            return {"status": "blocked", "reason": "repo_policy_disabled"}

        skill = self.registered_skills.get(routine.skill_ref)
        if not skill:
            return {"status": "error", "reason": f"skill_not_found: {routine.skill_ref}"}

        # Deduplication check
        invocation_key = self.compute_invocation_key(
            routine_id=routine_id,
            occurrence_timestamp=occurrence_timestamp,
            repo_id=repo_id,
            skill_ref=routine.skill_ref,
        )
        if invocation_key in self.triggered_keys:
            logger.info("Skipped duplicate routine occurrence", extra={"key": invocation_key})
            return {"status": "duplicate", "key": invocation_key}

        self.triggered_keys.add(invocation_key)

        # Enqueue routine task
        task_id = str(uuid4())
        run_id = str(uuid4())

        new_task = Task(
            id=task_id,
            workspace_id=str(repo_id),
            repo_id=str(repo_id),
            workflow_type=WorkflowType.CI_REPAIR.value,
            source_kind="routine",
            source_id=routine_id,
            semantic_key=f"routine:{invocation_key[:32]}",
            objective=f"Automated execution of routine {routine_id} ({skill.description})",
            status=RunStatus.QUEUED.value,
            created_by="orion-scheduler",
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
            "Triggered automated routine execution",
            extra={"routine_id": routine_id, "task_id": task_id, "key": invocation_key},
        )
        return {
            "status": "triggered",
            "task_id": task_id,
            "run_id": run_id,
            "invocation_key": invocation_key,
        }
