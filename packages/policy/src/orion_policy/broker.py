"""Deterministic tool execution broker backed by the action ledger (Deliverable P2-04)."""

import logging
from typing import Any
from uuid import UUID, uuid4

from orion_api.db.models import Approval, ToolAction
from orion_contracts.models import ApprovalStatus, RiskClass, ToolActionStatus
from orion_contracts.policy import (
    ActionProposal,
    ApprovalRequest,
    PolicyDecision,
    RepoPolicySpec,
    compute_argument_hash,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from orion_policy.evaluator import PolicyEvaluator

logger = logging.getLogger(__name__)


class ToolBroker:
    """Brokers all side-effecting and inspection actions through deterministic policy checks and action ledgers."""

    def __init__(self, evaluator: PolicyEvaluator | None = None) -> None:
        self.evaluator = evaluator or PolicyEvaluator()

    async def execute_action(
        self,
        proposal: ActionProposal,
        policy: RepoPolicySpec,
        db: AsyncSession,
        executor_func: Any = None,
    ) -> tuple[PolicyDecision, Any]:
        """Evaluates policy, checks the action ledger, executes allowed tool, and persists outcomes."""
        arg_hash = compute_argument_hash(proposal.arguments)
        if proposal.argument_hash != arg_hash:
            return self.evaluator.evaluate(proposal, policy), None

        # 1. Check Action Ledger for prior completed execution (Idempotency Replay Prevention)
        ledger_stmt = select(ToolAction).where(
            ToolAction.run_id == str(proposal.run_id),
            ToolAction.action_id == str(proposal.action_id),
            ToolAction.argument_hash == arg_hash,
        )
        ledger_res = await db.execute(ledger_stmt)
        existing_action = ledger_res.scalar_one_or_none()

        if existing_action and existing_action.status == ToolActionStatus.SUCCEEDED.value:
            logger.info(
                "Action already succeeded in ledger; skipping execution replay",
                extra={"action_id": str(proposal.action_id), "hash": arg_hash},
            )
            return (
                PolicyDecision(
                    status=ToolActionStatus.SUCCEEDED,
                    risk_class=RiskClass(existing_action.risk_class),
                    reason="Cached success from action ledger",
                    argument_hash=arg_hash,
                ),
                None,
            )

        # 2. Check for active human approval if required
        approval_stmt = select(Approval).where(
            Approval.run_id == str(proposal.run_id),
            Approval.action_id == str(proposal.action_id),
            Approval.argument_hash == arg_hash,
        )
        apprv_res = await db.execute(approval_stmt)
        approval_row = apprv_res.scalar_one_or_none()

        approved_req: ApprovalRequest | None = None
        if approval_row:
            approved_req = ApprovalRequest(
                id=UUID(str(approval_row.id)),
                run_id=UUID(str(approval_row.run_id)),
                action_id=UUID(str(approval_row.action_id)),
                argument_hash=approval_row.argument_hash,
                proposed_tool=proposal.tool,
                arguments=proposal.arguments,
                risk_class=RiskClass.R2_EXTERNAL_REVERSIBLE,
                required_role=approval_row.required_role,
                status=ApprovalStatus(approval_row.status),
                reason="Pre-existing approval check",
                expires_at=approval_row.expires_at,
            )

        # 3. Policy Evaluation
        decision = self.evaluator.evaluate(proposal, policy, approved_request=approved_req)

        # Record action in ledger
        target_action = existing_action
        if not target_action:
            target_action = ToolAction(
                id=str(uuid4()),
                run_id=str(proposal.run_id),
                action_id=str(proposal.action_id),
                tool=proposal.tool,
                argument_hash=arg_hash,
                proposal_json=proposal.model_dump(mode="json"),
                risk_class=decision.risk_class.value,
                policy_decision=decision.status.value,
                status=decision.status.value,
            )
            db.add(target_action)
            await db.commit()

        # If Denied, stop immediately
        if decision.status == ToolActionStatus.DENIED:
            logger.warning(
                "Tool action denied by policy broker",
                extra={"tool": proposal.tool, "reason": decision.reason},
            )
            return decision, None

        # If Needs Approval, persist pending approval request
        if decision.status == ToolActionStatus.NEEDS_APPROVAL:
            if not approval_row:
                from datetime import datetime, timedelta

                new_approval = Approval(
                    id=str(uuid4()),
                    run_id=str(proposal.run_id),
                    action_id=str(proposal.action_id),
                    argument_hash=arg_hash,
                    required_role=decision.required_role or "maintainer",
                    status=ApprovalStatus.PENDING.value,
                    expires_at=datetime.utcnow() + timedelta(hours=24),
                )
                db.add(new_approval)
                await db.commit()

            return decision, None

        # If Allowed, execute through executor_func
        tool_result = None
        if executor_func:
            try:
                tool_result = await executor_func()
                # Mark as succeeded in ledger
                if target_action:
                    target_action.status = ToolActionStatus.SUCCEEDED.value
                await db.commit()
            except Exception as e:
                logger.error("Execution failed during tool invocation", exc_info=True)
                if target_action:
                    target_action.status = ToolActionStatus.FAILED.value
                await db.commit()
                raise e

        return decision, tool_result
