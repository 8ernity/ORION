"""Workspace-scoped model provider resolution.

A process-global registry must never be mutated with one tenant's API key. These
helpers construct a short-lived registry containing only the credentials that
belong to the effective workspace, and they intentionally do not fall back to
environment credentials or another workspace's adapters.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any

from orion_orchestrator.gateway import ProductionModelGateway
from orion_orchestrator.providers.anthropic import AnthropicAdapter
from orion_orchestrator.providers.azure_openai import AzureOpenAIAdapter
from orion_orchestrator.providers.base import ProviderAdapter
from orion_orchestrator.providers.bedrock import BedrockAdapter
from orion_orchestrator.providers.catalog import (
    DEFAULT_BASE_URLS,
    DEFAULT_MODELS,
    get_provider_spec,
)
from orion_orchestrator.providers.cloudflare import CloudflareWorkersAIAdapter
from orion_orchestrator.providers.cohere import CohereAdapter
from orion_orchestrator.providers.gemini import GeminiAdapter
from orion_orchestrator.providers.openai_compatible import OpenAICompatibleAdapter
from orion_orchestrator.providers.registry import ProviderRegistry
from orion_orchestrator.providers.vertex_ai import VertexAIAdapter


@dataclass(frozen=True)
class WorkspaceProviderCredential:
    """Decrypted credential material for exactly one workspace/provider pair."""

    provider: str
    api_key: str
    base_url: str | None = None
    account_id: str | None = None
    extra_config: dict[str, Any] = field(default_factory=dict)


def _build_adapter(credential: WorkspaceProviderCredential) -> ProviderAdapter:
    provider = credential.provider.lower()
    spec = get_provider_spec(provider)
    default_model = DEFAULT_MODELS.get(provider, "gpt-4o")
    extra = credential.extra_config or {}

    if provider == "gemini":
        return GeminiAdapter(api_key=credential.api_key, default_model=default_model)
    if provider == "anthropic":
        return AnthropicAdapter(api_key=credential.api_key, default_model=default_model)
    if provider == "cohere":
        return CohereAdapter(
            api_key=credential.api_key,
            base_url=credential.base_url or DEFAULT_BASE_URLS.get("cohere"),
            default_model=default_model,
        )
    if provider == "azure_openai":
        return AzureOpenAIAdapter(
            api_key=credential.api_key,
            base_url=credential.base_url or str(extra.get("base_url") or ""),
            api_version=str(extra.get("api_version") or "2024-10-21"),
            default_model=str(extra.get("deployment") or default_model),
        )
    if provider == "bedrock":
        return BedrockAdapter(
            api_key=credential.api_key,
            base_url=credential.base_url,
            region=credential.account_id or str(extra.get("region") or "us-east-1"),
            default_model=default_model,
        )
    if provider == "vertex_ai":
        return VertexAIAdapter(
            api_key=credential.api_key,
            account_id=credential.account_id or str(extra.get("project_location") or ""),
            base_url=credential.base_url,
            default_model=default_model,
        )
    if provider == "cloudflare":
        cf_account = credential.account_id or os.getenv("CLOUDFLARE_ACCOUNT_ID")
        if not cf_account and credential.base_url and not credential.base_url.startswith("http"):
            cf_account = credential.base_url
        return CloudflareWorkersAIAdapter(
            account_id=cf_account,
            api_token=credential.api_key,
            default_model=default_model,
        )

    base_url = credential.base_url or DEFAULT_BASE_URLS.get(provider)
    if not base_url:
        raise ValueError(f"Provider '{provider}' requires a custom base_url")
    custom_headers = extra.get("headers") if isinstance(extra.get("headers"), dict) else None
    return OpenAICompatibleAdapter(
        name=provider,
        base_url=base_url,
        api_key=credential.api_key if credential.api_key != "__local_no_key__" else None,
        default_model=(spec.default_model if spec else default_model),
        custom_headers=custom_headers,
    )


def _credential_usable(cred: WorkspaceProviderCredential) -> bool:
    spec = get_provider_spec(cred.provider.lower())
    if spec and spec.auth_method == "optional_local":
        return bool(cred.api_key or cred.base_url)
    return bool(cred.api_key)


def build_workspace_registry(
    credentials: list[WorkspaceProviderCredential],
) -> ProviderRegistry:
    """Builds an isolated registry containing only the given workspace credentials."""
    registry = ProviderRegistry(include_environment_defaults=False)
    for credential in credentials:
        if not _credential_usable(credential):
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
    usable = [c for c in credentials if _credential_usable(c)]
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
