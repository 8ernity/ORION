"""Security intelligence and continuous monitoring endpoints."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from orion_api.auth.crypto import decrypt_token
from orion_api.auth.dependencies import (
    get_current_user,
    get_user_workspace_ids,
    verify_workspace_access,
)
from orion_api.db.models import Approval, Repository, SecurityScan, User, VulnerabilityFinding
from orion_api.db.session import get_db
from orion_api.services.finding_repair import queue_finding_repair
from orion_api.services.security_service import get_security_service
from orion_contracts.models import ApprovalStatus, UserRole
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

router = APIRouter(tags=["security"])


# ---------------------------------------------------------------------------
# Request & Response Models
# ---------------------------------------------------------------------------


class FindingResponse(BaseModel):
    id: str
    repo_id: str
    workspace_id: str
    scan_id: str | None
    commit_sha: str
    branch: str
    category: str
    scanner: str
    fingerprint: str
    cwe: str | None
    cve: str | None
    title: str
    description: str
    severity: str
    confidence: str
    file_path: str
    line_start: int | None
    line_end: int | None
    sanitized_evidence: str
    remediation_guidance: str
    ai_explanation: str | None
    ai_proposed_patch: str | None
    status: str
    first_seen_at: str
    last_seen_at: str
    github_alert_id: str | None
    github_alert_url: str | None


class ScanResponse(BaseModel):
    id: str
    repo_id: str
    commit_sha: str
    branch: str
    scan_type: str
    status: str
    scanners_executed: list[Any] | None
    findings_count: int
    critical_count: int
    high_count: int
    medium_count: int
    low_count: int
    duration_seconds: float
    error_message: str | None
    created_at: str
    completed_at: str | None


class UpdateFindingStatusRequest(BaseModel):
    status: str = Field(description="open, investigating, resolved, dismissed, false_positive")


class MonitoringEnrollmentRequest(BaseModel):
    auto_repair: bool = False
    enabled: bool
    scan_frequency: Literal["push", "hourly", "daily", "weekly"] = "hourly"
    monitored_branches: list[str] = Field(default_factory=lambda: ["main"], min_length=1, max_length=20)
    active_scanners: list[Literal["sast", "sca", "secrets", "workflows"]] = Field(default=["sast", "sca", "secrets", "workflows"], min_length=1)


class RemediationProposalResponse(BaseModel):
    run_id: str
    status: str
    error: str | None = None
    finding_id: str
    title: str
    severity: str
    affected_file: str
    root_cause_explanation: str
    candidate_patch: str
    approval_required: bool = True
    approval_id: str | None = None
    verification_passed: bool = False


class MonitoringHealth(BaseModel):
    operational: bool
    message: str
    broker_ready: bool
    worker_ready: bool
    scheduler_ready: bool
    repair_runner_message: str | None = None
    github_writes_enabled: bool | None = None


@router.get("/api/v1/security/monitoring/status", response_model=MonitoringHealth)
async def get_monitoring_status(user: User = Depends(get_current_user)) -> dict[str, object]:
    from orion_api.services.monitoring import monitoring_health
    return await asyncio.to_thread(monitoring_health)


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.get("/api/v1/security/overview")
async def get_security_overview(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Returns global vulnerability counts and scan status across user workspaces."""
    workspace_ids = await get_user_workspace_ids(user.id, db)
    if not workspace_ids:
        return {
            "total_open_findings": 0,
            "critical_count": 0,
            "high_count": 0,
            "medium_count": 0,
            "low_count": 0,
            "recent_scans": [],
        }

    service = get_security_service()
    return dict(await service.get_overview(db, list(workspace_ids)))


@router.get("/api/v1/repos/{repo_id}/security/overview")
async def get_repo_security_overview(
    repo_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Returns security posture overview for a specific repository."""
    repo = await db.get(Repository, repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")

    await verify_workspace_access(repo.workspace_id, user, db, min_role=UserRole.VIEWER)
    service = get_security_service()
    return dict(await service.get_repo_overview(repo_id, db))


@router.get("/api/v1/repos/{repo_id}/security/findings")
async def list_repo_findings(
    repo_id: str,
    severity: str | None = None,
    category: str | None = None,
    status_filter: str | None = Query(default=None, alias="status"),
    search: str | None = None,
    limit: int = 50,
    offset: int = 0,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[FindingResponse]:
    """Retrieves paginated findings for a repository with optional filters."""
    repo = await db.get(Repository, repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")

    await verify_workspace_access(repo.workspace_id, user, db, min_role=UserRole.VIEWER)

    stmt = select(VulnerabilityFinding).where(VulnerabilityFinding.repo_id == repo_id)

    if severity and severity.lower() != "all":
        stmt = stmt.where(VulnerabilityFinding.severity == severity.lower())
    if category and category.lower() != "all":
        stmt = stmt.where(VulnerabilityFinding.category == category.lower())
    if status_filter and status_filter.lower() != "all":
        stmt = stmt.where(VulnerabilityFinding.status == status_filter.lower())
    else:
        # Default to open findings unless explicitly queried
        stmt = stmt.where(VulnerabilityFinding.status == "open")

    if search:
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            (VulnerabilityFinding.title.ilike(pattern))
            | (VulnerabilityFinding.file_path.ilike(pattern))
            | (VulnerabilityFinding.cve.ilike(pattern))
            | (VulnerabilityFinding.cwe.ilike(pattern))
        )

    stmt = stmt.order_by(
        desc(VulnerabilityFinding.severity == "critical"),
        desc(VulnerabilityFinding.severity == "high"),
        desc(VulnerabilityFinding.severity == "medium"),
        desc(VulnerabilityFinding.last_seen_at),
    ).offset(offset).limit(limit)

    res = await db.execute(stmt)
    findings = res.scalars().all()

    return [
        FindingResponse(
            id=f.id,
            repo_id=f.repo_id,
            workspace_id=f.workspace_id,
            scan_id=f.scan_id,
            commit_sha=f.commit_sha,
            branch=f.branch,
            category=f.category,
            scanner=f.scanner,
            fingerprint=f.fingerprint,
            cwe=f.cwe,
            cve=f.cve,
            title=f.title,
            description=f.description,
            severity=f.severity,
            confidence=f.confidence,
            file_path=f.file_path,
            line_start=f.line_start,
            line_end=f.line_end,
            sanitized_evidence=f.sanitized_evidence,
            remediation_guidance=f.remediation_guidance,
            ai_explanation=f.ai_explanation,
            ai_proposed_patch=f.ai_proposed_patch,
            status=f.status,
            first_seen_at=f.first_seen_at.isoformat() if f.first_seen_at else "",
            last_seen_at=f.last_seen_at.isoformat() if f.last_seen_at else "",
            github_alert_id=f.github_alert_id,
            github_alert_url=f.github_alert_url,
        )
        for f in findings
    ]


@router.get("/api/v1/repos/{repo_id}/security/findings/{finding_id}")
async def get_finding_detail(
    repo_id: str,
    finding_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> FindingResponse:
    """Retrieves full details for a single finding."""
    finding = await db.get(VulnerabilityFinding, finding_id)
    if not finding or finding.repo_id != repo_id:
        raise HTTPException(status_code=404, detail="Finding not found")

    await verify_workspace_access(finding.workspace_id, user, db, min_role=UserRole.VIEWER)

    return FindingResponse(
        id=finding.id,
        repo_id=finding.repo_id,
        workspace_id=finding.workspace_id,
        scan_id=finding.scan_id,
        commit_sha=finding.commit_sha,
        branch=finding.branch,
        category=finding.category,
        scanner=finding.scanner,
        fingerprint=finding.fingerprint,
        cwe=finding.cwe,
        cve=finding.cve,
        title=finding.title,
        description=finding.description,
        severity=finding.severity,
        confidence=finding.confidence,
        file_path=finding.file_path,
        line_start=finding.line_start,
        line_end=finding.line_end,
        sanitized_evidence=finding.sanitized_evidence,
        remediation_guidance=finding.remediation_guidance,
        ai_explanation=finding.ai_explanation,
        ai_proposed_patch=finding.ai_proposed_patch,
        status=finding.status,
        first_seen_at=finding.first_seen_at.isoformat() if finding.first_seen_at else "",
        last_seen_at=finding.last_seen_at.isoformat() if finding.last_seen_at else "",
        github_alert_id=finding.github_alert_id,
        github_alert_url=finding.github_alert_url,
    )


@router.post("/api/v1/repos/{repo_id}/security/scan")
async def trigger_manual_scan(
    repo_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ScanResponse:
    """Triggers an on-demand security scan for a connected repository."""
    repo = await db.get(Repository, repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")

    await verify_workspace_access(repo.workspace_id, user, db, min_role=UserRole.MAINTAINER)

    from orion_api.services.monitoring import enqueue_scan
    scan = await enqueue_scan(db, repo, repo.default_branch or "main", "manual")
    await db.commit()

    return ScanResponse(
        id=scan.id,
        repo_id=scan.repo_id,
        commit_sha=scan.commit_sha,
        branch=scan.branch,
        scan_type=scan.scan_type,
        status=scan.status,
        scanners_executed=scan.scanners_executed,
        findings_count=scan.findings_count,
        critical_count=scan.critical_count,
        high_count=scan.high_count,
        medium_count=scan.medium_count,
        low_count=scan.low_count,
        duration_seconds=scan.duration_seconds,
        error_message=scan.error_message,
        created_at=scan.created_at.isoformat() if scan.created_at else "",
        completed_at=scan.completed_at.isoformat() if scan.completed_at else None,
    )


@router.post("/api/v1/repos/{repo_id}/security/enroll")
async def configure_continuous_monitoring(
    repo_id: str,
    body: MonitoringEnrollmentRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Toggles continuous monitoring and configures branch/scanner policies."""
    repo = await db.get(Repository, repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")

    await verify_workspace_access(repo.workspace_id, user, db, min_role=UserRole.MAINTAINER)

    if body.enabled and body.auto_repair and (not repo.enabled or not repo.enable_repair):
        raise HTTPException(status_code=409, detail="Enable repository automation and repair before automatic security repairs.")

    previously_enabled = repo.enable_monitoring
    previous_config = repo.monitoring_config_json
    previous = previous_config or {}
    frequency = body.scan_frequency if "scan_frequency" in body.model_fields_set else previous.get("scan_frequency", body.scan_frequency)
    branches_requested = body.monitored_branches if "monitored_branches" in body.model_fields_set else (
        previous.get("monitored_branches") or [repo.default_branch or "main"]
    )
    repo.enable_monitoring = body.enabled
    repo.monitoring_config_json = {
        "read_only_enrollment": body.enabled,
        "auto_repair": body.enabled and body.auto_repair,
        "scan_frequency": frequency,
        "monitored_branches": branches_requested,
        "active_scanners": body.active_scanners,
    }
    from orion_api.services.monitoring import enqueue_scan, monitored_branches
    jobs = []
    if body.enabled and (not previously_enabled or previous_config != repo.monitoring_config_json):
        branches = monitored_branches(repo)
        if set(branches) != set(branches_requested) or any(any(char in b for char in "*?[]") or not b.strip() or len(b) > 100 or b.startswith("-") or ".." in b for b in branches_requested):
            raise HTTPException(status_code=422, detail="Select valid branches allowed by this repository's policy.")
        for branch in branches:
            job = await enqueue_scan(db, repo, branch, "baseline", key=None)
            jobs.append({"id": job.id, "status": job.status})
    await db.commit()

    return {
        "repo_id": repo.id,
        "monitoring_enabled": repo.enable_monitoring,
        "config": repo.monitoring_config_json,
        "baseline_jobs": jobs,
        "execution": "queued; requires the background worker and scheduler" if jobs else ("enrolled" if body.enabled else "disabled"),
    }


@router.post("/api/v1/repos/{repo_id}/security/findings/{finding_id}/status")
async def update_finding_status(
    repo_id: str,
    finding_id: str,
    body: UpdateFindingStatusRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Updates finding triage state (dismiss, resolve, reopen, mark false positive)."""
    valid_states = {"open", "investigating", "resolved", "dismissed", "false_positive"}
    if body.status not in valid_states:
        raise HTTPException(status_code=400, detail=f"Invalid status. Must be one of {valid_states}")

    finding = await db.get(VulnerabilityFinding, finding_id)
    if not finding or finding.repo_id != repo_id:
        raise HTTPException(status_code=404, detail="Finding not found")

    await verify_workspace_access(finding.workspace_id, user, db, min_role=UserRole.MAINTAINER)

    finding.status = body.status
    await db.commit()
    return {"finding_id": finding.id, "status": finding.status}


@router.post("/api/v1/repos/{repo_id}/security/findings/{finding_id}/remediate")
async def create_remediation_proposal(
    repo_id: str,
    finding_id: str,
    retry_run_id: str | None = Query(default=None, min_length=1, max_length=36),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RemediationProposalResponse:
    """Prepares an autonomous remediation patch in sandbox.

    MANDATORY SAFETY GATE: Requires explicit human approval before any branch creation,
    git push, or draft PR opening.
    """
    finding = await db.get(VulnerabilityFinding, finding_id)
    if not finding or finding.repo_id != repo_id:
        raise HTTPException(status_code=404, detail="Finding not found")

    await verify_workspace_access(finding.workspace_id, user, db, min_role=UserRole.MAINTAINER)

    repo = await db.get(Repository, repo_id)
    if repo is None:
        raise HTTPException(status_code=404, detail="Repository not found")
    try:
        run = await queue_finding_repair(db, repo, finding, automatic=False, retry_run_id=retry_run_id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    await db.commit()
    approval = await db.scalar(select(Approval).where(Approval.run_id == run.id,
                                                       Approval.status == ApprovalStatus.PENDING.value))
    checkpoint = json.loads(decrypt_token(run.delivery_checkpoint_encrypted)) if run.delivery_checkpoint_encrypted else {}
    return RemediationProposalResponse(
        run_id=run.id, status=run.status, error=(run.result_json or {}).get("error"),
        finding_id=finding.id, title=finding.title, severity=finding.severity, affected_file=finding.file_path,
        root_cause_explanation=finding.remediation_guidance, candidate_patch=checkpoint.get("diff", ""),
        approval_id=approval.id if approval else None, verification_passed=bool(checkpoint),
    )


@router.get("/api/v1/repos/{repo_id}/security/scans")
async def list_repo_scans(
    repo_id: str,
    limit: int = 20,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ScanResponse]:
    """Retrieves scan execution history for a repository."""
    repo = await db.get(Repository, repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")

    await verify_workspace_access(repo.workspace_id, user, db, min_role=UserRole.VIEWER)

    stmt = (
        select(SecurityScan)
        .where(SecurityScan.repo_id == repo_id)
        .order_by(desc(SecurityScan.created_at))
        .limit(limit)
    )
    res = await db.execute(stmt)
    scans = res.scalars().all()

    return [
        ScanResponse(
            id=s.id,
            repo_id=s.repo_id,
            commit_sha=s.commit_sha,
            branch=s.branch,
            scan_type=s.scan_type,
            status=s.status,
            scanners_executed=s.scanners_executed,
            findings_count=s.findings_count,
            critical_count=s.critical_count,
            high_count=s.high_count,
            medium_count=s.medium_count,
            low_count=s.low_count,
            duration_seconds=s.duration_seconds,
            error_message=s.error_message,
            created_at=s.created_at.isoformat() if s.created_at else "",
            completed_at=s.completed_at.isoformat() if s.completed_at else None,
        )
        for s in scans
    ]
