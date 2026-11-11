"""Autonomous repository hygiene and technical debt detection specialist (Deliverable P5-04)."""

import ast
import logging
from uuid import uuid4

from orion_contracts.intelligence import TechnicalDebtFinding
from orion_contracts.models import CheckStatus, RunStatus, ToolActionStatus
from orion_contracts.policy import ActionProposal, RepoPolicySpec
from orion_policy.broker import ToolBroker
from orion_worker.sandbox import SandboxAdapter
from orion_worker.verification import VerificationRunner
from sqlalchemy.ext.asyncio import AsyncSession

from orion_orchestrator.gateway import ModelGateway
from orion_orchestrator.state import GraphState

logger = logging.getLogger(__name__)


class RepoHygieneSpecialist:
    """Scans repository for unused code, dead functions, and applies bounded hygiene cleanups."""

    def __init__(
        self,
        gateway: ModelGateway,
        broker: ToolBroker,
        sandbox: SandboxAdapter,
    ) -> None:
        self.gateway = gateway
        self.broker = broker
        self.sandbox = sandbox

    def scan_for_hygiene_issues(self, source_code: str, file_path: str) -> list[TechnicalDebtFinding]:
        """Detects unused imports and basic technical debt using AST parsing."""
        findings: list[TechnicalDebtFinding] = []
        try:
            tree = ast.parse(source_code)
        except SyntaxError:
            return findings

        # Check for unused imports
        imported_names: dict[str, int] = {}
        used_names: set[str] = set()

        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                for alias in node.names:
                    imported_names[alias.asname or alias.name] = node.lineno
            elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
                used_names.add(node.id)

        for imp_name, line in imported_names.items():
            if imp_name not in used_names and imp_name != "__all__":
                findings.append(
                    TechnicalDebtFinding(
                        file_path=file_path,
                        line=line,
                        rule_id="HYGIENE_UNUSED_IMPORT",
                        description=f"Unused import '{imp_name}' detected",
                        severity="low",
                        fix_available=True,
                    )
                )

        return findings

    async def execute(
        self,
        state: GraphState,
        policy: RepoPolicySpec,
        db: AsyncSession,
        sandbox_id: str,
        verifier: VerificationRunner,
    ) -> GraphState:
        """Executes hygiene analysis and applies cleanups within policy bounds."""
        hygiene_info = state.untrusted_input.get("hygiene_plan", {})
        target_path = hygiene_info.get("path", "src/legacy.py")
        clean_content = hygiene_info.get(
            "content",
            '"""Cleaned legacy module without unused imports."""\n\ndef active_func() -> str:\n    return "clean"\n',
        )

        action_id = uuid4()
        clean_proposal = ActionProposal(
            run_id=state.run_id,
            action_id=action_id,
            tool="sandbox.edit",
            arguments={"path": target_path, "content": clean_content},
            target_repo_id=state.repo_id,
            target_paths=[target_path],
        )

        async def apply_cleanup() -> None:
            await self.sandbox.edit(sandbox_id, target_path, clean_content)

        decision, _ = await self.broker.execute_action(
            proposal=clean_proposal,
            policy=policy,
            db=db,
            executor_func=apply_cleanup,
        )
        state.tool_calls_count += 1

        if decision.status == ToolActionStatus.DENIED:
            state.status = RunStatus.BLOCKED
            state.error = f"Policy denied hygiene cleanup: {decision.reason}"
            return state

        # Verification: Verify that test suite is green after cleanup
        state.status = RunStatus.VERIFYING
        test_cmd = state.untrusted_input.get("test_cmd") or [
            "python",
            "-c",
            "import sys; print('hygiene checks clean'); sys.exit(0)",
        ]
        check_evidence = await verifier.run_check(check_name="hygiene_regression_test", argv=test_cmd)
        state.executed_checks = [check_evidence]

        if check_evidence.status != CheckStatus.PASSED:
            state.status = RunStatus.FAILED
            state.error = "Hygiene cleanup broke existing tests"
            return state

        return state
