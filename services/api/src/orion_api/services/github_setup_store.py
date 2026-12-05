"""Server-owner bootstrap capabilities and encrypted GitHub App credentials.

Windows protects credentials with the service account's DPAPI identity. POSIX
uses a private Fernet key in a mode-0700 directory. Never store this directory
in source control; all API and worker processes must use the same store.
"""

from __future__ import annotations

import base64
import ctypes
import hashlib
import json
import os
import secrets
import sqlite3
import time
from collections.abc import Callable
from contextlib import closing
from functools import lru_cache
from pathlib import Path
from typing import Any, cast

from cryptography.fernet import Fernet
from orion_api.auth.pqc import hybrid_open, hybrid_seal

_POSIX_PQC_PREFIX = b"ORIONPQ1:"
_POSIX_PQC_DOMAIN = b"orion:setup-store:v1"


def store_directory() -> Path:
    override = os.environ.get("ORION_GITHUB_SETUP_DIR")
    if override:
        return Path(override).resolve()
    return Path(__file__).resolve().parents[5] / "data" / "github-setup"


def _enabled() -> bool:
    return os.environ.get("APP_ENV") != "test" or bool(os.environ.get("ORION_GITHUB_SETUP_DIR"))


def _directory() -> Path:
    directory = store_directory()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    if os.name != "nt":
        directory.chmod(0o700)
    return directory


def _dpapi(data: bytes, *, decrypt: bool) -> bytes:
    class Blob(ctypes.Structure):
        _fields_ = [("size", ctypes.c_ulong), ("data", ctypes.POINTER(ctypes.c_ubyte))]

    buffer = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
    source = Blob(len(data), buffer)
    target = Blob()
    windows = cast(Any, ctypes).windll
    if decrypt:
        result = windows.crypt32.CryptUnprotectData(
            ctypes.byref(source), None, None, None, None, 1, ctypes.byref(target)
        )
    else:
        result = windows.crypt32.CryptProtectData(
            ctypes.byref(source), "ORION GitHub App", None, None, None, 1, ctypes.byref(target)
        )
    if not result:
        raise OSError("Cannot access the GitHub credential store under this operating-system account.")
    try:
        return ctypes.string_at(target.data, target.size)
    finally:
        windows.kernel32.LocalFree.argtypes = [ctypes.c_void_p]
        windows.kernel32.LocalFree(ctypes.cast(target.data, ctypes.c_void_p))


def _read_or_create_key(filename: str, generate_key: Callable[[], bytes]) -> bytes:
    path = _directory() / filename
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        if os.name != "nt" and path.stat().st_mode & 0o077:
            raise OSError("GitHub credential key permissions must be 0600.") from None
    else:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(generate_key())
            handle.flush()
            os.fsync(handle.fileno())
    return path.read_bytes()


def _posix_cipher() -> Fernet:
    return Fernet(_read_or_create_key("master.key", Fernet.generate_key))


def _posix_pqc_root() -> bytes:
    return _read_or_create_key("pqc_master.key", lambda: os.urandom(64))


def _posix_encrypt(plain: bytes) -> bytes:
    return _POSIX_PQC_PREFIX + hybrid_seal(plain, _posix_pqc_root(), _POSIX_PQC_DOMAIN)


def _posix_decrypt(payload: bytes) -> bytes:
    if payload.startswith(_POSIX_PQC_PREFIX):
        return hybrid_open(payload[len(_POSIX_PQC_PREFIX) :], _posix_pqc_root(), _POSIX_PQC_DOMAIN)
    return _posix_cipher().decrypt(payload)


@lru_cache(maxsize=4)
def _decode(path: str, payload: bytes) -> dict[str, str]:
    plain = _dpapi(payload, decrypt=True) if os.name == "nt" else _posix_decrypt(payload)
    result = json.loads(plain)
    if not isinstance(result, dict) or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in result.items()
    ):
        raise ValueError("Invalid GitHub credential store.")
    return result


def load_credentials() -> dict[str, str]:
    if not _enabled():
        return {}
    path = store_directory() / "credentials.enc"
    if not path.exists():
        return {}
    return dict(_decode(str(path), path.read_bytes()))


def save_credentials(values: dict[str, str]) -> None:
    """Publish a complete encrypted file atomically, without replacing an App."""
    directory = _directory()
    values = {
        **values,
        "TOKEN_ENCRYPTION_KEY": Fernet.generate_key().decode(),
        "PQC_ROOT_SECRET": base64.urlsafe_b64encode(os.urandom(64)).decode("ascii"),
    }
    plain = json.dumps(values).encode()
    payload = _dpapi(plain, decrypt=False) if os.name == "nt" else _posix_encrypt(plain)
    temporary = directory / f"{secrets.token_hex(16)}.tmp"
    try:
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        if os.name == "nt":
            # Windows rename is atomic and fails if the destination exists.
            os.rename(temporary, directory / "credentials.enc")
        else:
            os.link(temporary, directory / "credentials.enc")
    finally:
        temporary.unlink(missing_ok=True)


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _database() -> sqlite3.Connection:
    db = sqlite3.connect(_directory() / "bootstrap.sqlite", timeout=10)
    db.executescript("""
        CREATE TABLE IF NOT EXISTS capability (digest TEXT PRIMARY KEY, expires REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS flow (
            digest TEXT PRIMARY KEY, browser TEXT NOT NULL, expires REAL NOT NULL,
            used INTEGER NOT NULL DEFAULT 0
        );
    """)
    return db


def issue_setup_token() -> str:
    if load_credentials():
        raise ValueError("GitHub App setup is already complete.")
    token = secrets.token_urlsafe(32)
    with closing(_database()) as db, db:
        db.execute("DELETE FROM capability")
        db.execute("DELETE FROM flow")
        db.execute("INSERT INTO capability VALUES (?, ?)", (_hash(token), time.time() + 3600))
    return token


def begin_setup(token: str, browser: str) -> str:
    if load_credentials():
        raise ValueError("GitHub App setup is already complete.")
    state = secrets.token_urlsafe(32)
    with closing(_database()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        valid = db.execute(
            "SELECT 1 FROM capability WHERE digest = ? AND expires > ?", (_hash(token), time.time())
        ).fetchone()
        if not valid:
            raise ValueError(
                "The administrator setup link is invalid or expired. Generate a new link on the server."
            )
        db.execute("DELETE FROM flow")
        db.execute(
            "INSERT INTO flow (digest, browser, expires) VALUES (?, ?, ?)",
            (_hash(state), _hash(browser), time.time() + 1800),
        )
    return state


def consume_setup(state: str, browser: str) -> None:
    with closing(_database()) as db, db:
        result = db.execute(
            "UPDATE flow SET used = 1 WHERE digest = ? AND browser = ? AND expires > ? AND used = 0",
            (_hash(state), _hash(browser), time.time()),
        )
        if result.rowcount != 1:
            raise ValueError(
                "The setup callback is invalid, expired, or already used. Restart administrator setup."
            )
