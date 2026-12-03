"""Queue a commit-bound defensive repair through the standard run/outbox pipeline."""

import hashlib
import re
from pathlib import PurePosixPath
from uuid import uuid4

from orion_api.db.models import OutboxEvent, Repository, Run, Task, VulnerabilityFinding
from orion_contracts.models import RunStatus, WorkflowType
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession


def repair_ineligibility(repo: Repository, finding: VulnerabilityFinding) -> str | None:
    if not repo.enabled or not repo.enable_repair:
        return "Enable repair for this repository in its automation settings."
    if repo.allowed_workflows_json and WorkflowType.SECURITY_REMEDIATION.value not in repo.allowed_workflows_json:
        return "Security remediation is disabled in the repository workflow policy."
    if finding.workspace_id != repo.workspace_id or finding.repo_id != repo.id or finding.status != "open":
        return "The finding must be open in this repository and workspace."
    if not re.fullmatch(r"[a-f0-9]{40}", finding.commit_sha):
        return "This finding has no pinned source commit."
    path = PurePosixPath(finding.file_path)
    if (finding.scanner == "npm-audit"
        or path.name.lower() in {"package-lock.json", "yarn.lock", "pnpm-lock.yaml", "uv.lock"}):
        return "Lockfile dependency advisories require package-manager resolution (for example, npm audit fix) rather than a single-file automated patch."
    if (finding.category not in {"sast", "sca"} or finding.scanner.startswith("github_")
        or path.is_absolute() or "\\" in finding.file_path or ":" in finding.file_path
        or any(p.startswith(".") or p.lower() in {"tests", "__tests__", "fixtures", "secrets"} for p in path.parts)):
        return "This finding requires manual review."
    return None


async def queue_finding_repair(
    db: AsyncSession, repo: Repository, finding: VulnerabilityFinding, *, automatic: bool,
    retry_run_id: str | None = None,
) -> Run:
    reason = repair_ineligibility(repo, finding)
    if reason:
        raise ValueError(reason)
    key = hashlib.sha256(f"security:{finding.fingerprint}:{finding.branch}:{finding.commit_sha}".encode()).hexdigest()
    lookup = (select(Run).join(Task, Task.id == Run.task_id)
              .where(Task.repo_id == repo.id, Task.semantic_key == key)
              .order_by(Run.attempt.desc()).limit(1))
    existing = await db.scalar(lookup)
    task_status = RunStatus.QUEUED.value
    if retry_run_id is not None:
        if not existing or existing.id != retry_run_id:
            raise ValueError("The repair has changed. Refresh its status before retrying.")
        retryable = (RunStatus.FAILED.value, RunStatus.BLOCKED.value)
        if existing.status not in retryable or existing.delivery_checkpoint_encrypted:
            raise ValueError("Only unsuccessful repairs that stopped before publication can be retried.")
        # Claim the terminal task once, even if two maintainers retry together.
        claimed = await db.scalar(update(Task).where(
            Task.id == existing.task_id, Task.status.in_(retryable),
            ~select(Run.id).where(Run.task_id == existing.task_id, Run.attempt > existing.attempt).exists(),
        ).values(status=task_status).returning(Task.id))
        if not claimed:
            raise ValueError("The task is no longer available for retry. Refresh its status.")
        task_id = existing.task_id
    elif existing:
        return existing
    else:
        task_id = str(uuid4())
    run = Run(id=str(uuid4()), task_id=task_id, status=task_status,
              attempt=existing.attempt + 1 if existing else 1,
              head_branch=finding.branch, base_commit_sha=finding.commit_sha,
              failure_context_json={"automatic_finding_repair": automatic})
    try:
        async with db.begin_nested():
            if existing is None:
                db.add(Task(id=task_id, workspace_id=repo.workspace_id, repo_id=repo.id,
                            workflow_type=WorkflowType.SECURITY_REMEDIATION.value, source_kind="vulnerability",
                            source_id=finding.id, semantic_key=key, objective=f"Review and repair {finding.title} in {finding.file_path}",
                            status=task_status))
                await db.flush()
            db.add_all([run, OutboxEvent(event_type="task.dispatched", aggregate_type="task",
                       aggregate_id=task_id, payload_json={"task_id": task_id, "run_id": run.id})])
            await db.flush()
    except IntegrityError:
        if retry_run_id is not None:
            raise
        existing = await db.scalar(lookup)
        if not existing:
            raise
        return existing
    return run
