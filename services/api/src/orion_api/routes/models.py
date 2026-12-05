"""Model management, unified provider catalog, and dynamic discovery API endpoints."""

from __future__ import annotations

import asyncio
import logging
import os
import socket
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from orion_api.auth.crypto import decrypt_token, encrypt_token
from orion_api.auth.dependencies import get_current_user, get_user_workspace_ids, verify_workspace_access
from orion_api.config import get_settings
from orion_api.db.models import AuditEvent, ProviderCredential, User, WorkspaceMember
from orion_api.db.session import get_db
from orion_api.services.provider_credentials import load_workspace_provider_credentials
from orion_contracts.models import UserRole
from orion_orchestrator.providers.base import ModelProviderError
from orion_orchestrator.providers.catalog import (
    DEFAULT_MODELS,
    PROVIDER_SPECS,
    cache_discovered_models,
    get_cached_discovered_models,
    get_provider_spec,
    is_known_provider,
    validate_provider_endpoint,
)
from orion_orchestrator.providers.scoped import (
    WorkspaceProviderCredential,
    build_workspace_registry,
)
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/api/v1/models", tags=["models"])
logger = logging.getLogger(__name__)


def encrypt_secret(val: str) -> str:
    return encrypt_token(val)


def decrypt_secret(val: str) -> str:
    return decrypt_token(val)


def is_safe_provider_url(url_str: str, provider: str, app_env: str) -> tuple[bool, str]:
    """Validates provider base URL against allowlists and SSRF protections."""
    return validate_provider_endpoint(url_str, provider, app_env, resolver=socket.getaddrinfo)


class ModelSpecInfo(BaseModel):
    id: str
    display_name: str
    context_window: int = 128000
    supports_streaming: bool = True
    supports_tool_calls: bool = True
    supports_structured_output: bool = True
    supports_vision: bool = False
    input_cost_per_m: float = 0.0
    output_cost_per_m: float = 0.0


class ProviderInfo(BaseModel):
    name: str
    display_name: str
    category: str
    provider_type: str
    auth_method: str
    available: bool
    cooldown_remaining_s: float
    models: list[str]
    model_specs: list[ModelSpecInfo] = Field(default_factory=list)
    default_model: str
    default_base_url: str | None = None
    allow_custom_base_url: bool = False
    supports_discovery: bool = True
    supports_extra_config: bool = False
    required_fields: list[str] = Field(default_factory=lambda: ["api_key"])
    setup_hint: str = ""
    has_api_key: bool
    configured_base_url: str | None = None
    configured_account_id: str | None = None
    last_tested_at: str | None = None
    last_test_ok: bool | None = None
    last_test_message: str | None = None


class TestConnectionRequest(BaseModel):
    workspace_id: str | None = None
    account_id: str | None = None
    provider: str
    model: str | None = None
    api_key: str | None = None
    base_url: str | None = None
    extra_config: dict[str, Any] | None = None


class ConfigureProviderRequest(BaseModel):
    provider: str
    api_key: str = ""
    workspace_id: str | None = None
    base_url: str | None = None
    account_id: str | None = None
    extra_config: dict[str, Any] | None = None


@router.get("", response_model=list[ProviderInfo])
async def list_providers(
    workspace_id: str | None = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ProviderInfo]:
    """Lists all supported AI providers from the central catalog with workspace credential status."""
    user_ws_ids = await get_user_workspace_ids(user.id, db)
    target_ws_ids = [workspace_id] if workspace_id and workspace_id in user_ws_ids else user_ws_ids

    cred_rows: dict[str, ProviderCredential] = {}
    if target_ws_ids:
        rows = (
            (
                await db.execute(
                    select(ProviderCredential).where(
                        ProviderCredential.is_active.is_(True),
                        ProviderCredential.workspace_id.in_(target_ws_ids),
                    )
                )
            )
            .scalars()
            .all()
        )
        for row in rows:
            cred_rows[row.provider.lower()] = row

    scope_key = sorted(target_ws_ids)[0] if target_ws_ids else user.id

    # Warm remote model discovery once per cache TTL for configured providers outside tests
    app_env = get_settings().app_env
    if app_env != "test" and target_ws_ids and cred_rows:
        cold_specs = [
            spec
            for spec in PROVIDER_SPECS
            if spec.provider_id in cred_rows
            and spec.supports_discovery
            and get_cached_discovered_models(spec.provider_id, scope_key) is None
        ]
        if cold_specs:
            try:
                ws_creds = await load_workspace_provider_credentials(db, sorted(target_ws_ids)[0])
                temp_reg = build_workspace_registry(ws_creds)

                async def _warm_one(spec_obj: Any) -> None:
                    adapter = temp_reg.get(spec_obj.provider_id)
                    static_ids = [m.id for m in spec_obj.models]
                    if adapter is None or not hasattr(adapter, "fetch_remote_models"):
                        cache_discovered_models(spec_obj.provider_id, scope_key, static_ids)
                        return
                    try:
                        live = await asyncio.wait_for(adapter.fetch_remote_models(), timeout=3.0)
                        merged = list(dict.fromkeys([*live, *static_ids]))
                        cache_discovered_models(spec_obj.provider_id, scope_key, merged)
                    except Exception:
                        cache_discovered_models(spec_obj.provider_id, scope_key, static_ids)

                await asyncio.gather(*(_warm_one(s) for s in cold_specs))
            except Exception as exc:
                logger.debug("Auto model discovery warmup skipped: %s", type(exc).__name__)

    results: list[ProviderInfo] = []
    for spec in PROVIDER_SPECS:
        cred_row = cred_rows.get(spec.provider_id)
        cached_models = get_cached_discovered_models(spec.provider_id, scope_key)
        static_models = [m.id for m in spec.models]
        merged_models = list(dict.fromkeys([*(cached_models or []), *static_models]))
        configured = cred_row is not None
        results.append(
            ProviderInfo(
                name=spec.provider_id,
                display_name=spec.display_name,
                category=spec.category,
                provider_type=spec.provider_type,
                auth_method=spec.auth_method,
                available=configured,
                cooldown_remaining_s=0.0,
                models=merged_models or ([spec.default_model] if spec.default_model else []),
                model_specs=[
                    ModelSpecInfo(
                        id=m.id,
                        display_name=m.display_name,
                        context_window=m.context_window,
                        supports_streaming=m.supports_streaming,
                        supports_tool_calls=m.supports_tool_calls,
                        supports_structured_output=m.supports_structured_output,
                        supports_vision=m.supports_vision,
                        input_cost_per_m=m.input_cost_per_m,
                        output_cost_per_m=m.output_cost_per_m,
                    )
                    for m in spec.models
                ],
                default_model=spec.default_model,
                default_base_url=spec.default_base_url,
                allow_custom_base_url=spec.allow_custom_base_url,
                supports_discovery=spec.supports_discovery,
                supports_extra_config=spec.supports_extra_config,
                required_fields=list(spec.required_fields),
                setup_hint=spec.setup_hint,
                has_api_key=configured,
                configured_base_url=cred_row.base_url if cred_row else None,
                configured_account_id=cred_row.account_id if cred_row else None,
                last_tested_at=cred_row.last_tested_at.isoformat() if cred_row and cred_row.last_tested_at else None,
                last_test_ok=cred_row.last_test_ok if cred_row else None,
                last_test_message=cred_row.last_test_message if cred_row else None,
            )
        )
    return results


@router.post("/{provider}/discover")
async def discover_provider_models(
    provider: str,
    workspace_id: str | None = None,
    force_refresh: bool = False,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Discovers available models dynamically for a configured provider with TTL caching."""
    prov = provider.lower()
    spec = get_provider_spec(prov)
    if not spec:
        raise HTTPException(status_code=400, detail="Unknown model provider")

    workspace_ids = await get_user_workspace_ids(user.id, db)
    target_ws = workspace_id or (sorted(workspace_ids)[0] if workspace_ids else "")
    await verify_workspace_access(target_ws, user, db, min_role=UserRole.VIEWER)

    static_models = [m.id for m in spec.models]
    if not force_refresh:
        cached = get_cached_discovered_models(prov, target_ws)
        if cached:
            return {
                "provider": prov,
                "models": cached,
                "source": "cache",
                "verified": True,
            }

    credentials = await load_workspace_provider_credentials(db, target_ws)
    credential = next((c for c in credentials if c.provider.lower() == prov), None)
    if credential is None:
        return {
            "provider": prov,
            "models": static_models,
            "source": "catalog",
            "verified": False,
            "message": "No active credential configured; showing curated catalog defaults.",
        }

    if credential.base_url:
        safe, reason = is_safe_provider_url(credential.base_url, prov, get_settings().app_env)
        if not safe:
            raise HTTPException(status_code=400, detail=f"SSRF_PROHIBITED: {reason}")

    adapter = build_workspace_registry([credential]).get(prov)
    if adapter is None or not hasattr(adapter, "fetch_remote_models"):
        return {"provider": prov, "models": static_models, "source": "catalog", "verified": False}

    try:
        live_models = await adapter.fetch_remote_models()
        merged = list(dict.fromkeys([*live_models, *static_models]))
        cache_discovered_models(prov, target_ws, merged)
        return {
            "provider": prov,
            "models": merged,
            "source": "live",
            "verified": True,
        }
    except Exception as exc:
        logger.warning("Dynamic discovery failed for provider %s: %s", prov, type(exc).__name__)
        return {
            "provider": prov,
            "models": static_models,
            "source": "catalog",
            "verified": False,
            "message": "Remote model discovery failed; showing curated catalog models.",
        }


@router.post("/test")
async def test_provider_connection(
    body: TestConnectionRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    prov = body.provider.lower()
    spec = get_provider_spec(prov)
    if not spec or prov not in DEFAULT_MODELS:
        raise HTTPException(status_code=400, detail="Unknown model provider")
    workspace_ids = await get_user_workspace_ids(user.id, db)
    workspace_id = body.workspace_id or (sorted(workspace_ids)[0] if workspace_ids else "")
    await verify_workspace_access(workspace_id, user, db, min_role=UserRole.ADMIN)
    credentials = await load_workspace_provider_credentials(db, workspace_id)
    credential = next((c for c in credentials if c.provider.lower() == prov), None)

    api_key = (body.api_key.strip() if body.api_key else "") or None
    account_id = (body.account_id.strip() if body.account_id else "") or None
    base_url = (body.base_url.strip() if body.base_url else "") or None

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
        credential = WorkspaceProviderCredential(
            prov,
            api_key,
            base_url or (credential.base_url if credential else None),
            account_id or (credential.account_id if credential else None),
            body.extra_config or (credential.extra_config if credential else {}),
        )
    elif base_url:
        if spec.auth_method == "optional_local":
            credential = WorkspaceProviderCredential(prov, "__local_no_key__", base_url, account_id, body.extra_config or {})
        else:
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

    ok = False
    message = "Connection failed"
    try:
        ok = await adapter.test_connection(body.model)
        message = "Connection verified" if ok else "Connection failed"
    except ModelProviderError as exc:
        ok = False
        message = f"Provider connection failed: {exc.category}"

    stored_row = await db.scalar(
        select(ProviderCredential).where(
            ProviderCredential.workspace_id == workspace_id,
            ProviderCredential.provider == prov,
        )
    )
    if stored_row and not body.api_key:
        stored_row.last_tested_at = datetime.utcnow()
        stored_row.last_test_ok = ok
        stored_row.last_test_message = message[:255]
        await db.commit()

    return {
        "provider": prov,
        "success": ok,
        "message": message,
        "tested_at": datetime.utcnow().isoformat(),
    }


@router.post("/configure", status_code=status.HTTP_200_OK)
async def configure_provider(
    body: ConfigureProviderRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Dynamically registers, updates, and encrypts API credentials for a provider (Admin only)."""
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
    spec = get_provider_spec(prov)
    if not spec or not is_known_provider(prov):
        raise HTTPException(status_code=400, detail="Unknown model provider")

    base_url = (body.base_url.strip() if body.base_url else "") or None
    if not base_url and "base_url" in spec.required_fields and spec.default_base_url:
        base_url = spec.default_base_url
    if not base_url and "base_url" in spec.required_fields:
        raise HTTPException(status_code=400, detail=f"{spec.display_name} requires a base_url endpoint.")

    if base_url:
        settings = get_settings()
        is_safe, reason = is_safe_provider_url(base_url, prov, settings.app_env)
        if not is_safe:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"SSRF_PROHIBITED: {reason}",
            )

    api_key = body.api_key.strip()
    if not api_key and spec.auth_method != "optional_local":
        raise HTTPException(status_code=400, detail="api_key is required for this provider.")
    if not api_key and spec.auth_method == "optional_local":
        api_key = "__local_no_key__"

    account_id = (body.account_id.strip() if body.account_id else "") or None
    if prov == "cloudflare":
        if ":" in api_key and not account_id:
            parts = api_key.split(":", 1)
            account_id = parts[0].strip()
            api_key = parts[1].strip()
        if not account_id:
            account_id = os.getenv("CLOUDFLARE_ACCOUNT_ID")

    stmt = select(ProviderCredential).where(
        ProviderCredential.workspace_id == target_ws_id,
        ProviderCredential.provider == prov,
    )
    res = await db.execute(stmt)
    cred = res.scalar_one_or_none()
    enc_key = encrypt_secret(api_key)
    if cred:
        cred.encrypted_key = enc_key
        cred.base_url = base_url
        cred.account_id = account_id
        cred.extra_config_json = body.extra_config
        cred.is_active = True
        cred.updated_at = datetime.utcnow()
    else:
        cred = ProviderCredential(
            workspace_id=target_ws_id,
            provider=prov,
            encrypted_key=enc_key,
            base_url=base_url,
            account_id=account_id,
            extra_config_json=body.extra_config,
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

    logger.info(
        "Stored encrypted provider credential for workspace %s provider %s",
        target_ws_id,
        prov,
    )
    return {"provider": prov, "status": "configured"}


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
