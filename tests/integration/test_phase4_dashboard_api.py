"""Integration tests for Phase 4 dashboard, approvals, task cancellation, and SSE timeline streaming (Deliverables P4-01..P4-04)."""

from datetime import datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from httpx import AsyncClient
from orion_api.db.models import (
    Approval,
    Installation,
    RepoPolicy,
    Repository,
    Run,
    Task,
    TaskEvent,
    User,
    Workspace,
    WorkspaceMember,
)
from orion_contracts.models import ApprovalStatus, RunStatus, UserRole, WorkflowType
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


@pytest.fixture
async def setup_dashboard_env(test_session: AsyncSession) -> dict[str, Any]:
    """Sets up workspace, repo, task, run, and approval entities."""
    ws = Workspace(id=str(uuid4()), name="Dashboard Test Workspace")
    test_session.add(ws)

    # Ensure test user (from auth_client: github_user_id=12345678) has admin membership in ws
    user_stmt = select(User).where(User.github_user_id == 12345678)
    user_res = await test_session.execute(user_stmt)
    test_user = user_res.scalar_one_or_none()
    if not test_user:
        test_user = User(id=str(uuid4()), github_user_id=12345678, display_name="Test Engineer")
        test_session.add(test_user)
        await test_session.flush()
    test_session.add(WorkspaceMember(workspace_id=ws.id, user_id=test_user.id, role=UserRole.ADMIN.value))
    await test_session.flush()

    inst = Installation(id=str(uuid4()), workspace_id=ws.id, github_installation_id=98765, active=True)
    test_session.add(inst)
    await test_session.flush()

    repo = Repository(
        id=str(uuid4()),
        workspace_id=ws.id,
        installation_id=inst.id,
        github_repo_id=12345,
        full_name="dashboard-org/dashboard-repo",
        enabled=True,
    )
    test_session.add(repo)
    await test_session.flush()

    task = Task(
        id=str(uuid4()),
        workspace_id=ws.id,
        repo_id=repo.id,
        workflow_type=WorkflowType.CI_REPAIR.value,
        source_kind="workflow_run",
        source_id="111222",
        semantic_key="dash_key_1",
        objective="Fix build failure",
        status=RunStatus.EXECUTING.value,
    )
    test_session.add(task)
    await test_session.flush()

    run = Run(
        id=str(uuid4()),
        task_id=task.id,
        attempt=1,
        status=RunStatus.EXECUTING.value,
        base_commit_sha="e" * 40,
        started_at=datetime.utcnow(),
    )
    test_session.add(run)

    # Seed task events for SSE stream
    ev1 = TaskEvent(
        task_id=task.id,
        run_id=run.id,
        event_type="plan.created",
        redacted_data_json={"step": "reproduce"},
    )
    ev2 = TaskEvent(
        task_id=task.id,
        run_id=run.id,
        event_type="check.executed",
        redacted_data_json={"exit_code": 0},
    )
    test_session.add_all([ev1, ev2])

    # Seed approval
    approval = Approval(
        id=str(uuid4()),
        run_id=run.id,
        action_id=str(uuid4()),
        argument_hash="hash123456",
        required_role="maintainer",
        status=ApprovalStatus.PENDING.value,
        expires_at=datetime.utcnow() + timedelta(hours=2),
    )
    test_session.add(approval)
    await test_session.commit()

    return {
        "workspace_id": ws.id,
        "repo_id": repo.id,
        "task_id": task.id,
        "run_id": run.id,
        "approval_id": approval.id,
    }


@pytest.mark.asyncio
async def test_task_cancellation_kill_switch(
    setup_dashboard_env: dict[str, Any],
    test_session: AsyncSession,
    auth_client: AsyncClient,
) -> None:
    """POST /api/v1/tasks/{id}/cancel marks task and active run as CANCELLED."""
    res = await auth_client.post(f"/api/v1/tasks/{setup_dashboard_env['task_id']}/cancel")
    assert res.status_code == 200
    assert res.json()["status"] == "cancelled"

    # Verify task status in DB
    t_stmt = select(Task).where(Task.id == setup_dashboard_env["task_id"])
    t_res = await test_session.execute(t_stmt)
    task = t_res.scalar_one()
    assert task.status == RunStatus.CANCELLED.value

    # Verify run status in DB
    r_stmt = select(Run).where(Run.id == setup_dashboard_env["run_id"])
    r_res = await test_session.execute(r_stmt)
    run = r_res.scalar_one()
    assert run.status == RunStatus.CANCELLED.value
    assert run.finished_at is not None


@pytest.mark.asyncio
async def test_sse_event_stream_and_replay(
    setup_dashboard_env: dict[str, Any],
    auth_client: AsyncClient,
) -> None:
    """GET /api/v1/tasks/{id}/events returns Server-Sent Events stream with heartbeat and replay."""
    res = await auth_client.get(f"/api/v1/tasks/{setup_dashboard_env['task_id']}/events")
    assert res.status_code == 200
    assert "text/event-stream" in res.headers["content-type"]
    body = res.text
    assert "event: plan.created" in body
    assert "event: check.executed" in body
    assert ": ping" in body


@pytest.mark.asyncio
async def test_approval_queue_decision_flow(
    setup_dashboard_env: dict[str, Any],
    test_session: AsyncSession,
    auth_client: AsyncClient,
) -> None:
    """Tests approval listing and decision submission."""
    # 1. List approvals
    res = await auth_client.get("/api/v1/approvals")
    assert res.status_code == 200
    approvals = res.json()
    assert len(approvals) >= 1
    assert any(a["id"] == setup_dashboard_env["approval_id"] for a in approvals)

    # 2. Submit approve decision
    dec_res = await auth_client.post(
        f"/api/v1/approvals/{setup_dashboard_env['approval_id']}/decision",
        json={"decision": "approved", "reason": "Verified safe by security team"},
    )
    assert dec_res.status_code == 200
    assert dec_res.json()["status"] == "approved"

    # Verify persisted in DB
    a_stmt = select(Approval).where(Approval.id == setup_dashboard_env["approval_id"])
    a_res = await test_session.execute(a_stmt)
    apprv = a_res.scalar_one()
    assert apprv.status == ApprovalStatus.APPROVED.value
    assert apprv.decided_at is not None


@pytest.mark.asyncio
async def test_policy_editor_retrieval_and_update(
    setup_dashboard_env: dict[str, Any],
    test_session: AsyncSession,
    auth_client: AsyncClient,
) -> None:
    """Tests policy retrieval and versioned updates via policy editor endpoints."""
    # 1. Get default policy
    get_res = await auth_client.get(f"/api/v1/repos/{setup_dashboard_env['repo_id']}/policy")
    assert get_res.status_code == 200
    default_policy = get_res.json()
    assert "max_tool_calls" in default_policy

    # 2. Update policy
    updated_spec = {
        **default_policy,
        "max_tool_calls": 50,
        "max_model_cost_usd": 2.50,
        "require_approval_for_draft_pr": True,
    }
    put_res = await auth_client.put(
        f"/api/v1/repos/{setup_dashboard_env['repo_id']}/policy",
        json=updated_spec,
    )
    assert put_res.status_code == 200
    saved_policy = put_res.json()
    assert saved_policy["max_tool_calls"] == 50
    assert saved_policy["version"] == 1
    assert saved_policy["require_approval_for_draft_pr"] is True

    # Verify versioned record in DB
    pol_stmt = select(RepoPolicy).where(RepoPolicy.repo_id == setup_dashboard_env["repo_id"])
    pol_res = await test_session.execute(pol_stmt)
    pol_row = pol_res.scalar_one()
    assert pol_row.version == 1
    assert pol_row.policy_json["max_tool_calls"] == 50
