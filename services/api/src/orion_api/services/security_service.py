"""Security monitoring and vulnerability intelligence service."""

from __future__ import annotations

import asyncio
import logging
import tempfile
import time
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote
from uuid import uuid4

from orion_api.db.models import Installation, Repository, SecurityScan, VulnerabilityFinding
from orion_api.services.finding_repair import queue_finding_repair, repair_ineligibility
from orion_worker.github_broker import RealGitHubBroker
from orion_worker.repo_checkout import RepositoryCheckoutError
from orion_worker.security_scanner import SecurityScanningEngine, sanitize_secret_text
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


async def resolve_repo_snapshot(
    repo: Repository,
    installation: Installation,
    base_dir: str | Path | None = None,
    *,
    commit_sha: str | None = None,
    branch: str | None = None,
) -> tuple[str, str]:
    """Resolve source with the same installation broker used by agent sessions."""
    from orion_api.services.repository_source import RepositorySource, RepositorySourceError

    try:
        source = RepositorySource(repo, installation, commit_sha)
        if branch and not commit_sha:
            commit = await source._get(f"commits/{quote(branch, safe='')}")
            source.sha = str(commit.get("sha", ""))
        sha = await source.pin()
        snapshot = await source.snapshot(base_dir=str(base_dir) if base_dir else None)
        return snapshot, sha
    except RepositorySourceError as exc:
        raise RepositoryCheckoutError(f"{exc.detail['code']}: {exc}") from exc


class SecurityService:
    """Manages continuous vulnerability intelligence and automated scanning."""

    def __init__(self) -> None:
        self.engine = SecurityScanningEngine()

    async def execute_scan(
        self,
        repo_id: str,
        db: AsyncSession,
        scan_type: str = "manual",
        custom_commit_sha: str | None = None,
        custom_branch: str | None = None,
        scan_id: str | None = None,
    ) -> SecurityScan:
        """Executes full or incremental security scan against repository snapshot."""
        start_time = time.time()

        # 1. Fetch Repository and Installation
        repo_stmt = (
            select(Repository, Installation)
            .join(Installation, Repository.installation_id == Installation.id)
            .where(Repository.id == repo_id)
        )
        res = await db.execute(repo_stmt)
        row = res.first()
        if not row:
            raise ValueError(f"Repository {repo_id} not found or has no installation")

        repo, installation = row
        branch = custom_branch or repo.default_branch or "main"
        existing_scan = await db.get(SecurityScan, scan_id) if scan_id else None
        active_scanners = list((repo.monitoring_config_json or {}).get("active_scanners", ["sast", "sca", "secrets", "workflows"]))

        # 2. Prepare Snapshot
        download_dir = tempfile.TemporaryDirectory(prefix="orion-scan-")
        try:
            snapshot_dir, resolved_sha = await resolve_repo_snapshot(
                repo, installation, base_dir=download_dir.name, commit_sha=custom_commit_sha, branch=branch
            )
            commit_sha = resolved_sha
        except RepositoryCheckoutError as err:
            download_dir.cleanup()
            logger.error("Failed to prepare repository snapshot for scan: %s", err)
            scan = existing_scan or SecurityScan(
                id=scan_id or str(uuid4()),
                repo_id=repo.id,
                workspace_id=repo.workspace_id,
                commit_sha=custom_commit_sha or "0" * 40,
                branch=branch,
                scan_type=scan_type,
                status="failed",
                scanners_executed=[],
                findings_count=0,
                duration_seconds=round(time.time() - start_time, 2),
                error_message=str(err),
                completed_at=datetime.utcnow(),
            )
            scan.status = "failed"
            scan.error_message = str(err)
            scan.completed_at = datetime.utcnow()
            db.add(scan)
            await db.commit()
            return scan

        # 3. Create Scan Record in DB
        scan = existing_scan or SecurityScan(
            id=scan_id or str(uuid4()),
            repo_id=repo.id,
            workspace_id=repo.workspace_id,
            commit_sha=commit_sha,
            branch=branch,
            scan_type=scan_type,
            status="running",
            scanners_executed=["sast", "sca", "secrets", "workflows"],
        )
        scan.commit_sha = commit_sha
        scan.status = "running"
        scan.error_message = None
        scan.scanners_executed = active_scanners
        db.add(scan)
        # Keep the scan record even if findings, repair tasks or outbox writes fail.
        scan_key = scan.id
        await db.commit()

        try:
            # 4. Run Scanner Engine on Sandbox Directory
            coverage: dict[str, Any] = {}
            raw_findings = await asyncio.to_thread(self.engine.scan_directory,
                repo_root=Path(snapshot_dir),
                repo_id=repo.id,
                active_scanners=active_scanners,
                coverage=coverage,
            )

            download_dir.cleanup()

            # 5. Ingest GitHub Alerts if token available
            alert_status: dict[str, Any] = {}
            try:
                broker = RealGitHubBroker(installation_id=int(installation.github_installation_id), repository_ids=[int(repo.github_repo_id)])
                await broker._ensure_token()
                if broker._token_installation_id != int(installation.github_installation_id):
                    raise ValueError("Installation token required")
                gh_alerts = await self.engine.ingest_github_alerts(
                    repo_full_name=repo.full_name,
                    token=broker.auth_token,
                    statuses=alert_status,
                )
                raw_findings.extend(f for f in gh_alerts if {"secret": "secrets"}.get(f.category, f.category) in active_scanners)
            except Exception:
                alert_status = {name: {"status": "unavailable", "code": "GITHUB_ALERT_AUTH_FAILED"} for name in ("github_dependabot", "github_secret_scanning", "github_code_scanning")}
            scan.scanners_executed = [*active_scanners, {"coverage": coverage, "github_alerts": alert_status}]

            # 6. Reconcile with Database Findings
            now = datetime.utcnow()
            active_fingerprints: set[str] = set()

            critical_cnt = 0
            high_cnt = 0
            medium_cnt = 0
            low_cnt = 0

            for f in raw_findings:
                if (
                    f.category == "secret"
                    and f.severity == "info"
                    and "[SYNTHETIC_TEST_FIXTURE]" in (f.description or "")
                ):
                    continue
                fp = f.compute_fingerprint(repo.id)
                active_fingerprints.add(fp)

                # Check if finding already tracked
                existing_stmt = select(VulnerabilityFinding).where(
                    VulnerabilityFinding.repo_id == repo.id,
                    VulnerabilityFinding.branch == branch,
                    VulnerabilityFinding.fingerprint == fp,
                )
                existing_res = await db.execute(existing_stmt)
                existing = existing_res.scalar_one_or_none()

                if existing:
                    # Update existing finding
                    existing.last_seen_at = now
                    existing.commit_sha = commit_sha
                    existing.scan_id = scan.id
                    existing.line_start = f.line_start
                    existing.line_end = f.line_end
                    existing.sanitized_evidence = sanitize_secret_text(f.sanitized_evidence)
                    existing.ai_proposed_patch = f.ai_proposed_patch
                    if existing.status == "resolved":
                        existing.status = "open"
                        existing.resolved_at = None
                        existing.resolved_commit_sha = None
                else:
                    # New finding
                    finding_rec = VulnerabilityFinding(
                        id=str(uuid4()),
                        repo_id=repo.id,
                        workspace_id=repo.workspace_id,
                        scan_id=scan.id,
                        commit_sha=commit_sha,
                        branch=branch,
                        category=f.category,
                        scanner=f.scanner,
                        fingerprint=fp,
                        cwe=f.cwe,
                        cve=f.cve,
                        title=f.title,
                        description=f.description,
                        severity=f.severity,
                        confidence=f.confidence,
                        file_path=f.file_path,
                        line_start=f.line_start,
                        line_end=f.line_end,
                        sanitized_evidence=sanitize_secret_text(f.sanitized_evidence),
                        remediation_guidance=f.remediation_guidance,
                        ai_explanation=f.ai_explanation,
                        ai_proposed_patch=f.ai_proposed_patch,
                        status="open",
                        first_seen_at=now,
                        last_seen_at=now,
                        github_alert_id=f.github_alert_id,
                        github_alert_url=f.github_alert_url,
                    )
                    db.add(finding_rec)

                recorded = existing or finding_rec
                if (repo.enable_monitoring and (repo.monitoring_config_json or {}).get("auto_repair")
                    and f.severity in {"critical", "high"} and not repair_ineligibility(repo, recorded)):
                    await queue_finding_repair(db, repo, recorded, automatic=True)

                # Count severities
                sev = f.severity.lower()
                if sev == "critical":
                    critical_cnt += 1
                elif sev == "high":
                    high_cnt += 1
                elif sev == "medium":
                    medium_cnt += 1
                else:
                    low_cnt += 1

            # 7. Mark resolved findings that are no longer present
            open_findings_stmt = select(VulnerabilityFinding).where(
                VulnerabilityFinding.repo_id == repo.id,
                VulnerabilityFinding.branch == branch,
                VulnerabilityFinding.status == "open",
            )
            open_findings_res = await db.execute(open_findings_stmt)
            for old_finding in open_findings_res.scalars().all():
                category = {"secret": "secrets", "workflow": "workflows"}.get(old_finding.category, old_finding.category)
                if category not in active_scanners:
                    continue
                if old_finding.scanner.startswith("github_") and alert_status.get(old_finding.scanner, {}).get("status") != "completed":
                    continue
                if not old_finding.scanner.startswith("github_") and old_finding.file_path not in coverage.get("files_scanned", []):
                    continue
                if old_finding.fingerprint not in active_fingerprints:
                    old_finding.status = "resolved"
                    old_finding.resolved_at = now
                    old_finding.resolved_commit_sha = commit_sha

            # 8. Complete Scan
            duration = round(time.time() - start_time, 2)
            scan.status = "completed"
            if any(v.get("status") != "completed" for v in alert_status.values()) or coverage.get("files_skipped"):
                scan.status = "partial"
                scan.error_message = "Some source files or GitHub alert sources could not be inspected; see scanner coverage. Existing findings from unavailable sources were preserved."
            scan.duration_seconds = duration
            scan.findings_count = len(active_fingerprints)
            scan.critical_count = critical_cnt
            scan.high_count = high_cnt
            scan.medium_count = medium_cnt
            scan.low_count = low_cnt
            scan.completed_at = now

            # Update repository scan pointers
            repo.last_scanned_sha = commit_sha
            repo.last_scanned_at = now

            await db.commit()
            return scan

        except Exception as exc:
            await db.rollback()
            logger.exception("Security scan %s failed", scan_key)
            download_dir.cleanup()
            scan = await db.get_one(SecurityScan, scan_key)
            scan.status = "failed"
            scan.error_message = str(exc)
            scan.duration_seconds = round(time.time() - start_time, 2)
            scan.completed_at = datetime.utcnow()
            await db.commit()
            raise

    async def get_overview(self, db: AsyncSession, workspace_ids: list[str]) -> dict[str, Any]:
        """Returns global vulnerability stats across all accessible workspaces."""
        # Open findings counts by severity
        sev_stmt = (
            select(VulnerabilityFinding.severity, func.count(VulnerabilityFinding.id))
            .where(
                VulnerabilityFinding.workspace_id.in_(workspace_ids),
                VulnerabilityFinding.status == "open",
            )
            .group_by(VulnerabilityFinding.severity)
        )
        sev_res = await db.execute(sev_stmt)
        sev_counts: dict[str, int] = {"critical": 0, "high": 0, "medium": 0, "low": 0}
        for sev, count in sev_res.all():
            sev_counts[sev.lower()] = count

        # Recent scans
        scans_stmt = (
            select(SecurityScan)
            .where(SecurityScan.workspace_id.in_(workspace_ids))
            .order_by(desc(SecurityScan.created_at))
            .limit(10)
        )
        scans_res = await db.execute(scans_stmt)
        recent_scans = [
            {
                "id": s.id,
                "repo_id": s.repo_id,
                "commit_sha": s.commit_sha[:7],
                "branch": s.branch,
                "scan_type": s.scan_type,
                "status": s.status,
                "findings_count": s.findings_count,
                "critical_count": s.critical_count,
                "high_count": s.high_count,
                "duration_seconds": s.duration_seconds,
                "created_at": s.created_at.isoformat() if s.created_at else None,
            }
            for s in scans_res.scalars().all()
        ]

        total_open = sum(sev_counts.values())
        return {
            "total_open_findings": total_open,
            "critical_count": sev_counts.get("critical", 0),
            "high_count": sev_counts.get("high", 0),
            "medium_count": sev_counts.get("medium", 0),
            "low_count": sev_counts.get("low", 0),
            "recent_scans": recent_scans,
        }

    async def get_repo_overview(self, repo_id: str, db: AsyncSession) -> dict[str, Any]:
        """Returns security posture overview for a specific repository."""
        repo = await db.get(Repository, repo_id)
        if not repo:
            raise ValueError("Repository not found")

        sev_stmt = (
            select(VulnerabilityFinding.severity, func.count(VulnerabilityFinding.id))
            .where(
                VulnerabilityFinding.repo_id == repo_id,
                VulnerabilityFinding.status == "open",
            )
            .group_by(VulnerabilityFinding.severity)
        )
        sev_res = await db.execute(sev_stmt)
        sev_counts: dict[str, int] = {"critical": 0, "high": 0, "medium": 0, "low": 0}
        for sev, count in sev_res.all():
            sev_counts[sev.lower()] = count

        # Last scan
        last_scan_stmt = (
            select(SecurityScan)
            .where(SecurityScan.repo_id == repo_id)
            .order_by(desc(SecurityScan.created_at))
            .limit(1)
        )
        last_scan_res = await db.execute(last_scan_stmt)
        last_scan = last_scan_res.scalar_one_or_none()

        return {
            "repo_id": repo.id,
            "repo_full_name": repo.full_name,
            "monitoring_enabled": repo.enable_monitoring,
            "monitoring_config": repo.monitoring_config_json,
            "last_scanned_sha": repo.last_scanned_sha[:7] if repo.last_scanned_sha else None,
            "last_scanned_at": repo.last_scanned_at.isoformat() if repo.last_scanned_at else None,
            "scan_status": last_scan.status if last_scan else "idle",
            "findings_count": sum(sev_counts.values()),
            "critical_count": sev_counts["critical"],
            "high_count": sev_counts["high"],
            "medium_count": sev_counts["medium"],
            "low_count": sev_counts["low"],
        }


_security_service: SecurityService | None = None


def get_security_service() -> SecurityService:
    global _security_service
    if _security_service is None:
        _security_service = SecurityService()
    return _security_service
