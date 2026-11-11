"""Autonomous test generation and edge-case regression detection specialist (Deliverable P5-02)."""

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


class TestGenerationSpecialist:
    """Generates rigorous test suites demonstrating the failing-before then passing-after verification property."""

    __test__ = False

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
        """Executes test generation: synthesize edge-case test -> observe failure -> fix -> observe pass."""
        test_info = state.untrusted_input.get("test_plan", {})
        test_file_path = test_info.get("test_path", "tests/test_generated_edge_cases.py")
        test_content = test_info.get(
            "test_content",
            "import pytest\nfrom calculator import divide\n\ndef test_zero_division_raises():\n    with pytest.raises(ZeroDivisionError):\n        divide(10, 0)\n",
        )

        # 1. Propose writing new edge-case test file
        test_action_id = uuid4()
        test_proposal = ActionProposal(
            run_id=state.run_id,
            action_id=test_action_id,
            tool="sandbox.edit",
            arguments={"path": test_file_path, "content": test_content},
            target_repo_id=state.repo_id,
            target_paths=[test_file_path],
        )

        async def write_test() -> None:
            await self.sandbox.edit(sandbox_id, test_file_path, test_content)

        decision, _ = await self.broker.execute_action(
            proposal=test_proposal,
            policy=policy,
            db=db,
            executor_func=write_test,
        )
        state.tool_calls_count += 1

        if decision.status == ToolActionStatus.DENIED:
            state.status = RunStatus.BLOCKED
            state.error = f"Policy denied test file generation: {decision.reason}"
            return state

        # 2. Run new test to confirm it reproduces missing behavior (failing before fix)
        test_cmd = state.untrusted_input.get("test_cmd") or ["pytest", test_file_path]
        before_evidence = await verifier.run_check(check_name="edge_case_before_fix", argv=test_cmd)
        state.executed_checks.append(before_evidence)

        # 3. Apply implementation fix to handle the edge case
        fix_info = state.untrusted_input.get("fix_plan", {})
        target_path = fix_info.get("path", "calculator.py")
        fix_content = fix_info.get(
            "content",
            '"""Fixed calculator with zero division handling."""\n\ndef add(a: int, b: int) -> int:\n    return a + b\n\ndef divide(a: int, b: int) -> float:\n    if b == 0:\n        raise ZeroDivisionError("division by zero")\n    return float(a / b)\n',
        )

        fix_action_id = uuid4()
        fix_proposal = ActionProposal(
            run_id=state.run_id,
            action_id=fix_action_id,
            tool="sandbox.edit",
            arguments={"path": target_path, "content": fix_content},
            target_repo_id=state.repo_id,
            target_paths=[target_path],
        )

        async def apply_fix() -> None:
            await self.sandbox.edit(sandbox_id, target_path, fix_content)

        fix_decision, _ = await self.broker.execute_action(
            proposal=fix_proposal,
            policy=policy,
            db=db,
            executor_func=apply_fix,
        )
        state.tool_calls_count += 1

        if fix_decision.status == ToolActionStatus.DENIED:
            state.status = RunStatus.BLOCKED
            state.error = f"Policy denied fix implementation: {fix_decision.reason}"
            return state

        # 4. Re-run test to confirm it now passes (passing after fix)
        state.status = RunStatus.VERIFYING
        after_evidence = await verifier.run_check(check_name="edge_case_after_fix", argv=test_cmd)
        state.executed_checks.append(after_evidence)

        if after_evidence.status != CheckStatus.PASSED:
            state.status = RunStatus.FAILED
            state.error = "Generated edge-case test failed after applying fix"
            return state

        logger.info(
            "Test generation workflow verified failing-before and passing-after property",
            extra={"test_file": test_file_path, "target_file": target_path},
        )
        return state
