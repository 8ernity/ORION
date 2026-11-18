"""Supabase Auth verification and user synchronization for ORION."""

from __future__ import annotations

import base64
import contextlib
import hashlib
import hmac
import json
import logging
import time
from typing import Any
from uuid import uuid4

import httpx
from orion_contracts.models import UserRole
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from orion_api.config import Settings, get_settings
from orion_api.db.models import User, Workspace, WorkspaceMember

logger = logging.getLogger(__name__)

# In-memory cache for token verification to minimize network latency: token -> (user_data, expire_ts)
_VERIFIED_TOKEN_CACHE: dict[str, tuple[dict[str, Any], float]] = {}
CACHE_TTL_SECONDS = 60.0


def decode_jwt_unverified(token: str) -> dict[str, Any] | None:
    """Decodes a JWT payload without verifying its signature."""
    try:
        parts = token.split(".")
        if len(parts) != 3:
            return None
        payload_b64 = parts[1] + "=" * (-len(parts[1]) % 4)
        raw_json = base64.urlsafe_b64decode(payload_b64.encode("utf-8"))
        payload = json.loads(raw_json.decode("utf-8"))
        if isinstance(payload, dict):
            return payload
        return None
    except Exception:
        return None


def verify_hs256_signature(token: str, secret: str) -> bool:
    """Verifies HS256 signature of a JWT against secret."""
    try:
        parts = token.split(".")
        if len(parts) != 3:
            return False
        signing_input = f"{parts[0]}.{parts[1]}".encode("utf-8")
        expected_sig_bytes = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
        expected_sig = base64.urlsafe_b64encode(expected_sig_bytes).decode("utf-8").rstrip("=")
        actual_sig = parts[2].rstrip("=")
        return hmac.compare_digest(expected_sig, actual_sig)
    except Exception:
        return False


def is_supabase_jwt(token: str) -> bool:
    """Checks whether token is formatted as a Supabase JWT based on payload claims."""
    if not token or token.count(".") != 2:
        return False
    payload = decode_jwt_unverified(token)
    if not payload:
        return False
    iss = str(payload.get("iss", ""))
    aud = payload.get("aud")
    role = payload.get("role")
    sub = payload.get("sub")
    return bool(
        "supabase" in iss
        or aud == "authenticated"
        or role == "authenticated"
        or (sub and "@" in str(payload.get("email", "")))
    )


async def verify_supabase_token(token: str, settings: Settings | None = None) -> dict[str, Any] | None:
    """Verifies a Supabase JWT either via secret or by contacting the Supabase Auth API."""
    if not token:
        return None

    now = time.time()
    cached = _VERIFIED_TOKEN_CACHE.get(token)
    if cached and cached[1] > now:
        return cached[0]

    if settings is None:
        settings = get_settings()

    # Handle synthetic test tokens in dev/test
    if settings.app_env in ("development", "test") and token.startswith("sb_mock_"):
        user_id = token[len("sb_mock_") :] or "mock-user-123"
        mock_user = {
            "id": user_id,
            "sub": user_id,
            "email": f"{user_id}@example.com",
            "user_metadata": {
                "full_name": f"Mock Supabase User ({user_id})",
                "avatar_url": "https://avatar.vercel.sh/supabase",
            },
            "app_metadata": {"provider": "supabase"},
        }
        _VERIFIED_TOKEN_CACHE[token] = (mock_user, now + CACHE_TTL_SECONDS)
        return mock_user

    # 1. Verification via JWT secret (HS256) if provided
    if settings.supabase_jwt_secret and verify_hs256_signature(token, settings.supabase_jwt_secret):
        decoded = decode_jwt_unverified(token)
        if decoded:
            exp = decoded.get("exp")
            if exp and now > exp:
                logger.warning("Supabase JWT token has expired")
                return None
            user_data = {
                "id": decoded.get("sub"),
                "sub": decoded.get("sub"),
                "email": decoded.get("email"),
                "user_metadata": decoded.get("user_metadata", {}),
                "app_metadata": decoded.get("app_metadata", {}),
            }
            _VERIFIED_TOKEN_CACHE[token] = (user_data, now + CACHE_TTL_SECONDS)
            return user_data

    # 2. Verification via Supabase Auth API endpoint /auth/v1/user
    if settings.supabase_url:
        supabase_url = settings.supabase_url.rstrip("/")
        headers = {
            "Authorization": f"Bearer {token}",
            "apikey": settings.supabase_anon_key or token,
        }
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                res = await client.get(f"{supabase_url}/auth/v1/user", headers=headers)
                if res.status_code == 200:
                    raw_data = res.json()
                    if isinstance(raw_data, dict):
                        _VERIFIED_TOKEN_CACHE[token] = (raw_data, now + CACHE_TTL_SECONDS)
                        return raw_data
                else:
                    logger.warning("Supabase /auth/v1/user returned %d: %s", res.status_code, res.text)
        except Exception as e:
            logger.error("Error communicating with Supabase Auth: %s", e)

    # 3. Fallback for development/testing if token is an unverified Supabase JWT
    if settings.app_env in ("development", "test") and is_supabase_jwt(token):
        decoded = decode_jwt_unverified(token)
        if decoded and decoded.get("sub"):
            user_data = {
                "id": decoded.get("sub"),
                "sub": decoded.get("sub"),
                "email": decoded.get("email"),
                "user_metadata": decoded.get("user_metadata", {}),
                "app_metadata": decoded.get("app_metadata", {}),
            }
            _VERIFIED_TOKEN_CACHE[token] = (user_data, now + CACHE_TTL_SECONDS)
            return user_data

    return None


async def _merge_duplicate_users(db: AsyncSession, *, source_user: User, target_user: User) -> None:
    """Merges a legacy or duplicate user record into the primary authenticated user."""
    from orion_api.db.models import (
        AuthSession,
        GitHubAccountConnection,
        InstallationSetupState,
        Session as OrionSession,
        WorkspaceMember,
    )
    from sqlalchemy import update

    source_id = source_user.id
    target_id = target_user.id

    # 1. Clear unique fields from source_user so constraints are freed
    source_user.github_user_id = None
    if source_user.email == target_user.email:
        source_user.email = None
    if source_user.supabase_user_id == target_user.supabase_user_id:
        source_user.supabase_user_id = None
    await db.flush()

    # 2. Re-point GitHub account connections
    await db.execute(
        update(GitHubAccountConnection)
        .where(GitHubAccountConnection.user_id == source_id)
        .values(user_id=target_id)
    )

    # 3. Re-point installation setup states
    await db.execute(
        update(InstallationSetupState)
        .where(InstallationSetupState.user_id == source_id)
        .values(user_id=target_id)
    )

    # 4. Re-point interactive sessions
    await db.execute(
        update(OrionSession)
        .where(OrionSession.user_id == source_id)
        .values(user_id=target_id)
    )

    # 5. Re-point auth sessions
    await db.execute(
        update(AuthSession)
        .where(AuthSession.user_id == source_id)
        .values(user_id=target_id)
    )

    # 6. Re-point or prune workspace memberships
    ws_target_res = await db.execute(
        select(WorkspaceMember.workspace_id).where(WorkspaceMember.user_id == target_id)
    )
    target_ws_ids = set(ws_target_res.scalars().all())

    ws_source_res = await db.execute(
        select(WorkspaceMember).where(WorkspaceMember.user_id == source_id)
    )
    for member in ws_source_res.scalars().all():
        if member.workspace_id in target_ws_ids:
            await db.delete(member)
        else:
            member.user_id = target_id

    # 7. Delete duplicate source user
    await db.delete(source_user)
    await db.flush()


async def get_or_create_supabase_user(db: AsyncSession, supabase_data: dict[str, Any]) -> User:
    """Finds or creates a local User and personal Workspace for a verified Supabase account."""
    sub = str(supabase_data.get("id") or supabase_data.get("sub"))
    email = supabase_data.get("email")
    phone = supabase_data.get("phone")
    user_metadata = supabase_data.get("user_metadata") or {}
    display_name = (
        user_metadata.get("full_name")
        or user_metadata.get("name")
        or user_metadata.get("user_name")
        or (email.split("@")[0] if email else (phone if phone else "ORION User"))
    )
    avatar_url = user_metadata.get("avatar_url") or user_metadata.get("picture")

    # Extract GitHub user id if available in identities
    github_user_id: int | None = None
    identities = supabase_data.get("identities") or []
    for identity in identities:
        if identity.get("provider") == "github":
            id_data = identity.get("identity_data") or {}
            raw_id = id_data.get("sub") or id_data.get("provider_id") or identity.get("id")
            if raw_id:
                with contextlib.suppress(ValueError, TypeError):
                    github_user_id = int(raw_id)
            break

    # 1. Lookup by Supabase user id
    stmt = select(User).where(User.supabase_user_id == sub)
    res = await db.execute(stmt)
    user = res.scalar_one_or_none()

    # 2. Lookup by email if not found
    if not user and email:
        stmt = select(User).where(User.email == email)
        res = await db.execute(stmt)
        user = res.scalar_one_or_none()

    # 3. Lookup by github_user_id if not found
    if not user and github_user_id is not None:
        stmt = select(User).where(User.github_user_id == github_user_id)
        res = await db.execute(stmt)
        user = res.scalar_one_or_none()

    if user:
        if not user.supabase_user_id:
            user.supabase_user_id = sub
        if email and not user.email:
            user.email = email
        if avatar_url:
            user.avatar_url = avatar_url
        if github_user_id is not None and user.github_user_id != github_user_id:
            # Check if another user already has this github_user_id
            other_stmt = select(User).where(User.github_user_id == github_user_id)
            other_res = await db.execute(other_stmt)
            other_user = other_res.scalar_one_or_none()
            if other_user and other_user.id != user.id:
                await _merge_duplicate_users(db, source_user=other_user, target_user=user)
            user.github_user_id = github_user_id
    else:
        user = User(
            id=str(uuid4()),
            supabase_user_id=sub,
            email=email,
            display_name=display_name,
            avatar_url=avatar_url,
            github_user_id=github_user_id,
        )
        db.add(user)
        await db.flush()

    # Ensure user has at least one personal workspace
    ws_stmt = select(WorkspaceMember).where(WorkspaceMember.user_id == user.id).limit(1)
    ws_res = await db.execute(ws_stmt)
    has_workspace = ws_res.scalar_one_or_none() is not None

    if not has_workspace:
        personal_ws = Workspace(
            id=str(uuid4()),
            name=f"{display_name}'s Workspace",
        )
        db.add(personal_ws)
        await db.flush()

        member = WorkspaceMember(
            id=str(uuid4()),
            workspace_id=personal_ws.id,
            user_id=user.id,
            role=UserRole.OWNER.value,
        )
        db.add(member)

    await db.commit()
    return user
