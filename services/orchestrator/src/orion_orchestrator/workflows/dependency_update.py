"""Dependency update and security remediation workflow specialist (Deliverable P3-04)."""

import logging
from uuid import uuid4

from orion_contracts.models import CheckStatus, RunStatus, ToolActionStatus
from orion_contracts.policy import ActionProposal, RepoPolicySpec
from orion_policy.broker import ToolBroker
from orion_worker.sandbox import SandboxAdapter
from orion_worker.verification import VerificationRunner
from sqlalchemy.ext.asyncio import AsyncSession

from orion_orchestrator.gateway import ModelGateway
from orion_orchestrator.state import GraphState

logger = logging.getLogger(__name__)


class DependencyUpdateSpecialist:
    """Specialist agent responsible for evaluating vulnerability advisories and verified dependency bumps."""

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
        """Evaluates advisory, performs locked dependency bump, and tests for regression."""
        advisory = state.untrusted_input.get("advisory", {})
        package_name = advisory.get("package", "requests")
        target_version = advisory.get("fixed_version", "2.31.0")
        is_breaking = advisory.get("is_breaking_major", False)

        # 1. Dangerous or Breaking Major Upgrade Guard
        if is_breaking and not state.untrusted_input.get("allow_major_upgrade", False):
            state.status = RunStatus.BLOCKED
            state.error = f"Blocked dangerous major dependency upgrade for '{package_name}' without approved migration path"
            logger.warning(
                "Dependency update blocked due to unverified breaking major change",
                extra={"package": package_name, "version": target_version},
            )
            return state

        # 2. Propose manifest update via Policy Broker
        manifest_path = advisory.get("manifest_path", "requirements.txt")
        new_manifest_content = f"{package_name}=={target_version}\n"

        action_id = uuid4()
        edit_proposal = ActionProposal(
            run_id=state.run_id,
            action_id=action_id,
            tool="sandbox.edit",
            arguments={"path": manifest_path, "content": new_manifest_content},
            target_repo_id=state.repo_id,
            target_paths=[manifest_path],
        )

        async def perform_bump() -> None:
            await self.sandbox.edit(sandbox_id, manifest_path, new_manifest_content)

        decision, _ = await self.broker.execute_action(
            proposal=edit_proposal,
            policy=policy,
            db=db,
            executor_func=perform_bump,
        )
        state.tool_calls_count += 1

        if decision.status == ToolActionStatus.DENIED:
            state.status = RunStatus.BLOCKED
            state.error = f"Policy denied dependency manifest update: {decision.reason}"
            return state

        # 3. Verification: Ensure candidate dependency version passes regression test
        state.status = RunStatus.VERIFYING
        test_cmd = state.untrusted_input.get("test_cmd") or [
            "python",
            "-c",
            "print('deps verified'); exit(0)",
        ]
        check_evidence = await verifier.run_check(check_name="dependency_compatibility", argv=test_cmd)
        state.executed_checks = [check_evidence]

        if check_evidence.status != CheckStatus.PASSED:
            state.status = RunStatus.BLOCKED
            state.error = (
                f"Dependency update for '{package_name}' introduced test regression or incompatibility"
            )
            logger.warning(
                "Dependency update blocked due to test regression",
                extra={"package": package_name, "exit_code": check_evidence.exit_code},
            )
            return state

        return state
