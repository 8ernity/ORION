"""Post-quantum hybrid encryption primitives (X25519 + ML-KEM-768 + HKDF-SHA512 + AES-256-GCM)."""

from __future__ import annotations

import base64
import binascii
import os
from functools import lru_cache

from cryptography.exceptions import InvalidTag, UnsupportedAlgorithm
from cryptography.fernet import InvalidToken
from cryptography.hazmat.backends.openssl.backend import backend
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import mlkem, x25519
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

PQC_TOKEN_PREFIX = "pq1:"
PQC_VERSION_BYTE = b"\x01"
_X25519_PUB_LEN = 32
_MLKEM768_CT_LEN = 1088
_GCM_NONCE_LEN = 12
_GCM_TAG_MIN_LEN = 16
_HEADER_LEN = len(PQC_VERSION_BYTE) + _X25519_PUB_LEN + _MLKEM768_CT_LEN + _GCM_NONCE_LEN


def pqc_supported() -> bool:
    """Return True when the underlying OpenSSL backend supports NIST ML-KEM-768."""
    return bool(backend.mlkem_supported())


def pqc_status() -> dict[str, object]:
    """Return non-secret cryptographic posture metadata for diagnostics."""
    return {
        "kem": "X25519+ML-KEM-768",
        "kdf": "HKDF-SHA512",
        "aead": "AES-256-GCM",
        "session_mac": "HMAC-SHA512",
        "pqc_kem_available": pqc_supported(),
    }


def _require_pqc() -> None:
    if not pqc_supported():
        raise UnsupportedAlgorithm("ML-KEM-768 post-quantum cryptography requires OpenSSL 3.5+.")


@lru_cache(maxsize=8)
def _derive_hybrid_keypair(
    root_secret: bytes,
    domain: bytes,
) -> tuple[
    x25519.X25519PrivateKey,
    x25519.X25519PublicKey,
    mlkem.MLKEM768PrivateKey,
    mlkem.MLKEM768PublicKey,
]:
    """Deterministically derive classical X25519 and FIPS-203 ML-KEM-768 keypairs from a root secret."""
    _require_pqc()
    if not root_secret:
        raise ValueError("Root secret must not be empty.")
    x25519_seed = HKDF(
        algorithm=hashes.SHA512(),
        length=32,
        salt=domain,
        info=b"orion:pqc:v1:x25519-sk",
    ).derive(root_secret)
    mlkem_seed = HKDF(
        algorithm=hashes.SHA512(),
        length=64,
        salt=domain,
        info=b"orion:pqc:v1:mlkem768-seed",
    ).derive(root_secret)
    x_sk = x25519.X25519PrivateKey.from_private_bytes(x25519_seed)
    m_sk = mlkem.MLKEM768PrivateKey.from_seed_bytes(mlkem_seed)
    return x_sk, x_sk.public_key(), m_sk, m_sk.public_key()


def _derive_aead_key(
    ss_x25519: bytes,
    ss_mlkem: bytes,
    eph_pk_bytes: bytes,
    kem_ct: bytes,
    domain: bytes,
) -> bytes:
    return HKDF(
        algorithm=hashes.SHA512(),
        length=32,
        salt=eph_pk_bytes + kem_ct,
        info=b"orion:pqc:v1:hybrid-aead:" + domain,
    ).derive(ss_x25519 + ss_mlkem)


def hybrid_seal(plaintext: bytes, root_secret: bytes, domain: bytes) -> bytes:
    """Encrypt bytes under a fresh hybrid X25519 + ML-KEM-768 encapsulation + AES-256-GCM."""
    _, x_pk, _, m_pk = _derive_hybrid_keypair(root_secret, domain)

    eph_sk = x25519.X25519PrivateKey.generate()
    eph_pk_bytes = eph_sk.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    ss_x25519 = eph_sk.exchange(x_pk)
    ss_mlkem, kem_ct = m_pk.encapsulate()

    aes_key = _derive_aead_key(ss_x25519, ss_mlkem, eph_pk_bytes, kem_ct, domain)
    nonce = os.urandom(_GCM_NONCE_LEN)
    aad = PQC_VERSION_BYTE + eph_pk_bytes + kem_ct + domain
    ciphertext = AESGCM(aes_key).encrypt(nonce, plaintext, aad)
    return PQC_VERSION_BYTE + eph_pk_bytes + kem_ct + nonce + ciphertext


def hybrid_open(envelope: bytes, root_secret: bytes, domain: bytes) -> bytes:
    """Decrypt and authenticate a binary hybrid X25519 + ML-KEM-768 + AES-256-GCM envelope."""
    if len(envelope) < _HEADER_LEN + _GCM_TAG_MIN_LEN:
        raise InvalidToken("Invalid post-quantum ciphertext envelope.")
    if envelope[:1] != PQC_VERSION_BYTE:
        raise InvalidToken("Unsupported post-quantum envelope version.")

    offset = 1
    eph_pk_bytes = envelope[offset : offset + _X25519_PUB_LEN]
    offset += _X25519_PUB_LEN
    kem_ct = envelope[offset : offset + _MLKEM768_CT_LEN]
    offset += _MLKEM768_CT_LEN
    nonce = envelope[offset : offset + _GCM_NONCE_LEN]
    offset += _GCM_NONCE_LEN
    ciphertext = envelope[offset:]

    x_sk, _, m_sk, _ = _derive_hybrid_keypair(root_secret, domain)
    try:
        eph_pk = x25519.X25519PublicKey.from_public_bytes(eph_pk_bytes)
        ss_x25519 = x_sk.exchange(eph_pk)
        ss_mlkem = m_sk.decapsulate(kem_ct)
        aes_key = _derive_aead_key(ss_x25519, ss_mlkem, eph_pk_bytes, kem_ct, domain)
        aad = PQC_VERSION_BYTE + eph_pk_bytes + kem_ct + domain
        return AESGCM(aes_key).decrypt(nonce, ciphertext, aad)
    except (InvalidTag, ValueError, TypeError) as exc:
        raise InvalidToken("Failed to authenticate or decrypt post-quantum token.") from exc


def hybrid_encrypt_str(plain_text: str, root_secret: bytes, domain: bytes) -> str:
    """Encrypt a UTF-8 string into a urlsafe base64 'pq1:...' token."""
    envelope = hybrid_seal(plain_text.encode("utf-8"), root_secret, domain)
    return PQC_TOKEN_PREFIX + base64.urlsafe_b64encode(envelope).decode("ascii")


def hybrid_decrypt_str(token: str, root_secret: bytes, domain: bytes) -> str:
    """Decrypt a 'pq1:...' token back to a UTF-8 string."""
    if not token.startswith(PQC_TOKEN_PREFIX):
        raise InvalidToken("Missing post-quantum token prefix.")
    b64_payload = token[len(PQC_TOKEN_PREFIX) :]
    try:
        envelope = base64.urlsafe_b64decode(b64_payload.encode("ascii"))
        plain = hybrid_open(envelope, root_secret, domain)
        return plain.decode("utf-8")
    except (binascii.Error, UnicodeDecodeError, ValueError) as exc:
        raise InvalidToken("Malformed post-quantum token encoding.") from exc
