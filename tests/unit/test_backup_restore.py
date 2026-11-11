"""Unit tests for backup snapshot creation, HMAC integrity, and dry-run validation (Deliverable 6.10)."""

from uuid import uuid4

import pytest
from orion_api.backup import BackupManager
from orion_api.db.models import Installation, Repository, Task, Workspace
from orion_contracts.models import RunStatus, WorkflowType
from sqlalchemy.ext.asyncio import AsyncSession


@pytest.mark.asyncio
async def test_backup_snapshot_creation_and_validation(test_session: AsyncSession) -> None:
    """Verifies that backup snapshots are HMAC signed and pass dry-run verification."""
    ws = Workspace(id=str(uuid4()), name="Backup Workspace")
    test_session.add(ws)

    inst = Installation(id=str(uuid4()), workspace_id=ws.id, github_installation_id=12999, active=True)
    test_session.add(inst)
    await test_session.flush()

    repo = Repository(
        id=str(uuid4()),
        workspace_id=ws.id,
        installation_id=inst.id,
        github_repo_id=98989,
        full_name="backup-org/backup-repo",
        enabled=True,
    )
    test_session.add(repo)

    task = Task(
        id=str(uuid4()),
        workspace_id=ws.id,
        repo_id=repo.id,
        workflow_type=WorkflowType.CI_REPAIR.value,
        source_kind="manual",
        semantic_key="backup_task_key",
        objective="Backup task",
        status=RunStatus.QUEUED.value,
    )
    test_session.add(task)
    await test_session.commit()

    manager = BackupManager(hmac_secret="test_hmac_secret_key_12345")
    snapshot = await manager.create_snapshot(test_session)

    assert "signature" in snapshot
    assert "payload" in snapshot
    assert len(snapshot["signature"]) == 64

    # Validate snapshot in dry-run mode
    val_res = manager.verify_and_validate(snapshot, dry_run=True)
    assert val_res["status"] == "valid"
    assert val_res["dry_run"] is True
    assert val_res["record_counts"]["repositories"] >= 1
    assert val_res["record_counts"]["tasks"] >= 1


def test_tampered_snapshot_signature_fails() -> None:
    """Modifying snapshot payload without updating signature raises ValueError."""
    manager = BackupManager(hmac_secret="secret123")
    fake_snapshot = {
        "signature": "badsignature1234567890abcdef1234567890abcdef1234567890abcdef1234",
        "payload": {"version": 1, "repositories": []},
    }

    with pytest.raises(ValueError, match="snapshot signature does not match payload"):
        manager.verify_and_validate(fake_snapshot)
