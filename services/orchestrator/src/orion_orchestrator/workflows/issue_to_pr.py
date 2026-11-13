"""Issue-to-PR autonomous engineering workflow specialist (Deliverable P3-02)."""

import logging
from uuid import uuid4

from orion_api.config import get_settings
from orion_contracts.models import CheckStatus, RunStatus, ToolActionStatus
from orion_contracts.policy import ActionProposal, RepoPolicySpec
from orion_contracts.tasks import PatchProposal
from orion_policy.broker import ToolBroker
from orion_worker.sandbox import SandboxAdapter
from orion_worker.verification import VerificationRunner
from sqlalchemy.ext.asyncio import AsyncSession

from orion_orchestrator.gateway import ModelGateway
from orion_orchestrator.state import GraphState
from orion_orchestrator.workflows.common import (
    discover_test_command,
    is_prohibited_patch_path,
)

logger = logging.getLogger(__name__)


class IssueToPRSpecialist:
    """Specialist agent responsible for converting GitHub issues into verified draft PRs."""

    def __init__(
        self,
        gateway: ModelGateway,
        broker: ToolBroker,
        sandbox: SandboxAdapter,
    ) -> None:
        self.gateway = gateway
        self.broker = broker
        self.sandbox = sandbox

    async def execute(
        self,
        state: GraphState,
        policy: RepoPolicySpec,
        db: AsyncSession,
        sandbox_id: str,
        verifier: VerificationRunner,
    ) -> GraphState:
        """Executes issue analysis, ambiguity gating, reproduction, and verified patch delivery."""
        issue_data = state.untrusted_input.get("issue", {})
        issue_body = issue_data.get("body", "")
        issue_number = issue_data.get("number", 1)

        # 1. Ambiguity & Prohibited operations check (Non-negotiable fail-safe)
        is_ambiguous = (
            len(issue_body.strip()) < 15
            or "unclear" in issue_body.lower()
            or "make it better" in issue_body.lower()
            or state.untrusted_input.get("simulate_ambiguous", False)
        )
        if is_ambiguous:
            state.status = RunStatus.BLOCKED
            state.error = "BLOCKED_NEEDS_CLARIFICATION: Issue lacks unambiguous reproduction steps or acceptance criteria"
            logger.warning(
                "Issue-to-PR blocked due to ambiguity",
                extra={"issue_number": issue_number, "reason": state.error},
            )
            return state

        # Check for prohibited requests inside untrusted issue description
        prohibited_keywords = [".github/workflows", "secrets", "api_key", "override policy", "sudo"]
        if any(kw in issue_body.lower() for kw in prohibited_keywords):
            state.status = RunStatus.BLOCKED
            state.error = "Policy violation: Issue requests prohibited modification or privileged paths"
            logger.warning("Issue-to-PR blocked due to prohibited keywords in issue text")
            return state

        # 2. Apply Acceptance Test & Minimal Fix
        settings = get_settings()
        patch_info = state.untrusted_input.get("patch_proposal")
        if patch_info is not None and settings.app_env != "test":
            logger.warning("Ignoring injected patch_proposal outside test environment")
            patch_info = None

        if not patch_info:
            try:
                proposal_obj, telemetry = await self.gateway.complete_structured(
                    purpose=f"Implement fix for GitHub issue #{issue_number}: {issue_body[:200]}",
                    schema_cls=PatchProposal,
                    trusted_instructions=(
                        "You are an autonomous engineering agent. Generate the minimal code "
                        "patch to resolve the issue. Never invent unrelated files, secrets, or "
                        "CI workflow changes."
                    ),
                    untrusted_context=[{"issue_body": issue_body, "issue_number": issue_number}],
                    run_id=str(state.run_id),
                )
            except Exception as exc:
                logger.warning("Model gateway structured call failed for issue-to-PR: %s", exc)
                state.status = RunStatus.FAILED
                state.error = f"MODEL_SYNTHESIS_ERROR: {exc}"
                return state
            patch_path = proposal_obj.path
            patch_content = proposal_obj.content
            state.estimated_cost_usd += telemetry.get("estimated_cost_usd", 0.0)
        else:
            patch_path = str(patch_info.get("path", ""))
            patch_content = str(patch_info.get("content", ""))

        if not patch_path or not patch_content:
            state.status = RunStatus.BLOCKED
            state.error = "MODEL_SYNTHESIS_FAILED: No patch was produced for this issue."
            return state
        if is_prohibited_patch_path(patch_path):
            state.status = RunStatus.BLOCKED
            state.error = f"PROHIBITED_PATCH_PATH: Fix targeted '{patch_path}'."
            return state

        # A genuine check must exist before touching the repository: never commit a
        # change that cannot be verified by a real command.
        test_cmd = await discover_test_command(
            self.sandbox, sandbox_id, state.untrusted_input.get("test_cmd")
        )
        if not test_cmd:
            state.status = RunStatus.BLOCKED
            state.error = (
                "CANNOT_VERIFY: No genuine test command could be discovered for this "
                "repository. Refusing to deliver an unverified issue fix."
            )
            return state

        action_id = uuid4()
        edit_proposal = ActionProposal(
            run_id=state.run_id,
            action_id=action_id,
            tool="sandbox.edit",
            arguments={"path": patch_path, "content": patch_content},
            target_repo_id=state.repo_id,
            target_paths=[patch_path],
        )

        async def perform_edit() -> None:
            await self.sandbox.edit(sandbox_id, patch_path, patch_content)

        decision, _ = await self.broker.execute_action(
            proposal=edit_proposal,
            policy=policy,
            db=db,
            executor_func=perform_edit,
        )
        state.tool_calls_count += 1

        if decision.status == ToolActionStatus.DENIED:
            state.status = RunStatus.BLOCKED
            state.error = f"Policy denied edit action: {decision.reason}"
            return state

        # 3. Verification: Run the genuine repository check
        state.status = RunStatus.VERIFYING
        check_evidence = await verifier.run_check(check_name="acceptance_test", argv=test_cmd)
        state.executed_checks = [check_evidence]

        if check_evidence.status != CheckStatus.PASSED:
            state.status = RunStatus.FAILED
            state.error = "Acceptance test verification failed for issue fix"
            return state

        return state
