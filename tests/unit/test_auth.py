"""Unit tests for session token signing, expiration, CSRF, and RBAC hierarchy."""

import base64
import hashlib
import hmac
import json
import time
from typing import Any

import pytest
from fastapi import HTTPException
from orion_api.auth.dependencies import has_sufficient_role
from orion_api.auth.session import (
    generate_csrf_token,
    sign_token,
    verify_csrf_token,
    verify_token,
)
from orion_api.auth.supabase import verify_supabase_token
from orion_api.config import Settings
from orion_contracts.models import UserRole

SECRET = "super-secret-key-123456"
CSRF_SECRET = "csrf-secret-key-abcdef"


def test_sign_and_verify_valid_token() -> None:
    """Verifies that a signed token correctly decodes with matching secret."""
    data = {"user_id": "usr-12345", "role": "admin"}
    token = sign_token(data, secret=SECRET, ttl_seconds=3600)
    payload = verify_token(token, secret=SECRET)

    assert payload["user_id"] == "usr-12345"
    assert payload["role"] == "admin"
    assert payload["exp"] > int(time.time())


def test_verify_tampered_token_fails() -> None:
    """Verifies that an altered payload fails HMAC signature verification."""
    token = sign_token({"user_id": "usr-1"}, secret=SECRET)
    b64_payload, sig = token.split(".", 1)
    tampered_sig = "a" * len(sig)
    tampered_token = f"{b64_payload}.{tampered_sig}"

    with pytest.raises(HTTPException) as exc_info:
        verify_token(tampered_token, secret=SECRET)
    assert exc_info.value.status_code == 401
    assert "Invalid session token signature" in exc_info.value.detail


def test_verify_expired_token_fails() -> None:
    """Verifies that an expired token raises 401 Unauthorized."""
    token = sign_token({"user_id": "usr-expired"}, secret=SECRET, ttl_seconds=-10)

    with pytest.raises(HTTPException) as exc_info:
        verify_token(token, secret=SECRET)
    assert exc_info.value.status_code == 401
    assert "Session token has expired" in exc_info.value.detail


def test_verify_malformed_token_fails() -> None:
    """Verifies that a token without period separator fails."""
    with pytest.raises(HTTPException) as exc_info:
        verify_token("not-a-valid-token", secret=SECRET)
    assert exc_info.value.status_code == 401
    assert "Malformed session token format" in exc_info.value.detail


def test_csrf_token_validation() -> None:
    """Verifies CSRF token derivation and verification."""
    session_id = "sess-xyz-987"
    csrf = generate_csrf_token(session_id, CSRF_SECRET)

    assert verify_csrf_token(csrf, session_id, CSRF_SECRET) is True
    assert verify_csrf_token("invalid-csrf", session_id, CSRF_SECRET) is False
    assert verify_csrf_token(None, session_id, CSRF_SECRET) is False


def test_rbac_role_hierarchy() -> None:
    """Verifies that higher roles satisfy lower role requirements."""
    # Owner satisfies all
    assert has_sufficient_role("owner", UserRole.OWNER) is True
    assert has_sufficient_role("owner", UserRole.ADMIN) is True
    assert has_sufficient_role("owner", UserRole.MAINTAINER) is True
    assert has_sufficient_role("owner", UserRole.VIEWER) is True

    # Admin satisfies maintainer and viewer, but not owner
    assert has_sufficient_role("admin", UserRole.OWNER) is False
    assert has_sufficient_role("admin", UserRole.ADMIN) is True
    assert has_sufficient_role("admin", UserRole.MAINTAINER) is True
    assert has_sufficient_role("admin", UserRole.VIEWER) is True

    # Maintainer satisfies viewer only
    assert has_sufficient_role("maintainer", UserRole.ADMIN) is False
    assert has_sufficient_role("maintainer", UserRole.MAINTAINER) is True
    assert has_sufficient_role("maintainer", UserRole.VIEWER) is True

    # Viewer cannot perform maintainer actions
    assert has_sufficient_role("viewer", UserRole.MAINTAINER) is False
    assert has_sufficient_role("viewer", UserRole.VIEWER) is True


def _make_supabase_jwt(payload: dict[str, Any], secret: str = "test-supabase-secret-123456") -> str:
    header = {"alg": "HS256", "typ": "JWT"}
    h_b64 = base64.urlsafe_b64encode(json.dumps(header).encode()).decode().rstrip("=")
    p_b64 = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")
    signing_input = f"{h_b64}.{p_b64}".encode()
    sig = base64.urlsafe_b64encode(hmac.new(secret.encode(), signing_input, hashlib.sha256).digest()).decode().rstrip("=")
    return f"{h_b64}.{p_b64}.{sig}"


@pytest.mark.asyncio
async def test_supabase_jwt_valid_claims_succeed() -> None:
    secret = "jwt-secret-xyz-987"
    settings = Settings(
        SUPABASE_JWT_SECRET=secret,
        SUPABASE_URL="https://example.supabase.co",
    )
    payload = {
        "sub": "user-uuid-1234",
        "aud": "authenticated",
        "iss": "https://example.supabase.co/auth/v1",
        "exp": int(time.time()) + 3600,
        "email": "user@example.com",
    }
    token = _make_supabase_jwt(payload, secret=secret)
    verified = await verify_supabase_token(token, settings=settings)
    assert verified is not None
    assert verified["sub"] == "user-uuid-1234"
    assert verified["email"] == "user@example.com"


@pytest.mark.asyncio
async def test_supabase_jwt_tampered_signature_rejected() -> None:
    secret = "jwt-secret-xyz-987"
    settings = Settings(SUPABASE_JWT_SECRET=secret)
    payload = {
        "sub": "user-uuid-1234",
        "aud": "authenticated",
        "exp": int(time.time()) + 3600,
    }
    token = _make_supabase_jwt(payload, secret="wrong-secret")
    verified = await verify_supabase_token(token, settings=settings)
    assert verified is None


@pytest.mark.asyncio
async def test_supabase_jwt_expired_rejected() -> None:
    secret = "jwt-secret-xyz-987"
    settings = Settings(SUPABASE_JWT_SECRET=secret)
    payload = {
        "sub": "user-uuid-1234",
        "aud": "authenticated",
        "exp": int(time.time()) - 100,
    }
    token = _make_supabase_jwt(payload, secret=secret)
    verified = await verify_supabase_token(token, settings=settings)
    assert verified is None


@pytest.mark.asyncio
async def test_supabase_jwt_invalid_audience_rejected() -> None:
    secret = "jwt-secret-xyz-987"
    settings = Settings(SUPABASE_JWT_SECRET=secret)
    # Anon token or invalid audience must NOT authenticate user session
    payload = {
        "sub": "user-uuid-1234",
        "aud": "anon",
        "exp": int(time.time()) + 3600,
    }
    token = _make_supabase_jwt(payload, secret=secret)
    verified = await verify_supabase_token(token, settings=settings)
    assert verified is None


@pytest.mark.asyncio
async def test_supabase_jwt_missing_sub_rejected() -> None:
    secret = "jwt-secret-xyz-987"
    settings = Settings(SUPABASE_JWT_SECRET=secret)
    payload = {
        "aud": "authenticated",
        "exp": int(time.time()) + 3600,
    }
    token = _make_supabase_jwt(payload, secret=secret)
    verified = await verify_supabase_token(token, settings=settings)
    assert verified is None


@pytest.mark.asyncio
async def test_supabase_jwt_issuer_mismatch_rejected() -> None:
    secret = "jwt-secret-xyz-987"
    settings = Settings(
        SUPABASE_JWT_SECRET=secret,
        SUPABASE_URL="https://trusted.supabase.co",
    )
    payload = {
        "sub": "user-uuid-1234",
        "aud": "authenticated",
        "iss": "https://malicious-attacker.supabase.co/auth/v1",
        "exp": int(time.time()) + 3600,
    }
    token = _make_supabase_jwt(payload, secret=secret)
    verified = await verify_supabase_token(token, settings=settings)
    assert verified is None
