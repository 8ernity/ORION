"""Model management and provider discovery API endpoints."""

from __future__ import annotations

import base64
import hashlib
import ipaddress
import os
import socket
from datetime import datetime
from typing import Any
from urllib.parse import urlparse

from cryptography.fernet import Fernet
from fastapi import APIRouter, Depends, HTTPException, status
from orion_api.auth.dependencies import get_current_user, get_user_workspace_ids
from orion_api.config import get_settings
from orion_api.db.models import ProviderCredential, User, WorkspaceMember
from orion_api.db.session import get_db
from orion_orchestrator.providers.anthropic import AnthropicAdapter
from orion_orchestrator.providers.base import ModelProviderError, ProviderAdapter
from orion_orchestrator.providers.cloudflare import CloudflareWorkersAIAdapter
from orion_orchestrator.providers.gemini import GeminiAdapter
from orion_orchestrator.providers.openai_compatible import OpenAICompatibleAdapter
from orion_orchestrator.providers.registry import get_provider_registry
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/api/v1/models", tags=["models"])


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

    # Deny localhost unless ollama in dev/test
    if hostname.lower() in ("localhost", "127.0.0.1", "::1"):
        if provider == "ollama" and app_env in ("development", "test"):
            return True, ""
        return False, "Access to localhost or loopback is blocked."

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

    key_env_map = {
        "openai": "OPENAI_API_KEY",
        "groq": "GROQ_API_KEY",
        "deepseek": "DEEPSEEK_API_KEY",
        "gemini": "GEMINI_API_KEY",
        "anthropic": "ANTHROPIC_API_KEY",
        "openrouter": "OPENROUTER_API_KEY",
        "cerebras": "CEREBRAS_API_KEY",
        "cloudflare": "CLOUDFLARE_API_TOKEN",
        "ollama": "OLLAMA_HOST",
    }

    settings = get_settings()

    # Query active credentials from database scoped to user's authorized workspaces
    user_ws_ids = await get_user_workspace_ids(user.id, db)
    db_stmt = select(ProviderCredential.provider).where(
        ProviderCredential.is_active.is_(True),
        (ProviderCredential.workspace_id.in_(user_ws_ids) | ProviderCredential.workspace_id.is_(None)),
    )
    db_res = await db.execute(db_stmt)
    db_providers = set(db_res.scalars().all())

    results: list[ProviderInfo] = []
    for p in providers_data:
        prov_name = p["name"].lower()
        has_db_key = prov_name in db_providers
        has_env_key = False

        if prov_name == "gemini":
            has_env_key = bool(
                settings.gemini_api_key
                or settings.google_api_key
                or os.getenv("GEMINI_API_KEY")
                or os.getenv("GOOGLE_API_KEY")
            )
        elif prov_name == "groq":
            has_env_key = bool(settings.groq_api_key or os.getenv("GROQ_API_KEY"))
        elif prov_name == "openrouter":
            has_env_key = bool(settings.openrouter_api_key or os.getenv("OPENROUTER_API_KEY"))
        elif prov_name == "cloudflare":
            has_env_key = bool(
                settings.cloudflare_api_token
                or getattr(settings, "cloudflare_api_key", None)
                or os.getenv("CLOUDFLARE_API_TOKEN")
                or os.getenv("CLOUDFLARE_API_KEY")
            )
        elif prov_name == "deepseek":
            has_env_key = bool(settings.deepseek_api_key or os.getenv("DEEPSEEK_API_KEY"))
        elif prov_name == "cerebras":
            has_env_key = bool(settings.cerebras_api_key or os.getenv("CEREBRAS_API_KEY"))
        elif prov_name == "openai":
            has_env_key = bool(settings.openai_api_key or os.getenv("OPENAI_API_KEY"))
        elif prov_name == "anthropic":
            has_env_key = bool(settings.anthropic_api_key or os.getenv("ANTHROPIC_API_KEY"))
        elif prov_name == "ollama":
            has_env_key = True
        else:
            env_var = key_env_map.get(prov_name, "")
            has_env_key = bool(os.getenv(env_var)) if env_var else True

        has_key = has_env_key or has_db_key

        results.append(
            ProviderInfo(
                name=p["name"],
                available=p["available"] and (has_key or prov_name == "ollama"),
                cooldown_remaining_s=p["cooldown_remaining_s"],
                models=p["models"],
                has_api_key=has_key,
            )
        )
    return results


@router.post("/test")
async def test_provider_connection(
    body: TestConnectionRequest,
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Tests live connection to a model provider with SSRF validation."""
    prov = body.provider.lower()
    registry = get_provider_registry()
    adapter = registry.get(prov)

    # SSRF protection on custom URL (Finding OR-09)
    if body.base_url:
        settings = get_settings()
        is_safe, reason = is_safe_provider_url(body.base_url, prov, settings.app_env)
        if not is_safe:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"SSRF_PROHIBITED: {reason}",
            )

    # If custom key or url supplied, instantiate a test adapter of the correct provider type
    if body.api_key or body.base_url:
        test_adapter: ProviderAdapter
        if prov == "gemini":
            test_adapter = GeminiAdapter(api_key=body.api_key)
        elif prov == "cloudflare":
            acct_id = os.getenv("CLOUDFLARE_ACCOUNT_ID") or "default"
            test_adapter = CloudflareWorkersAIAdapter(account_id=acct_id, api_token=body.api_key)
        elif prov == "anthropic":
            test_adapter = AnthropicAdapter(api_key=body.api_key)
        else:
            base_urls = {
                "openai": "https://api.openai.com/v1",
                "groq": "https://api.groq.com/openai/v1",
                "deepseek": "https://api.deepseek.com/v1",
                "openrouter": "https://openrouter.ai/api/v1",
                "cerebras": "https://api.cerebras.ai/v1",
                "ollama": "http://localhost:11434/v1",
            }
            test_adapter = OpenAICompatibleAdapter(
                name=f"test_{prov}",
                base_url=body.base_url or base_urls.get(prov, "https://api.openai.com/v1"),
                api_key=body.api_key,
            )
        try:
            ok = await test_adapter.test_connection(body.model)
            return {
                "provider": body.provider,
                "success": ok,
                "message": "Connection verified" if ok else "Connection handshake returned empty or failed",
            }
        except ModelProviderError as mpe:
            return {"provider": body.provider, "success": False, "message": f"{mpe.category}: {mpe.message}"}
        except Exception as exc:
            return {"provider": body.provider, "success": False, "message": str(exc)}

    if not adapter:
        raise HTTPException(status_code=404, detail=f"Provider '{body.provider}' not recognized")

    try:
        ok = await adapter.test_connection(body.model)
        return {
            "provider": body.provider,
            "success": ok,
            "message": "Connection verified" if ok else "Provider returned empty or failed handshake",
        }
    except ModelProviderError as mpe:
        return {"provider": body.provider, "success": False, "message": f"{mpe.category}: {mpe.message}"}
    except Exception as exc:
        return {"provider": body.provider, "success": False, "message": str(exc)}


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
        WorkspaceMember.role.in_(["admin", "owner", "maintainer"]),
    )
    mem_res = await db.execute(mem_stmt)
    if not mem_res.first():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Admin role required in workspace '{target_ws_id}' to configure provider credentials",
        )

    prov = body.provider.lower()

    # SSRF protection on custom URL
    if body.base_url:
        settings = get_settings()
        is_safe, reason = is_safe_provider_url(body.base_url, prov, settings.app_env)
        if not is_safe:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"SSRF_PROHIBITED: {reason}",
            )

    # Persist encrypted credential to database scoped by workspace (Finding OR-10, OR-11)
    stmt = select(ProviderCredential).where(
        ProviderCredential.workspace_id == target_ws_id,
        ProviderCredential.provider == prov,
    )
    res = await db.execute(stmt)
    cred = res.scalar_one_or_none()
    enc_key = encrypt_secret(body.api_key)
    if cred:
        cred.encrypted_key = enc_key
        cred.base_url = body.base_url
        cred.account_id = body.account_id
        cred.is_active = True
        cred.updated_at = datetime.utcnow()
    else:
        cred = ProviderCredential(
            workspace_id=target_ws_id,
            provider=prov,
            encrypted_key=enc_key,
            base_url=body.base_url,
            account_id=body.account_id,
            is_active=True,
        )
        db.add(cred)
    await db.commit()

    registry = get_provider_registry()
    if prov == "gemini":
        registry.register(GeminiAdapter(api_key=body.api_key))
    elif prov == "cloudflare":
        acct_id = body.account_id or os.getenv("CLOUDFLARE_ACCOUNT_ID") or body.base_url or "default"
        registry.register(CloudflareWorkersAIAdapter(account_id=acct_id, api_token=body.api_key))
    elif prov == "anthropic":
        registry.register(AnthropicAdapter(api_key=body.api_key))
    else:
        base_urls = {
            "openai": "https://api.openai.com/v1",
            "groq": "https://api.groq.com/openai/v1",
            "deepseek": "https://api.deepseek.com/v1",
            "openrouter": "https://openrouter.ai/api/v1",
            "cerebras": "https://api.cerebras.ai/v1",
            "ollama": "http://localhost:11434/v1",
        }
        url = body.base_url or base_urls.get(prov, "https://api.openai.com/v1")
        registry.register(
            OpenAICompatibleAdapter(
                name=prov,
                base_url=url,
                api_key=body.api_key,
            )
        )
    return {"provider": body.provider, "status": "configured"}
