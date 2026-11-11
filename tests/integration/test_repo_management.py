"""Integration tests for repository enrollment, RBAC, and emergency disable."""

from datetime import datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from httpx import AsyncClient
from orion_api.auth.session import sign_token
from orion_api.config import get_settings
from orion_api.db.models import (
    Approval,
    Installation,
    Repository,
    Run,
    Task,
    User,
    Workspace,
    WorkspaceMember,
)
from orion_contracts.models import ApprovalStatus, RunStatus, UserRole
from sqlalchemy.ext.asyncio import AsyncSession


@pytest.fixture
async def setup_test_workspace(test_session: AsyncSession) -> dict[str, Any]:
    """Pre-populates a test workspace with admin, viewer, and non-member users."""
    settings = get_settings()

    ws = Workspace(id=str(uuid4()), name="Engineering Core")
    test_session.add(ws)

    # Admin user
    admin_user = User(id=str(uuid4()), github_user_id=101, display_name="Admin User")
    test_session.add(admin_user)

    # Viewer user
    viewer_user = User(id=str(uuid4()), github_user_id=102, display_name="Viewer User")
    test_session.add(viewer_user)

    # Non-member user
    stranger = User(id=str(uuid4()), github_user_id=103, display_name="Stranger")
    test_session.add(stranger)

    await test_session.flush()

    # Memberships
    test_session.add(WorkspaceMember(workspace_id=ws.id, user_id=admin_user.id, role=UserRole.ADMIN.value))
    test_session.add(WorkspaceMember(workspace_id=ws.id, user_id=viewer_user.id, role=UserRole.VIEWER.value))

    # Installation & Repo
    inst = Installation(
        id=str(uuid4()),
        workspace_id=ws.id,
        github_installation_id=99999,
        active=True,
    )
    test_session.add(inst)
    await test_session.flush()

    repo = Repository(
        id=str(uuid4()),
        workspace_id=ws.id,
        installation_id=inst.id,
        github_repo_id=88888,
        full_name="org/managed-repo",
        enabled=False,
    )
    test_session.add(repo)
    await test_session.commit()

    return {
        "workspace_id": ws.id,
        "repo_id": repo.id,
        "admin_token": sign_token({"user_id": admin_user.id}, settings.session_secret),
        "viewer_token": sign_token({"user_id": viewer_user.id}, settings.session_secret),
        "stranger_token": sign_token({"user_id": stranger.id}, settings.session_secret),
    }


@pytest.mark.asyncio
async def test_list_repos_rbac(client: AsyncClient, setup_test_workspace: dict[str, Any]) -> None:
    """Viewer can list repos, non-member receives 403 Forbidden."""
    ws_id = setup_test_workspace["workspace_id"]

    # Viewer listing repos
    res_viewer = await client.get(
        f"/workspaces/{ws_id}/repos",
        headers={"Authorization": f"Bearer {setup_test_workspace['viewer_token']}"},
    )
    assert res_viewer.status_code == 200
    repos = res_viewer.json()
    assert len(repos) == 1
    assert repos[0]["full_name"] == "org/managed-repo"

    # Stranger receives 403
    res_stranger = await client.get(
        f"/workspaces/{ws_id}/repos",
        headers={"Authorization": f"Bearer {setup_test_workspace['stranger_token']}"},
    )
    assert res_stranger.status_code == 403


@pytest.mark.asyncio
async def test_enable_repo_requires_admin(client: AsyncClient, setup_test_workspace: dict[str, Any]) -> None:
    """Viewer receives 403 attempting to enable repo, Admin succeeds with 200."""
    repo_id = setup_test_workspace["repo_id"]

    # Viewer attempt -> 403
    res_viewer = await client.post(
        f"/repos/{repo_id}/enable",
        headers={"Authorization": f"Bearer {setup_test_workspace['viewer_token']}"},
    )
    assert res_viewer.status_code == 403

    # Admin attempt -> 200
    res_admin = await client.post(
        f"/repos/{repo_id}/enable",
        headers={"Authorization": f"Bearer {setup_test_workspace['admin_token']}"},
    )
    assert res_admin.status_code == 200
    assert res_admin.json()["enabled"] is True


@pytest.mark.asyncio
async def test_emergency_disable_cancels_active_tasks(
    client: AsyncClient,
    setup_test_workspace: dict[str, Any],
    test_session: AsyncSession,
) -> None:
    """Emergency disable sets enabled=False, cancels running tasks, and revokes pending approvals."""
    repo_id = setup_test_workspace["repo_id"]
    ws_id = setup_test_workspace["workspace_id"]

    # First enable repository
    await client.post(
        f"/repos/{repo_id}/enable",
        headers={"Authorization": f"Bearer {setup_test_workspace['admin_token']}"},
    )

    # Seed an active task, running run, and pending approval
    task_id = str(uuid4())
    run_id = str(uuid4())
    approval_id = str(uuid4())

    task = Task(
        id=task_id,
        workspace_id=ws_id,
        repo_id=repo_id,
        workflow_type="CI_REPAIR",
        source_kind="workflow_run",
        semantic_key="test-key-active",
        objective="Repair build",
        status=RunStatus.EXECUTING.value,
    )
    run = Run(
        id=run_id,
        task_id=task_id,
        status=RunStatus.EXECUTING.value,
        base_commit_sha="a" * 40,
        started_at=datetime.utcnow(),
    )
    approval = Approval(
        id=approval_id,
        run_id=run_id,
        action_id=str(uuid4()),
        argument_hash="hash-1234",
        status=ApprovalStatus.PENDING.value,
        expires_at=datetime.utcnow() + timedelta(hours=1),
    )
    test_session.add(task)
    test_session.add(run)
    test_session.add(approval)
    await test_session.commit()

    # Trigger emergency disable
    res = await client.post(
        f"/repos/{repo_id}/disable",
        headers={"Authorization": f"Bearer {setup_test_workspace['admin_token']}"},
    )
    assert res.status_code == 200
    assert res.json()["enabled"] is False

    # Verify task was CANCELLED
    await test_session.refresh(task)
    assert task.status == RunStatus.CANCELLED.value

    # Verify run was CANCELLED
    await test_session.refresh(run)
    assert run.status == RunStatus.CANCELLED.value
    assert run.finished_at is not None

    # Verify approval was REVOKED
    await test_session.refresh(approval)
    assert approval.status == ApprovalStatus.REVOKED.value
