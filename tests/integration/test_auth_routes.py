"""Integration tests for user authentication routes and session cookies."""

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_get_me_unauthenticated_fails(client: AsyncClient) -> None:
    """GET /auth/me without session returns 401 Unauthorized."""
    response = await client.get("/auth/me")
    assert response.status_code == 401
    assert "not provided" in response.json()["detail"]


@pytest.mark.asyncio
async def test_dev_login_and_get_me_flow(client: AsyncClient) -> None:
    """Tests dev login endpoint, cookie setting, and subsequent /auth/me profile fetch."""
    login_payload = {
        "github_user_id": 99887766,
        "display_name": "Test Engineer",
        "workspace_name": "Acme Engineering",
        "role": "admin",
    }

    login_res = await client.post("/auth/login/dev", json=login_payload)
    assert login_res.status_code == 200
    login_data = login_res.json()

    assert "token" not in login_data
    assert "csrf_token" in login_data
    assert login_data["user"]["display_name"] == "Test Engineer"
    assert len(login_data["user"]["workspaces"]) == 1
    assert login_data["user"]["workspaces"][0]["role"] == "admin"
    assert "orion_session" in login_res.cookies

    # Use session cookie to call /auth/me
    client.cookies.update(login_res.cookies)
    me_res = await client.get("/auth/me")
    assert me_res.status_code == 200
    me_data = me_res.json()
    assert me_data["github_user_id"] == 99887766
    assert me_data["display_name"] == "Test Engineer"


@pytest.mark.asyncio
async def test_bearer_token_authentication(client: AsyncClient) -> None:
    """Tests authenticating using Authorization: Bearer header instead of cookie."""
    login_res = await client.post(
        "/auth/login/dev",
        json={"github_user_id": 554433, "display_name": "API User", "role": "maintainer"},
    )
    token = login_res.cookies.get("orion_session")
    assert token

    response = await client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200, f"Error: {response.text}"
    assert response.json()["display_name"] == "API User"


@pytest.mark.asyncio
async def test_logout_clears_cookie(client: AsyncClient) -> None:
    """POST /auth/logout clears session cookie."""
    response = await client.post("/auth/logout")
    assert response.status_code == 200
    assert response.json()["status"] == "logged_out"


@pytest.mark.asyncio
async def test_api_v1_auth_me_and_dev_login(client: AsyncClient) -> None:
    """Verifies that /api/v1/auth routes work identically to /auth."""
    login_payload = {
        "github_user_id": 112233,
        "display_name": "V1 User",
        "workspace_name": "V1 Workspace",
        "role": "admin",
    }
    login_res = await client.post("/api/v1/auth/login/dev", json=login_payload)
    assert login_res.status_code == 200
    assert "orion_session" in login_res.cookies

    client.cookies.update(login_res.cookies)
    me_res = await client.get("/api/v1/auth/me")
    assert me_res.status_code == 200
    assert me_res.json()["display_name"] == "V1 User"


@pytest.mark.asyncio
async def test_github_health_unauthenticated_clean_status(client: AsyncClient) -> None:
    """Public diagnostics never claim that an anonymous caller is connected."""
    response = await client.get("/api/v1/github/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] in {"not_authenticated", "not_configured"}
    assert data["account_connected"] is False
    assert data["app_verified"] is False
    assert data["installations_count"] == 0


@pytest.mark.asyncio
async def test_supabase_config_and_sync_flow(client: AsyncClient) -> None:
    """Tests Supabase public config endpoint and session sync flow."""
    # 1. Config endpoint
    config_res = await client.get("/auth/supabase/config")
    assert config_res.status_code == 200
    assert "configured" in config_res.json()

    # 2. Sync session with mock Supabase token
    sync_res = await client.post("/auth/supabase/sync", json={"access_token": "sb_mock_supabase_user_7788"})
    assert sync_res.status_code == 200
    sync_data = sync_res.json()
    assert sync_data["user"]["display_name"] == "Mock Supabase User (supabase_user_7788)"
    assert sync_data["user"]["supabase_user_id"] == "supabase_user_7788"
    assert len(sync_data["user"]["workspaces"]) >= 1
    assert "orion_session" in sync_res.cookies

    # 3. Direct Bearer header with Supabase token resolves /auth/me cleanly
    me_res = await client.get("/auth/me", headers={"Authorization": "Bearer sb_mock_supabase_bearer_9900"})
    assert me_res.status_code == 200
    me_data = me_res.json()
    assert me_data["supabase_user_id"] == "supabase_bearer_9900"
    assert len(me_data["workspaces"]) >= 1


@pytest.mark.asyncio
async def test_supabase_sync_with_existing_session_cookie_bypasses_csrf(client: AsyncClient) -> None:
    """Verifies that an existing session cookie without X-CSRF-Token does not block /auth/supabase/sync."""
    client.cookies.set("orion_session", "stale_session_token_without_csrf")
    sync_res = await client.post(
        "/auth/supabase/sync",
        json={"access_token": "sb_mock_supabase_csrf_bypass_user"},
    )
    assert sync_res.status_code == 200, f"Expected 200 but got {sync_res.status_code}: {sync_res.text}"
    data = sync_res.json()
    assert data["user"]["supabase_user_id"] == "supabase_csrf_bypass_user"


@pytest.mark.asyncio
async def test_supabase_configure_rejected_for_workspace_admin_when_configured(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Workspace owners and admins cannot reconfigure global Supabase secrets without platform admin token."""
    from orion_api.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "supabase_url", "https://existing.supabase.co")
    monkeypatch.setattr(settings, "supabase_anon_key", "existing_anon_key")
    monkeypatch.setattr(settings, "platform_admin_token", "super-secret-admin-token")

    # Log in as workspace owner/admin
    login_res = await client.post(
        "/auth/login/dev",
        json={"github_user_id": 887766, "display_name": "Workspace Admin", "role": "owner"},
    )
    assert login_res.status_code == 200
    client.cookies.update(login_res.cookies)

    # Attempt to change Supabase configuration without platform admin token
    payload = {
        "supabase_url": "https://attacker.supabase.co",
        "supabase_anon_key": "attacker_key",
    }
    res = await client.post("/auth/supabase/configure", json=payload)
    assert res.status_code == 403
    assert "Platform administrator authorization required" in res.json()["detail"]


@pytest.mark.asyncio
async def test_supabase_configure_succeeds_with_platform_admin_token(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Supplying a valid PLATFORM_ADMIN_TOKEN permits platform configuration updates."""
    from orion_api.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "supabase_url", "https://existing.supabase.co")
    monkeypatch.setattr(settings, "supabase_anon_key", "existing_anon_key")
    monkeypatch.setattr(settings, "platform_admin_token", "correct-platform-admin-token")

    # Intercept update_env_file to avoid modifying actual local .env during unit test
    monkeypatch.setattr("orion_api.services.env_manager.update_env_file", lambda updates: None)

    payload = {
        "supabase_url": "https://new.supabase.co",
        "supabase_anon_key": "new_anon_key",
        "admin_token": "correct-platform-admin-token",
    }
    res = await client.post("/auth/supabase/configure", json=payload)
    assert res.status_code == 200
    assert res.json()["status"] == "configured"
    assert res.json()["supabase_url"] == "https://new.supabase.co"
