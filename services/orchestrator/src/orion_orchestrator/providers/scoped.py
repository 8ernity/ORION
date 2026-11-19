"""Workspace-scoped model provider resolution.

A process-global registry must never be mutated with one tenant's API key. These
helpers construct a short-lived registry containing only the credentials that
belong to the effective workspace, and they intentionally do not fall back to
environment credentials or another workspace's adapters.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from orion_orchestrator.gateway import ProductionModelGateway
from orion_orchestrator.providers.anthropic import AnthropicAdapter
from orion_orchestrator.providers.base import ProviderAdapter
from orion_orchestrator.providers.cloudflare import CloudflareWorkersAIAdapter
from orion_orchestrator.providers.gemini import GeminiAdapter
from orion_orchestrator.providers.openai_compatible import OpenAICompatibleAdapter
from orion_orchestrator.providers.registry import ProviderRegistry

DEFAULT_MODELS: dict[str, str] = {
    "gemini": "gemini-3.1-flash-lite",
    "groq": "qwen/qwen3.8-27b",
    "openrouter": "anthropic/claude-3.5-sonnet",
    "cloudflare": "@cf/meta/llama-3.3-70b-instruct-fp8-fast",
    "openai": "gpt-4o",
    "anthropic": "claude-3-5-sonnet-20241022",
    "deepseek": "deepseek-chat",
    "cerebras": "llama3.1-70b",
    "ollama": "llama3.2:latest",
}

_DEFAULT_BASE_URLS: dict[str, str] = {
    "openai": "https://api.openai.com/v1",
    "groq": "https://api.groq.com/openai/v1",
    "deepseek": "https://api.deepseek.com/v1",
    "openrouter": "https://openrouter.ai/api/v1",
    "cerebras": "https://api.cerebras.ai/v1",
    "ollama": "http://localhost:11434/v1",
}


@dataclass(frozen=True)
class WorkspaceProviderCredential:
    """Decrypted credential material for exactly one workspace/provider pair."""

    provider: str
    api_key: str
    base_url: str | None = None
    account_id: str | None = None


def _build_adapter(credential: WorkspaceProviderCredential) -> ProviderAdapter:
    provider = credential.provider.lower()
    if provider == "gemini":
        return GeminiAdapter(api_key=credential.api_key)
    if provider == "anthropic":
        return AnthropicAdapter(api_key=credential.api_key)
    if provider == "cloudflare":
        cf_account = credential.account_id or os.getenv("CLOUDFLARE_ACCOUNT_ID")
        if not cf_account and credential.base_url and not credential.base_url.startswith("http"):
            cf_account = credential.base_url
        return CloudflareWorkersAIAdapter(
            account_id=cf_account,
            api_token=credential.api_key,
        )
    return OpenAICompatibleAdapter(
        name=provider,
        base_url=credential.base_url or _DEFAULT_BASE_URLS.get(provider, "https://api.openai.com/v1"),
        api_key=credential.api_key,
    )


def build_workspace_registry(
    credentials: list[WorkspaceProviderCredential],
) -> ProviderRegistry:
    """Builds an isolated registry containing only the given workspace credentials."""
    registry = ProviderRegistry(include_environment_defaults=False)
    for credential in credentials:
        if not credential.api_key:
            continue
        registry.register(_build_adapter(credential))
    return registry


def build_workspace_gateway(
    credentials: list[WorkspaceProviderCredential],
    *,
    model_name: str | None = None,
    max_budget_usd: float = 5.0,
) -> ProductionModelGateway | None:
    """Returns a gateway scoped to one workspace, or ``None`` if it has no keys.

    Fallback is deliberately empty: an outage in the tenant's provider must never
    silently route prompts or credentials through another tenant or the host env.
    """
    usable = [c for c in credentials if c.api_key]
    if not usable:
        return None

    registry = build_workspace_registry(usable)
    preferred: WorkspaceProviderCredential | None = None
    if model_name and ":" in model_name:
        requested_provider = model_name.split(":", 1)[0].strip().lower()
        preferred = next((c for c in usable if c.provider.lower() == requested_provider), None)
    preferred = preferred or usable[0]
    model = (
        model_name.split(":", 1)[1].strip()
        if model_name and ":" in model_name
        else model_name or DEFAULT_MODELS.get(preferred.provider.lower(), "gpt-4o")
    )
    return ProductionModelGateway(
        registry=registry,
        max_budget_usd=max_budget_usd,
        primary_provider=preferred.provider.lower(),
        primary_model=model,
        fallback_chain=[],
    )
