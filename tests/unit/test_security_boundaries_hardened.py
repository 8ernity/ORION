"""Unit tests for hardened security boundaries (Docker sandbox, sensitive file blocks, workspace isolation)."""

from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from fastapi import HTTPException
from orion_api.db.models import (
    Installation,
    Repository,
    User,
    Workspace,
    WorkspaceMember,
)
from orion_api.routes.models import (
    ConfigureProviderRequest,
    configure_provider,
)
from orion_api.routes.sessions import CreateSessionRequest, create_session
from orion_contracts.models import UserRole
from orion_orchestrator.agent_runtime import AgentExecutionRuntime
from orion_worker.sandbox import DockerIsolatedSandboxAdapter
from sqlalchemy.ext.asyncio import AsyncSession


@pytest.mark.asyncio
async def test_docker_sandbox_production_fail_closed() -> None:
    """Verifies DockerIsolatedSandboxAdapter fails closed in production when docker is unavailable."""
    with (
        patch("orion_worker.sandbox.get_settings") as mock_settings,
        patch("shutil.which", return_value=None),
    ):
        mock_settings.return_value.app_env = "production"
        mock_settings.return_value.enable_sandbox_execution = True
        mock_settings.return_value.sandbox_adapter = "docker"
        adapter = DockerIsolatedSandboxAdapter()

        with pytest.raises(Exception, match="SANDBOX_RUNNER_UNAVAILABLE"):
            await adapter.create("test-run-123", "digest", {})


@pytest.mark.asyncio
async def test_session_creation_rejects_foreign_repository(test_session: AsyncSession) -> None:
    """Verifies that creating a session with a repository belonging to another workspace is rejected."""
    ws_a_id = str(uuid4())
    ws_b_id = str(uuid4())
    user_a_id = str(uuid4())
    inst_b_id = str(uuid4())
    repo_b_id = str(uuid4())

    ws_a = Workspace(id=ws_a_id, name="Workspace A")
    ws_b = Workspace(id=ws_b_id, name="Workspace B")
    user_a = User(id=user_a_id, github_user_id=111, display_name="User A")
    member_a = WorkspaceMember(user_id=user_a_id, workspace_id=ws_a_id, role=UserRole.ADMIN.value)

    inst_b = Installation(
        id=inst_b_id,
        workspace_id=ws_b_id,
        github_installation_id=999,
        installation_owner="org-b",
        account_type="Organization",
        active=True,
    )
    repo_b = Repository(
        id=repo_b_id,
        workspace_id=ws_b_id,
        installation_id=inst_b_id,
        github_repo_id=888,
        full_name="org-b/repo-b",
        default_branch="main",
        is_private=True,
        enabled=True,
    )

    test_session.add_all([ws_a, ws_b, user_a, member_a, inst_b, repo_b])
    await test_session.commit()

    req = CreateSessionRequest(
        title="Unauthorized Cross-Workspace Session",
        workspace_id=ws_a_id,
        repo_id=repo_b_id,
    )

    with pytest.raises(HTTPException) as exc_info:
        await create_session(
            body=req,
            user=user_a,
            db=test_session,
        )
    assert exc_info.value.status_code == 403
    assert "does not belong to authorized workspace" in exc_info.value.detail


@pytest.mark.asyncio
async def test_provider_credential_workspace_scoping(test_session: AsyncSession) -> None:
    """Verifies ProviderCredential storage and listing is strictly isolated per workspace."""
    ws_a_id = str(uuid4())
    ws_b_id = str(uuid4())
    user_a_id = str(uuid4())

    ws_a = Workspace(id=ws_a_id, name="Workspace A")
    ws_b = Workspace(id=ws_b_id, name="Workspace B")
    user_a = User(id=user_a_id, github_user_id=111, display_name="User A")
    member_a = WorkspaceMember(user_id=user_a_id, workspace_id=ws_a_id, role=UserRole.ADMIN.value)

    test_session.add_all([ws_a, ws_b, user_a, member_a])
    await test_session.commit()

    # Store credential in Workspace A
    cred_req = ConfigureProviderRequest(
        provider="anthropic",
        api_key="sk-ant-test-key-12345",
        workspace_id=ws_a_id,
    )
    saved = await configure_provider(
        body=cred_req,
        user=user_a,
        db=test_session,
    )
    assert saved["status"] == "configured"
    assert saved["provider"] == "anthropic"

    # User cannot configure credentials for Workspace B (where they are not admin)
    cred_req_b = ConfigureProviderRequest(
        provider="anthropic",
        api_key="sk-ant-test-key-99999",
        workspace_id=ws_b_id,
    )
    with pytest.raises(HTTPException) as exc_info:
        await configure_provider(
            body=cred_req_b,
            user=user_a,
            db=test_session,
        )
    assert exc_info.value.status_code == 403


@pytest.mark.asyncio
async def test_agent_runtime_blocks_sensitive_files() -> None:
    """Verifies that AgentExecutionRuntime denies reading or writing sensitive files (.env, id_rsa, orion.db)."""
    runtime = AgentExecutionRuntime(sandbox_service=AsyncMock())

    # 1. Deny reading .env
    output, meta = await runtime.execute_tool(
        sandbox_id="sbx-123",
        tool_name="read_file",
        args={"path": ".env"},
        execution_mode="autonomous",
    )
    assert meta["status"] == "blocked"
    assert "prohibited by security policy" in output

    # 2. Deny reading id_rsa
    output, meta = await runtime.execute_tool(
        sandbox_id="sbx-123",
        tool_name="read_file",
        args={"path": "keys/id_rsa"},
        execution_mode="autonomous",
    )
    assert meta["status"] == "blocked"
    assert "prohibited by security policy" in output

    # 3. Deny writing to orion.db
    output, meta = await runtime.execute_tool(
        sandbox_id="sbx-123",
        tool_name="write_file",
        args={"path": "data/orion.db", "content": "malicious"},
        execution_mode="autonomous",
    )
    assert meta["status"] == "blocked"
    assert "prohibited by security policy" in output
