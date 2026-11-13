"""CI failure-to-PR autonomous repair workflow specialist.

The workflow is deliberately evidence-driven:

1. reproduction command must be discovered from the checked-out repository or
   supplied by the ingestion path;
2. the failing command must actually fail before a repair is attempted;
3. the model receives the real reproduction stderr/stdout and GitHub failure
   context;
4. the repaired tree must pass the same command before delivery proceeds.

No synthetic "calculator" patch, no no-op compilation fallback, and no injected
patch outside the test environment.
"""

import logging
from uuid import UUID, uuid4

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


class CIRepairSpecialist:
    """Specialist agent responsible for reproducing CI failures and verifying fixes."""

    def __init__(
        self,
        gateway: ModelGateway,
        broker: ToolBroker,
        sandbox: SandboxAdapter,
    ) -> None:
        self.gateway = gateway
        self.broker = broker
        self.sandbox = sandbox

    async def discover_test_command(
        self, sandbox_id: str, supplied: object
    ) -> list[str]:
        """Discovers a genuine verification command from the checked-out repository."""
        return await discover_test_command(self.sandbox, sandbox_id, supplied)

    async def execute(
        self,
        state: GraphState,
        policy: RepoPolicySpec,
        db: AsyncSession,
        sandbox_id: str,
        verifier: VerificationRunner,
    ) -> GraphState:
        """Runs the bounded reproduce -> repair -> verify cycle."""
        logger.info(
            "Starting CI_REPAIR execution cycle",
            extra={"task_id": str(state.task_id), "run_id": str(state.run_id)},
        )

        settings = get_settings()
        failure_context = state.untrusted_input.get("failure_context") or {}
        check_name = str(
            state.untrusted_input.get("check_name")
            or failure_context.get("workflow_name")
            or "ci_check"
        )
        test_cmd = await self.discover_test_command(
            sandbox_id, state.untrusted_input.get("test_cmd")
        )

        if not test_cmd:
            state.status = RunStatus.BLOCKED
            state.error = (
                "CANNOT_REPRODUCE: No verified test command could be discovered for the "
                "failing CI check. ORION will not guess a command or fabricate a result."
            )
            return state

        # 1. Reproduce the failure before attempting any repair.
        reproduction = await self.sandbox.exec(sandbox_id, argv=test_cmd)
        reproduction_output = (
            f"=== STDOUT ===\n{reproduction.get('stdout', '')}\n"
            f"=== STDERR ===\n{reproduction.get('stderr', '')}"
        )
        logger.info(
            "CI failure reproduction result",
            extra={
                "exit_code": reproduction["exit_code"],
                "timed_out": reproduction["timed_out"],
            },
        )

        if reproduction.get("timed_out"):
            state.status = RunStatus.BLOCKED
            state.error = "CANNOT_REPRODUCE: Reproduction command timed out in the sandbox."
            return state

        if reproduction.get("exit_code") == 0:
            state.status = RunStatus.BLOCKED
            state.error = (
                "CANNOT_REPRODUCE: The configured check passed on the exact failing commit. "
                "Refusing to modify code without a reproducible failure."
            )
            return state

        supplied_patch = state.untrusted_input.get("patch_proposal")
        if supplied_patch is not None and settings.app_env != "test":
            logger.warning("Ignoring injected patch_proposal outside test environment")
            supplied_patch = None

        max_cycles = min(
            state.plan.max_repair_cycles if state.plan else 3,
            policy.max_repair_cycles,
        )
        all_passed = False

        for cycle in range(max_cycles):
            state.repair_cycles = cycle + 1
            state.status = RunStatus.EXECUTING

            repair_patch = supplied_patch
            supplied_patch = None  # consume once; later cycles must re-diagnose

            if repair_patch:
                patch_path = str(repair_patch.get("path", ""))
                patch_content = str(repair_patch.get("content", ""))
            else:
                try:
                    proposal_obj, telemetry = await self.gateway.complete_structured(
                        purpose=(
                            f"Synthesize repair patch for CI check {check_name} failure "
                            f"in cycle {cycle + 1}"
                        ),
                        schema_cls=PatchProposal,
                        trusted_instructions=(
                            "You are an autonomous CI repair agent. Diagnose the observed "
                            "failure and output a minimal fix. Never edit CI workflow files, "
                            "secrets, or protected configuration."
                        ),
                        untrusted_context=[
                            {
                                "check_name": check_name,
                                "command": test_cmd,
                                "exit_code": reproduction.get("exit_code"),
                                "reproduction_output": reproduction_output[-12000:],
                                "github_failure_context": failure_context,
                                "previous_checks": [
                                    {
                                        "name": check.name,
                                        "status": check.status.value,
                                        "reason": check.reason,
                                    }
                                    for check in state.executed_checks
                                ],
                            }
                        ],
                        run_id=str(state.run_id),
                    )
                    state.estimated_cost_usd += telemetry.get("estimated_cost_usd", 0.0)
                    patch_path = proposal_obj.path
                    patch_content = proposal_obj.content
                except Exception as exc:
                    logger.warning("Model gateway structured call failed in CI repair: %s", exc)
                    state.status = RunStatus.FAILED
                    state.error = f"MODEL_SYNTHESIS_ERROR: {exc}"
                    return state

            if not patch_path or patch_content is None or patch_content == "":
                state.status = RunStatus.BLOCKED
                state.error = (
                    "MODEL_SYNTHESIS_FAILED: Model proposal returned empty patch path or content."
                )
                return state
            if is_prohibited_patch_path(patch_path):
                state.status = RunStatus.BLOCKED
                state.error = f"PROHIBITED_PATCH_PATH: Repair targeted '{patch_path}'."
                return state

            action_id = UUID(str(uuid4()))
            edit_proposal = ActionProposal(
                run_id=state.run_id,
                action_id=action_id,
                tool="sandbox.edit",
                arguments={"path": patch_path, "content": patch_content},
                target_repo_id=state.repo_id,
                target_paths=[patch_path],
            )

            target_p = patch_path
            target_c = patch_content

            async def perform_edit(p: str = target_p, c: str = target_c) -> None:
                await self.sandbox.edit(sandbox_id, p, c)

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

            # 3. Verify with the same command that reproduced the failure.
            state.status = RunStatus.VERIFYING
            check_evidence = await verifier.run_check(check_name=check_name, argv=test_cmd)
            state.executed_checks = [check_evidence]

            if check_evidence.status == CheckStatus.PASSED:
                all_passed = True
                logger.info(
                    "CI failure successfully resolved and verified",
                    extra={"cycle": cycle + 1, "check": check_name},
                )
                break

            # Feed the new failure back into the next diagnosis cycle.
            try:
                artifact = await self.sandbox.collect_artifact(
                    sandbox_id, patch_path
                )  # confirm edit persists
                logger.debug("Patch %s persisted (%s bytes)", patch_path, len(artifact))
            except Exception:
                pass

        if not all_passed:
            state.status = RunStatus.FAILED
            state.error = "Required verification checks failed after exhausting repair cycles"
            return state

        return state
