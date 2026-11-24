"""Model management and provider discovery API endpoints."""

from __future__ import annotations

import base64
import hashlib
import ipaddress
import logging
import os
import socket
from datetime import datetime
from typing import Any
from urllib.parse import urlparse

from cryptography.fernet import Fernet
from fastapi import APIRouter, Depends, HTTPException, status
from orion_api.auth.dependencies import get_current_user, get_user_workspace_ids, verify_workspace_access
from orion_api.config import get_settings
from orion_api.db.models import AuditEvent, ProviderCredential, User, WorkspaceMember
from orion_api.db.session import get_db
from orion_api.services.provider_credentials import load_workspace_provider_credentials
from orion_contracts.models import UserRole
from orion_orchestrator.providers.base import ModelProviderError
from orion_orchestrator.providers.registry import get_provider_registry
from orion_orchestrator.providers.scoped import (
    DEFAULT_MODELS,
    WorkspaceProviderCredential,
    build_workspace_registry,
)
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/api/v1/models", tags=["models"])
logger = logging.getLogger(__name__)


def _get_cipher() -> Fernet:
    settings = get_settings()
    # Separate encryption key from auth session secret (Finding OR-11)
    if settings.credential_encryption_key:
        key_source = settings.credential_encryption_key.encode("utf-8")
    else:
        key_source = b"orion-credential-encryption-isolated-salt:" + settings.session_secret.encode("utf-8")
    derived_key = base64.urlsafe_b64encode(hashlib.sha256(key_source).digest())
    return Fernet(derived_key)


def encrypt_secret(val: str) -> str:
    return _get_cipher().encrypt(val.encode("utf-8")).decode("utf-8")


def decrypt_secret(val: str) -> str:
    return _get_cipher().decrypt(val.encode("utf-8")).decode("utf-8")


def is_safe_provider_url(url_str: str, provider: str, app_env: str) -> tuple[bool, str]:
    """Validates that a provider URL is safe and not targeting internal networks or metadata endpoints (SSRF)."""
    parsed = urlparse(url_str)
    if not parsed.scheme:
        return False, "URL must include scheme (e.g. https://)"

    # Only ollama in dev/test is permitted http
    if parsed.scheme.lower() != "https":
        if provider == "ollama" and app_env in ("development", "test"):
            pass
        else:
            return False, "Only secure HTTPS provider endpoints are allowed."

    hostname = parsed.hostname
    if not hostname:
        return False, "Invalid URL hostname."
    if parsed.username or parsed.password or parsed.fragment:
        return False, "Provider URLs must not include credentials or fragments."
    if parsed.scheme not in ("http", "https"):
        return False, "Unsupported provider URL scheme."

    # Deny localhost unless ollama in dev/test
    if hostname.lower() in ("localhost", "127.0.0.1", "::1"):
        if provider == "ollama" and app_env in ("development", "test"):
            return True, ""
        return False, "Access to localhost or loopback is blocked."

    allowed_hosts = {
        "openai": {"api.openai.com"},
        "groq": {"api.groq.com"},
        "openrouter": {"openrouter.ai"},
        "anthropic": {"api.anthropic.com"},
        "gemini": {"generativelanguage.googleapis.com"},
        "deepseek": {"api.deepseek.com"},
        "cerebras": {"api.cerebras.ai"},
        "cloudflare": {"api.cloudflare.com"},
    }
    if hostname.lower() not in allowed_hosts.get(provider, set()):
        return False, "Endpoint is not an approved host for this provider."

    # Resolve IP and check against private/link-local/metadata ranges
    try:
        addr_info = socket.getaddrinfo(hostname, None)
        for _, _, _, _, sockaddr in addr_info:
            ip_str = sockaddr[0]
            ip = ipaddress.ip_address(ip_str)
            if ip.is_loopback or ip.is_private or ip.is_link_local or ip.is_reserved or ip.is_unspecified:
                return False, f"Access to private/internal network IP ({ip_str}) is blocked."
    except Exception as exc:
        return False, f"DNS resolution failed: {exc}"

    return True, ""


class ModelInfo(BaseModel):
    id: str
    name: str
    provider: str
    context_window: int = 128000
    supports_tools: bool = True
    supports_vision: bool = False
    is_available: bool = True


class ProviderInfo(BaseModel):
    name: str
    available: bool
    cooldown_remaining_s: float
    models: list[str]
    has_api_key: bool


class TestConnectionRequest(BaseModel):
    workspace_id: str | None = None
    account_id: str | None = None
    provider: str
    model: str | None = None
    api_key: str | None = None
    base_url: str | None = None


class ConfigureProviderRequest(BaseModel):
    provider: str
    api_key: str = Field(..., min_length=1)
    workspace_id: str | None = None
    base_url: str | None = None
    account_id: str | None = None


@router.get("", response_model=list[ProviderInfo])
async def list_providers(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ProviderInfo]:
    """Lists all configured model providers, discovery models, and availability status."""
    registry = get_provider_registry()
    providers_data = registry.list_providers()

    user_ws_ids = await get_user_workspace_ids(user.id, db)
    db_providers = set(
        (
            await db.execute(
                select(ProviderCredential.provider).where(
                    ProviderCredential.is_active.is_(True),
                    ProviderCredential.workspace_id.in_(user_ws_ids),
                )
            )
        )
        .scalars()
        .all()
    )
    return [
        ProviderInfo(
            name=p["name"],
            available=p["name"].lower() in db_providers,
            cooldown_remaining_s=0,
            models=p["models"],
            has_api_key=p["name"].lower() in db_providers,
        )
        for p in providers_data
    ]


@router.post("/test")
async def test_provider_connection(
    body: TestConnectionRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    prov = body.provider.lower()
    if prov not in DEFAULT_MODELS:
        raise HTTPException(status_code=400, detail="Unknown model provider")
    workspace_ids = await get_user_workspace_ids(user.id, db)
    workspace_id = body.workspace_id or (sorted(workspace_ids)[0] if workspace_ids else "")
    await verify_workspace_access(workspace_id, user, db, min_role=UserRole.ADMIN)
    credentials = await load_workspace_provider_credentials(db, workspace_id)
    credential = next((c for c in credentials if c.provider == prov), None)

    api_key = (body.api_key.strip() if body.api_key else "") or None
    account_id = (body.account_id.strip() if body.account_id else "") or None

    if prov == "cloudflare":
        if api_key and ":" in api_key and not account_id:
            parts = api_key.split(":", 1)
            account_id = parts[0].strip()
            api_key = parts[1].strip()
        if not account_id:
            account_id = (credential.account_id if credential else None) or os.getenv("CLOUDFLARE_ACCOUNT_ID")
        if not api_key and not credential:
            api_key = os.getenv("CLOUDFLARE_API_TOKEN") or os.getenv("CLOUDFLARE_API_KEY")

    if api_key:
        credential = WorkspaceProviderCredential(prov, api_key, body.base_url, account_id)
    elif body.base_url:
        raise HTTPException(status_code=400, detail="A custom endpoint test requires an explicit API key")
    if credential is None:
        raise HTTPException(status_code=400, detail="No credential configured in this workspace")
    if credential.base_url:
        safe, reason = is_safe_provider_url(credential.base_url, prov, get_settings().app_env)
        if not safe:
            raise HTTPException(status_code=400, detail=f"SSRF_PROHIBITED: {reason}")
    adapter = build_workspace_registry([credential]).get(prov)
    if adapter is None:
        raise HTTPException(status_code=400, detail="Provider unavailable")
    try:
        ok = await adapter.test_connection(body.model)
        return {
            "provider": prov,
            "success": ok,
            "message": "Connection verified" if ok else "Connection failed",
        }
    except ModelProviderError as exc:
        return {"provider": prov, "success": False, "message": f"Provider connection failed: {exc.category}"}


@router.post("/configure", status_code=status.HTTP_200_OK)
async def configure_provider(
    body: ConfigureProviderRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Dynamically registers, updates, and encrypts API credentials for a provider (Admin only)."""
    # Authorize via WorkspaceMember role (Finding OR-10)
    user_ws_ids = await get_user_workspace_ids(user.id, db)
    if not user_ws_ids:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin role in workspace required to configure provider credentials",
        )
    target_ws_id = body.workspace_id or sorted(user_ws_ids)[0]
    mem_stmt = select(WorkspaceMember).where(
        WorkspaceMember.user_id == user.id,
        WorkspaceMember.workspace_id == target_ws_id,
        WorkspaceMember.role.in_(["admin", "owner"]),
    )
    mem_res = await db.execute(mem_stmt)
    if not mem_res.first():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Admin role required in workspace '{target_ws_id}' to configure provider credentials",
        )

    prov = body.provider.lower()
    if prov not in DEFAULT_MODELS:
        raise HTTPException(status_code=400, detail="Unknown model provider")

    # SSRF protection on custom URL
    if body.base_url:
        settings = get_settings()
        is_safe, reason = is_safe_provider_url(body.base_url, prov, settings.app_env)
        if not is_safe:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"SSRF_PROHIBITED: {reason}",
            )

    # Parse and validate credentials
    api_key = body.api_key.strip()
    account_id = (body.account_id.strip() if body.account_id else "") or None
    if prov == "cloudflare":
        if ":" in api_key and not account_id:
            parts = api_key.split(":", 1)
            account_id = parts[0].strip()
            api_key = parts[1].strip()
        if not account_id:
            account_id = os.getenv("CLOUDFLARE_ACCOUNT_ID")

    # Persist encrypted credential to database scoped by workspace (Finding OR-10, OR-11)
    stmt = select(ProviderCredential).where(
        ProviderCredential.workspace_id == target_ws_id,
        ProviderCredential.provider == prov,
    )
    res = await db.execute(stmt)
    cred = res.scalar_one_or_none()
    enc_key = encrypt_secret(api_key)
    if cred:
        cred.encrypted_key = enc_key
        cred.base_url = body.base_url
        cred.account_id = account_id
        cred.is_active = True
        cred.updated_at = datetime.utcnow()
    else:
        cred = ProviderCredential(
            workspace_id=target_ws_id,
            provider=prov,
            encrypted_key=enc_key,
            base_url=body.base_url,
            account_id=account_id,
            is_active=True,
        )
        db.add(cred)
    db.add(
        AuditEvent(
            workspace_id=target_ws_id,
            repo_id=None,
            actor_type="user",
            actor_id=user.id,
            action="provider.credential_configured",
            decision="allowed",
            metadata_json={"provider": prov},
        )
    )
    await db.commit()

    # Deliberately do NOT mutate the process-global provider registry with this
    # tenant's key. Runtime callers (worker, session agent) build a scoped
    # registry from the database for the effective workspace only.
    logger.info(
        "Stored encrypted provider credential for workspace %s provider %s",
        target_ws_id,
        prov,
    )
    return {"provider": body.provider, "status": "configured"}


@router.delete("/{provider}", status_code=status.HTTP_200_OK)
async def delete_provider_credential(
    provider: str,
    workspace_id: str | None = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Removes a configured workspace provider credential (Admin+ only)."""
    user_ws_ids = await get_user_workspace_ids(user.id, db)
    if not user_ws_ids:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin role in workspace required to remove provider credentials",
        )
    target_ws_id = workspace_id or sorted(user_ws_ids)[0]
    await verify_workspace_access(target_ws_id, user, db, min_role=UserRole.ADMIN)

    prov = provider.lower()
    if prov not in DEFAULT_MODELS:
        raise HTTPException(status_code=400, detail="Unknown model provider")

    cred = await db.scalar(
        select(ProviderCredential).where(
            ProviderCredential.workspace_id == target_ws_id,
            ProviderCredential.provider == prov,
        )
    )
    if not cred:
        raise HTTPException(status_code=404, detail="Provider credential not configured in this workspace")

    await db.delete(cred)
    db.add(
        AuditEvent(
            workspace_id=target_ws_id,
            repo_id=None,
            actor_type="user",
            actor_id=user.id,
            action="provider.credential_removed",
            decision="allowed",
            metadata_json={"provider": prov},
        )
    )
    await db.commit()
    return {"provider": prov, "status": "removed"}
