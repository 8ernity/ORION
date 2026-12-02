"""Regression tests for linking GitHub while signed in through cloud auth.

The provider identity below is a test fixture, not a live OAuth verification.
"""

from typing import Any
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import pytest
from httpx import AsyncClient
from orion_api.auth.crypto import encrypt_token
from orion_api.auth.server_sessions import create_auth_session
from orion_api.auth.session import sign_token
from orion_api.config import get_settings
from orion_api.db.models import (
    AuthSession,
    GitHubAccountConnection,
    OAuthState,
    User,
    Workspace,
    WorkspaceMember,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

GITHUB_ID = 99887766


@pytest.fixture(autouse=True)
def isolated_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "github_client_secret", "dummy-secret")


async def sign_in(client: AsyncClient, db: AsyncSession, user: User) -> AuthSession:
    session = await create_auth_session(db, user_id=user.id, method="supabase")
    client.cookies.set(
        "orion_session",
        sign_token({"user_id": user.id, "sid": session.id}, get_settings().session_secret),
    )
    return session


async def cloud_user(db: AsyncSession) -> tuple[User, Workspace]:
    user = User(id=str(uuid4()), supabase_user_id=str(uuid4()), display_name="Cloud user")
    workspace = Workspace(id=str(uuid4()), name="Existing cloud workspace")
    db.add_all([user, workspace])
    await db.flush()
    db.add(WorkspaceMember(user_id=user.id, workspace_id=workspace.id, role="owner"))
    await db.commit()
    return user, workspace


@pytest.mark.asyncio
async def test_connect_preserves_cloud_identity_and_workspace(
    client: AsyncClient, test_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    user, workspace = await cloud_user(test_session)
    await sign_in(client, test_session, user)

    # Native cookie authentication must not call Supabase merely because it is configured.
    async def unexpected_supabase(*args: Any, **kwargs: Any) -> None:
        pytest.fail("A native session was incorrectly sent to Supabase")

    monkeypatch.setattr(get_settings(), "supabase_url", "https://configured.supabase.co")
    monkeypatch.setattr("orion_api.auth.dependencies.verify_supabase_token", unexpected_supabase)
    started = await client.get("/api/v1/auth/github/start")
    assert started.status_code == 200
    state = started.json()["state"]
    record = await test_session.scalar(select(OAuthState).where(OAuthState.state == state))
    assert record is not None
    assert record.initiating_user_id == user.id
    callback = await client.get(
        "/api/v1/auth/github/callback", params={"code": "test-code", "state": state}
    )
    assert callback.status_code == 200, callback.text
    assert callback.json()["user_id"] == user.id
    connection = await test_session.scalar(select(GitHubAccountConnection))
    assert connection is not None
    assert connection.user_id == user.id
    assert user.github_user_id == GITHUB_ID
    memberships = (await test_session.scalars(select(WorkspaceMember))).all()
    assert [(m.user_id, m.workspace_id, m.role) for m in memberships] == [
        (user.id, workspace.id, "owner")
    ]
    me = await client.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["id"] == user.id


@pytest.mark.asyncio
async def test_reconnect_recovers_legacy_duplicate_without_losing_workspaces(
    client: AsyncClient, test_session: AsyncSession
) -> None:
    user, shared_workspace = await cloud_user(test_session)
    old_user = User(id=str(uuid4()), github_user_id=GITHUB_ID, display_name="GitHub-only user")
    old_workspace = Workspace(id=str(uuid4()), name="Existing GitHub workspace")
    test_session.add_all([old_user, old_workspace])
    await test_session.flush()
    test_session.add_all([
        WorkspaceMember(user_id=old_user.id, workspace_id=old_workspace.id, role="owner"),
        WorkspaceMember(user_id=old_user.id, workspace_id=shared_workspace.id, role="viewer"),
        GitHubAccountConnection(
            user_id=old_user.id, github_user_id=GITHUB_ID, github_username="old-name",
            access_token_encrypted=encrypt_token("old-test-token"),
        ),
    ])
    await test_session.commit()
    old_session = await create_auth_session(test_session, user_id=old_user.id, method="oauth")
    await sign_in(client, test_session, user)
    started = await client.get("/api/v1/auth/github/start")
    callback = await client.get(
        "/api/v1/auth/github/callback",
        params={"code": "test-code", "state": started.json()["state"]},
        headers={"Accept": "text/html"},
    )
    assert callback.status_code == 303, callback.text
    assert callback.headers["location"].endswith("/integrations?github_connected=true")
    assert old_user.github_user_id is None
    assert user.github_user_id == GITHUB_ID
    conn_rec = await test_session.scalar(select(GitHubAccountConnection))
    assert conn_rec is not None
    assert conn_rec.user_id == user.id
    await test_session.refresh(old_session)
    assert old_session.revoked_at is not None
    memberships = (await test_session.scalars(select(WorkspaceMember))).all()
    assert {(m.user_id, m.workspace_id, m.role) for m in memberships} == {
        (user.id, shared_workspace.id, "owner"), (user.id, old_workspace.id, "owner")
    }
    assert await test_session.get(User, old_user.id) is not None


@pytest.mark.asyncio
@pytest.mark.parametrize("switch_account", [False, True])
async def test_callback_rejects_logout_or_account_switch(
    client: AsyncClient, test_session: AsyncSession, switch_account: bool
) -> None:
    user, _ = await cloud_user(test_session)
    await sign_in(client, test_session, user)
    started = await client.get("/api/v1/auth/github/start")
    client.cookies.delete("orion_session")
    if switch_account:
        other, _ = await cloud_user(test_session)
        await sign_in(client, test_session, other)
    callback = await client.get(
        "/api/v1/auth/github/callback",
        params={"code": "test-code", "state": started.json()["state"]},
    )
    assert callback.status_code == 403
    assert "OAUTH_ACCOUNT_CHANGED" in callback.text
    assert await test_session.scalar(select(GitHubAccountConnection)) is None
    assert user.github_user_id is None


@pytest.mark.asyncio
@pytest.mark.parametrize("conflict", ["another_cloud_user", "different_github_account"])
async def test_callback_does_not_overwrite_existing_identity(
    client: AsyncClient, test_session: AsyncSession, conflict: str
) -> None:
    user, _ = await cloud_user(test_session)
    if conflict == "another_cloud_user":
        other, _ = await cloud_user(test_session)
        other.github_user_id = GITHUB_ID
    else:
        user.github_user_id = 1234
    await test_session.commit()
    await sign_in(client, test_session, user)
    started = await client.get("/api/v1/auth/github/start")
    callback = await client.get(
        "/api/v1/auth/github/callback",
        params={"code": "test-code", "state": started.json()["state"]},
    )
    assert callback.status_code == 409
    assert "GITHUB_ACCOUNT_CONFLICT" in callback.text
    assert await test_session.scalar(select(GitHubAccountConnection)) is None


@pytest.mark.asyncio
async def test_expired_login_does_not_silently_start_anonymous_oauth(client: AsyncClient) -> None:
    client.cookies.set("orion_session", "expired-session")
    response = await client.get("/api/v1/auth/github/start")
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_desktop_oauth_preserves_localhost_callback_and_links_without_browser_cookies(
    client: AsyncClient, test_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    user, _ = await cloud_user(test_session)
    session = await create_auth_session(test_session, user_id=user.id, method="supabase")
    await test_session.commit()
    bearer = sign_token({"user_id": user.id, "sid": session.id}, get_settings().session_secret)
    monkeypatch.setattr(get_settings(), "api_base_url", "http://localhost:8000")

    started = await client.get(
        "/api/v1/auth/github/start",
        params={"desktop": "true"},
        headers={"Authorization": f"Bearer {bearer}", "Host": "127.0.0.1:8000"},
    )
    assert started.status_code == 200
    data = started.json()
    assert data["state"].startswith("desktop_")
    auth_qs = parse_qs(urlparse(data["authorization_url"]).query)
    assert auth_qs["redirect_uri"] == ["http://localhost:8000/api/v1/auth/github/callback"]

    # External browser callback has neither desktop cookies nor bearer token.
    client.cookies.clear()
    callback = await client.get(
        "/api/v1/auth/github/callback",
        params={"code": "test-code", "state": data["state"]},
        headers={"Accept": "text/html"},
    )
    assert callback.status_code == 200
    assert "GitHub Account Connected" in callback.text
    connection = await test_session.scalar(select(GitHubAccountConnection))
    assert connection is not None
    assert connection.user_id == user.id


@pytest.mark.asyncio
async def test_duplicate_display_name_creates_distinct_workspace_name(
    test_session: AsyncSession,
) -> None:
    from orion_api.auth.supabase import get_or_create_supabase_user

    first = await get_or_create_supabase_user(
        test_session,
        {
            "sub": str(uuid4()),
            "email": "one@example.com",
            "email_confirmed_at": "2026-01-01T00:00:00Z",
            "user_metadata": {"full_name": "Same Name"},
            "app_metadata": {"provider": "google"},
        },
    )
    second = await get_or_create_supabase_user(
        test_session,
        {
            "sub": str(uuid4()),
            "email": "two@example.com",
            "email_confirmed_at": "2026-01-01T00:00:00Z",
            "user_metadata": {"full_name": "Same Name"},
            "app_metadata": {"provider": "google"},
        },
    )
    first_ws = await test_session.scalar(
        select(Workspace).join(WorkspaceMember).where(WorkspaceMember.user_id == first.id)
    )
    second_ws = await test_session.scalar(
        select(Workspace).join(WorkspaceMember).where(WorkspaceMember.user_id == second.id)
    )
    assert first_ws is not None and second_ws is not None
    assert first_ws.id != second_ws.id
    assert first_ws.name == "Same Name's Workspace"
    assert second_ws.name == "Same Name's Workspace (two@example.com)"
