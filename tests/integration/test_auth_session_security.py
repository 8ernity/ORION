"""Security regressions for revocable sessions and single-use OAuth state."""

from datetime import datetime, timedelta
from uuid import uuid4

import pytest
from fastapi import HTTPException
from httpx import AsyncClient
from orion_api.auth.server_sessions import (
    consume_oauth_state,
    create_auth_session,
    create_oauth_state,
)
from orion_api.auth.session import sign_token
from orion_api.config import get_settings
from orion_api.db.models import AuthSession, User
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


@pytest.mark.asyncio
async def test_logout_revokes_existing_signed_token(auth_client: AsyncClient) -> None:
    """A copied cookie must stop working immediately after logout."""
    token = auth_client.cookies.get("orion_session")
    assert token

    logout_res = await auth_client.post("/auth/logout")
    assert logout_res.status_code == 200

    # Replay the pre-logout cookie explicitly: the signature is still valid, but
    # the server-side session must have been revoked.
    replay = await auth_client.get(
        "/auth/me", headers={"Authorization": f"Bearer {token}"}
    )
    assert replay.status_code == 401


@pytest.mark.asyncio
async def test_oauth_state_is_single_use(test_session: AsyncSession) -> None:
    """Consuming an OAuth state twice must be rejected as a replay."""
    state_value = f"state-{uuid4()}"
    verifier = f"verifier-{uuid4()}"
    await create_oauth_state(
        test_session, state=state_value, code_verifier=verifier
    )

    first = await consume_oauth_state(
        test_session,
        state=state_value,
        cookie_verifier=verifier,
        require_server_state=True,
    )
    assert first.state == state_value

    with pytest.raises(HTTPException) as exc_info:
        await consume_oauth_state(
            test_session,
            state=state_value,
            cookie_verifier=verifier,
            require_server_state=True,
        )
    assert exc_info.value.status_code == 400
    assert "OAUTH_STATE_REPLAY" in exc_info.value.detail


@pytest.mark.asyncio
async def test_oauth_state_rejects_forged_pkce_verifier(test_session: AsyncSession) -> None:
    """A state issued by the server cannot be paired with an attacker verifier."""
    state_value = f"state-{uuid4()}"
    await create_oauth_state(
        test_session, state=state_value, code_verifier=f"real-{uuid4()}"
    )

    with pytest.raises(HTTPException) as exc_info:
        await consume_oauth_state(
            test_session,
            state=state_value,
            cookie_verifier="attacker-verifier",
            require_server_state=True,
        )
    assert exc_info.value.status_code == 400
    assert "OAUTH_STATE_MISMATCH" in exc_info.value.detail


@pytest.mark.asyncio
async def test_oauth_state_rejects_unknown_state_in_production_mode(
    test_session: AsyncSession,
) -> None:
    """When server state is required, an unissued state is rejected."""
    with pytest.raises(HTTPException) as exc_info:
        await consume_oauth_state(
            test_session,
            state=f"never-issued-{uuid4()}",
            cookie_verifier="anything",
            require_server_state=True,
        )
    assert exc_info.value.status_code == 400
    assert "OAUTH_STATE_UNKNOWN" in exc_info.value.detail


@pytest.mark.asyncio
async def test_session_cannot_be_rebound_to_another_user(test_session: AsyncSession) -> None:
    """A token carrying another user's ID with a stolen sid must be rejected."""
    user = User(
        id=str(uuid4()),
        github_user_id=918273,
        display_name="Session Owner",
    )
    attacker = User(
        id=str(uuid4()),
        github_user_id=918274,
        display_name="Session Attacker",
    )
    test_session.add_all([user, attacker])
    await test_session.flush()

    session = await create_auth_session(test_session, user_id=user.id)
    await test_session.commit()

    settings = get_settings()
    forged = sign_token(
        {"user_id": attacker.id, "sid": session.id}, settings.session_secret
    )

    # Import here to exercise the real dependency path against the test DB.
    from orion_api.auth.dependencies import get_current_user

    with pytest.raises(HTTPException) as exc_info:
        await get_current_user(
            request=None,  # type: ignore[arg-type]
            authorization=None,
            orion_session=forged,
            db=test_session,
        )
    assert exc_info.value.status_code == 401


@pytest.mark.asyncio
async def test_expired_server_session_is_rejected(test_session: AsyncSession) -> None:
    """Expiry is enforced from the database row, not only from the signed TTL."""
    user = User(id=str(uuid4()), github_user_id=918275, display_name="Expired")
    test_session.add(user)
    await test_session.flush()

    session = AuthSession(
        id=str(uuid4()),
        user_id=user.id,
        method="dev",
        created_at=datetime.utcnow() - timedelta(hours=2),
        last_seen_at=datetime.utcnow() - timedelta(hours=2),
        expires_at=datetime.utcnow() - timedelta(minutes=1),
    )
    test_session.add(session)
    await test_session.commit()

    from orion_api.auth.server_sessions import validate_auth_session

    with pytest.raises(HTTPException) as exc_info:
        await validate_auth_session(
            test_session, session_id=session.id, user_id=user.id
        )
    assert exc_info.value.status_code == 401

    row = (
        await test_session.execute(
            select(AuthSession).where(AuthSession.id == session.id)
        )
    ).scalar_one()
    assert row.expires_at <= datetime.utcnow()
