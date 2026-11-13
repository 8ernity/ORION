"""Cryptographic utilities for encrypting credentials and tokens at rest."""

from __future__ import annotations

import base64
import hashlib

from cryptography.fernet import Fernet

from orion_api.config import get_settings


def get_credential_cipher() -> Fernet:
    """Returns a Fernet cipher instance using dedicated credential encryption key."""
    settings = get_settings()
    if settings.credential_encryption_key:
        key_source = settings.credential_encryption_key.encode("utf-8")
    else:
        key_source = b"orion-credential-encryption-isolated-salt:" + settings.session_secret.encode("utf-8")
    derived_key = base64.urlsafe_b64encode(hashlib.sha256(key_source).digest())
    return Fernet(derived_key)


def encrypt_token(plain_token: str) -> str:
    """Encrypts a plaintext secret token with Fernet."""
    if not plain_token:
        return ""
    cipher = get_credential_cipher()
    return cipher.encrypt(plain_token.encode("utf-8")).decode("utf-8")


def decrypt_token(encrypted_token: str) -> str:
    """Decrypts a Fernet encrypted secret token."""
    if not encrypted_token:
        return ""
    cipher = get_credential_cipher()
    return cipher.decrypt(encrypted_token.encode("utf-8")).decode("utf-8")
