"""Session token signing, verification, and CSRF protection."""

import base64
import hashlib
import hmac
import json
import time
from typing import Any

from fastapi import HTTPException, status


def sign_token(data: dict[str, Any], secret: str, ttl_seconds: int = 86400) -> str:
    """Creates an HMAC-SHA512 signed session token with an expiration timestamp."""
    payload = data.copy()
    payload["exp"] = int(time.time()) + ttl_seconds
    raw_json = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    b64_payload = base64.urlsafe_b64encode(raw_json).decode("utf-8")

    sig = hmac.new(secret.encode("utf-8"), b64_payload.encode("utf-8"), hashlib.sha512).hexdigest()
    return f"{b64_payload}.{sig}"


def verify_token(token: str, secret: str) -> dict[str, Any]:
    """Verifies a signed token (HMAC-SHA512 or legacy HMAC-SHA256) and returns its payload.

    Raises HTTPException(401) on invalid signature or expiration.
    """
    if "." not in token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Malformed session token format",
        )

    b64_payload, signature = token.split(".", 1)

    digest_algo = hashlib.sha256 if len(signature) == 64 else hashlib.sha512
    expected_sig = hmac.new(secret.encode("utf-8"), b64_payload.encode("utf-8"), digest_algo).hexdigest()
    if not hmac.compare_digest(signature, expected_sig):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid session token signature",
        )

    try:
        raw_json = base64.urlsafe_b64decode(b64_payload.encode("utf-8"))
        payload: dict[str, Any] = json.loads(raw_json.decode("utf-8"))
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Malformed session token payload: {e}",
        ) from e

    exp = payload.get("exp")
    if not exp or int(time.time()) > exp:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session token has expired",
        )

    return payload


def generate_csrf_token(session_id: str, csrf_secret: str) -> str:
    """Derives an HMAC-SHA512 CSRF token bound to a session ID."""
    return hmac.new(csrf_secret.encode("utf-8"), session_id.encode("utf-8"), hashlib.sha512).hexdigest()


def token_session_id(token: str | None, secret: str) -> str | None:
    """Best-effort extraction of the server-side session ID from a signed token."""
    if not token:
        return None
    try:
        payload = verify_token(token, secret)
    except HTTPException:
        return None
    sid = payload.get("sid")
    return str(sid) if sid else None


def verify_csrf_token(csrf_token: str | None, session_id: str, csrf_secret: str) -> bool:
    """Validates the CSRF token (HMAC-SHA512 or legacy HMAC-SHA256) for the session."""
    if not csrf_token:
        return False
    digest_algo = hashlib.sha256 if len(csrf_token) == 64 else hashlib.sha512
    expected = hmac.new(csrf_secret.encode("utf-8"), session_id.encode("utf-8"), digest_algo).hexdigest()
    return hmac.compare_digest(csrf_token, expected)
