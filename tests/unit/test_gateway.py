"""Unit tests for Model Gateway, structured validation, and spend limits (Deliverable P2-02)."""

import pytest
from orion_contracts.tasks import ExecutionPlan
from orion_orchestrator.gateway import BudgetExhaustedError, MockModelGateway


@pytest.mark.asyncio
async def test_gateway_produces_structured_plan() -> None:
    """Gateway returns typed ExecutionPlan instance and telemetry."""
    gateway = MockModelGateway(cost_per_call=0.10, max_budget_usd=1.0)
    plan, telemetry = await gateway.complete_structured(
        purpose="Fix failing pytest",
        schema_cls=ExecutionPlan,
        trusted_instructions="Create plan",
        untrusted_context=[{"issue": "bug"}],
        run_id="run-1",
    )

    assert isinstance(plan, ExecutionPlan)
    assert plan.target_output == "draft_pull_request"
    assert telemetry["estimated_cost_usd"] == 0.10
    assert gateway.total_spent["run-1"] == 0.10


@pytest.mark.asyncio
async def test_gateway_enforces_budget_cap() -> None:
    """Gateway raises BudgetExhaustedError when spend exceeds limit."""
    gateway = MockModelGateway(cost_per_call=0.60, max_budget_usd=1.00)

    # First call: $0.60 (under $1.00)
    await gateway.complete_structured(
        purpose="Plan",
        schema_cls=ExecutionPlan,
        trusted_instructions="Inst",
        untrusted_context=[],
        run_id="run-budget",
    )

    # Second call: $0.60 + $0.60 = $1.20 (> $1.00) -> raises
    with pytest.raises(BudgetExhaustedError) as exc_info:
        await gateway.complete_structured(
            purpose="Refine",
            schema_cls=ExecutionPlan,
            trusted_instructions="Inst",
            untrusted_context=[],
            run_id="run-budget",
        )
    assert "exceeded model spend budget" in str(exc_info.value)
