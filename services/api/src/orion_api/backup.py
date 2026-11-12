"""Backup, restore, and release-operations hardening engine (Deliverable 6.10)."""

import hashlib
import hmac
import json
import logging
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from orion_api.config import get_settings
from orion_api.db.models import Approval, RepoPolicy, Repository, Run, Task

logger = logging.getLogger(__name__)


class BackupManager:
    """Manages integrity-verified backups and dry-run restore validation for ORION operations."""

    def __init__(self, hmac_secret: str | None = None) -> None:
        settings = get_settings()
        # Separate backup signing key from session authentication secret (Finding OR-22)
        base_secret = hmac_secret or settings.session_secret or "backup_default_secret"
        self.secret = hashlib.sha256(f"orion-backup-signing-key:{base_secret}".encode("utf-8")).digest()

    def _sign_payload(self, data_str: str) -> str:
        """Calculates HMAC-SHA256 signature for backup integrity verification."""
        return hmac.new(self.secret, data_str.encode("utf-8"), hashlib.sha256).hexdigest()

    async def create_snapshot(self, db: AsyncSession) -> dict[str, Any]:
        """Creates an integrity-signed JSON snapshot of active configuration and task records."""
        repos = (await db.execute(select(Repository))).scalars().all()
        policies = (await db.execute(select(RepoPolicy))).scalars().all()
        tasks = (await db.execute(select(Task))).scalars().all()
        runs = (await db.execute(select(Run))).scalars().all()
        approvals = (await db.execute(select(Approval))).scalars().all()

        snapshot_data = {
            "version": 1,
            "created_at": datetime.utcnow().isoformat(),
            "repositories": [{"id": r.id, "full_name": r.full_name, "enabled": r.enabled} for r in repos],
            "policies": [
                {"id": p.id, "repo_id": p.repo_id, "version": p.version, "policy": p.policy_json}
                for p in policies
            ],
            "tasks": [
                {"id": t.id, "repo_id": t.repo_id, "objective": t.objective, "status": t.status}
                for t in tasks
            ],
            "runs": [{"id": rn.id, "task_id": rn.task_id, "status": rn.status} for rn in runs],
            "approvals": [
                {"id": a.id, "run_id": a.run_id, "status": a.status, "hash": a.argument_hash}
                for a in approvals
            ],
        }

        serialized = json.dumps(snapshot_data, sort_keys=True)
        signature = self._sign_payload(serialized)

        logger.info(
            "Created integrity-verified backup snapshot",
            extra={"repos_count": len(repos), "tasks_count": len(tasks)},
        )
        return {
            "schema_version": 1,
            "signature": signature,
            "payload": snapshot_data,
        }

    def verify_and_validate(self, snapshot_envelope: dict[str, Any], dry_run: bool = True) -> dict[str, Any]:
        """Verifies HMAC signature and validates restore compatibility."""
        signature = snapshot_envelope.get("signature", "")
        payload = snapshot_envelope.get("payload", {})

        serialized = json.dumps(payload, sort_keys=True)
        expected_sig = self._sign_payload(serialized)

        if not hmac.compare_digest(signature, expected_sig):
            logger.error("Backup signature verification failed: tampered snapshot payload")
            raise ValueError("Integrity verification failed: snapshot signature does not match payload")

        counts = {
            "repositories": len(payload.get("repositories", [])),
            "policies": len(payload.get("policies", [])),
            "tasks": len(payload.get("tasks", [])),
            "runs": len(payload.get("runs", [])),
            "approvals": len(payload.get("approvals", [])),
        }

        return {
            "status": "valid",
            "dry_run": dry_run,
            "record_counts": counts,
            "created_at": payload.get("created_at"),
        }
