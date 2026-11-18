"""Celery worker task definitions and queue consumers (Deliverables P1-05, P3-01..P3-05)."""

import asyncio
import contextlib
import fnmatch
import logging
import shutil
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from celery import Celery
from orion_api.config import get_settings
from orion_api.db.models import Installation, RepoPolicy, Repository, Run, Task
from orion_api.db.session import get_db_context
from orion_api.leases import (
    LEASE_HEARTBEAT_SECONDS,
    acquire_run_lease,
    heartbeat_run_lease,
    release_run_lease,
    verify_run_lease,
)
from orion_api.logging import redact_data, redact_string
from orion_api.outbox import dispatch_pending_outbox_events, reap_stuck_outbox_events
from orion_api.services.provider_credentials import load_workspace_provider_credentials
from orion_contracts.models import RunStatus, WorkflowType
from orion_contracts.policy import RepoPolicySpec
from orion_orchestrator.gateway import MockModelGateway, ModelGateway
from orion_orchestrator.providers.scoped import build_workspace_gateway
from orion_orchestrator.state import GraphState
from orion_policy.broker import ToolBroker
from sqlalchemy import select

from orion_worker.github_broker import (
    RealGitHubBroker,
    get_github_broker_for_installation,
)
from orion_worker.repo_checkout import fetch_repository_at_sha
from orion_worker.sandbox import get_default_sandbox_adapter

logger = logging.getLogger(__name__)
settings = get_settings()

celery_app = Celery(
    "orion_worker",
    broker=settings.redis_url,
    backend=settings.redis_url,
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
)

celery_app.conf.beat_schedule = {
    "dispatch-outbox-every-5s": {
        "task": "orion.dispatch_outbox",
        "schedule": 5.0,
    },
    "reap-stuck-outbox-every-minute": {
        "task": "orion.reap_outbox",
        "schedule": 60.0,
    },
}


async def _build_untrusted_input(
    run: Run,
    task: Task,
    repo: Repository,
    github: RealGitHubBroker,
) -> dict[str, Any]:
    """Fetches the real failure/issue/PR context that the model is allowed to see."""
    untrusted: dict[str, Any] = {
        "failure_context": redact_data(dict(run.failure_context_json or {})),
    }
    if run.workflow_name:
        untrusted["check_name"] = run.workflow_name

    workflow_type = WorkflowType(task.workflow_type)
    if workflow_type == WorkflowType.CI_REPAIR and run.github_run_id:
        try:
            workflow_run = await github.get_workflow_run(repo.full_name, int(run.github_run_id))
            if workflow_run:
                untrusted["failure_context"].update(
                    {
                        "workflow_run": workflow_run,
                        "head_sha": workflow_run.get("head_sha"),
                        "head_branch": workflow_run.get("head_branch"),
                    }
                )
            jobs = await github.get_workflow_jobs(repo.full_name, int(run.github_run_id))
            failed_logs: list[dict[str, Any]] = []
            for job in jobs:
                if job.get("conclusion") not in ("failure", "timed_out"):
                    continue
                log_text = ""
                if job.get("id"):
                    log_text = await github.download_job_logs(repo.full_name, int(job["id"]))
                # Logs are adversarial and may contain secrets: redact before they
                # can be persisted or sent to any model.
                safe_log = redact_string(log_text)[-100000:]
                failed_logs.append(
                    {
                        "name": job.get("name"),
                        "conclusion": job.get("conclusion"),
                        "steps": [
                            step.get("name")
                            for step in job.get("steps", [])
                            if step.get("conclusion") in ("failure", "timed_out")
                        ],
                        "logs": safe_log,
                    }
                )
            untrusted["failure_context"]["failed_jobs"] = failed_logs
        except Exception as exc:  # noqa: BLE001 - missing logs must not fake success
            logger.warning("Could not fetch GitHub CI failure context: %s", exc)

    elif workflow_type == WorkflowType.ISSUE_TO_PR and task.source_id:
        try:
            issue = await github.get_issue(repo.full_name, int(task.source_id))
            if issue:
                untrusted["issue"] = {
                    "number": issue.get("number"),
                    "title": issue.get("title"),
                    "body": issue.get("body") or "",
                }
        except Exception as exc:  # noqa: BLE001
            logger.warning("Could not fetch issue context: %s", exc)

    elif workflow_type == WorkflowType.PR_REVIEW and task.source_id:
        try:
            pr = await github.get_pull_request(repo.full_name, int(task.source_id))
            if pr:
                untrusted["pull_request"] = pr
        except Exception as exc:  # noqa: BLE001
            logger.warning("Could not fetch pull request context: %s", exc)

    return untrusted


async def run_task_async(task_id_str: str, run_id_str: str) -> dict[str, Any]:
    """Asynchronous runner invoked by the worker execution lease."""
    owner = f"worker-{uuid4()}"
    async with get_db_context() as db:
        # Load task and run
        t_stmt = select(Task).where(Task.id == task_id_str)
        t_res = await db.execute(t_stmt)
        task = t_res.scalar_one_or_none()
        if not task:
            logger.error("Task not found for worker execution", extra={"task_id": task_id_str})
            return {"status": "error", "reason": "Task not found"}

        r_stmt = select(Run).where(Run.id == run_id_str)
        r_res = await db.execute(r_stmt)
        run = r_res.scalar_one_or_none()
        if not run:
            logger.error("Run not found for worker execution", extra={"run_id": run_id_str})
            return {"status": "error", "reason": "Run not found"}

        # The run must belong to the dispatched task. A forged payload must not
        # attach an arbitrary run to another task.
        if run.task_id != task.id:
            logger.error("Run/task mismatch; refusing execution", extra={"run_id": run_id_str})
            return {"status": "error", "reason": "Run does not belong to task"}

        if RunStatus(task.status).is_terminal or RunStatus(run.status).is_terminal:
            return {"status": "duplicate", "reason": "Task or run is already terminal"}

        leased = await acquire_run_lease(
            db,
            task_id=task.id,
            run_id=run.id,
            attempt=int(run.attempt or 1),
            owner=owner,
        )
        if not leased:
            logger.warning(
                "Duplicate delivery ignored; run lease is already held",
                extra={"task_id": task.id, "run_id": run.id},
            )
            return {"status": "duplicate", "reason": "Run lease is held by another worker"}

        attempt = int(run.attempt or 1)
        execution = asyncio.create_task(_execute_leased_run(db, task, run, owner))
        watchdog = asyncio.create_task(_watch_run(task.id, run.id, attempt, owner))
        try:
            done, _ = await asyncio.wait(
                {execution, watchdog},
                timeout=get_settings().max_runtime_minutes * 60,
                return_when=asyncio.FIRST_COMPLETED,
            )
            if execution in done:
                outcome = await execution
            else:
                execution.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await execution
                await db.rollback()
                reason = await watchdog if watchdog in done else "Run exceeded its wall-clock budget"
                outcome = {"status": "failed", "reason": reason}
            await db.refresh(task)
            await db.refresh(run)
            if outcome.get("status") in ("failed", "blocked"):
                terminal = RunStatus.BLOCKED if outcome["status"] == "blocked" else RunStatus.FAILED
                if not RunStatus(task.status).is_terminal:
                    task.status = terminal.value
                    task.updated_at = datetime.utcnow()
                if not RunStatus(run.status).is_terminal or run.finished_at is None:
                    run.status = task.status if RunStatus(task.status).is_terminal else terminal.value
                    run.finished_at = datetime.utcnow()
                run.result_json = {
                    **(run.result_json or {}),
                    "error": redact_string(str(outcome.get("reason", "Execution failed"))),
                }
                await db.commit()
            return outcome
        except Exception as exc:
            await db.rollback()
            await db.refresh(task)
            await db.refresh(run)
            if not RunStatus(task.status).is_terminal:
                task.status = RunStatus.FAILED.value
            if not RunStatus(run.status).is_terminal:
                run.status = RunStatus.FAILED.value
                run.finished_at = datetime.utcnow()
            run.result_json = {"error": redact_string(str(exc))}
            await db.commit()
            return {"status": "failed", "reason": redact_string(str(exc))}
        finally:
            for pending in (execution, watchdog):
                pending.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await pending
            await release_run_lease(
                db,
                task_id=task_id_str,
                run_id=run_id_str,
                attempt=attempt,
                owner=owner,
            )


async def _watch_run(task_id: str, run_id: str, attempt: int, owner: str) -> str:
    """Renew ownership using an independent transaction; stop on cancellation or lost lease."""
    while True:
        await asyncio.sleep(LEASE_HEARTBEAT_SECONDS)
        async with get_db_context() as db:
            task_status = await db.scalar(select(Task.status).where(Task.id == task_id))
            if task_status is None or RunStatus(task_status).is_terminal:
                return "Task was cancelled or finalized"
            if not await heartbeat_run_lease(
                db, task_id=task_id, run_id=run_id, attempt=attempt, owner=owner
            ):
                return "Run execution lease was lost"


async def _execute_leased_run(
    db: Any,
    task: Task,
    run: Run,
    owner: str,
) -> dict[str, Any]:
    """Executes a run that this worker has already leased."""
    settings = get_settings()

    # Verify repository is enabled and belongs to the task's workspace.
    repo_stmt = select(Repository).where(Repository.id == task.repo_id)
    repo_res = await db.execute(repo_stmt)
    repo = repo_res.scalar_one_or_none()
    if not repo or repo.workspace_id != task.workspace_id or not repo.enabled:
        logger.warning(
            "Repository is disabled, missing, or cross-tenant; failing closed",
            extra={"repo_id": task.repo_id},
        )
        run.status = RunStatus.FAILED.value
        await db.commit()
        return {"status": "failed", "reason": "Repository is disabled, missing, or cross-tenant"}

    workflow_type = WorkflowType(task.workflow_type)

    # Consent and policy are enforced again at execution time, not only at ingest.
    allowed_workflows = [str(item) for item in (repo.allowed_workflows_json or [])]
    if allowed_workflows and workflow_type.value not in allowed_workflows:
        run.status = RunStatus.BLOCKED.value
        await db.commit()
        return {"status": "blocked", "reason": "Workflow is not allowed by repository consent"}
    if workflow_type == WorkflowType.CI_REPAIR and (not repo.enable_monitoring or not repo.enable_diagnosis):
        run.status = RunStatus.BLOCKED.value
        await db.commit()
        return {
            "status": "blocked",
            "reason": "CI monitoring/diagnosis consent is disabled for this repository",
        }
    if (
        workflow_type
        in (
            WorkflowType.CI_REPAIR,
            WorkflowType.ISSUE_TO_PR,
            WorkflowType.DEPENDENCY_UPDATE,
            WorkflowType.SECURITY_REMEDIATION,
        )
        and not repo.enable_repair
    ):
        run.status = RunStatus.BLOCKED.value
        await db.commit()
        return {"status": "blocked", "reason": "Repair consent is disabled for this repository"}
    if workflow_type == WorkflowType.PR_REVIEW and not repo.enable_diagnosis:
        run.status = RunStatus.BLOCKED.value
        await db.commit()
        return {"status": "blocked", "reason": "Diagnosis consent is disabled for this repository"}

    if run.head_branch and repo.allowed_branches_json:
        allowed_branches = [str(item) for item in repo.allowed_branches_json]
        if allowed_branches and not any(
            fnmatch.fnmatch(run.head_branch, pattern) for pattern in allowed_branches
        ):
            run.status = RunStatus.BLOCKED.value
            await db.commit()
            return {"status": "blocked", "reason": "Branch is not allowed by repository consent"}

    inst_stmt = select(Installation).where(
        Installation.id == repo.installation_id,
        Installation.workspace_id == task.workspace_id,
    )
    inst_res = await db.execute(inst_stmt)
    installation = inst_res.scalar_one_or_none()
    if not installation or not installation.active or installation.suspended_at:
        logger.warning(
            "GitHub installation is missing or inactive; failing closed",
            extra={"repo_id": repo.id},
        )
        run.status = RunStatus.FAILED.value
        await db.commit()
        return {"status": "failed", "reason": "GitHub installation is inactive"}

    # Load repository policy with version sort DESC and fail closed if missing.
    p_stmt = select(RepoPolicy).where(RepoPolicy.repo_id == task.repo_id).order_by(RepoPolicy.version.desc())
    p_res = await db.execute(p_stmt)
    policy_row = p_res.scalars().first()
    if not policy_row:
        logger.warning(
            "No security policy found for repository; failing closed", extra={"repo_id": task.repo_id}
        )
        run.status = RunStatus.FAILED.value
        await db.commit()
        return {"status": "failed", "reason": "No policy configured for repository"}

    policy = RepoPolicySpec.model_validate(policy_row.policy_json)
    policy.require_approval_for_draft_pr = policy.require_approval_for_draft_pr or repo.require_approval
    policy.max_runtime_minutes = min(
        policy.max_runtime_minutes, repo.max_runtime_minutes, settings.max_runtime_minutes
    )
    policy.max_model_cost_usd = min(policy.max_model_cost_usd, repo.max_cost_usd, settings.max_model_cost_usd)
    policy.max_repair_cycles = min(
        policy.max_repair_cycles, repo.max_repair_attempts, settings.max_repair_cycles
    )
    if not policy.enabled:
        logger.warning("Repository policy is disabled; failing closed", extra={"repo_id": task.repo_id})
        run.status = RunStatus.FAILED.value
        await db.commit()
        return {"status": "failed", "reason": "Repository policy is disabled"}

    github = get_github_broker_for_installation(int(installation.github_installation_id))
    try:
        await github.authenticate_as_installation(int(installation.github_installation_id))
    except Exception as exc:  # noqa: BLE001 - never run untrusted code without auth
        logger.error("Could not obtain installation token: %s", exc)
        run.status = RunStatus.FAILED.value
        await db.commit()
        return {"status": "failed", "reason": "GitHub installation authentication failed"}

    if run.delivery_checkpoint_encrypted:
        from orion_orchestrator.engine import OrchestrationEngine

        delivery_engine = OrchestrationEngine(
            gateway=MockModelGateway(),
            broker=ToolBroker(),
            sandbox=get_default_sandbox_adapter(),
            github=github,
            delivery_guard=lambda: _check_delivery_lease(task.id, run.id, int(run.attempt or 1), owner),
        )
        final = await delivery_engine.resume_delivery(run, policy, db)
        return {"status": final.status.value, "error": final.error}

    untrusted_input = await _build_untrusted_input(run, task, repo, github)

    # Exact-SHA verification: the GitHub workflow run must be a real failure at
    # the same commit recorded on this run.
    if workflow_type == WorkflowType.CI_REPAIR:
        wf = untrusted_input.get("failure_context", {}).get("workflow_run") or {}
        conclusion = str(wf.get("conclusion") or "").lower()
        if not wf or conclusion not in ("failure", "timed_out"):
            run.status = RunStatus.BLOCKED.value
            await db.commit()
            return {
                "status": "blocked",
                "reason": "GitHub workflow run is missing or is not a genuine failure or test timeout",
            }
        # For timed_out workflows, distinguish reproducible test timeouts from runner/infrastructure drops
        if conclusion == "timed_out":
            failed_jobs = untrusted_input.get("failure_context", {}).get("failed_jobs") or []
            has_test_evidence = any(
                bool(j.get("steps") or (j.get("logs") and len(str(j.get("logs", ""))) > 50))
                for j in failed_jobs
            )
            if not has_test_evidence:
                run.status = RunStatus.BLOCKED.value
                await db.commit()
                return {
                    "status": "blocked",
                    "reason": "Timed-out workflow lacks job or test execution evidence (unreproducible infrastructure/runner timeout)",
                }
        if str(wf.get("head_sha") or "") != run.base_commit_sha:
            run.status = RunStatus.BLOCKED.value
            await db.commit()
            return {
                "status": "blocked",
                "reason": "Recorded base SHA does not match the failed workflow run head SHA",
            }

    credentials = await load_workspace_provider_credentials(db, task.workspace_id)
    scoped_gateway = build_workspace_gateway(
        credentials,
        model_name=repo.model_name,
        max_budget_usd=min(float(repo.max_cost_usd), float(policy.max_model_cost_usd)),
    )
    gateway: ModelGateway
    if scoped_gateway is not None:
        gateway = scoped_gateway
    elif settings.app_env == "test":
        gateway = MockModelGateway(max_budget_usd=float(policy.max_model_cost_usd))
    else:
        run.status = RunStatus.BLOCKED.value
        await db.commit()
        return {
            "status": "blocked",
            "reason": "No workspace-scoped model credential is configured",
        }

    state = GraphState(
        task_id=UUID(task.id),
        run_id=UUID(run.id),
        repo_id=UUID(task.repo_id),
        workflow_type=workflow_type,
        status=RunStatus(run.status),
        base_commit_sha=run.base_commit_sha,
        untrusted_input=untrusted_input,
    )

    checkout_dir: str | None = None
    sandbox = get_default_sandbox_adapter()
    try:
        if not github.auth_token:
            raise RuntimeError("Missing installation token for exact-SHA checkout")
        checkout_dir = await fetch_repository_at_sha(
            repo_full_name=repo.full_name,
            sha=run.base_commit_sha,
            token=github.auth_token,
        )

        from orion_orchestrator.engine import OrchestrationEngine

        engine = OrchestrationEngine(
            gateway=gateway,
            broker=ToolBroker(),
            sandbox=sandbox,
            github=github,
            delivery_guard=lambda: _check_delivery_lease(task.id, run.id, int(run.attempt or 1), owner),
        )

        final_state = await engine.run_workflow(state, policy, db, repo_snapshot_path=checkout_dir)
        return {
            "task_id": str(final_state.task_id),
            "run_id": str(final_state.run_id),
            "status": final_state.status.value,
            "cost_usd": final_state.estimated_cost_usd,
            "error": final_state.error,
        }
    except Exception as exc:  # noqa: BLE001 - leftover state must be terminal
        logger.error("Worker execution failed", exc_info=True)
        run.status = RunStatus.FAILED.value
        await db.commit()
        return {"status": "failed", "reason": f"{type(exc).__name__}: {exc}"}
    finally:
        if checkout_dir:
            shutil.rmtree(checkout_dir, ignore_errors=True)


async def _check_delivery_lease(task_id: str, run_id: str, attempt: int, owner: str) -> None:
    async with get_db_context() as db:
        task_status = await db.scalar(select(Task.status).where(Task.id == task_id))
        if task_status is None or RunStatus(task_status).is_terminal:
            raise PermissionError("TASK_TERMINAL: Publication is no longer authorized")
        if not await verify_run_lease(db, task_id=task_id, run_id=run_id, attempt=attempt, owner=owner):
            raise PermissionError("LEASE_LOST: Publication requires a live execution lease")


@celery_app.task(name="orion.execute_task", bind=True, max_retries=3)
def execute_task(self: Any, task_id: str, run_id: str) -> dict[str, Any]:
    """Entrypoint for task execution worker."""
    logger.info("Worker executing task", extra={"task_id": task_id, "run_id": run_id})
    try:
        return asyncio.run(run_task_async(task_id, run_id))
    except Exception as exc:
        logger.error(
            "Worker failed task execution", exc_info=True, extra={"task_id": task_id, "run_id": run_id}
        )
        raise self.retry(exc=exc, countdown=10) from exc


async def _publish_task_event(event_type: str, payload: dict[str, Any]) -> None:
    """Broker acknowledgement callable for the transactional outbox."""
    if event_type != "task.dispatched":
        raise ValueError(f"UNKNOWN_OUTBOX_EVENT: no consumer for '{event_type}'")
    task_id = payload.get("task_id")
    run_id = payload.get("run_id")
    if not task_id or not run_id:
        raise ValueError("task.dispatched payload is missing task_id/run_id")
    execute_task.delay(str(task_id), str(run_id))


async def _dispatch_outbox_async() -> int:
    async with get_db_context() as db:
        return await dispatch_pending_outbox_events(db, broker_callable=_publish_task_event)


async def _reap_outbox_async() -> int:
    async with get_db_context() as db:
        return await reap_stuck_outbox_events(db)


@celery_app.task(name="orion.dispatch_outbox")
def dispatch_outbox() -> int:
    """Periodic transactional-outbox publisher."""
    return asyncio.run(_dispatch_outbox_async())


@celery_app.task(name="orion.reap_outbox")
def reap_outbox() -> int:
    """Periodic recoverer for stolen/crashed outbox claims."""
    return asyncio.run(_reap_outbox_async())
