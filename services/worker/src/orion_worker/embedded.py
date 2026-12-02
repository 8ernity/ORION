"""In-process job runner for ORION's local background app.

It does what the Celery worker and beat do, inside the API process, so a single
local install needs no Redis, Docker or extra worker processes:

* dispatches pending transactional-outbox events (every 5 s),
* recovers stale outbox claims (every 60 s),
* queues scheduled security scans, which also catches up scans missed while the
  computer was off (at startup, then every 5 min),
* refreshes GitHub App permissions (no webhooks reach a personal computer) and reports
  GitHub Actions results on ORION's draft PRs,
* records worker/scheduler heartbeats for the monitoring health endpoint.

Enable it with ``ORION_EMBEDDED_WORKER=true``. Hosted deployments keep using Celery.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Awaitable, Callable, Coroutine
from typing import Any

from orion_api.config import get_settings
from orion_api.db.session import get_db_context
from orion_api.outbox import dispatch_pending_outbox_events, reap_stuck_outbox_events
from orion_api.services.monitoring import reconcile_schedules, record_monitor_heartbeat

logger = logging.getLogger(__name__)

JOB_ATTEMPTS = 3
TICK_SECONDS = 1.0


def retry_delay_seconds(attempt: int) -> float:
    """Backoff between failed attempts; mirrors the Celery tasks (15 s doubling, 5 min cap)."""
    return float(min(300, 15 * (2**attempt)))


class EmbeddedWorker:
    """Runs scheduled and queued ORION jobs on the API's event loop."""

    def __init__(
        self,
        *,
        dispatch_interval: float = 5.0,
        reap_interval: float = 60.0,
        reconcile_interval: float = 300.0,
        heartbeat_interval: float = 10.0,
        installation_interval: float = 900.0,
        ci_interval: float = 120.0,
    ) -> None:
        self._steps: dict[str, tuple[Callable[[], Awaitable[object]], float]] = {
            "heartbeat": (self.heartbeat_once, heartbeat_interval),
            # First, so permissions are current before anything is delivered.
            "installations": (self.refresh_installations_once, installation_interval),
            "dispatch": (self.dispatch_once, dispatch_interval),
            "ci": (self.report_ci_once, ci_interval),
            "reap": (self.reap_once, reap_interval),
            # Runs immediately at startup, which queues any scan missed while the PC was off.
            "reconcile": (self.reconcile_once, reconcile_interval),
        }
        # One scan and one workflow run at a time keeps a personal computer responsive.
        self._scan_slot = asyncio.Semaphore(1)
        self._run_slot = asyncio.Semaphore(1)
        self._jobs: set[asyncio.Task[None]] = set()
        self._loop_task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        if self._loop_task is not None:
            return
        record_monitor_heartbeat("worker")
        record_monitor_heartbeat("scheduler")
        self._loop_task = asyncio.create_task(self._run(), name="orion-embedded-worker")
        logger.info("Embedded ORION worker started")

    async def stop(self) -> None:
        loop_task, self._loop_task = self._loop_task, None
        if loop_task is not None:
            loop_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await loop_task
        jobs = list(self._jobs)
        for job in jobs:
            job.cancel()
        await asyncio.gather(*jobs, return_exceptions=True)
        logger.info("Embedded ORION worker stopped")

    async def _run(self) -> None:
        loop = asyncio.get_running_loop()
        due = {name: loop.time() for name in self._steps}
        while True:
            now = loop.time()
            for name, (step, interval) in self._steps.items():
                if now < due[name]:
                    continue
                due[name] = now + interval
                try:
                    await step()
                except asyncio.CancelledError:
                    raise
                except Exception:
                    logger.exception("Embedded worker step %r failed", name)
            await asyncio.sleep(TICK_SECONDS)

    async def heartbeat_once(self) -> None:
        record_monitor_heartbeat("worker")

    async def dispatch_once(self) -> int:
        async with get_db_context() as db:
            return int(await dispatch_pending_outbox_events(db, broker_callable=self._publish))

    async def reap_once(self) -> int:
        async with get_db_context() as db:
            return int(await reap_stuck_outbox_events(db))

    async def reconcile_once(self) -> int:
        from orion_worker.sandbox import repair_runner_diagnostic

        async with get_db_context() as db:
            queued = int(await reconcile_schedules(db))
        runner = await asyncio.to_thread(repair_runner_diagnostic)
        record_monitor_heartbeat(
            "scheduler",
            {"runner": runner, "writes": get_settings().enable_github_write_actions},
        )
        return queued

    async def refresh_installations_once(self) -> int:
        from orion_api.services.installation_refresh import refresh_installation_permissions

        async with get_db_context() as db:
            return await refresh_installation_permissions(db)

    async def report_ci_once(self) -> int:
        from orion_api.services.ci_followup import report_pending_ci

        async with get_db_context() as db:
            return await report_pending_ci(db)

    async def _publish(self, event_type: str, payload: dict[str, Any]) -> None:
        """Outbox broker callable: starts the job and acknowledges, like Celery's ``.delay``."""
        if event_type == "task.dispatched":
            task_id, run_id = payload.get("task_id"), payload.get("run_id")
            if not task_id or not run_id:
                raise ValueError("task.dispatched payload is missing task_id/run_id")
            self._spawn(self._execute_task(str(task_id), str(run_id)), f"run-{run_id}")
        elif event_type == "security_scan.dispatched":
            repo_id = payload.get("repo_id")
            if not repo_id:
                raise ValueError("security_scan.dispatched payload is missing repo_id")
            self._spawn(
                self._execute_scan(
                    str(repo_id),
                    str(payload.get("scan_type", "event")),
                    payload.get("commit_sha"),
                    payload.get("delivery_id"),
                    payload.get("branch"),
                    payload.get("scan_id"),
                ),
                f"scan-{payload.get('scan_id') or repo_id}",
            )
        else:
            raise ValueError(f"UNKNOWN_OUTBOX_EVENT: no consumer for '{event_type}'")

    def _spawn(self, coroutine: Coroutine[Any, Any, None], name: str) -> None:
        job = asyncio.create_task(coroutine, name=name)
        self._jobs.add(job)
        job.add_done_callback(self._jobs.discard)

    async def _execute_scan(
        self,
        repo_id: str,
        scan_type: str,
        commit_sha: str | None,
        delivery_id: str | None,
        branch: str | None,
        scan_id: str | None,
    ) -> None:
        from orion_worker import tasks

        await self._with_retries(
            self._scan_slot,
            f"security scan {scan_id or repo_id}",
            lambda: tasks.run_security_scan_async(
                repo_id, scan_type, commit_sha, delivery_id, branch, scan_id
            ),
        )

    async def _execute_task(self, task_id: str, run_id: str) -> None:
        from orion_worker import tasks

        await self._with_retries(
            self._run_slot, f"run {run_id}", lambda: tasks.run_task_async(task_id, run_id)
        )

    async def _with_retries(
        self,
        slot: asyncio.Semaphore,
        label: str,
        job: Callable[[], Awaitable[object]],
    ) -> None:
        for attempt in range(JOB_ATTEMPTS):
            async with slot:
                try:
                    await job()
                    return
                except asyncio.CancelledError:
                    raise
                except Exception:
                    logger.exception("Embedded worker: %s failed (attempt %d)", label, attempt + 1)
            if attempt < JOB_ATTEMPTS - 1:
                await asyncio.sleep(retry_delay_seconds(attempt))
        logger.error("Embedded worker: %s gave up after %d attempts", label, JOB_ATTEMPTS)
