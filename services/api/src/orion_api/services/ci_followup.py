"""Reports GitHub Actions results on ORION's draft PRs when tests are deferred to CI.

In ``ORION_REPAIR_VERIFICATION=github_actions`` mode ORION opens a draft PR after its own
scanner re-check and leaves the repository tests to the repository's workflows. This job
watches those PRs, then comments once with the outcome so a reviewer knows whether the
fix was actually tested.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from orion_api.db.models import Installation, Repository, Run, Task
from orion_contracts.models import RunStatus, WorkflowType
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

NO_CHECKS_GRACE = timedelta(minutes=10)  # wait this long for workflows to start before saying "none"
GIVE_UP_AFTER = timedelta(hours=24)
WATCH_WINDOW = timedelta(days=3)
FAILING_CONCLUSIONS = {"failure", "timed_out", "cancelled", "action_required", "startup_failure", "stale"}


def _safe_name(value: object) -> str:
    """Check names come from GitHub: keep them short and free of markup before quoting them."""
    return re.sub(r"[^A-Za-z0-9 ._/()-]", "", str(value))[:60].strip()


def classify_ci(state: dict[str, Any], age: timedelta) -> tuple[str, str]:
    """Maps a GitHub CI snapshot to ``(outcome, detail)``.

    Outcomes: ``pending`` (keep watching), ``passed``, ``failed``, ``none`` (no workflow ran) and
    ``unknown`` (still unfinished after 24 hours).
    """
    runs: list[dict[str, Any]] = state.get("check_runs") or []
    legacy_total = int(state.get("status_total") or 0)
    legacy_state = state.get("status_state")
    unfinished = any(r.get("status") != "completed" for r in runs) or (
        legacy_total > 0 and legacy_state == "pending"
    )
    if unfinished:
        return ("unknown", "checks did not finish within 24 hours") if age >= GIVE_UP_AFTER else ("pending", "")
    failed = sorted({_safe_name(r.get("name")) for r in runs if r.get("conclusion") in FAILING_CONCLUSIONS})
    if failed or (legacy_total > 0 and legacy_state in ("failure", "error")):
        return "failed", ", ".join(n for n in failed if n) or "a commit status check"
    if runs or legacy_total:
        return "passed", f"{len(runs) + legacy_total} check(s) completed without failures"
    if age >= NO_CHECKS_GRACE:
        return "none", "no GitHub Actions checks ran on this branch"
    return "pending", ""


def comment_for(outcome: str, detail: str, sha: str) -> str:
    short = sha[:7] if sha else "the branch head"
    if outcome == "passed":
        return (
            f"**ORION:** GitHub Actions finished on `{short}`: {detail}. "
            "This pull request is still a draft. Please review the change before marking it ready."
        )
    if outcome == "failed":
        return (
            f"**ORION:** GitHub Actions reported failing checks on `{short}`: {detail}. "
            "The fix is **not verified**. Do not merge. ORION will not retry automatically."
        )
    if outcome == "none":
        return (
            "**ORION:** No GitHub Actions checks ran on this branch, so the repository tests have "
            "**not been run**. Test this change yourself before merging."
        )
    return (
        "**ORION:** GitHub Actions did not finish within 24 hours, so the fix is **unverified**. "
        "Check the workflow runs before merging."
    )


async def report_pending_ci(
    db: AsyncSession,
    *,
    broker_factory: Callable[[int], Any] | None = None,
    now: datetime | None = None,
) -> int:
    """Comments the CI outcome on draft PRs whose tests were deferred. Returns PRs resolved."""
    from orion_worker.github_broker import get_github_broker_for_installation

    factory = broker_factory or get_github_broker_for_installation
    now = now or datetime.utcnow()
    rows = (
        await db.execute(
            select(Run, Task)
            .join(Task, Task.id == Run.task_id)
            .where(
                Task.workflow_type == WorkflowType.SECURITY_REMEDIATION.value,
                Run.status == RunStatus.SUCCEEDED.value,
                Run.finished_at >= now - WATCH_WINDOW,
            )
        )
    ).all()
    resolved = 0
    for run, task in rows:
        result = dict(run.result_json or {})
        ci = dict(result.get("ci_verification") or {})
        number = result.get("number")
        if ci.get("status") != "pending" or not number:
            continue
        repo = await db.get(Repository, task.repo_id)
        installation = await db.get(Installation, repo.installation_id) if repo else None
        if repo is None or installation is None or not installation.active or installation.suspended_at:
            continue
        try:
            broker = factory(int(installation.github_installation_id))
            pull_request = await broker.get_pull_request(repo.full_name, int(number))
            if pull_request is None:
                continue
            if pull_request.get("merged") or pull_request.get("state") == "closed":
                result["ci_verification"] = {**ci, "status": "closed", "checked_at": now.isoformat()}
                run.result_json = result
                await db.commit()
                continue
            head = pull_request.get("head")
            sha = str(head.get("sha") or "") if isinstance(head, dict) else ""
            ref = sha or str(result.get("head") or "")
            snapshot = await broker.get_ci_state(repo.full_name, ref)
            outcome, detail = classify_ci(snapshot, now - (run.finished_at or now))
            if outcome == "pending":
                continue
            posted = True
            try:
                await broker.post_issue_comment(repo.full_name, int(number), comment_for(outcome, detail, sha))
            except Exception as exc:  # noqa: BLE001 - the result is still recorded locally
                posted = False
                logger.warning("Could not comment the CI result on %s#%s: %s", repo.full_name, number, exc)
            result["ci_verification"] = {
                **ci,
                "status": outcome,
                "detail": detail,
                "sha": sha,
                "checked_at": now.isoformat(),
                "comment_posted": posted,
            }
            run.result_json = result
            await db.commit()
            resolved += 1
        except Exception:
            logger.exception("CI follow-up failed for run %s; it will be retried", run.id)
            await db.rollback()
    return resolved
