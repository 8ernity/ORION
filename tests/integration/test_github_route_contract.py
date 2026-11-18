"""Local contract/security checks. These do not substitute for live GitHub acceptance."""

import pytest
from httpx import AsyncClient
from orion_api.config import Settings, get_settings
from orion_api.main import create_app
from orion_api.services.github_configuration import github_configuration


def test_frontend_routes_are_in_openapi() -> None:
    paths = create_app().openapi()["paths"]
    for path, method in (
        ("/api/v1/auth/me", "get"),
        ("/api/v1/auth/logout", "post"),
        ("/api/v1/github/health", "get"),
        ("/api/v1/auth/github/start", "get"),
        ("/api/v1/auth/github/callback", "get"),
        ("/api/v1/github/installations/start", "post"),
        ("/api/v1/github/installations/callback", "get"),
        ("/api/v1/github/installations/{installation_id}/sync", "post"),
    ):
        assert method in paths[path]
    assert "/api/v1/auth/github/configure" not in paths
    assert "/api/v1/auth/github/manifest-form" not in paths


@pytest.mark.asyncio
async def test_health_is_public_and_reports_missing_credentials(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = get_settings()
    for name in (
        "github_client_id",
        "github_client_secret",
        "github_app_id",
        "github_app_private_key",
        "github_private_key_path",
    ):
        monkeypatch.setattr(settings, name, None)
    monkeypatch.setattr(settings, "github_oauth_client_id", "dummy-client-id")
    response = await client.get("/api/v1/github/health")
    assert response.status_code == 200
    health = response.json()
    assert health["status"] == "not_configured"
    assert not health["app_verified"] and not health["account_connected"]
    assert not health["oauth_configured"] and not health["app_configured"]
    assert health["installations_count"] == 0
    assert health["callback_url"].endswith("/api/v1/auth/github/callback")
    assert "no-store" in response.headers["cache-control"]


def test_health_rejects_invalid_key_and_does_not_echo_secrets() -> None:
    settings = Settings(
        GITHUB_APP_ID="123",
        GITHUB_CLIENT_ID="Iv1.example",
        GITHUB_CLIENT_SECRET="private-client-secret",
        GITHUB_APP_PRIVATE_KEY="private-invalid-key",
    )
    health = github_configuration(settings)
    assert health.oauth_configured and not health.app_configured
    assert "private-client-secret" not in health.model_dump_json()
    assert "private-invalid-key" not in health.model_dump_json()


@pytest.mark.asyncio
async def test_current_user_aliases_and_csrf(auth_client: AsyncClient) -> None:
    canonical = await auth_client.get("/api/v1/auth/me")
    legacy = await auth_client.get("/auth/me")
    assert canonical.status_code == legacy.status_code == 200
    assert canonical.json() == legacy.json()
    assert canonical.json()["workspaces"]
    auth_client.headers.pop("X-CSRF-Token", None)
    assert (await auth_client.post("/api/v1/auth/logout")).status_code == 403


@pytest.mark.asyncio
async def test_cors_allows_configured_frontend_only(client: AsyncClient) -> None:
    headers = {
        "Origin": "http://localhost:3000",
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "content-type,x-csrf-token",
    }
    response = await client.options("/api/v1/github/installations/start", headers=headers)
    assert response.status_code == 200
    assert response.headers["access-control-allow-credentials"] == "true"
    headers["Origin"] = "https://untrusted.example"
    rejected = await client.options("/api/v1/github/installations/start", headers=headers)
    assert "access-control-allow-origin" not in rejected.headers


@pytest.mark.asyncio
async def test_oauth_browser_callback_clears_state_and_exposes_workspace(client: AsyncClient) -> None:
    started = await client.get("/api/v1/auth/github/start")
    state = started.json()["state"]
    response = await client.get(
        f"/api/v1/auth/github/callback?state={state}&code=test", headers={"Accept": "text/html"}
    )
    assert response.status_code == 303
    assert "orion_oauth_state" not in client.cookies
    assert "httponly" in next(
        cookie.lower()
        for cookie in response.headers.get_list("set-cookie")
        if cookie.startswith("orion_session=")
    )
    assert (await client.get("/api/v1/auth/me")).json()["workspaces"]


@pytest.mark.asyncio
async def test_oauth_unissued_state_is_rejected_in_development(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "app_env", "development")
    client.cookies.set("orion_oauth_state", "forged:verifier")
    response = await client.get("/api/v1/auth/github/callback?state=forged&code=invalid")
    assert response.status_code == 400
    assert "OAUTH_STATE_UNKNOWN" in response.text
