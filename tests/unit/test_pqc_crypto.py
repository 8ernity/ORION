"""Tests for post-quantum hybrid X25519 + ML-KEM-768 encryption and SHA-512 session MACs."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
from pathlib import Path

import pytest
from cryptography.fernet import Fernet, InvalidToken
from orion_api.auth.crypto import decrypt_token, encrypt_token, get_credential_cipher
from orion_api.auth.pqc import (
    PQC_TOKEN_PREFIX,
    hybrid_decrypt_str,
    hybrid_encrypt_str,
    hybrid_open,
    hybrid_seal,
    pqc_status,
    pqc_supported,
)
from orion_api.auth.session import (
    generate_csrf_token,
    sign_token,
    verify_csrf_token,
    verify_token,
)
from orion_api.config import get_settings
from orion_api.services import github_setup_store as store


def test_pqc_backend_and_status() -> None:
    assert pqc_supported() is True
    status = pqc_status()
    assert status["kem"] == "X25519+ML-KEM-768"
    assert status["kdf"] == "HKDF-SHA512"
    assert status["aead"] == "AES-256-GCM"
    assert status["session_mac"] == "HMAC-SHA512"
    assert status["pqc_kem_available"] is True


def test_hybrid_seal_open_is_randomized_and_authenticated() -> None:
    root = os.urandom(64)
    domain = b"orion:unit:v1"
    secret = b"sk-orion-pqc-secret-payload"

    env_a = hybrid_seal(secret, root, domain)
    env_b = hybrid_seal(secret, root, domain)
    assert env_a != env_b
    assert secret not in env_a
    assert hybrid_open(env_a, root, domain) == secret
    assert hybrid_open(env_b, root, domain) == secret

    # Wrong domain or wrong key must fail authentication.
    with pytest.raises(InvalidToken):
        hybrid_open(env_a, root, b"orion:wrong-domain")
    with pytest.raises(InvalidToken):
        hybrid_open(env_a, os.urandom(64), domain)

    # Bit-flip tampering anywhere inside ciphertext or KEM ciphertext must fail.
    tampered = bytearray(env_a)
    tampered[50] ^= 0x01
    with pytest.raises(InvalidToken):
        hybrid_open(bytes(tampered), root, domain)

    with pytest.raises(InvalidToken):
        hybrid_open(b"short", root, domain)


def test_hybrid_str_roundtrip_and_malformed_failures() -> None:
    root = b"unit-test-root-secret-material-64-bytes-long-padded-for-kdf"
    domain = b"orion:str:v1"
    token = hybrid_encrypt_str("ghp_example_secret_123", root, domain)
    assert token.startswith(PQC_TOKEN_PREFIX)
    assert "ghp_example_secret_123" not in token
    assert hybrid_decrypt_str(token, root, domain) == "ghp_example_secret_123"

    with pytest.raises(InvalidToken):
        hybrid_decrypt_str("not-pq1", root, domain)
    with pytest.raises(InvalidToken):
        hybrid_decrypt_str("pq1:!!!not-base64!!!", root, domain)


def test_encrypt_decrypt_token_uses_pqc_and_supports_legacy_fernet(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ORION_GITHUB_SETUP_DIR", str(tmp_path / "empty_vault"))
    settings = get_settings()
    monkeypatch.setattr(settings, "credential_encryption_key", "pqc-dedicated-secret-key-material")

    encrypted = encrypt_token("sk-ant-pqc-test")
    assert encrypted.startswith("pq1:")
    assert "sk-ant-pqc-test" not in encrypted
    assert decrypt_token(encrypted) == "sk-ant-pqc-test"

    # Legacy Fernet token encrypted with the same key still decrypts cleanly.
    legacy = get_credential_cipher().encrypt(b"legacy-secret-value").decode("utf-8")
    assert decrypt_token(legacy) == "legacy-secret-value"


def test_vault_legacy_fernet_compatibility(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ORION_GITHUB_SETUP_DIR", str(tmp_path / "vault"))
    fernet_key = Fernet.generate_key().decode()
    legacy_vault_payload = "vault:" + Fernet(fernet_key.encode()).encrypt(b"old-vault-secret").decode()

    pqc_root = base64.urlsafe_b64encode(os.urandom(64)).decode()
    monkeypatch.setattr(
        "orion_api.auth.crypto.load_credentials",
        lambda: {"TOKEN_ENCRYPTION_KEY": fernet_key, "PQC_ROOT_SECRET": pqc_root},
    )
    assert decrypt_token(legacy_vault_payload) == "old-vault-secret"

    fresh = encrypt_token("new-vault-secret")
    assert fresh.startswith("vault:pq1:")
    assert decrypt_token(fresh) == "new-vault-secret"


def test_posix_pqc_helpers_roundtrip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ORION_GITHUB_SETUP_DIR", str(tmp_path / "posix_vault"))
    # Exercise hybrid POSIX encryption/decryption path even on Windows CI.
    payload = store._posix_encrypt(b'{"GITHUB_CLIENT_SECRET":"abc"}')
    assert payload.startswith(store._POSIX_PQC_PREFIX)
    assert b"abc" not in payload
    assert store._posix_decrypt(payload) == b'{"GITHUB_CLIENT_SECRET":"abc"}'


def test_session_and_csrf_upgrade_to_sha512_with_legacy_sha256_support() -> None:
    secret = "session-secret-key"
    csrf_secret = "csrf-secret-key"

    token = sign_token({"user_id": "u-1", "sid": "s-1"}, secret, ttl_seconds=600)
    _, sig = token.split(".", 1)
    assert len(sig) == 128
    assert verify_token(token, secret)["user_id"] == "u-1"

    # Legacy 64-hex HMAC-SHA256 session token remains valid during rollout.
    legacy_payload = {"user_id": "u-legacy", "exp": int(time.time()) + 600}
    raw = json.dumps(legacy_payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    b64 = base64.urlsafe_b64encode(raw).decode("utf-8")
    legacy_sig = hmac.new(secret.encode("utf-8"), b64.encode("utf-8"), hashlib.sha256).hexdigest()
    assert len(legacy_sig) == 64
    assert verify_token(f"{b64}.{legacy_sig}", secret)["user_id"] == "u-legacy"

    csrf = generate_csrf_token("s-1", csrf_secret)
    assert len(csrf) == 128
    assert verify_csrf_token(csrf, "s-1", csrf_secret) is True

    legacy_csrf = hmac.new(csrf_secret.encode("utf-8"), b"s-1", hashlib.sha256).hexdigest()
    assert len(legacy_csrf) == 64
    assert verify_csrf_token(legacy_csrf, "s-1", csrf_secret) is True
