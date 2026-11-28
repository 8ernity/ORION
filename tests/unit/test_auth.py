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


@pytest.mark.asyncio
async def test_supabase_jwt_hardened_alg_issuer_prefix_role_and_jwks(monkeypatch: pytest.MonkeyPatch) -> None:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding, rsa
    from orion_api.auth.supabase import clear_supabase_caches

    clear_supabase_caches()
    secret = "jwt-secret-xyz-987"
    settings = Settings(
        SUPABASE_JWT_SECRET=secret,
        SUPABASE_URL="https://trusted.supabase.co",
        APP_ENV="development",
    )

    # 1. alg=none rejected even if signature segment crafted
    header_none = base64.urlsafe_b64encode(json.dumps({"alg": "none"}).encode()).decode().rstrip("=")
    payload_ok = base64.urlsafe_b64encode(
        json.dumps(
            {
                "sub": "user-uuid-1",
                "aud": "authenticated",
                "iss": "https://trusted.supabase.co/auth/v1",
                "exp": int(time.time()) + 3600,
            }
        ).encode()
    ).decode().rstrip("=")
    assert await verify_supabase_token(f"{header_none}.{payload_ok}.", settings=settings) is None

    # 2. Subdomain prefix spoofing rejected (must match exact /auth/v1 issuer)
    spoof_tok = _make_supabase_jwt(
        {
            "sub": "user-uuid-1",
            "aud": "authenticated",
            "iss": "https://trusted.supabase.co.attacker.example/auth/v1",
            "exp": int(time.time()) + 3600,
        },
        secret=secret,
    )
    assert await verify_supabase_token(spoof_tok, settings=settings) is None

    # 3. Missing audience or service_role rejected
    no_aud = _make_supabase_jwt(
        {"sub": "u1", "iss": "https://trusted.supabase.co/auth/v1", "exp": int(time.time()) + 3600},
        secret=secret,
    )
    assert await verify_supabase_token(no_aud, settings=settings) is None

    svc_role = _make_supabase_jwt(
        {
            "sub": "u1",
            "aud": "authenticated",
            "role": "service_role",
            "iss": "https://trusted.supabase.co/auth/v1",
            "exp": int(time.time()) + 3600,
        },
        secret=secret,
    )
    assert await verify_supabase_token(svc_role, settings=settings) is None

    # 4. Synthetic sb_mock_ token rejected when APP_ENV != "test"
    assert await verify_supabase_token("sb_mock_attacker", settings=settings) is None

    # 5. Asymmetric RS256 JWKS verification succeeds with valid signature & fails with wrong key
    priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pub_nums = priv.public_key().public_numbers()

    def _int_b64(val: int) -> str:
        raw = val.to_bytes((val.bit_length() + 7) // 8, "big")
        return base64.urlsafe_b64encode(raw).decode().rstrip("=")

    async def _fake_jwks(_url: str, _now: float) -> list[dict[str, Any]]:
        return [{"kty": "RSA", "kid": "k1", "n": _int_b64(pub_nums.n), "e": _int_b64(pub_nums.e)}]

    monkeypatch.setattr("orion_api.auth.supabase._fetch_jwks", _fake_jwks)

    rs_hdr = base64.urlsafe_b64encode(json.dumps({"alg": "RS256", "kid": "k1"}).encode()).decode().rstrip("=")
    rs_pay = base64.urlsafe_b64encode(
        json.dumps(
            {
                "sub": "rs-user-1",
                "aud": "authenticated",
                "role": "authenticated",
                "iss": "https://trusted.supabase.co/auth/v1",
                "exp": int(time.time()) + 300,
            }
        ).encode()
    ).decode().rstrip("=")
    signing_in = f"{rs_hdr}.{rs_pay}".encode()
    rs_sig = base64.urlsafe_b64encode(priv.sign(signing_in, padding.PKCS1v15(), hashes.SHA256())).decode().rstrip("=")
    jwks_settings = Settings(SUPABASE_URL="https://trusted.supabase.co", APP_ENV="development")
    rs_verified = await verify_supabase_token(f"{rs_hdr}.{rs_pay}.{rs_sig}", settings=jwks_settings)
    assert rs_verified is not None
    assert rs_verified["sub"] == "rs-user-1"

    # 6. Remote /auth/v1/user fallback when local key unavailable & network rejection handling
    import httpx

    clear_supabase_caches()

    def _remote_ok(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"id": "remote-sb-1", "sub": "remote-sb-1", "email": "rem@example.com"})

    orig_client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kw: orig_client(**kw, transport=httpx.MockTransport(_remote_ok))
    )
    remote_tok = _make_supabase_jwt(
        {
            "sub": "remote-sb-1",
            "aud": "authenticated",
            "iss": "https://trusted.supabase.co/auth/v1",
            "exp": int(time.time()) + 120,
        },
        secret="other-unknown-secret",
    )
    rem_verified = await verify_supabase_token(remote_tok, settings=jwks_settings)
    assert rem_verified is not None
    assert rem_verified["sub"] == "remote-sb-1"

    # 7. Cache hit on verified token respects TTL & clears cleanly
    cached_again = await verify_supabase_token(remote_tok, settings=jwks_settings)
    assert cached_again is not None and cached_again["sub"] == "remote-sb-1"
    clear_supabase_caches()


@pytest.mark.asyncio
async def test_supabase_token_blocked_outside_test_env_in_dependencies(test_session: Any) -> None:
    from unittest.mock import patch

    from orion_api.auth.dependencies import get_current_user

    prod_like = Settings(APP_ENV="development", SESSION_SECRET="s" * 40, CSRF_SECRET="c" * 40)
    with patch("orion_api.auth.dependencies.get_settings", return_value=prod_like):
        with pytest.raises(HTTPException) as exc_info:
            await get_current_user(
                request=None,  # type: ignore[arg-type]
                authorization="Bearer sb_mock_attacker",
                orion_session=None,
                db=test_session,
            )
        assert exc_info.value.status_code == 401
