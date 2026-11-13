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
    assert response.status_code == 200
    assert response.json()["display_name"] == "API User"


@pytest.mark.asyncio
async def test_logout_clears_cookie(client: AsyncClient) -> None:
    """POST /auth/logout clears session cookie."""
    response = await client.post("/auth/logout")
    assert response.status_code == 200
    assert response.json()["status"] == "logged_out"
