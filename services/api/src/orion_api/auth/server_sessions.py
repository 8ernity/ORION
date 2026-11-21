"""Server-side auth session and OAuth state persistence.

Signed cookies alone cannot be revoked. Every token issued by ORION now carries a
``sid`` claim that maps to a row in ``auth_sessions``. Logout, GitHub disconnect,
and incident response therefore revoke access immediately instead of waiting for
the token to expire.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from orion_api.db.models import AuthSession, OAuthState

SESSION_TTL_SECONDS = 24 * 60 * 60
OAUTH_STATE_TTL_SECONDS = 10 * 60


def _utcnow() -> datetime:
    return datetime.utcnow()


async def create_auth_session(
    db: AsyncSession,
    *,
    user_id: str,
    method: str = "oauth",
    user_agent: str | None = None,
    ip_address: str | None = None,
    ttl_seconds: int = SESSION_TTL_SECONDS,
) -> AuthSession:
    """Creates a server-side session row and flushes it so the ID is available."""
    now = _utcnow()
    session = AuthSession(
        user_id=user_id,
        method=method,
        user_agent=(user_agent or "")[:500] or None,
        ip_address=(ip_address or "")[:64] or None,
        created_at=now,
        last_seen_at=now,
        expires_at=now + timedelta(seconds=ttl_seconds),
    )
    db.add(session)
    await db.flush()
    return session


async def validate_auth_session(
    db: AsyncSession,
    *,
    session_id: str,
    user_id: str,
) -> AuthSession:
    """Validates that a server-side session exists, belongs to the user, and is live."""
    stmt = select(AuthSession).where(AuthSession.id == str(session_id))
    result = await db.execute(stmt)
    session = result.scalar_one_or_none()

    now = _utcnow()
    if (
        session is None
        or session.revoked_at is not None
        or session.expires_at <= now
        or session.user_id != str(user_id)
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session has been revoked or expired",
        )

    session.last_seen_at = now
    return session


async def revoke_auth_session(db: AsyncSession, session_id: str) -> bool:
    """Revokes a single server-side session. Returns True when a row was updated."""
    stmt = select(AuthSession).where(AuthSession.id == str(session_id))
    result = await db.execute(stmt)
    session = result.scalar_one_or_none()
    if not session or session.revoked_at is not None:
        return False
    session.revoked_at = _utcnow()
    await db.commit()
    return True


async def revoke_user_sessions(db: AsyncSession, user_id: str) -> int:
    """Revokes every live session for a user (used on GitHub disconnect)."""
    stmt = select(AuthSession).where(AuthSession.user_id == str(user_id), AuthSession.revoked_at.is_(None))
    result = await db.execute(stmt)
    sessions = result.scalars().all()
    now = _utcnow()
    for session in sessions:
        session.revoked_at = now
    if sessions:
        await db.commit()
    return len(sessions)


async def create_oauth_state(
    db: AsyncSession,
    *,
    state: str,
    code_verifier: str,
    redirect_uri: str | None = None,
    initiating_user_id: str | None = None,
    ttl_seconds: int = OAUTH_STATE_TTL_SECONDS,
) -> OAuthState:
    """Persists a single-use OAuth state with its PKCE verifier."""
    now = _utcnow()
    record = OAuthState(
        state=state,
        code_verifier=code_verifier,
        redirect_uri=redirect_uri,
        initiating_user_id=initiating_user_id,
        created_at=now,
        expires_at=now + timedelta(seconds=ttl_seconds),
    )
    db.add(record)
    await db.commit()
    return record


async def consume_oauth_state(
    db: AsyncSession,
    *,
    state: str,
    cookie_verifier: str | None,
    require_server_state: bool,
) -> OAuthState:
    """Validates and atomically consumes a server-side OAuth state record.

    ``require_server_state`` is True in production. Development/test keeps a
    cookie-only fallback so local OAuth runs against mocked providers continue to
    work, but the state must still match the PKCE verifier stored in the cookie.
    """
    stmt = select(OAuthState).where(OAuthState.state == state)
    result = await db.execute(stmt)
    record = result.scalar_one_or_none()
    now = _utcnow()

    if record is None:
        if require_server_state:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="OAUTH_STATE_UNKNOWN: OAuth state was not issued by this server.",
            )
        if not cookie_verifier:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="OAUTH_STATE_MISSING: Missing or expired OAuth state cookie.",
            )
        # Non-production compatibility record: never persisted, single request.
        return OAuthState(
            state=state,
            code_verifier=cookie_verifier,
            created_at=now,
            expires_at=now,
        )

    if record.consumed_at is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="OAUTH_STATE_REPLAY: OAuth state has already been used.",
        )
    if record.expires_at <= now:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="OAUTH_STATE_EXPIRED: OAuth state has expired.",
        )
    if cookie_verifier is not None and cookie_verifier != record.code_verifier:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="OAUTH_STATE_MISMATCH: Forged or expired OAuth state parameter.",
        )

    consumed = await db.execute(
        update(OAuthState)
        .where(
            OAuthState.id == record.id,
            OAuthState.consumed_at.is_(None),
            OAuthState.expires_at > now,
        )
        .values(consumed_at=now)
        .returning(OAuthState.id)
    )
    if consumed.scalar_one_or_none() is None:
        await db.rollback()
        raise HTTPException(status_code=400, detail="OAUTH_STATE_REPLAY: OAuth state has already been used.")
    await db.commit()
    return record
