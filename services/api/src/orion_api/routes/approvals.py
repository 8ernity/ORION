"""Human approval endpoints for exact-action review gates."""

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from orion_api.auth.dependencies import get_current_user
from orion_api.db.models import Approval, User
from orion_api.db.session import get_db
from orion_contracts.models import ApprovalStatus, RiskClass
from orion_contracts.policy import ApprovalRequest
from pydantic import BaseModel
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/api/v1/approvals", tags=["approvals"])


class ApprovalDecisionRequest(BaseModel):
    decision: str  # "approved" or "rejected"
    argument_hash: str | None = None
    reason: str | None = None


@router.get("", response_model=list[ApprovalRequest])
async def list_pending_approvals(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ApprovalRequest]:
    """Lists pending human approval requests."""
    stmt = (
        select(Approval)
        .where(Approval.status == ApprovalStatus.PENDING.value)
        .order_by(desc(Approval.expires_at))
    )
    result = await db.execute(stmt)
    records = result.scalars().all()

    items = []
    for a in records:
        items.append(
            ApprovalRequest(
                id=UUID(a.id),
                run_id=UUID(a.run_id),
                action_id=UUID(a.action_id),
                argument_hash=a.argument_hash,
                proposed_tool="",
                arguments={},
                risk_class=RiskClass.R2_EXTERNAL_REVERSIBLE,
                required_role=a.required_role,
                status=ApprovalStatus(a.status),
                reason="Human approval required",
                expires_at=a.expires_at,
                decided_by=a.decided_by,
                decided_at=a.decided_at,
            )
        )
    return items


@router.post("/{approval_id}/decision", response_model=ApprovalRequest)
async def submit_approval_decision(
    approval_id: UUID,
    decision_req: ApprovalDecisionRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ApprovalRequest:
    """Submits approve or reject decision for an exact action approval request."""
    stmt = select(Approval).where(Approval.id == str(approval_id))
    result = await db.execute(stmt)
    approval = result.scalar_one_or_none()

    if not approval:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Approval request not found")

    if approval.status != ApprovalStatus.PENDING.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Approval request is already {approval.status}",
        )

    if datetime.utcnow() > approval.expires_at:
        approval.status = ApprovalStatus.EXPIRED.value
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="Approval request has expired and cannot be approved",
        )

    if decision_req.argument_hash and decision_req.argument_hash != approval.argument_hash:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Argument hash mismatch: proposed arguments have changed.",
        )

    if decision_req.decision == "approved":
        approval.status = ApprovalStatus.APPROVED.value
    elif decision_req.decision == "rejected":
        approval.status = ApprovalStatus.REJECTED.value
    else:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Decision must be 'approved' or 'rejected'",
        )

    approval.decided_at = datetime.utcnow()
    approval.decided_by = current_user.id
    await db.commit()

    return ApprovalRequest(
        id=UUID(approval.id),
        run_id=UUID(approval.run_id),
        action_id=UUID(approval.action_id),
        argument_hash=approval.argument_hash,
        proposed_tool="",
        arguments={},
        risk_class=RiskClass.R2_EXTERNAL_REVERSIBLE,
        required_role=approval.required_role,
        status=ApprovalStatus(approval.status),
        reason=decision_req.reason or "Decision recorded",
        expires_at=approval.expires_at,
        decided_by=approval.decided_by,
        decided_at=approval.decided_at,
    )
