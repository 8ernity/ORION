"""Unit tests for session token signing, expiration, CSRF, and RBAC hierarchy."""

import time

import pytest
from fastapi import HTTPException
from orion_api.auth.dependencies import has_sufficient_role
from orion_api.auth.session import (
    generate_csrf_token,
    sign_token,
    verify_csrf_token,
    verify_token,
)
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
