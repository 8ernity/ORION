"""Cryptographic utilities for encrypting credentials and tokens at rest."""

from __future__ import annotations

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from orion_api.auth.pqc import (
    PQC_TOKEN_PREFIX,
    hybrid_decrypt_str,
    hybrid_encrypt_str,
)
from orion_api.config import get_settings
from orion_api.services.github_setup_store import load_credentials

_VAULT_DOMAIN = b"orion:vault-token:v1"
_SETTINGS_DOMAIN = b"orion:settings-token:v1"


def _credential_root_secret() -> bytes:
    """Return root secret bytes from dedicated key or isolated session fallback."""
    settings = get_settings()
    if settings.credential_encryption_key:
        return settings.credential_encryption_key.encode("utf-8")
    return b"orion-credential-encryption-isolated-salt:" + settings.session_secret.encode("utf-8")


def _vault_root_secret(credentials: dict[str, str]) -> bytes | None:
    pqc_root = credentials.get("PQC_ROOT_SECRET")
    if pqc_root:
        return pqc_root.encode("utf-8")
    fernet_key = credentials.get("TOKEN_ENCRYPTION_KEY")
    if fernet_key:
        return fernet_key.encode("utf-8")
    return None


def get_credential_cipher() -> Fernet:
    """Returns a legacy Fernet cipher instance using dedicated credential encryption key."""
    derived_key = base64.urlsafe_b64encode(hashlib.sha256(_credential_root_secret()).digest())
    return Fernet(derived_key)


def encrypt_token(plain_token: str) -> str:
    """Encrypts a plaintext secret token with hybrid X25519 + ML-KEM-768 + AES-256-GCM."""
    if not plain_token:
        return ""
    vault_root = _vault_root_secret(load_credentials())
    if vault_root is not None:
        return "vault:" + hybrid_encrypt_str(plain_token, vault_root, _VAULT_DOMAIN)
    return hybrid_encrypt_str(plain_token, _credential_root_secret(), _SETTINGS_DOMAIN)


def decrypt_token(encrypted_token: str) -> str:
    """Decrypts PQC hybrid ('pq1:', 'vault:pq1:') and legacy Fernet secret tokens."""
    if not encrypted_token:
        return ""
    if encrypted_token.startswith("vault:"):
        inner = encrypted_token[6:]
        credentials = load_credentials()
        if inner.startswith(PQC_TOKEN_PREFIX):
            vault_root = _vault_root_secret(credentials)
            if vault_root is None:
                raise InvalidToken("The GitHub credential store is unavailable.")
            return hybrid_decrypt_str(inner, vault_root, _VAULT_DOMAIN)
        key = credentials.get("TOKEN_ENCRYPTION_KEY")
        if not key:
            raise ValueError("The GitHub credential store is unavailable.")
        return Fernet(key.encode()).decrypt(inner.encode()).decode()
    if encrypted_token.startswith(PQC_TOKEN_PREFIX):
        return hybrid_decrypt_str(encrypted_token, _credential_root_secret(), _SETTINGS_DOMAIN)
    cipher = get_credential_cipher()
    return cipher.decrypt(encrypted_token.encode("utf-8")).decode("utf-8")
