"""GitHub Webhook Receiver with HMAC validation, App lifecycle handling, deduplication, and task ingestion."""

import fnmatch
import hashlib
import hmac
import json
import logging
import re
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, status
from orion_api.config import get_settings
from orion_api.db.models import (
    Installation,
    OutboxEvent,
    Repository,
    Run,
    Task,
    WebhookDelivery,
)
from orion_api.db.session import get_db
from orion_api.services.ci_repair_service import create_ci_repair_task
from orion_contracts.models import RunStatus, WorkflowType
from orion_contracts.webhooks import WebhookIntakeResult
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)
router = APIRouter(tags=["webhooks"])

# GitHub SHAs are lowercase 40-hex. Anything else (including the historical
# all-zero placeholder) is never a real failing commit.
_SHA_RE = re.compile(r"^[0-9a-f]{40}$")


def _is_valid_sha(value: str) -> bool:
    return bool(_SHA_RE.match(value or "")) and set(value) != {"0"}


def _branch_allowed(branch: str, allowlist: list[Any] | None) -> bool:
    """Fail-closed branch allowlist using fnmatch-style globs."""
    patterns = [str(item) for item in (allowlist or []) if str(item).strip()]
    if not patterns:
        return True
    candidate = (branch or "").strip()
    if candidate.startswith("refs/heads/"):
        candidate = candidate[len("refs/heads/") :]
    if not candidate:
        return False
    return any(fnmatch.fnmatchcase(candidate, pattern) for pattern in patterns)


def verify_github_signature(raw_body: bytes, signature_header: str | None, secret: str) -> bool:
    """Verifies X-Hub-Signature-256 using HMAC-SHA256 with constant-time comparison."""
    if not signature_header or not signature_header.startswith("sha256="):
        return False
    received_signature = signature_header[len("sha256=") :]
    expected_mac = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(received_signature, expected_mac)


def compute_event_semantic_key(
    repo_id: str,
    workflow_type: str,
    source_kind: str,
    source_id: str,
    head_sha: str,
) -> str:
    """Computes a deterministic semantic identity hash for a task."""
    raw = f"{repo_id}:{workflow_type}:{source_kind}:{source_id}:{head_sha}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


async def handle_installation_lifecycle(
    event: str,
    payload: dict[str, Any],
    db: AsyncSession,
) -> str:
    """Handles GitHub App installation suspension, deletion, and repository updates."""
    installation_info = payload.get("installation", {})
    github_install_id = installation_info.get("id")
    action = payload.get("action")

    if not github_install_id:
        return "No installation ID in payload"

    stmt = select(Installation).where(Installation.github_installation_id == github_install_id)
    res = await db.execute(stmt)
    installation = res.scalar_one_or_none()

    if not installation:
        return f"Installation {github_install_id} not tracked locally"

    if event == "installation":
        if action in ("deleted", "suspend"):
            installation.active = False
            # Disable all associated repositories and cancel active tasks
            repos_stmt = select(Repository).where(Repository.installation_id == installation.id)
            repos_res = await db.execute(repos_stmt)
            for repo in repos_res.scalars().all():
                repo.enabled = False
                repo.enable_monitoring = False
                # Cancel running tasks
                tasks_stmt = select(Task).where(
                    Task.repo_id == repo.id,
                    Task.status.not_in(
                        [
                            RunStatus.SUCCEEDED.value,
                            RunStatus.BLOCKED.value,
                            RunStatus.FAILED.value,
                            RunStatus.CANCELLED.value,
                            RunStatus.TIMED_OUT.value,
                        ]
                    ),
                )
                tasks_res = await db.execute(tasks_stmt)
                for task in tasks_res.scalars().all():
                    task.status = RunStatus.CANCELLED.value
                    task.updated_at = datetime.utcnow()
            await db.commit()
            return f"Installation {github_install_id} suspended/deleted; repos disabled and tasks cancelled"

        elif action == "unsuspend":
            installation.active = True
            await db.commit()
            return f"Installation {github_install_id} unsuspended"

    elif event == "installation_repositories" and action == "removed":
        removed_repos = payload.get("repositories_removed", [])
        for r in removed_repos:
            gid = r.get("id")
            if gid:
                repo_stmt = select(Repository).where(
                    Repository.installation_id == installation.id,
                    Repository.github_repo_id == gid,
                )
                repo_res = await db.execute(repo_stmt)
                target_repo = repo_res.scalar_one_or_none()
                if target_repo:
                    target_repo.enabled = False
                    target_repo.enable_monitoring = False
        await db.commit()
        return "Removed repositories disabled"

    return f"Processed {event}.{action}"


@router.post("/webhooks/github", response_model=WebhookIntakeResult, status_code=status.HTTP_202_ACCEPTED)
@router.post(
    "/api/v1/webhooks/github",
    response_model=WebhookIntakeResult,
    status_code=status.HTTP_202_ACCEPTED,
)
async def github_webhook_endpoint(
    request: Request,
    response: Response,
    x_hub_signature_256: str | None = Header(None, alias="X-Hub-Signature-256"),
    x_github_delivery: str | None = Header(None, alias="X-GitHub-Delivery"),
    x_github_event: str | None = Header(None, alias="X-GitHub-Event"),
    db: AsyncSession = Depends(get_db),
) -> WebhookIntakeResult:
    """Intakes GitHub webhooks, verifies HMAC signature, deduplicates, and enqueues tasks."""
    settings = get_settings()

    # Early Content-Length check before reading into memory (Finding OR-18)
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > 25 * 1024 * 1024:
                raise HTTPException(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    detail="Webhook payload exceeds 25MB limit",
                )
        except ValueError:
            pass

    # 1. Read bounded raw request body
    raw_body = await request.body()
    if len(raw_body) > 25 * 1024 * 1024:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="Webhook payload exceeds limit"
        )

    # 2. Verify HMAC signature
    if (
        not settings.github_webhook_secret
        or settings.github_webhook_secret == "test-webhook-secret-do-not-use-in-prod"
    ):
        raise HTTPException(
            status_code=503, detail="GitHub webhooks are unavailable until administrator setup is complete."
        )
    if not verify_github_signature(raw_body, x_hub_signature_256, settings.github_webhook_secret):
        logger.warning(
            "Webhook signature verification failed",
            extra={"delivery_id": x_github_delivery, "event": x_github_event},
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing X-Hub-Signature-256 signature",
        )

    # 3. Delivery ID validation
    if not x_github_delivery:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing X-GitHub-Delivery header",
        )

    # 4. Check for duplicate delivery
    stmt = select(WebhookDelivery).where(WebhookDelivery.github_delivery_id == x_github_delivery)
    result = await db.execute(stmt)
    existing_delivery = result.scalar_one_or_none()

    if existing_delivery:
        logger.info(
            "Duplicate webhook delivery received; acknowledging without re-execution",
            extra={"delivery_id": x_github_delivery},
        )
        return WebhookIntakeResult(
            accepted=True,
            status_code=202,
            reason="Duplicate webhook delivery acknowledged",
            delivery_id=x_github_delivery,
            task_id=UUID(existing_delivery.task_id) if existing_delivery.task_id else None,
            duplicate=True,
        )

    # 5. Parse JSON payload
    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Malformed JSON payload: {e}",
        ) from e

    # 6. Extract installation and repository metadata
    installation_info = payload.get("installation", {})
    installation_id = installation_info.get("id") or 0
    repo_info = payload.get("repository", {})
    github_repo_id = repo_info.get("id")
    repo_full_name = repo_info.get("full_name", "")
    action = payload.get("action")
    payload_digest = hashlib.sha256(raw_body).hexdigest()

    # Record delivery
    new_delivery = WebhookDelivery(
        github_delivery_id=x_github_delivery,
        installation_id=installation_id,
        event_type=x_github_event or "unknown",
        action=action,
        payload_digest=payload_digest,
    )
    db.add(new_delivery)
    await db.flush()

    # 7. Check for GitHub App Lifecycle Events
    if x_github_event in ("installation", "installation_repositories"):
        msg = await handle_installation_lifecycle(x_github_event, payload, db)
        return WebhookIntakeResult(
            accepted=True,
            status_code=202,
            reason=msg,
            delivery_id=x_github_delivery,
            duplicate=False,
        )

    # 8. Workflow Event Mapping
    workflow_type: WorkflowType | None = None
    source_kind: str = x_github_event or "unknown"
    source_id: str = ""
    head_sha: str = ""
    objective: str = ""
    wf_run: dict[str, Any] = {}
    # Issue/PR automation is high-risk and is never enabled implicitly: the
    # repository must list the workflow in its consent allowlist.
    requires_explicit_opt_in = False

    if x_github_event in ("workflow_run", "check_run") and action == "completed":
        wf_run = payload.get("workflow_run") or payload.get("check_run", {})
        conclusion = wf_run.get("conclusion")
        if conclusion in ("failure", "timed_out"):
            candidate_sha = str(wf_run.get("head_sha") or "").lower()
            if not _is_valid_sha(candidate_sha):
                return WebhookIntakeResult(
                    accepted=True,
                    status_code=202,
                    reason="CI failure acknowledged without task: invalid or missing head SHA",
                    delivery_id=x_github_delivery,
                    duplicate=False,
                )
            workflow_type = WorkflowType.CI_REPAIR
            source_id = str(wf_run.get("id", ""))
            head_sha = candidate_sha
            objective = (
                f"Diagnose and repair failing CI check '{wf_run.get('name', 'build')}' on {head_sha[:7]}"
            )

    elif x_github_event == "issues" and action in ("opened", "labeled"):
        issue = payload.get("issue", {})
        label = payload.get("label", {}).get("name", "") if action == "labeled" else ""
        # Accept opened issues or labeled with orion/fix/bug
        if action == "opened" or "fix" in label.lower() or "bug" in label.lower() or "orion" in label.lower():
            workflow_type = WorkflowType.ISSUE_TO_PR
            requires_explicit_opt_in = True
            source_id = str(issue.get("number", ""))
            objective = f"Resolve issue #{issue.get('number')}: {issue.get('title', '')}"

    elif x_github_event == "pull_request" and action in ("opened", "synchronize"):
        pr = payload.get("pull_request", {})
        candidate_sha = str(pr.get("head", {}).get("sha", "")).lower()
        if _is_valid_sha(candidate_sha):
            workflow_type = WorkflowType.PR_REVIEW
            requires_explicit_opt_in = True
            source_id = str(pr.get("number", ""))
            head_sha = candidate_sha
            objective = f"Review pull request #{pr.get('number')} at commit {head_sha[:7]}"

    elif x_github_event == "push":
        after_sha = str(payload.get("after") or "").lower()
        if _is_valid_sha(after_sha):
            workflow_type = WorkflowType.SECURITY_REMEDIATION
            source_id = after_sha[:7]
            head_sha = after_sha
            objective = f"Security vulnerability monitoring scan on push {head_sha[:7]}"

    elif x_github_event in ("dependabot_alert", "code_scanning_alert", "secret_scanning_alert"):
        workflow_type = WorkflowType.SECURITY_REMEDIATION
        alert_info = payload.get("alert", {})
        source_id = str(alert_info.get("number", "alert"))
        head_sha = "0" * 40
        objective = f"Synchronize GitHub {x_github_event} #{source_id}"

    # If event does not map to an enabled workflow, acknowledge safely
    if not workflow_type or not github_repo_id:
        return WebhookIntakeResult(
            accepted=True,
            status_code=202,
            reason=f"Event {x_github_event}.{action} acknowledged without task creation",
            delivery_id=x_github_delivery,
            duplicate=False,
        )

    # 9. Repository enrollment under an active installation whose ownership was
    #    proven server-side. An installation row that was never verified cannot
    #    drive tenant automation.
    repo_stmt = (
        select(Repository, Installation)
        .join(Installation, Repository.installation_id == Installation.id)
        .where(
            Repository.github_repo_id == github_repo_id,
            Repository.workspace_id == Installation.workspace_id,
            Installation.github_installation_id == installation_id,
            Installation.active.is_(True),
            Installation.suspended_at.is_(None),
            Installation.verified_at.is_not(None),
        )
    )
    repo_res = await db.execute(repo_stmt)
    row = repo_res.first()

    if not row:
        return WebhookIntakeResult(
            accepted=True,
            status_code=202,
            reason=(
                f"Repository {repo_full_name} is not enrolled under an active, "
                f"ownership-verified installation {installation_id}"
            ),
            delivery_id=x_github_delivery,
            duplicate=False,
        )

    repo: Repository = row[0]
    _installation: Installation = row[1]

    # Suppress recursive repair from bot's own repair branches (Finding OR-18)
    branch_name = (
        payload.get("workflow_run", {}).get("head_branch")
        or payload.get("check_run", {}).get("check_suite", {}).get("head_branch")
        or payload.get("ref")
        or payload.get("pull_request", {}).get("head", {}).get("ref")
        or ""
    )
    if branch_name.startswith("orion/") or branch_name.startswith("refs/heads/orion/"):
        return WebhookIntakeResult(
            accepted=True,
            status_code=202,
            reason=f"Recursive repair suppressed: triggered by ORION branch {branch_name}",
            delivery_id=x_github_delivery,
            duplicate=False,
        )

    read_only_monitor = workflow_type == WorkflowType.SECURITY_REMEDIATION and repo.enable_monitoring and (repo.monitoring_config_json or {}).get("read_only_enrollment") is True
    if not repo.enabled and not read_only_monitor:
        return WebhookIntakeResult(
            accepted=True,
            status_code=202,
            reason=f"Automation is disabled on repository {repo_full_name}",
            delivery_id=x_github_delivery,
            duplicate=False,
        )

    # 10. Per-repository consent and allowlists are re-checked here, not only at
    #     enable time. A stale or malicious webhook must not widen consent.
    allowed_workflows = [str(item) for item in (repo.allowed_workflows_json or []) if str(item).strip()]
    if allowed_workflows and workflow_type.value not in allowed_workflows:
        return WebhookIntakeResult(
            accepted=True,
            status_code=202,
            reason=(f"Workflow {workflow_type.value} is not in the repository workflow allowlist"),
            delivery_id=x_github_delivery,
            duplicate=False,
        )
    if requires_explicit_opt_in and workflow_type.value not in allowed_workflows:
        return WebhookIntakeResult(
            accepted=True,
            status_code=202,
            reason=(f"Workflow {workflow_type.value} requires explicit repository opt-in and is not enabled"),
            delivery_id=x_github_delivery,
            duplicate=False,
        )

    if workflow_type == WorkflowType.CI_REPAIR and not (
        repo.enable_monitoring and repo.enable_diagnosis and repo.enable_repair
    ):
        return WebhookIntakeResult(
            accepted=True,
            status_code=202,
            reason=(
                f"CI monitoring, diagnosis, and repair consent are required on repository {repo_full_name}"
            ),
            delivery_id=x_github_delivery,
            duplicate=False,
        )
    if workflow_type == WorkflowType.PR_REVIEW and not repo.enable_diagnosis:
        return WebhookIntakeResult(
            accepted=True,
            status_code=202,
            reason=f"Diagnosis consent is disabled on repository {repo_full_name}",
            delivery_id=x_github_delivery,
            duplicate=False,
        )
    if workflow_type == WorkflowType.SECURITY_REMEDIATION:
        if not repo.enable_monitoring:
            return WebhookIntakeResult(
                accepted=True,
                status_code=202,
                reason=f"Security monitoring consent is disabled on repository {repo_full_name}",
                delivery_id=x_github_delivery,
                duplicate=False,
            )
        from orion_api.services.monitoring import enqueue_scan, monitoring_allows
        branch_name = branch_name.removeprefix("refs/heads/") or repo.default_branch
        if x_github_event == "push" and (repo.monitoring_config_json or {}).get("scan_frequency", "push") != "push":
            return WebhookIntakeResult(accepted=True, status_code=202, reason="Repository uses scheduled scans", delivery_id=x_github_delivery, duplicate=False)
        if not monitoring_allows(repo, branch_name):
            return WebhookIntakeResult(accepted=True, status_code=202, reason="Branch is not enrolled for security monitoring", delivery_id=x_github_delivery, duplicate=False)
        # Persist the queued scan and its publication atomically.
        scan_commit = head_sha if head_sha != "0" * 40 else None
        await enqueue_scan(db, repo, branch_name, "push" if x_github_event == "push" else "event", commit_sha=scan_commit,
                           key=f"security-webhook:{repo.id}:{branch_name}:{scan_commit or x_github_delivery}:{x_github_event}")
        await db.commit()
        return WebhookIntakeResult(
            accepted=True,
            status_code=202,
            reason=f"Continuous security scan queued for {repo_full_name} via transactional outbox",
            delivery_id=x_github_delivery,
            duplicate=False,
        )

    if (
        workflow_type
        in (
            WorkflowType.ISSUE_TO_PR,
            WorkflowType.DEPENDENCY_UPDATE,
        )
        and not repo.enable_repair
    ):
        return WebhookIntakeResult(
            accepted=True,
            status_code=202,
            reason=f"Repair consent is disabled on repository {repo_full_name}",
            delivery_id=x_github_delivery,
            duplicate=False,
        )

    if not _branch_allowed(branch_name, repo.allowed_branches_json):
        return WebhookIntakeResult(
            accepted=True,
            status_code=202,
            reason=(f"Branch {branch_name!r} is not in the repository branch allowlist"),
            delivery_id=x_github_delivery,
            duplicate=False,
        )

    # CI repair must reference a real, non-placeholder commit SHA.
    if workflow_type == WorkflowType.CI_REPAIR and not _is_valid_sha(head_sha):
        return WebhookIntakeResult(
            accepted=True,
            status_code=202,
            reason="CI failure acknowledged without task: invalid head SHA",
            delivery_id=x_github_delivery,
            duplicate=False,
        )

    # 10. Semantic Deduplication Key
    semantic_key = compute_event_semantic_key(
        repo_id=repo.id,
        workflow_type=workflow_type.value,
        source_kind=source_kind,
        source_id=source_id,
        head_sha=head_sha,
    )

    # Check if task already exists
    task_stmt = select(Task).where(Task.repo_id == repo.id, Task.semantic_key == semantic_key)
    task_res = await db.execute(task_stmt)
    existing_task = task_res.scalar_one_or_none()

    if existing_task:
        new_delivery.task_id = existing_task.id
        await db.commit()
        return WebhookIntakeResult(
            accepted=True,
            status_code=202,
            reason=f"Task already exists for semantic key {semantic_key[:8]}",
            delivery_id=x_github_delivery,
            task_id=UUID(existing_task.id),
            duplicate=True,
        )

    # 11. Transactionally Create Task, Initial Run, and OutboxEvent (Finding OR-18)
    if workflow_type == WorkflowType.CI_REPAIR:
        new_task, new_run, outbox_event = await create_ci_repair_task(
            db,
            repo=repo,
            workflow_run=wf_run,
            head_sha=head_sha,
            source_kind=source_kind,
            source_id=source_id,
            semantic_key=semantic_key,
            objective=objective,
            github_delivery_id=x_github_delivery,
        )
        task_id = new_task.id
        run_id = new_run.id
    else:
        task_id = str(uuid4())
        run_id = str(uuid4())

        failure_context: dict[str, Any] = {}

        new_task = Task(
            id=task_id,
            workspace_id=repo.workspace_id,
            repo_id=repo.id,
            workflow_type=workflow_type.value,
            source_kind=source_kind,
            source_id=source_id,
            semantic_key=semantic_key,
            objective=objective,
            status=RunStatus.QUEUED.value,
        )
        db.add(new_task)

        new_run = Run(
            id=run_id,
            task_id=task_id,
            attempt=1,
            status=RunStatus.PLANNING.value,
            base_commit_sha=head_sha,
            started_at=datetime.utcnow(),
            failure_context_json=failure_context,
        )
        db.add(new_run)

        outbox_event = OutboxEvent(
            id=str(uuid4()),
            event_type="task.dispatched",
            aggregate_type="task",
            aggregate_id=task_id,
            payload_json={
                "task_id": task_id,
                "run_id": run_id,
                "repo_id": repo.id,
                "workspace_id": repo.workspace_id,
                "workflow_type": workflow_type.value,
                "base_commit_sha": head_sha,
                "source_kind": source_kind,
                "source_id": source_id,
                "objective": objective,
                "failure_context": failure_context,
            },
            status="PENDING",
        )
        db.add(outbox_event)

    new_delivery.task_id = task_id
    await db.commit()

    logger.info(
        "Created and enqueued new task from webhook",
        extra={
            "task_id": task_id,
            "run_id": run_id,
            "workflow": workflow_type.value,
            "repo": repo_full_name,
        },
    )

    return WebhookIntakeResult(
        accepted=True,
        status_code=202,
        reason=f"Created task {task_id} for workflow {workflow_type.value}",
        delivery_id=x_github_delivery,
        task_id=UUID(task_id),
        duplicate=False,
    )
