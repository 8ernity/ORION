"""Integration tests for repository automation controls and genuine evidence APIs."""

from datetime import datetime
from typing import Any
from uuid import uuid4

import pytest
from httpx import AsyncClient
from orion_api.db.models import (
    Artifact,
    AuditEvent,
    Installation,
    Repository,
    Run,
    Task,
    User,
    Workspace,
    WorkspaceMember,
)
from orion_contracts.models import RunStatus, UserRole, WorkflowType
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


@pytest.fixture
async def automation_env(test_session: AsyncSession) -> dict[str, Any]:
    """Seeds an admin workspace, installation, and repository with automation settings."""
    ws = Workspace(id=str(uuid4()), name="Automation Test Workspace")
    test_session.add(ws)

    user_stmt = select(User).where(User.github_user_id == 12345678)
    user = (await test_session.execute(user_stmt)).scalar_one_or_none()
    if not user:
        user = User(id=str(uuid4()), github_user_id=12345678, display_name="Test Engineer")
        test_session.add(user)
        await test_session.flush()
    test_session.add(
        WorkspaceMember(workspace_id=ws.id, user_id=user.id, role=UserRole.ADMIN.value)
    )

    inst = Installation(
        id=str(uuid4()),
        workspace_id=ws.id,
        github_installation_id=555001,
        installation_owner="automation-org",
        account_type="Organization",
        permissions_json={"contents": "write", "pull_requests": "write"},
        active=True,
    )
    test_session.add(inst)
    await test_session.flush()

    repo = Repository(
        id=str(uuid4()),
        workspace_id=ws.id,
        installation_id=inst.id,
        github_repo_id=555002,
        full_name="automation-org/service",
        default_branch="main",
        enabled=True,
        enable_monitoring=True,
        enable_diagnosis=True,
        enable_repair=True,
        enable_draft_pr=False,
        require_approval=True,
        allowed_workflows_json=["CI_REPAIR", "ISSUE_TO_PR"],
        allowed_branches_json=["orion/*"],
    )
    test_session.add(repo)
    await test_session.flush()

    task = Task(
        id=str(uuid4()),
        workspace_id=ws.id,
        repo_id=repo.id,
        workflow_type=WorkflowType.CI_REPAIR.value,
        source_kind="workflow_run",
        semantic_key="automation-evidence-1",
        objective="Repair failing CI",
        status=RunStatus.SUCCEEDED.value,
    )
    test_session.add(task)
    await test_session.flush()

    run = Run(
        id=str(uuid4()),
        task_id=task.id,
        attempt=1,
        status=RunStatus.SUCCEEDED.value,
        base_commit_sha="a" * 40,
        started_at=datetime.utcnow(),
        finished_at=datetime.utcnow(),
        checks_json=[
            {
                "name": "pytest",
                "status": "passed",
                "exit_code": 0,
                "duration_ms": 1200,
                "command": ["python", "-m", "pytest", "-q"],
                "artifact_id": "artifact-1",
                "reason": "Command exited cleanly with code 0",
            }
        ],
        result_json={
            "number": 42,
            "html_url": "https://github.com/automation-org/service/pull/42",
            "draft": True,
        },
    )
    test_session.add(run)
    test_session.add(
        Artifact(
            id="artifact-1",
            workspace_id=ws.id,
            repo_id=repo.id,
            run_id=run.id,
            kind="CHECK_LOG",
            storage_key=f"evidence/{run.id}/pytest.log",
            sha256="b" * 64,
            redaction_level="standard",
        )
    )
    await test_session.commit()

    return {
        "workspace_id": ws.id,
        "repo_id": repo.id,
        "task_id": task.id,
        "run_id": run.id,
    }


@pytest.mark.asyncio
async def test_automation_repositories_read_model(
    automation_env: dict[str, Any],
    auth_client: AsyncClient,
) -> None:
    """The automation screen receives the full consent configuration, not a partial summary."""
    res = await auth_client.get("/api/v1/automation/repositories")
    assert res.status_code == 200
    repos = res.json()
    assert len(repos) == 1
    repo = repos[0]
    assert repo["id"] == automation_env["repo_id"]
    assert repo["enable_monitoring"] is True
    assert repo["enable_diagnosis"] is True
    assert repo["enable_repair"] is True
    assert repo["enable_draft_pr"] is False
    assert repo["require_approval"] is True
    assert repo["allowed_workflows"] == ["CI_REPAIR", "ISSUE_TO_PR"]
    assert repo["allowed_branches"] == ["orion/*"]
    assert "access_token" not in repo
    assert "encrypted" not in repo


@pytest.mark.asyncio
async def test_update_repository_automation_controls(
    automation_env: dict[str, Any],
    auth_client: AsyncClient,
    test_session: AsyncSession,
) -> None:
    """Every operator control is persisted and audited."""
    payload = {
        "enable_monitoring": False,
        "enable_diagnosis": False,
        "enable_repair": True,
        "enable_draft_pr": True,
        "require_approval": False,
        "model_name": "gpt-5-mini",
        "max_runtime_minutes": 30,
        "max_cost_usd": 2.5,
        "max_repair_attempts": 2,
        "allowed_workflows": ["CI_REPAIR"],
        "allowed_branches": ["orion/*", "fix/*"],
    }
    res = await auth_client.patch(
        f"/api/v1/repos/{automation_env['repo_id']}/automation", json=payload
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["enable_monitoring"] is False
    assert body["enable_diagnosis"] is False
    assert body["enable_draft_pr"] is True
    assert body["require_approval"] is False
    assert body["model_name"] == "gpt-5-mini"
    assert body["max_runtime_minutes"] == 30
    assert body["max_cost_usd"] == 2.5
    assert body["max_repair_attempts"] == 2
    assert body["allowed_workflows"] == ["CI_REPAIR"]
    assert body["allowed_branches"] == ["orion/*", "fix/*"]

    audit_stmt = select(AuditEvent).where(
        AuditEvent.repo_id == automation_env["repo_id"],
        AuditEvent.action == "repo.automation_policy_updated",
    )
    audit = (await test_session.execute(audit_stmt)).scalars().first()
    assert audit is not None
    assert audit.metadata_json["enable_diagnosis"] is False
    assert audit.metadata_json["allowed_branches"] == ["orion/*", "fix/*"]


@pytest.mark.asyncio
async def test_task_detail_returns_persisted_checks_and_artifacts(
    automation_env: dict[str, Any],
    auth_client: AsyncClient,
) -> None:
    """Mission Control evidence is sourced from persisted check/artifact rows."""
    res = await auth_client.get(f"/api/v1/tasks/{automation_env['task_id']}")
    assert res.status_code == 200
    detail = res.json()
    assert detail["checks"] == [
        {
            "name": "pytest",
            "status": "passed",
            "exit_code": 0,
            "duration_ms": 1200,
            "command": ["python", "-m", "pytest", "-q"],
            "artifact_id": "artifact-1",
            "reason": "Command exited cleanly with code 0",
        }
    ]
    assert detail["artifacts"][0]["sha256"] == "b" * 64
    assert detail["artifacts"][0]["kind"] == "CHECK_LOG"
    assert detail["result"]["draft"] is True
    assert detail["result"]["html_url"].endswith("/pull/42")
