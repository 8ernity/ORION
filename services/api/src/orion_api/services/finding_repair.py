"""Queue a commit-bound defensive repair through the standard run/outbox pipeline."""

import hashlib
import re
from pathlib import PurePosixPath
from uuid import uuid4

from orion_api.db.models import OutboxEvent, Repository, Run, Task, VulnerabilityFinding
from orion_contracts.models import RunStatus, WorkflowType
from sqlalchemy import select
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
    if (finding.category not in {"sast", "sca"} or finding.scanner.startswith("github_")
        or path.is_absolute() or "\\" in finding.file_path or ":" in finding.file_path
        or any(p.startswith(".") or p.lower() in {"tests", "__tests__", "fixtures", "secrets"} for p in path.parts)):
        return "This finding requires manual review."
    return None


async def queue_finding_repair(
    db: AsyncSession, repo: Repository, finding: VulnerabilityFinding, *, automatic: bool
) -> Run:
    reason = repair_ineligibility(repo, finding)
    if reason:
        raise ValueError(reason)
    key = hashlib.sha256(f"security:{finding.fingerprint}:{finding.branch}:{finding.commit_sha}".encode()).hexdigest()
    lookup = select(Run).join(Task, Task.id == Run.task_id).where(Task.repo_id == repo.id, Task.semantic_key == key)
    existing = await db.scalar(lookup)
    if existing:
        return existing
    task = Task(id=str(uuid4()), workspace_id=repo.workspace_id, repo_id=repo.id,
                workflow_type=WorkflowType.SECURITY_REMEDIATION.value, source_kind="vulnerability",
                source_id=finding.id, semantic_key=key, objective=f"Review and repair {finding.title} in {finding.file_path}",
                status=RunStatus.QUEUED.value)
    run = Run(id=str(uuid4()), task_id=task.id, status=RunStatus.QUEUED.value,
              head_branch=finding.branch, base_commit_sha=finding.commit_sha,
              failure_context_json={"automatic_finding_repair": automatic})
    try:
        async with db.begin_nested():
            db.add(task)
            await db.flush()
            db.add_all([run, OutboxEvent(event_type="task.dispatched", aggregate_type="task",
                       aggregate_id=task.id, payload_json={"task_id": task.id, "run_id": run.id})])
            await db.flush()
    except IntegrityError:
        existing = await db.scalar(lookup)
        if not existing:
            raise
        return existing
    return run
