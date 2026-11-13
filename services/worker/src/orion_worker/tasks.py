"""Celery worker task definitions and queue consumers (Deliverables P1-05, P3-01..P3-05)."""

import asyncio
import logging
from typing import Any
from uuid import UUID

from celery import Celery
from orion_api.config import get_settings
from orion_api.db.models import RepoPolicy, Repository, Run, Task
from orion_api.db.session import get_db_context
from orion_contracts.models import RunStatus, WorkflowType
from orion_contracts.policy import RepoPolicySpec
from orion_orchestrator.gateway import get_default_model_gateway
from orion_orchestrator.state import GraphState
from orion_policy.broker import ToolBroker
from sqlalchemy import select

from orion_worker.github_broker import get_default_github_broker
from orion_worker.sandbox import LocalIsolatedSandboxAdapter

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


async def run_task_async(task_id_str: str, run_id_str: str) -> dict[str, Any]:
    """Asynchronous runner invoked by the worker execution lease."""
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

        # Verify repository is enabled and active (Finding OR-12)
        repo_stmt = select(Repository).where(Repository.id == task.repo_id)
        repo_res = await db.execute(repo_stmt)
        repo = repo_res.scalar_one_or_none()
        if not repo or not repo.enabled:
            logger.warning(
                "Repository is disabled or missing; failing closed", extra={"repo_id": task.repo_id}
            )
            run.status = RunStatus.FAILED.value
            await db.commit()
            return {"status": "failed", "reason": "Repository is disabled or missing"}

        # Load repository policy with version sort DESC and fail closed if missing (Finding OR-12)
        p_stmt = (
            select(RepoPolicy).where(RepoPolicy.repo_id == task.repo_id).order_by(RepoPolicy.version.desc())
        )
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
        if not policy.enabled:
            logger.warning("Repository policy is disabled; failing closed", extra={"repo_id": task.repo_id})
            run.status = RunStatus.FAILED.value
            await db.commit()
            return {"status": "failed", "reason": "Repository policy is disabled"}

        state = GraphState(
            task_id=UUID(task.id),
            run_id=UUID(run.id),
            repo_id=UUID(task.repo_id),
            workflow_type=WorkflowType(task.workflow_type),
            status=RunStatus(run.status),
            base_commit_sha=run.base_commit_sha,
        )

        from orion_orchestrator.engine import OrchestrationEngine

        engine = OrchestrationEngine(
            gateway=get_default_model_gateway(),
            broker=ToolBroker(),
            sandbox=LocalIsolatedSandboxAdapter(),
            github=get_default_github_broker(),
        )

        final_state = await engine.run_workflow(state, policy, db)
        return {
            "task_id": str(final_state.task_id),
            "run_id": str(final_state.run_id),
            "status": final_state.status.value,
            "cost_usd": final_state.estimated_cost_usd,
            "error": final_state.error,
        }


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
