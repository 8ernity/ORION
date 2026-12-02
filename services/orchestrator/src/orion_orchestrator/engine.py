"""Orchestration engine coordinating specialist nodes and task state machine (Deliverables P2-01, P2-06, P3-01..P3-05)."""

import fnmatch
import hashlib
import json
import logging
import re
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Any
from uuid import UUID, uuid5

from orion_api.auth.crypto import decrypt_token, encrypt_token
from orion_api.config import get_settings
from orion_api.db.models import AuditEvent, Installation, RepoPolicy, Repository, Run, Task, TaskEvent
from orion_contracts.models import CheckStatus, RunStatus, ToolActionStatus, WorkflowType
from orion_contracts.policy import ActionProposal, RepoPolicySpec
from orion_contracts.tasks import CheckEvidence, ExecutionPlan
from orion_policy.broker import ToolBroker
from orion_worker.github_broker import GitHubBroker
from orion_worker.sandbox import SandboxAdapter
from orion_worker.verification import VerificationRunner
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from orion_orchestrator.gateway import ModelGateway
from orion_orchestrator.locking import BranchLockManager
from orion_orchestrator.state import GraphState
from orion_orchestrator.workflows.ci_repair import CIRepairSpecialist
from orion_orchestrator.workflows.common import CI_PENDING_CHECK
from orion_orchestrator.workflows.dependency_update import DependencyUpdateSpecialist
from orion_orchestrator.workflows.finding_repair import repair_finding
from orion_orchestrator.workflows.issue_to_pr import IssueToPRSpecialist
from orion_orchestrator.workflows.pr_review import PRReviewSpecialist

logger = logging.getLogger(__name__)

_DIFF_HEADER_RE = re.compile(r"^diff --git a/(.*?) b/(.*?)$", re.MULTILINE)
_REQUIRED_GITHUB_PERMISSIONS = ("contents", "pull_requests")

def evidence_permits_delivery(checks: list[CheckEvidence]) -> bool:
    """True when every check passed, apart from tests that GitHub Actions will run on the PR.

    The deferred-tests exception only applies in ``github_actions`` mode, and at least one
    other genuine check (the scanner re-scan) must still have passed.
    """
    deferred = get_settings().repair_verification == "github_actions"
    required = [
        c for c in checks if not (deferred and c.name == CI_PENDING_CHECK and c.status == CheckStatus.NOT_RUN)
    ]
    return bool(required) and all(c.status == CheckStatus.PASSED for c in required)


def _path_is_prohibited(path: str, policy: RepoPolicySpec) -> bool:
    """Returns True when a delivery path escapes the repository or is policy-prohibited."""
    normalized = path.replace("\\", "/").lstrip("/")
    if not normalized or normalized.startswith("..") or "/../" in normalized:
        return True
    return any(fnmatch.fnmatch(normalized, pattern) for pattern in policy.prohibited_paths)


def extract_changed_paths(diff_output: str) -> list[str]:
    """Extracts unique repository-relative paths from a staged git diff."""
    seen: set[str] = set()
    ordered: list[str] = []
    for match in _DIFF_HEADER_RE.finditer(diff_output or ""):
        path = match.group(2).strip()
        if path and path not in seen:
            seen.add(path)
            ordered.append(path)
    return ordered


class OrchestrationEngine:
    """Coordinates specialist nodes to execute verified autonomous engineering workflows."""

    def __init__(
        self,
        gateway: ModelGateway,
        broker: ToolBroker,
        sandbox: SandboxAdapter,
        github: GitHubBroker,
        lock_manager: BranchLockManager | None = None,
        delivery_guard: Callable[[], Awaitable[None]] | None = None,
    ) -> None:
        self.gateway = gateway
        self.broker = broker
        self.sandbox = sandbox
        self.github = github
        if lock_manager is None and get_settings().app_env == "production":
            from redis.asyncio import Redis

            lock_manager = BranchLockManager(Redis.from_url(get_settings().redis_url))
        self.lock_manager = lock_manager or BranchLockManager()
        self.delivery_guard = delivery_guard

    async def run_workflow(
        self,
        state: GraphState,
        policy: RepoPolicySpec,
        db: AsyncSession,
        repo_snapshot_path: str = "",
    ) -> GraphState:
        """Executes the coordinator state machine through specialist nodes."""

        # 1. Eligibility Check
        if not policy.enabled and state.workflow_type != WorkflowType.PR_REVIEW:
            state.status = RunStatus.BLOCKED
            state.error = "Repository automation is disabled by policy"
            await self._finalize_run(state, db)
            return state

        # Lookup repo and workspace
        repo_stmt = select(Repository).where(Repository.id == str(state.repo_id))
        r_res = await db.execute(repo_stmt)
        repo_row = r_res.scalar_one_or_none()
        repo_full_name = repo_row.full_name if repo_row else "org/repo"

        # Create Ephemeral Sandbox with a content-addressed runner image.
        sandbox_id = await self.sandbox.create(
            run_id=str(state.run_id),
            image_digest=get_settings().sandbox_image_digest,
            limits={"timeout_s": policy.max_runtime_minutes * 60},
        )

        target_branch: str | None = None

        try:
            # Checkout repository in sandbox. An empty snapshot still initializes a
            # git baseline so the staged diff is authoritative and no-op runs are
            # detectable.
            await self.sandbox.checkout(
                sandbox_id=sandbox_id,
                repo_snapshot_ref=repo_snapshot_path,
                sha=state.base_commit_sha,
            )

            # Special path for PR Review: Read-only, no draft PR delivery
            if state.workflow_type == WorkflowType.PR_REVIEW:
                state.status = RunStatus.REVIEWING
                await self._update_run_status(state, db)

                review_specialist = PRReviewSpecialist(
                    gateway=self.gateway,
                    broker=self.broker,
                    sandbox=self.sandbox,
                    github=self.github,
                )
                state = await review_specialist.execute(
                    state=state,
                    policy=policy,
                    db=db,
                    sandbox_id=sandbox_id,
                    repo_full_name=repo_full_name,
                )
                await self._finalize_run(state, db)
                return state

            # 2. Planner Node
            state.status = RunStatus.PLANNING
            await self._update_run_status(state, db)

            # Check for cancellation before calling model
            if await self._is_cancel_requested(state.task_id, db):
                state.status = RunStatus.CANCELLED
                await self._finalize_run(state, db)
                return state

            plan, telemetry = await self.gateway.complete_structured(
                purpose=f"Plan resolution for {state.workflow_type.value}",
                schema_cls=ExecutionPlan,
                trusted_instructions="You are an autonomous engineering agent. Produce a minimal, verified plan.",
                untrusted_context=[{"base_sha": state.base_commit_sha, "input": state.untrusted_input}],
                run_id=str(state.run_id),
            )
            state.plan = plan
            state.estimated_cost_usd += telemetry.get("estimated_cost_usd", 0.0)

            # 3. Branch Lock Acquisition (P3-05 Concurrency Control)
            target_branch = f"orion/{state.workflow_type.value.lower()}-{str(state.run_id)[:8]}"
            state.target_branch = target_branch

            acquired = await self.lock_manager.acquire_lock(
                repo_id=str(state.repo_id),
                branch_name=target_branch,
                task_id=str(state.task_id),
                run_id=str(state.run_id),
            )
            if not acquired:
                state.status = RunStatus.BLOCKED
                state.error = f"Branch conflict: {target_branch} is leased by another active task"
                await self._finalize_run(state, db)
                return state

            verifier = VerificationRunner(
                sandbox=self.sandbox,
                sandbox_id=sandbox_id,
                db=db,
                workspace_id=repo_row.workspace_id if repo_row else str(state.repo_id),
                repo_id=str(state.repo_id),
                run_id=str(state.run_id),
            )

            # 4. Specialist Execution Node
            if state.workflow_type == WorkflowType.CI_REPAIR:
                ci_specialist = CIRepairSpecialist(
                    gateway=self.gateway,
                    broker=self.broker,
                    sandbox=self.sandbox,
                )
                state = await ci_specialist.execute(state, policy, db, sandbox_id, verifier)

            elif state.workflow_type == WorkflowType.ISSUE_TO_PR:
                issue_specialist = IssueToPRSpecialist(
                    gateway=self.gateway,
                    broker=self.broker,
                    sandbox=self.sandbox,
                )
                state = await issue_specialist.execute(state, policy, db, sandbox_id, verifier)

            elif state.workflow_type == WorkflowType.SECURITY_REMEDIATION and "verified_finding" in state.untrusted_input:
                state = await repair_finding(state, policy, db, self.sandbox, sandbox_id, verifier, self.gateway, self.broker)
            elif state.workflow_type == WorkflowType.DEPENDENCY_UPDATE or (
                state.workflow_type == WorkflowType.SECURITY_REMEDIATION and state.untrusted_input.get("advisory")
            ):
                deps_specialist = DependencyUpdateSpecialist(
                    gateway=self.gateway,
                    broker=self.broker,
                    sandbox=self.sandbox,
                )
                state = await deps_specialist.execute(state, policy, db, sandbox_id, verifier)

            else:
                # No synthetic patch fallback: an unsupported workflow must fail closed
                # rather than committing a placeholder file to a customer repository.
                state.status = RunStatus.BLOCKED
                state.error = (
                    f"UNSUPPORTED_WORKFLOW: No verified specialist is implemented for "
                    f"{state.workflow_type.value}."
                )
                await self._finalize_run(state, db)
                return state

            # Check if specialist terminated with blocked, failed, or cancelled
            if state.status in (RunStatus.BLOCKED, RunStatus.FAILED, RunStatus.CANCELLED):
                await self._finalize_run(state, db)
                return state

            # 4b. Evidence gate: delivery is only permitted when genuine checks passed.
            if not evidence_permits_delivery(state.executed_checks):
                state.status = RunStatus.BLOCKED
                state.error = (
                    "UNVERIFIED_DELIVERY: Refusing to create a pull request without at "
                    "least one genuine passing verification check."
                )
                await self._finalize_run(state, db)
                return state

            # 5. Critic Node
            state.status = RunStatus.REVIEWING
            await self._update_run_status(state, db)
            diff_output = await self.sandbox.diff(sandbox_id)

            if not diff_output.strip():
                state.status = RunStatus.BLOCKED
                state.error = "NO_GENUINE_CHANGES: The sandbox produced no staged changes to deliver."
                await self._finalize_run(state, db)
                return state

            try:
                changed_files, deleted_files = await self._collect_staged_changes(
                    sandbox_id=sandbox_id,
                    diff_output=diff_output,
                    policy=policy,
                )
            except PermissionError as exc:
                state.status = RunStatus.BLOCKED
                state.error = str(exc)
                await self._finalize_run(state, db)
                return state
            if not changed_files and not deleted_files:
                state.status = RunStatus.BLOCKED
                state.error = (
                    "NO_GENUINE_CHANGES: No collectable files were modified or deleted in the sandbox."
                )
                await self._finalize_run(state, db)
                return state
            if len(changed_files) + len(deleted_files) > policy.max_changed_files:
                state.status = RunStatus.BLOCKED
                state.error = (
                    f"CHANGE_BUDGET_EXCEEDED: {len(changed_files) + len(deleted_files)} files "
                    f"exceed policy.max_changed_files={policy.max_changed_files}."
                )
                await self._finalize_run(state, db)
                return state

            return await self._deliver(
                state, policy, db, repo_full_name, changed_files, deleted_files, diff_output
            )

        finally:
            if target_branch:
                await self.lock_manager.release_lock(
                    repo_id=str(state.repo_id),
                    branch_name=target_branch,
                    task_id=str(state.task_id),
                )
            await self.sandbox.destroy(sandbox_id)

    async def _deliver(
        self,
        state: GraphState,
        policy: RepoPolicySpec,
        db: AsyncSession,
        repo_full_name: str,
        changed_files: dict[str, str],
        deleted_files: list[str],
        diff_output: str,
    ) -> GraphState:
        assert state.plan is not None and state.target_branch is not None
        plan = state.plan
        target_branch = state.target_branch
        policy_row = (
            (
                await db.execute(
                    select(RepoPolicy)
                    .where(RepoPolicy.repo_id == str(state.repo_id))
                    .order_by(RepoPolicy.version.desc())
                    .execution_options(populate_existing=True)
                )
            )
            .scalars()
            .first()
        )
        if policy_row:
            policy = RepoPolicySpec.model_validate(policy_row.policy_json)
        finding = state.untrusted_input.get("verified_finding")
        if finding:
            policy.require_approval_for_draft_pr = True
            path = finding["path"]
            if (set(changed_files) != {path} or deleted_files
                or hashlib.sha256(changed_files[path].encode()).hexdigest() != (state.result or {}).get("verified_content_sha256")):
                raise PermissionError("The proposed delivery differs from the verified repair.")
        for path in list(changed_files) + deleted_files:
            if _path_is_prohibited(path, policy) or not any(
                fnmatch.fnmatch(path, p) for p in policy.allowed_paths
            ):
                raise PermissionError(f"PROHIBITED_DELIVERY_PATH: {path}")
        if len(changed_files) + len(deleted_files) > policy.max_changed_files:
            raise PermissionError("CHANGE_BUDGET_EXCEEDED")
        # 6. Deliverer Node
        state.status = RunStatus.DELIVERING
        await self._update_run_status(state, db)

        pr_title = f"[ORION] {plan.objective}"
        if state.workflow_type == WorkflowType.ISSUE_TO_PR:
            issue_num = state.untrusted_input.get("issue", {}).get("number", 1)
            pr_title = f"[ORION] Fix issue #{issue_num}: {plan.objective}"

        # Check if creating Draft PR requires human approval
        pr_proposal = ActionProposal(
            run_id=state.run_id,
            action_id=uuid5(state.run_id, "draft-pr-delivery"),
            tool="pr.create_draft",
            arguments={
                "branch": target_branch,
                "title": pr_title,
                "repo_id": str(state.repo_id),
                "base_commit_sha": state.base_commit_sha,
                **({"base_branch": finding["branch"], "finding_id": finding["finding_id"], "verified_diff": diff_output} if finding else {}),
                "files": {
                    path: hashlib.sha256(content.encode()).hexdigest()
                    for path, content in changed_files.items()
                },
                "deleted_files": sorted(deleted_files),
                "diff_sha256": hashlib.sha256(diff_output.encode()).hexdigest(),
                "checks": [check.model_dump(mode="json") for check in state.executed_checks],
            },
            target_repo_id=state.repo_id,
            target_branch=target_branch,
            target_paths=list(changed_files) + deleted_files,
        )

        async def authorize_delivery() -> Repository:
            if self.delivery_guard:
                await self.delivery_guard()
            if await self._is_cancel_requested(state.task_id, db):
                raise PermissionError("TASK_CANCELLED: Publication is no longer authorized")
            # 1. Revalidate consent, installation status and permissions immediately
            #    before any external GitHub write. Values cached earlier in the run
            #    are never trusted (Finding OR-07, OR-14).
            repo_check_stmt = (
                select(Repository)
                .where(Repository.id == str(state.repo_id))
                .execution_options(populate_existing=True)
            )
            repo_res = await db.execute(repo_check_stmt)
            repo_entity = repo_res.scalar_one_or_none()
            if not repo_entity or not repo_entity.enabled:
                raise PermissionError(
                    f"EMERGENCY_DISABLED: Repository {state.repo_id} was disabled prior to external GitHub delivery."
                )
            if not repo_entity.enable_repair:
                raise PermissionError("REPAIR_NOT_CONSENTED: Repository automation has repair disabled.")
            if not repo_entity.enable_draft_pr:
                raise PermissionError(
                    "DRAFT_PR_NOT_CONSENTED: Repository has not opted in to draft pull requests."
                )
            if finding:
                from orion_api.db.models import VulnerabilityFinding
                from orion_api.services.finding_repair import repair_ineligibility
                from orion_api.services.monitoring import monitoring_allows
                current = await db.get(VulnerabilityFinding, finding["finding_id"], populate_existing=True)
                if (not current or repair_ineligibility(repo_entity, current)
                    or current.commit_sha != state.base_commit_sha or current.branch != finding["branch"]
                    or (repo_entity.allowed_branches_json and not any(fnmatch.fnmatch(current.branch, p) for p in repo_entity.allowed_branches_json))
                    or (finding["automatic"] and (not (repo_entity.monitoring_config_json or {}).get("auto_repair")
                        or not monitoring_allows(repo_entity, current.branch)))):
                    raise PermissionError("The finding, branch, or repository repair consent changed.")
            if not policy.enabled:
                raise PermissionError("POLICY_DISABLED: Repository policy is disabled.")

            inst_stmt = (
                select(Installation)
                .where(Installation.id == repo_entity.installation_id)
                .execution_options(populate_existing=True)
            )
            inst_res = await db.execute(inst_stmt)
            installation = inst_res.scalar_one_or_none()
            if not installation or not installation.active or installation.suspended_at:
                raise PermissionError(
                    "INSTALLATION_INACTIVE: GitHub App installation is missing, suspended, or deleted."
                )
            if finding and (not installation.verified_at or installation.workspace_id != repo_entity.workspace_id):
                raise PermissionError("The repair installation is no longer authorized for the workspace.")
            missing_permissions = [
                permission
                for permission in _REQUIRED_GITHUB_PERMISSIONS
                if str((installation.permissions_json or {}).get(permission, "")).lower() != "write"
            ]
            if missing_permissions:
                raise PermissionError(
                    "INSUFFICIENT_GITHUB_PERMISSIONS: Delivery requires write access to "
                    f"{', '.join(missing_permissions)}."
                )

            if target_branch.lower() == repo_entity.default_branch.lower() or any(
                fnmatch.fnmatch(target_branch.lower(), pattern.lower())
                for pattern in policy.protected_branches
            ):
                raise PermissionError(
                    f"PROTECTED_BRANCH: Refusing to write to protected branch '{target_branch}'."
                )

            return repo_entity

        async def perform_pr_delivery() -> dict[str, Any]:
            repo_entity = await authorize_delivery()
            await self.github.create_task_branch(repo_full_name, target_branch, state.base_commit_sha)

            try:
                await authorize_delivery()
                await self.github.commit_and_push_changes(
                    repo_full_name=repo_full_name,
                    branch_name=target_branch,
                    commit_message=f"[ORION] {plan.objective}",
                    changed_files=changed_files,
                    deleted_files=deleted_files,
                )
            except Exception as exc:
                logger.error("Commit and push via Git API failed: %s", exc)
                raise RuntimeError(f"Commit and push failed: {exc}") from exc

            await authorize_delivery()
            tests_deferred = any(
                c.name == CI_PENDING_CHECK and c.status == CheckStatus.NOT_RUN for c in state.executed_checks
            )
            pr_res = await self.github.create_draft_pr(
                repo_full_name=repo_full_name,
                title=pr_title,
                body=(
                    "Autonomous fix generated with verified checks:\n\n"
                    f"Checks: {', '.join(f'{c.name}={c.status.value}' for c in state.executed_checks)}\n\n"
                    + (
                        "**Repository tests have not been run by ORION.** GitHub Actions will run them "
                        "on this branch. ORION will comment here with the result. Do not merge until "
                        "they pass and you have reviewed the change.\n\n"
                        if tests_deferred
                        else ""
                    )
                    + f"```diff\n{diff_output}\n```"
                ),
                head_branch=target_branch,
                base_branch=finding["branch"] if finding else repo_entity.default_branch,
            )
            if not pr_res:
                raise RuntimeError("create_draft_pr returned empty response")
            # Idempotency reconciliation: never create a duplicate PR.
            if pr_res.get("draft") is not True:
                raise RuntimeError(
                    "NON_DRAFT_PR_REJECTED: GitHub broker did not confirm a draft pull request."
                )
            delivered = dict(pr_res)
            if tests_deferred:
                # Picked up by the CI follow-up job, which reports the Actions result on the PR.
                delivered["ci_verification"] = {"status": "pending", "mode": "github_actions"}
            return delivered

        run_row = await db.get(Run, str(state.run_id))
        if run_row:
            run_row.delivery_checkpoint_encrypted = encrypt_token(
                json.dumps(
                    {
                        "state": state.model_dump(mode="json"),
                        "repo_full_name": repo_full_name,
                        "changed_files": changed_files,
                        "deleted_files": deleted_files,
                        "diff": diff_output,
                    }
                )
            )
            await db.commit()

        try:
            pr_decision, pr_result = await self.broker.execute_action(
                proposal=pr_proposal,
                policy=policy,
                db=db,
                executor_func=perform_pr_delivery,
            )
        except Exception as exc:  # noqa: BLE001 - delivery failures are run state
            logger.error("Draft PR delivery failed: %s", exc)
            state.status = RunStatus.FAILED
            state.error = f"DELIVERY_FAILED: {type(exc).__name__}: {exc}"
            await self._finalize_run(state, db)
            return state
        state.tool_calls_count += 1

        if pr_decision.status == ToolActionStatus.NEEDS_APPROVAL:
            state.status = RunStatus.AWAITING_APPROVAL
            await self._update_run_status(state, db)
            return state

        if pr_decision.status == ToolActionStatus.DENIED:
            state.status = RunStatus.BLOCKED
            state.error = f"Policy denied draft PR delivery: {pr_decision.reason}"
            await self._finalize_run(state, db)
            return state

        if not pr_result:
            state.status = RunStatus.FAILED
            state.error = "Draft PR delivery failed or was aborted."
            await self._finalize_run(state, db)
            return state

        state.result = pr_result

        # 7. Finalizer Node
        state.status = RunStatus.SUCCEEDED
        await self._finalize_run(state, db)
        return state

    async def resume_delivery(self, run: Run, policy: RepoPolicySpec, db: AsyncSession) -> GraphState:
        if RunStatus(run.status).is_terminal:
            raise PermissionError("Terminal runs cannot resume delivery")
        if not run.delivery_checkpoint_encrypted:
            raise ValueError("No verified delivery checkpoint exists")
        checkpoint = json.loads(decrypt_token(run.delivery_checkpoint_encrypted))
        state = GraphState.model_validate(checkpoint["state"])
        if str(state.run_id) != run.id or str(state.task_id) != run.task_id:
            raise PermissionError("Checkpoint does not belong to this run")
        if not evidence_permits_delivery(state.executed_checks):
            raise PermissionError("Checkpoint has no passing verification evidence")
        return await self._deliver(
            state,
            policy,
            db,
            checkpoint["repo_full_name"],
            checkpoint["changed_files"],
            checkpoint["deleted_files"],
            checkpoint["diff"],
        )

    async def _collect_staged_changes(
        self,
        *,
        sandbox_id: str,
        diff_output: str,
        policy: RepoPolicySpec,
    ) -> tuple[dict[str, str], list[str]]:
        """Collects modified/added file contents and deletions from a staged diff.

        Only the sandbox's own staged diff is authoritative. Caller-supplied
        ``changed_files`` and injected patches are deliberately ignored so a model
        or webhook payload cannot smuggle content into an external commit.
        """
        changed_files: dict[str, str] = {}
        deleted_files: list[str] = []
        for path in extract_changed_paths(diff_output):
            if _path_is_prohibited(path, policy):
                raise PermissionError(f"PROHIBITED_DELIVERY_PATH: Refusing to deliver changes to '{path}'.")
            try:
                changed_files[path] = await self.sandbox.collect_artifact(sandbox_id, path)
            except FileNotFoundError:
                # The file no longer exists in the sandbox: this is a genuine deletion.
                deleted_files.append(path)
        return changed_files, deleted_files

    async def _is_cancel_requested(self, task_id: UUID, db: AsyncSession) -> bool:
        stmt = select(Task.status).where(Task.id == str(task_id))
        res = await db.execute(stmt)
        current_status = res.scalar_one_or_none()
        return bool(current_status == RunStatus.CANCELLED.value)

    async def _record_event(
        self,
        state: GraphState,
        db: AsyncSession,
        event_type: str,
        data: dict[str, Any] | None = None,
    ) -> None:
        """Persists an immutable task event for the SSE timeline (no commit)."""
        db.add(
            TaskEvent(
                task_id=str(state.task_id),
                run_id=str(state.run_id),
                event_type=event_type,
                redacted_data_json=data or {},
            )
        )

    async def _update_run_status(self, state: GraphState, db: AsyncSession) -> None:
        checks = [check.model_dump(mode="json") for check in state.executed_checks]
        run_stmt = select(Run).where(Run.id == str(state.run_id))
        res = await db.execute(run_stmt)
        run = res.scalar_one_or_none()
        if run:
            run.status = state.status.value
            run.cost_usd = state.estimated_cost_usd
            run.checks_json = checks
            run.budget_json = {**(run.budget_json or {}), "tool_calls_used": state.tool_calls_count}

        task_stmt = select(Task).where(Task.id == str(state.task_id))
        t_res = await db.execute(task_stmt)
        task = t_res.scalar_one_or_none()
        if task and not RunStatus(task.status).is_terminal:
            task.status = state.status.value
            task.updated_at = datetime.utcnow()

        await self._record_event(
            state,
            db,
            "run.status",
            {"status": state.status.value, "tool_calls": state.tool_calls_count},
        )
        await db.commit()

    async def _finalize_run(self, state: GraphState, db: AsyncSession) -> None:
        now = datetime.utcnow()
        checks = [check.model_dump(mode="json") for check in state.executed_checks]
        run_stmt = select(Run).where(Run.id == str(state.run_id))
        res = await db.execute(run_stmt)
        run = res.scalar_one_or_none()
        if run:
            run.status = state.status.value
            run.finished_at = now
            run.cost_usd = state.estimated_cost_usd
            run.checks_json = checks
            run.result_json = {**(state.result or {}), **({"error": state.error} if state.error else {})}
            run.budget_json = {**(run.budget_json or {}), "tool_calls_used": state.tool_calls_count}

        task_stmt = select(Task).where(Task.id == str(state.task_id))
        t_res = await db.execute(task_stmt)
        task = t_res.scalar_one_or_none()
        if task:
            if task.status == RunStatus.CANCELLED.value:
                state.status = RunStatus.CANCELLED
                if run:
                    run.status = state.status.value
            task.status = state.status.value
            task.updated_at = now

        repo_stmt = select(Repository.workspace_id).where(Repository.id == str(state.repo_id))
        r_res = await db.execute(repo_stmt)
        ws_id = r_res.scalar_one_or_none() or str(state.repo_id)

        # Record audit event
        audit = AuditEvent(
            workspace_id=ws_id,
            repo_id=str(state.repo_id),
            run_id=str(state.run_id),
            actor_type="agent",
            actor_id="orion-kernel",
            action=f"task.{state.status.value.lower()}",
            decision="completed",
            metadata_json={
                "task_id": str(state.task_id),
                "workflow_type": state.workflow_type.value,
                "status": state.status.value,
                "cost_usd": state.estimated_cost_usd,
                "tool_calls": state.tool_calls_count,
                "error": state.error,
            },
            occurred_at=now,
        )
        db.add(audit)
        await self._record_event(
            state,
            db,
            "run.finalized",
            {
                "status": state.status.value,
                "error": state.error,
                "checks": checks,
                "result": state.result or {},
            },
        )
        await db.commit()
