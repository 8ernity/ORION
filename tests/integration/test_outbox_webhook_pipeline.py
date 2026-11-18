"""Integration tests for transactional webhook outbox and CI failure ingestion."""

import hashlib
import hmac
import json
from collections.abc import AsyncGenerator
from datetime import datetime
from typing import Any
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from orion_api.config import get_settings
from orion_api.db.models import (
    Installation,
    OutboxEvent,
    Repository,
    Run,
    Task,
    Workspace,
)
from orion_api.db.session import get_db
from orion_api.main import create_app
from orion_api.outbox import dispatch_pending_outbox_events
from orion_contracts.models import RunStatus, WorkflowType
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


def _make_sig(payload_bytes: bytes, secret: str) -> str:
    mac = hmac.new(secret.encode("utf-8"), payload_bytes, hashlib.sha256).hexdigest()
    return f"sha256={mac}"


@pytest.mark.asyncio
async def test_webhook_outbox_transaction_and_dispatch(test_session: AsyncSession) -> None:
    """Verifies that an incoming CI failure webhook atomically writes Task, Run, and OutboxEvent."""
    app = create_app()

    async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
        yield test_session

    app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=app)

    settings = get_settings()
    secret = settings.github_webhook_secret

    # Seed installation and monitored repository
    ws_id = str(uuid4())
    inst_id = str(uuid4())
    repo_id = str(uuid4())

    ws = Workspace(id=ws_id, name="Outbox Pipeline Workspace")
    inst = Installation(
        id=inst_id,
        workspace_id=ws_id,
        github_installation_id=5555,
        installation_owner="acme-corp",
        account_type="Organization",
        active=True,
        verified_at=datetime.utcnow(),
    )
    repo = Repository(
        id=repo_id,
        workspace_id=ws_id,
        installation_id=inst_id,
        github_repo_id=77777,
        full_name="acme-corp/backend-service",
        default_branch="main",
        is_private=True,
        enabled=True,
        enable_monitoring=True,
        enable_draft_pr=False,
    )
    test_session.add_all([ws, inst, repo])
    await test_session.commit()

    payload = {
        "action": "completed",
        "installation": {"id": 5555},
        "repository": {"id": 77777, "full_name": "acme-corp/backend-service"},
        "workflow_run": {
            "id": 12345678,
            "name": "Integration Tests",
            "head_branch": "feature/payment-v2",
            "head_sha": "a" * 40,
            "conclusion": "failure",
            "html_url": "https://github.com/acme-corp/backend-service/actions/runs/12345678",
        },
    }
    payload_bytes = json.dumps(payload).encode("utf-8")
    sig = _make_sig(payload_bytes, secret)

    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        res = await client.post(
            "/api/v1/webhooks/github",
            content=payload_bytes,
            headers={
                "Content-Type": "application/json",
                "X-GitHub-Delivery": str(uuid4()),
                "X-GitHub-Event": "workflow_run",
                "X-Hub-Signature-256": sig,
            },
        )
        assert res.status_code == 202
        body = res.json()
        assert body["accepted"] is True
        assert body["task_id"] is not None

        # Verify atomic database state
        task_stmt = select(Task).where(Task.id == body["task_id"])
        task = (await test_session.execute(task_stmt)).scalar_one_or_none()
        assert task is not None
        assert task.workflow_type == WorkflowType.CI_REPAIR.value

        run_stmt = select(Run).where(Run.task_id == task.id)
        run = (await test_session.execute(run_stmt)).scalar_one_or_none()
        assert run is not None
        assert run.status == RunStatus.PLANNING.value

        outbox_stmt = select(OutboxEvent).where(
            OutboxEvent.aggregate_id == task.id,
            OutboxEvent.event_type == "task.dispatched",
        )
        event = (await test_session.execute(outbox_stmt)).scalar_one_or_none()
        assert event is not None
        assert event.status == "PENDING"

        # Dispatch pending outbox events using an explicit test publisher
        async def test_broker_ack(event_type: str, payload: dict[str, Any]) -> None:
            pass

        dispatched_count = await dispatch_pending_outbox_events(test_session, broker_callable=test_broker_ack)
        assert dispatched_count >= 1

        await test_session.refresh(event)
        assert event.status == "DISPATCHED"
        assert event.dispatched_at is not None


@pytest.mark.asyncio
async def test_webhook_suppresses_recursive_repair(test_session: AsyncSession) -> None:
    """Verifies that CI failures originating on orion/* branches are suppressed."""
    app = create_app()

    async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
        yield test_session

    app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=app)

    settings = get_settings()
    secret = settings.github_webhook_secret

    ws_id = str(uuid4())
    inst_id = str(uuid4())
    repo_id = str(uuid4())

    ws = Workspace(id=ws_id, name="Recursive Protection WS")
    inst = Installation(
        id=inst_id,
        workspace_id=ws_id,
        github_installation_id=6666,
        installation_owner="acme-corp",
        account_type="Organization",
        active=True,
        verified_at=datetime.utcnow(),
    )
    repo = Repository(
        id=repo_id,
        workspace_id=ws_id,
        installation_id=inst_id,
        github_repo_id=88888,
        full_name="acme-corp/bot-service",
        default_branch="main",
        is_private=True,
        enabled=True,
        enable_monitoring=True,
        enable_draft_pr=True,
    )
    test_session.add_all([ws, inst, repo])
    await test_session.commit()

    # Webhook with orion branch name
    payload = {
        "action": "completed",
        "installation": {"id": 6666},
        "repository": {"id": 88888, "full_name": "acme-corp/bot-service"},
        "workflow_run": {
            "id": 999999,
            "name": "CI Run",
            "head_branch": "orion/ci-fix-sha-1234",
            "head_sha": "b" * 40,
            "conclusion": "failure",
        },
    }
    payload_bytes = json.dumps(payload).encode("utf-8")
    sig = _make_sig(payload_bytes, secret)

    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        res = await client.post(
            "/api/v1/webhooks/github",
            content=payload_bytes,
            headers={
                "Content-Type": "application/json",
                "X-GitHub-Delivery": str(uuid4()),
                "X-GitHub-Event": "workflow_run",
                "X-Hub-Signature-256": sig,
            },
        )
        assert res.status_code == 202
        body = res.json()
        assert body["accepted"] is True
        assert "Recursive repair suppressed" in body["reason"]
        assert body.get("task_id") is None


@pytest.mark.asyncio
async def test_webhook_unmonitored_repo_ignored(test_session: AsyncSession) -> None:
    """Verifies that CI failures on repos with enable_monitoring=False are ignored."""
    app = create_app()

    async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
        yield test_session

    app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=app)

    settings = get_settings()
    secret = settings.github_webhook_secret

    ws_id = str(uuid4())
    inst_id = str(uuid4())
    repo_id = str(uuid4())

    ws = Workspace(id=ws_id, name="Unmonitored WS")
    inst = Installation(
        id=inst_id,
        workspace_id=ws_id,
        github_installation_id=7777,
        installation_owner="acme-corp",
        account_type="Organization",
        active=True,
        verified_at=datetime.utcnow(),
    )
    repo = Repository(
        id=repo_id,
        workspace_id=ws_id,
        installation_id=inst_id,
        github_repo_id=99991,
        full_name="acme-corp/unmonitored-service",
        default_branch="main",
        is_private=True,
        enabled=True,
        enable_monitoring=False,
        enable_draft_pr=False,
    )
    test_session.add_all([ws, inst, repo])
    await test_session.commit()

    payload = {
        "action": "completed",
        "installation": {"id": 7777},
        "repository": {"id": 99991, "full_name": "acme-corp/unmonitored-service"},
        "workflow_run": {
            "id": 111111,
            "name": "CI Run",
            "head_branch": "main",
            "head_sha": "c" * 40,
            "conclusion": "failure",
        },
    }
    payload_bytes = json.dumps(payload).encode("utf-8")
    sig = _make_sig(payload_bytes, secret)

    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        res = await client.post(
            "/api/v1/webhooks/github",
            content=payload_bytes,
            headers={
                "Content-Type": "application/json",
                "X-GitHub-Delivery": str(uuid4()),
                "X-GitHub-Event": "workflow_run",
                "X-Hub-Signature-256": sig,
            },
        )
        assert res.status_code == 202
        body = res.json()
        assert "CI monitoring" in body["reason"]
        assert body.get("task_id") is None
