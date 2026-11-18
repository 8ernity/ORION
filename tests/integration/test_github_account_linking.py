"""Integration tests for GitHub account linking, PKCE OAuth flow, and per-repository consent."""

from collections.abc import AsyncGenerator
from datetime import datetime
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from orion_api.db.models import (
    GitHubAccountConnection,
    Installation,
    Repository,
    User,
    Workspace,
    WorkspaceMember,
)
from orion_api.db.session import get_db
from orion_api.main import create_app
from orion_contracts.models import UserRole
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


@pytest.mark.asyncio
async def test_github_oauth_start_and_pkce(test_session: AsyncSession) -> None:
    """Verifies that GET /api/v1/auth/github/start generates PKCE challenge and state cookie."""
    app = create_app()

    async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
        yield test_session

    app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        resp = await client.get("/api/v1/auth/github/start")
        assert resp.status_code == 200
        data = resp.json()
        assert "authorization_url" in data
        assert "state" in data
        assert "code_challenge=" in data["authorization_url"]
        assert "code_challenge_method=S256" in data["authorization_url"]

        # Verify secure state cookie was set
        assert "orion_oauth_state" in resp.cookies
        cookie_val = resp.cookies["orion_oauth_state"]
        parts = cookie_val.split(":")
        assert len(parts) == 2
        assert parts[0] == data["state"]


@pytest.mark.asyncio
async def test_github_oauth_start_unconfigured_in_dev_fails(
    test_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verifies that GET /api/v1/auth/github/start raises 503 in development if GITHUB_CLIENT_ID is unconfigured."""
    from orion_api.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "app_env", "development")
    monkeypatch.setattr(settings, "github_client_id", None)
    monkeypatch.setattr(settings, "github_oauth_client_id", "dummy-client-id")

    app = create_app()

    async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
        yield test_session

    app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        resp = await client.get("/api/v1/auth/github/start")
        assert resp.status_code == 503
        assert "GITHUB_NOT_CONFIGURED" in resp.json()["detail"]


@pytest.mark.asyncio
async def test_unsupported_registration_endpoints_removed(client: AsyncClient) -> None:
    """Global credentials cannot be rewritten through an unauthenticated HTTP route."""
    assert (await client.get("/api/v1/auth/github/manifest-form")).status_code == 404
    assert (await client.get("/api/v1/auth/github/manifest-callback?code=x")).status_code == 404
    assert (
        await client.post(
            "/api/v1/auth/github/configure", json={"client_id": "unexpected", "client_secret": "unexpected"}
        )
    ).status_code == 404


@pytest.mark.asyncio
async def test_github_oauth_callback_validation(test_session: AsyncSession) -> None:
    """Verifies OAuth callback validates state cookie against query parameter."""
    app = create_app()

    async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
        yield test_session

    app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        # 1. Missing cookie -> 400
        res_no_cookie = await client.get("/api/v1/auth/github/callback?code=mock_code&state=fake_state")
        assert res_no_cookie.status_code == 400
        assert "OAUTH_STATE_MISSING" in res_no_cookie.text

        # 2. State mismatch -> 400
        start_res = await client.get("/api/v1/auth/github/start")
        client.cookies.update(start_res.cookies)

        res_mismatch = await client.get("/api/v1/auth/github/callback?code=mock_code&state=wrong_state")
        assert res_mismatch.status_code == 400
        assert "OAUTH_STATE_MISMATCH" in res_mismatch.text

        # 3. Valid callback in test env
        valid_state = start_res.json()["state"]
        res_valid = await client.get(f"/api/v1/auth/github/callback?code=mock_code&state={valid_state}")
        assert res_valid.status_code == 200
        data = res_valid.json()
        assert "csrf_token" in data
        assert data["github_user_id"] == 99887766

        # Check DB connection record created
        conn_stmt = select(GitHubAccountConnection).where(GitHubAccountConnection.github_user_id == 99887766)
        conn = (await test_session.execute(conn_stmt)).scalar_one_or_none()
        assert conn is not None
        assert conn.revoked_at is None
        assert conn.access_token_encrypted is not None


@pytest.mark.asyncio
async def test_repo_enrollment_and_automation_consent(test_session: AsyncSession) -> None:
    """Verifies repo enrollment and fine-grained automation consent toggles."""
    app = create_app()

    async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
        yield test_session

    app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=app)

    # Seed Admin User, Workspace, Installation, and Repository
    user_id = str(uuid4())
    ws_id = str(uuid4())
    inst_id = str(uuid4())
    repo_id = str(uuid4())

    user = User(id=user_id, github_user_id=12345, display_name="Consent Admin")
    ws = Workspace(id=ws_id, name="Security Workspace")
    member = WorkspaceMember(user_id=user_id, workspace_id=ws_id, role=UserRole.ADMIN.value)

    inst = Installation(
        id=inst_id,
        workspace_id=ws_id,
        github_installation_id=8888,
        installation_owner="consent-org",
        account_type="Organization",
        active=True,
        verified_at=datetime.utcnow(),
    )
    repo = Repository(
        id=repo_id,
        workspace_id=ws_id,
        installation_id=inst_id,
        github_repo_id=99999,
        full_name="consent-org/monitored-service",
        default_branch="main",
        is_private=True,
        enabled=False,
        enable_monitoring=False,
        enable_draft_pr=False,
    )

    test_session.add_all([user, ws, member, inst, repo])
    await test_session.commit()

    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        # Login as Admin
        login_res = await client.post(
            "/auth/login/dev",
            json={
                "github_user_id": 12345,
                "display_name": "Consent Admin",
                "workspace_name": "Security Workspace",
            },
        )
        assert login_res.status_code == 200
        client.cookies.update(login_res.cookies)
        csrf = login_res.json()["csrf_token"]
        client.headers["X-CSRF-Token"] = csrf

        # Enroll repo with monitoring enabled and draft PR disabled
        enroll_res = await client.post(
            f"/api/v1/repos/{repo_id}/enroll",
            json={
                "workspace_id": ws_id,
                "enable_monitoring": True,
                "enable_draft_pr": False,
            },
        )
        assert enroll_res.status_code == 200
        enroll_data = enroll_res.json()
        assert enroll_data["enable_monitoring"] is True
        assert enroll_data["enable_draft_pr"] is False
        assert enroll_data["enabled"] is True

        # Toggle draft PR automation on
        patch_res = await client.patch(
            f"/api/v1/repos/{repo_id}/automation",
            json={"enable_draft_pr": True},
        )
        assert patch_res.status_code == 200
        patch_data = patch_res.json()
        assert patch_data["enable_monitoring"] is True
        assert patch_data["enable_draft_pr"] is True

        # Verify DB persisted changes
        await test_session.refresh(repo)
        assert repo.enable_monitoring is True
        assert repo.enable_draft_pr is True
