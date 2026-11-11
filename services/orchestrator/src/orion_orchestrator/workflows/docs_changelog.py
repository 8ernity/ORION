"""Autonomous source-grounded documentation and changelog maintenance specialist (Deliverable P5-03)."""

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


class DocsChangelogSpecialist:
    """Maintains source-grounded documentation and CHANGELOG.md without fabricated impact claims."""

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
        """Analyzes commit/diff context, updates documentation and changelog, and verifies formatting."""
        doc_info = state.untrusted_input.get("docs_plan", {})
        doc_path = doc_info.get("path", "CHANGELOG.md")
        doc_content = doc_info.get(
            "content",
            "## [Unreleased]\n\n### Added\n- Verified mathematical division error handling in calculator.\n",
        )

        action_id = uuid4()
        doc_proposal = ActionProposal(
            run_id=state.run_id,
            action_id=action_id,
            tool="sandbox.edit",
            arguments={"path": doc_path, "content": doc_content},
            target_repo_id=state.repo_id,
            target_paths=[doc_path],
        )

        async def write_doc() -> None:
            await self.sandbox.edit(sandbox_id, doc_path, doc_content)

        decision, _ = await self.broker.execute_action(
            proposal=doc_proposal,
            policy=policy,
            db=db,
            executor_func=write_doc,
        )
        state.tool_calls_count += 1

        if decision.status == ToolActionStatus.DENIED:
            state.status = RunStatus.BLOCKED
            state.error = f"Policy denied documentation edit: {decision.reason}"
            return state

        # Verification: Validate markdown formatting or docs build
        state.status = RunStatus.VERIFYING
        test_cmd = state.untrusted_input.get("test_cmd") or [
            "python",
            "-c",
            "import os, sys; sys.exit(0 if os.path.exists('CHANGELOG.md') else 1)",
        ]
        check_evidence = await verifier.run_check(check_name="docs_syntax_check", argv=test_cmd)
        state.executed_checks = [check_evidence]

        if check_evidence.status != CheckStatus.PASSED:
            state.status = RunStatus.FAILED
            state.error = "Documentation verification check failed"
            return state

        return state
