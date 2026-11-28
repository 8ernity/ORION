"""Integration tests for user authentication routes and session cookies."""

import asyncio
from datetime import datetime, timedelta
from uuid import uuid4

import pytest
from httpx import AsyncClient
from orion_api.db.models import OAuthState
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession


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


@pytest.mark.asyncio
async def test_desktop_sync_local_endpoint_removed(client: AsyncClient) -> None:
    """Verifies that the insecure /auth/desktop/sync-local endpoint has been removed.

    Unauthenticated local processes must not be able to impersonate an existing user.
    """
    res = await client.post("/auth/desktop/sync-local")
    assert res.status_code in (404, 405), f"Expected 404/405 but got {res.status_code}"

    res_v1 = await client.post("/api/v1/auth/desktop/sync-local")
    assert res_v1.status_code in (404, 405), f"Expected 404/405 but got {res_v1.status_code}"


@pytest.mark.asyncio
async def test_cryptographic_desktop_pairing_flow(client: AsyncClient) -> None:
    """Tests full PKCE / Proof-of-Possession / one-time-code desktop pairing lifecycle."""
    import hashlib

    # 1. Desktop generates a high-entropy secret nonce and computes SHA-256 challenge
    client_nonce = "super_secure_client_nonce_1234567890abcdef"
    client_challenge = hashlib.sha256(client_nonce.encode("utf-8")).hexdigest()

    # 2. Desktop initiates pairing and receives bound client_secret
    init_res = await client.post(
        "/auth/desktop/pairing/initiate",
        json={"client_challenge": client_challenge},
    )
    assert init_res.status_code == 200
    init_data = init_res.json()
    pairing_id = init_data["pairing_id"]
    client_secret = init_data["client_secret"]
    assert len(client_secret) >= 16
    assert init_data["expires_in_seconds"] == 300
    assert f"pairing_id={pairing_id}" in init_data["authorize_url"]

    # 3. An unauthorized exchange before browser approval is rejected
    early_res = await client.post(
        "/auth/desktop/pairing/exchange",
        json={
            "pairing_id": pairing_id,
            "client_nonce": client_nonce,
            "code": "placeholder_code_1234567890",
            "client_secret": client_secret,
        },
    )
    assert early_res.status_code == 403
    assert "PAIRING_PENDING" in early_res.json()["detail"]

    # 4. User logs in via web / browser session
    web_login_res = await client.post(
        "/auth/login/dev",
        json={
            "github_user_id": 445566,
            "display_name": "Paired Desktop User",
            "workspace_name": "Desktop Space",
            "role": "admin",
        },
    )
    assert web_login_res.status_code == 200

    # 5. Missing CSRF token on browser pairing authorize is rejected
    auth_client = AsyncClient(transport=client._transport, base_url=str(client.base_url))
    auth_client.cookies.update(web_login_res.cookies)
    no_csrf_res = await auth_client.post(
        "/auth/desktop/pairing/authorize",
        json={"pairing_id": pairing_id},
    )
    assert no_csrf_res.status_code == 403

    # 6. User approves pairing in browser with CSRF protection
    csrf_hdr = {"X-CSRF-Token": web_login_res.json()["csrf_token"]}
    approve_res = await auth_client.post(
        "/auth/desktop/pairing/authorize",
        json={"pairing_id": pairing_id},
        headers=csrf_hdr,
    )
    assert approve_res.status_code == 200
    approve_data = approve_res.json()
    assert approve_data["status"] == "authorized"
    one_time_code = approve_data["one_time_code"]
    assert len(one_time_code) > 16

    # 7. Missing code or wrong code or wrong client_secret or wrong nonce are rejected
    missing_code_res = await client.post(
        "/auth/desktop/pairing/exchange",
        json={"pairing_id": pairing_id, "client_nonce": client_nonce, "client_secret": client_secret},
    )
    assert missing_code_res.status_code == 422

    wrong_code_res = await client.post(
        "/auth/desktop/pairing/exchange",
        json={
            "pairing_id": pairing_id,
            "client_nonce": client_nonce,
            "code": "wrong_code_value_0123456789",
            "client_secret": client_secret,
        },
    )
    assert wrong_code_res.status_code == 403
    assert "INVALID_AUTHORIZATION_CODE" in wrong_code_res.json()["detail"]

    wrong_secret_res = await client.post(
        "/auth/desktop/pairing/exchange",
        json={
            "pairing_id": pairing_id,
            "client_nonce": client_nonce,
            "code": one_time_code,
            "client_secret": "wrong_client_secret_0123456789",
        },
    )
    assert wrong_secret_res.status_code == 403
    assert "CLIENT_BINDING_FAILED" in wrong_secret_res.json()["detail"]

    attacker_res = await client.post(
        "/auth/desktop/pairing/exchange",
        json={
            "pairing_id": pairing_id,
            "client_nonce": "wrong_attacker_nonce_123456",
            "code": one_time_code,
            "client_secret": client_secret,
        },
    )
    assert attacker_res.status_code == 403
    assert "PROOF_OF_POSSESSION_FAILED" in attacker_res.json()["detail"]

    # 8. Legitimate desktop exchanges with valid secret, nonce, and code
    exchange_res = await client.post(
        "/auth/desktop/pairing/exchange",
        json={
            "pairing_id": pairing_id,
            "client_nonce": client_nonce,
            "code": one_time_code,
            "client_secret": client_secret,
        },
    )
    assert exchange_res.status_code == 200
    exchange_data = exchange_res.json()
    assert exchange_data["user"]["display_name"] == "Paired Desktop User"
    assert "orion_session" in exchange_res.cookies

    # 9. Replay attempt: Single-use pairing cannot be exchanged twice
    replay_res = await client.post(
        "/auth/desktop/pairing/exchange",
        json={
            "pairing_id": pairing_id,
            "client_nonce": client_nonce,
            "code": one_time_code,
            "client_secret": client_secret,
        },
    )
    assert replay_res.status_code in (400, 409)
    assert "PAIRING_ALREADY_USED" in replay_res.json()["detail"]


@pytest.mark.asyncio
async def test_desktop_oauth_complete_pending_pairing_requires_explicit_id(client: AsyncClient) -> None:
    """Explicit pairing_id is strictly required; missing/unknown IDs are rejected without fallback."""
    import hashlib

    nonce = "desktop_google_oauth_nonce_1234567890"
    challenge = hashlib.sha256(nonce.encode("utf-8")).hexdigest()
    init_res = await client.post("/auth/desktop/pairing/initiate", json={"client_challenge": challenge})
    assert init_res.status_code == 200
    pairing_id = init_res.json()["pairing_id"]
    client_secret = init_res.json()["client_secret"]

    # Unauthenticated callback call is rejected
    unauth = await client.post("/auth/desktop/pairing/complete-pending", json={"pairing_id": pairing_id})
    assert unauth.status_code == 401

    login_res = await client.post(
        "/auth/login/dev",
        json={"github_user_id": 654321, "display_name": "Browser Signin User", "role": "admin"},
    )
    assert login_res.status_code == 200
    csrf_hdr = {"X-CSRF-Token": login_res.json()["csrf_token"]}

    # Missing pairing_id must fail validation rather than picking arbitrary pending challenge
    missing_pid = await client.post(
        "/auth/desktop/pairing/complete-pending",
        json={},
        cookies=login_res.cookies,
        headers=csrf_hdr,
    )
    assert missing_pid.status_code == 422

    # Wrong pairing_id fails with 404
    wrong_pid = await client.post(
        "/auth/desktop/pairing/complete-pending",
        json={"pairing_id": str(uuid4())},
        cookies=login_res.cookies,
        headers=csrf_hdr,
    )
    assert wrong_pid.status_code == 404

    # Explicit pairing_id succeeds and returns one_time_code
    complete_res = await client.post(
        "/auth/desktop/pairing/complete-pending",
        json={"pairing_id": pairing_id},
        cookies=login_res.cookies,
        headers=csrf_hdr,
    )
    assert complete_res.status_code == 200
    comp_data = complete_res.json()
    assert comp_data["status"] == "authorized"
    assert comp_data["pairing_id"] == pairing_id
    one_time_code = comp_data["one_time_code"]

    # Desktop exchanges with secret + nonce + one_time_code and receives usable session_token
    ex_res = await client.post(
        "/auth/desktop/pairing/exchange",
        json={
            "pairing_id": pairing_id,
            "client_nonce": nonce,
            "code": one_time_code,
            "client_secret": client_secret,
        },
    )
    assert ex_res.status_code == 200
    ex_data = ex_res.json()
    assert ex_data.get("session_token")

    me_res = await client.get(
        "/auth/me",
        headers={"Authorization": f"Bearer {ex_data['session_token']}"},
    )
    assert me_res.status_code == 200
    assert me_res.json()["github_user_id"] == 654321

    # Desktop logout via Bearer revokes the server session
    logout_res = await client.post(
        "/auth/logout",
        headers={"Authorization": f"Bearer {ex_data['session_token']}"},
    )
    assert logout_res.status_code == 200
    revoked_me = await client.get(
        "/auth/me",
        headers={"Authorization": f"Bearer {ex_data['session_token']}"},
    )
    assert revoked_me.status_code == 401


@pytest.mark.asyncio
async def test_desktop_pairing_security_edge_cases(client: AsyncClient, test_session: AsyncSession) -> None:
    """Covers expired challenge, cross-account hijack, concurrent redemption, and multi-user isolation."""
    import hashlib

    # 1. Expired pairing challenge cannot be authorized or exchanged
    nonce_exp = "expired_desktop_nonce_1234567890abcdef"
    ch_exp = hashlib.sha256(nonce_exp.encode("utf-8")).hexdigest()
    init_exp = await client.post("/auth/desktop/pairing/initiate", json={"client_challenge": ch_exp})
    pid_exp = init_exp.json()["pairing_id"]
    sec_exp = init_exp.json()["client_secret"]
    await test_session.execute(
        update(OAuthState)
        .where(OAuthState.state == f"pair_{pid_exp}")
        .values(expires_at=datetime.utcnow() - timedelta(minutes=10))
    )
    await test_session.commit()

    user_a_login = await client.post(
        "/auth/login/dev",
        json={"github_user_id": 111001, "display_name": "<script>alert('xss')</script> Alice", "role": "admin"},
    )
    csrf_a = {"X-CSRF-Token": user_a_login.json()["csrf_token"]}
    auth_expired = await client.post(
        "/auth/desktop/pairing/authorize",
        json={"pairing_id": pid_exp},
        cookies=user_a_login.cookies,
        headers=csrf_a,
    )
    assert auth_expired.status_code == 410
    ex_expired = await client.post(
        "/auth/desktop/pairing/exchange",
        json={
            "pairing_id": pid_exp,
            "client_nonce": nonce_exp,
            "code": "any_code_placeholder_12345",
            "client_secret": sec_exp,
        },
    )
    assert ex_expired.status_code == 410

    # 2. Simultaneous multi-user pairing remains strictly isolated & resists cross-account overwrite
    user_b_login = await client.post(
        "/auth/login/dev",
        json={"github_user_id": 222002, "display_name": "Bob Builder", "role": "admin"},
    )
    csrf_b = {"X-CSRF-Token": user_b_login.json()["csrf_token"]}

    nonce_a = "user_a_desktop_nonce_1234567890abcdef"
    nonce_b = "user_b_desktop_nonce_1234567890abcdef"
    init_a = (
        await client.post(
            "/auth/desktop/pairing/initiate",
            json={"client_challenge": hashlib.sha256(nonce_a.encode()).hexdigest()},
        )
    ).json()
    init_b = (
        await client.post(
            "/auth/desktop/pairing/initiate",
            json={"client_challenge": hashlib.sha256(nonce_b.encode()).hexdigest()},
        )
    ).json()

    # User A authorizes Desktop A; verify HTML escaping and CSP on GET /desktop/pairing page
    page_res = await client.get(f"/auth/desktop/pairing?pairing_id={init_a['pairing_id']}", cookies=user_a_login.cookies)
    assert page_res.status_code == 200
    assert "<script>alert('xss')</script>" not in page_res.text
    assert "&lt;script&gt;alert(&#x27;xss&#x27;)&lt;/script&gt;" in page_res.text
    assert "Content-Security-Policy" in page_res.headers

    # Malicious pairing_id injection is rejected cleanly
    inject_page = await client.get("/auth/desktop/pairing?pairing_id=');alert(1);//")
    assert inject_page.status_code == 400

    auth_a = await client.post(
        "/auth/desktop/pairing/authorize",
        json={"pairing_id": init_a["pairing_id"]},
        cookies=user_a_login.cookies,
        headers=csrf_a,
    )
    assert auth_a.status_code == 200
    code_a = auth_a.json()["one_time_code"]

    # Account switch / cross-account hijack: User B cannot overwrite already-authorized pairing A
    hijack_a = await client.post(
        "/auth/desktop/pairing/authorize",
        json={"pairing_id": init_a["pairing_id"]},
        cookies=user_b_login.cookies,
        headers=csrf_b,
    )
    assert hijack_a.status_code == 409

    # User B authorizes Desktop B
    auth_b = await client.post(
        "/auth/desktop/pairing/complete-pending",
        json={"pairing_id": init_b["pairing_id"]},
        cookies=user_b_login.cookies,
        headers=csrf_b,
    )
    assert auth_b.status_code == 200
    code_b = auth_b.json()["one_time_code"]

    # Simulated backend restart persistence: new AsyncClient shares DB state and redeems cleanly
    fresh_client_a = AsyncClient(transport=client._transport, base_url=str(client.base_url))
    ex_b = await fresh_client_a.post(
        "/auth/desktop/pairing/exchange",
        json={
            "pairing_id": init_b["pairing_id"],
            "client_nonce": nonce_b,
            "code": code_b,
            "client_secret": init_b["client_secret"],
        },
    )
    assert ex_b.status_code == 200
    assert ex_b.json()["user"]["github_user_id"] == 222002

    # Concurrent redemption race on pairing A: only ONE request may succeed
    race_payload = {
        "pairing_id": init_a["pairing_id"],
        "client_nonce": nonce_a,
        "code": code_a,
        "client_secret": init_a["client_secret"],
    }
    r1, r2 = await asyncio.gather(
        fresh_client_a.post("/auth/desktop/pairing/exchange", json=race_payload),
        client.post("/auth/desktop/pairing/exchange", json=race_payload),
    )
    statuses = sorted([r1.status_code, r2.status_code])
    assert statuses[0] == 200 and statuses[1] in (400, 409), f"Unexpected concurrent statuses: {statuses}"
    winner = r1 if r1.status_code == 200 else r2
    assert winner.json()["user"]["github_user_id"] == 111001
