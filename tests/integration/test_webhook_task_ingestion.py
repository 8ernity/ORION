"""Integration tests for webhook event mapping, task ingestion, and deduplication (Deliverables P1-04, P1-05)."""

import hashlib
import hmac
import json
from datetime import datetime
from typing import Any
from uuid import uuid4

import pytest
from httpx import AsyncClient
from orion_api.db.models import Installation, Repository, Run, Task, Workspace
from orion_contracts.models import RunStatus
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

SECRET = "test-secret-123456"


def make_sig(body: bytes) -> str:
    mac = hmac.new(SECRET.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return f"sha256={mac}"


@pytest.fixture
async def setup_enrolled_repo(test_session: AsyncSession) -> dict[str, Any]:
    """Creates a workspace, active installation, and enabled repository."""
    ws = Workspace(id=str(uuid4()), name="Webhook Test Org")
    test_session.add(ws)

    inst = Installation(
        id=str(uuid4()),
        workspace_id=ws.id,
        github_installation_id=777777,
        active=True,
        verified_at=datetime.utcnow(),
    )
    test_session.add(inst)
    await test_session.flush()

    repo = Repository(
        id=str(uuid4()),
        workspace_id=ws.id,
        installation_id=inst.id,
        github_repo_id=666666,
        full_name="test-org/test-repo",
        enabled=True,
        enable_monitoring=True,
    )
    test_session.add(repo)
    await test_session.commit()

    return {"workspace_id": ws.id, "installation_id": inst.id, "repo_id": repo.id}


@pytest.mark.asyncio
async def test_ci_failure_webhook_creates_task(
    client: AsyncClient,
    setup_enrolled_repo: dict[str, Any],
    test_session: AsyncSession,
) -> None:
    """Failing CI workflow_run creates a QUEUED Task and initial Run."""
    payload = {
        "action": "completed",
        "workflow_run": {
            "id": 999111,
            "name": "CI Tests",
            "conclusion": "failure",
            "head_sha": "1234567890abcdef1234567890abcdef12345678",
        },
        "repository": {"id": 666666, "full_name": "test-org/test-repo"},
        "installation": {"id": 777777},
    }
    raw = json.dumps(payload).encode("utf-8")
    delivery_id = str(uuid4())

    response = await client.post(
        "/webhooks/github",
        content=raw,
        headers={
            "Content-Type": "application/json",
            "X-Hub-Signature-256": make_sig(raw),
            "X-GitHub-Delivery": delivery_id,
            "X-GitHub-Event": "workflow_run",
        },
    )

    assert response.status_code == 202
    data = response.json()
    assert data["accepted"] is True
    assert data["duplicate"] is False
    assert data["task_id"] is not None

    # Verify task in DB
    task_stmt = select(Task).where(Task.id == data["task_id"])
    task_res = await test_session.execute(task_stmt)
    task = task_res.scalar_one_or_none()

    assert task is not None
    assert task.workflow_type == "CI_REPAIR"
    assert task.status == RunStatus.QUEUED.value
    assert "Diagnose and repair" in task.objective

    # Verify run in DB
    run_stmt = select(Run).where(Run.task_id == data["task_id"])
    run_res = await test_session.execute(run_stmt)
    run = run_res.scalar_one_or_none()
    assert run is not None
    assert run.base_commit_sha == "1234567890abcdef1234567890abcdef12345678"


@pytest.mark.asyncio
async def test_semantic_event_deduplication(
    client: AsyncClient,
    setup_enrolled_repo: dict[str, Any],
    test_session: AsyncSession,
) -> None:
    """Same logical CI failure sent with different delivery IDs does not create duplicate tasks."""
    payload = {
        "action": "completed",
        "workflow_run": {
            "id": 888222,
            "name": "Integration Tests",
            "conclusion": "failure",
            "head_sha": "abcdef1234567890abcdef1234567890abcdef12",
        },
        "repository": {"id": 666666, "full_name": "test-org/test-repo"},
        "installation": {"id": 777777},
    }
    raw = json.dumps(payload).encode("utf-8")

    # First delivery
    res1 = await client.post(
        "/webhooks/github",
        content=raw,
        headers={
            "Content-Type": "application/json",
            "X-Hub-Signature-256": make_sig(raw),
            "X-GitHub-Delivery": str(uuid4()),
            "X-GitHub-Event": "workflow_run",
        },
    )
    first_task_id = res1.json()["task_id"]
    assert res1.json()["duplicate"] is False

    # Second delivery with different delivery ID but identical semantic event
    res2 = await client.post(
        "/webhooks/github",
        content=raw,
        headers={
            "Content-Type": "application/json",
            "X-Hub-Signature-256": make_sig(raw),
            "X-GitHub-Delivery": str(uuid4()),
            "X-GitHub-Event": "workflow_run",
        },
    )
    assert res2.status_code == 202
    assert res2.json()["duplicate"] is True
    assert res2.json()["task_id"] == first_task_id


@pytest.mark.asyncio
async def test_disabled_repo_ignores_webhook(
    client: AsyncClient,
    setup_enrolled_repo: dict[str, Any],
    test_session: AsyncSession,
) -> None:
    """A disabled repository acknowledges webhooks but creates no tasks."""
    # Disable repo
    repo_stmt = select(Repository).where(Repository.id == setup_enrolled_repo["repo_id"])
    repo_res = await test_session.execute(repo_stmt)
    repo = repo_res.scalar_one()
    repo.enabled = False
    await test_session.commit()

    payload = {
        "action": "completed",
        "workflow_run": {
            "id": 12345,
            "conclusion": "failure",
            "head_sha": "d" * 40,
        },
        "repository": {"id": 666666, "full_name": "test-org/test-repo"},
        "installation": {"id": 777777},
    }
    raw = json.dumps(payload).encode("utf-8")

    response = await client.post(
        "/webhooks/github",
        content=raw,
        headers={
            "Content-Type": "application/json",
            "X-Hub-Signature-256": make_sig(raw),
            "X-GitHub-Delivery": str(uuid4()),
            "X-GitHub-Event": "workflow_run",
        },
    )
    assert response.status_code == 202
    assert response.json()["task_id"] is None
    assert "Automation is disabled" in response.json()["reason"]


@pytest.mark.asyncio
async def test_installation_deleted_disables_repos(
    client: AsyncClient,
    setup_enrolled_repo: dict[str, Any],
    test_session: AsyncSession,
) -> None:
    """GitHub installation.deleted event deactivates installation and disables its repositories."""
    payload = {
        "action": "deleted",
        "installation": {"id": 777777},
    }
    raw = json.dumps(payload).encode("utf-8")

    response = await client.post(
        "/webhooks/github",
        content=raw,
        headers={
            "Content-Type": "application/json",
            "X-Hub-Signature-256": make_sig(raw),
            "X-GitHub-Delivery": str(uuid4()),
            "X-GitHub-Event": "installation",
        },
    )
    assert response.status_code == 202

    # Check installation deactivated
    inst_stmt = select(Installation).where(Installation.id == setup_enrolled_repo["installation_id"])
    inst = (await test_session.execute(inst_stmt)).scalar_one()
    assert inst.active is False

    # Check repo disabled
    repo_stmt = select(Repository).where(Repository.id == setup_enrolled_repo["repo_id"])
    repo = (await test_session.execute(repo_stmt)).scalar_one()
    assert repo.enabled is False
