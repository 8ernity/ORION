"""Model management and provider discovery API endpoints."""

from __future__ import annotations

import os
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from orion_api.auth.dependencies import get_current_user
from orion_api.db.models import User
from orion_orchestrator.providers.base import ModelProviderError
from orion_orchestrator.providers.openai_compatible import OpenAICompatibleAdapter
from orion_orchestrator.providers.registry import get_provider_registry
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/v1/models", tags=["models"])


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
    base_url: str | None = None


@router.get("", response_model=list[ProviderInfo])
async def list_providers(user: User = Depends(get_current_user)) -> list[ProviderInfo]:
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

    results: list[ProviderInfo] = []
    for p in providers_data:
        env_var = key_env_map.get(p["name"].lower(), "")
        has_key = bool(os.getenv(env_var)) if env_var else True

        results.append(
            ProviderInfo(
                name=p["name"],
                available=p["available"] and (has_key or p["name"].lower() == "ollama"),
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
    """Tests live connection to a model provider."""
    registry = get_provider_registry()
    adapter = registry.get(body.provider)

    if not adapter:
        raise HTTPException(status_code=404, detail=f"Provider '{body.provider}' not recognized")

    # If custom key or url supplied, test directly
    if body.api_key or body.base_url:
        temp_adapter = OpenAICompatibleAdapter(
            name=f"test_{body.provider}",
            base_url=body.base_url or "https://api.openai.com/v1",
            api_key=body.api_key,
        )
        try:
            ok = await temp_adapter.test_connection(body.model)
            return {
                "provider": body.provider,
                "success": ok,
                "message": "Connection verified" if ok else "Connection failed",
            }
        except Exception as exc:
            return {"provider": body.provider, "success": False, "message": str(exc)}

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
) -> dict[str, Any]:
    """Dynamically registers or updates an API key for a provider in the active registry."""
    key_env_map = {
        "openai": "OPENAI_API_KEY",
        "groq": "GROQ_API_KEY",
        "deepseek": "DEEPSEEK_API_KEY",
        "gemini": "GEMINI_API_KEY",
        "anthropic": "ANTHROPIC_API_KEY",
        "openrouter": "OPENROUTER_API_KEY",
        "cerebras": "CEREBRAS_API_KEY",
        "cloudflare": "CLOUDFLARE_API_TOKEN",
    }
    env_var = key_env_map.get(body.provider.lower())
    if env_var:
        os.environ[env_var] = body.api_key

    registry = get_provider_registry()
    if body.provider.lower() in ("openai", "groq", "deepseek", "openrouter", "cerebras", "ollama"):
        base_urls = {
            "openai": "https://api.openai.com/v1",
            "groq": "https://api.groq.com/openai/v1",
            "deepseek": "https://api.deepseek.com/v1",
            "openrouter": "https://openrouter.ai/api/v1",
            "cerebras": "https://api.cerebras.ai/v1",
            "ollama": "http://localhost:11434/v1",
        }
        url = body.base_url or base_urls.get(body.provider.lower(), "https://api.openai.com/v1")
        registry.register(
            OpenAICompatibleAdapter(
                name=body.provider.lower(),
                base_url=url,
                api_key=body.api_key,
            )
        )
    return {"provider": body.provider, "status": "configured"}
