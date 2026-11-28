"""Unit tests for the expanded AI provider catalog, Wave 1 & Wave 2 adapters, discovery, and capability fallback."""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from orion_orchestrator.agent_runtime import AgentExecutionRuntime
from orion_orchestrator.providers.azure_openai import AzureOpenAIAdapter
from orion_orchestrator.providers.base import ErrorCategory, ModelProviderError, ToolDefinition
from orion_orchestrator.providers.bedrock import BedrockAdapter
from orion_orchestrator.providers.catalog import (
    PROVIDER_CATALOG_MAP,
    PROVIDER_SPECS,
    cache_discovered_models,
    get_cached_discovered_models,
    model_supports_requirements,
    validate_provider_endpoint,
)
from orion_orchestrator.providers.cohere import CohereAdapter
from orion_orchestrator.providers.registry import ProviderRegistry
from orion_orchestrator.providers.scoped import WorkspaceProviderCredential, build_workspace_registry
from orion_orchestrator.providers.vertex_ai import VertexAIAdapter


def test_catalog_contains_existing_wave1_and_wave2_providers() -> None:
    expected = {
        "openai",
        "anthropic",
        "gemini",
        "groq",
        "openrouter",
        "deepseek",
        "cerebras",
        "cloudflare",
        "ollama",
        # Wave 1
        "mistral",
        "together",
        "fireworks",
        "nvidia",
        "sambanova",
        "huggingface",
        "github_models",
        "lmstudio",
        "vllm",
        "custom_openai",
        # Wave 2
        "azure_openai",
        "bedrock",
        "vertex_ai",
        "cohere",
    }
    assert expected.issubset(set(PROVIDER_CATALOG_MAP.keys()))
    assert len(PROVIDER_SPECS) >= 23


def test_ssrf_validation_handles_wave1_local_and_custom_hosts() -> None:
    def public_dns(*_args):
        return [(2, 1, 6, "", ("20.1.2.3", 443))]
    # Public Wave 1 HTTPS hosts allowed
    assert validate_provider_endpoint("https://api.mistral.ai/v1", "mistral", "production", resolver=public_dns)[0]
    assert validate_provider_endpoint("https://integrate.api.nvidia.com/v1", "nvidia", "production", resolver=public_dns)[0]
    assert validate_provider_endpoint(
        "https://myres.openai.azure.com", "azure_openai", "production", resolver=public_dns
    )[0]

    # Azure suffix enforcement rejects arbitrary hosts
    assert not validate_provider_endpoint("https://evil.example.com", "azure_openai", "production", resolver=public_dns)[0]

    # Loopback allowed for local providers only in development/test, never production
    assert validate_provider_endpoint("http://localhost:1234/v1", "lmstudio", "development")[0]
    assert not validate_provider_endpoint("http://localhost:1234/v1", "lmstudio", "production")[0]

    # Custom endpoint blocks private IPs & metadata endpoints everywhere
    assert not validate_provider_endpoint("http://169.254.169.254/v1", "custom_openai", "development")[0]
    assert not validate_provider_endpoint("https://10.0.0.5/v1", "custom_openai", "production")[0]


def test_strict_model_resolution_never_defaults_unknown_to_openai() -> None:
    runtime = AgentExecutionRuntime(allow_env_fallback=False)
    prov, mod, fallbacks = runtime._resolve_provider_and_model("unknown_vendor:alpha-1")
    assert prov == "unknown_vendor"
    assert mod == "alpha-1"
    assert fallbacks == []

    b_prov, b_mod, _ = runtime._resolve_provider_and_model("bedrock:anthropic.claude-3-5-sonnet-20241022-v2:0")
    assert b_prov == "bedrock"
    assert "claude-3-5-sonnet" in b_mod


@pytest.mark.asyncio
async def test_capability_aware_fallback_filters_non_tool_models() -> None:
    class MockFailingAdapter:
        name = "mistral"

        async def complete(self, **kwargs: Any) -> Any:
            raise ModelProviderError("Rate limit", ErrorCategory.RATE_LIMIT, 429, retryable=True, cooldown_seconds=5)

        def discover_models(self) -> list[str]:
            return ["mistral-large-latest"]

    class MockDeepSeekAdapter:
        name = "deepseek"
        called_models: list[str] = []

        async def complete(self, **kwargs: Any) -> Any:
            from orion_orchestrator.providers.base import ModelResponse

            self.called_models.append(str(kwargs.get("model")))
            return ModelResponse(content="ok", provider="deepseek", model=str(kwargs.get("model")))

        def discover_models(self) -> list[str]:
            return ["deepseek-reasoner", "deepseek-chat"]

    registry = ProviderRegistry(include_environment_defaults=False)
    registry.register(MockFailingAdapter())  # type: ignore[arg-type]
    ds = MockDeepSeekAdapter()
    registry.register(ds)  # type: ignore[arg-type]

    assert not model_supports_requirements("deepseek", "deepseek-reasoner", needs_tools=True)
    assert model_supports_requirements("deepseek", "deepseek-chat", needs_tools=True)

    resp = await registry.complete_with_fallback(
        primary_provider="mistral",
        primary_model="mistral-large-latest",
        messages=[{"role": "user", "content": "hi"}],
        tools=[ToolDefinition(name="read_file", description="Read", parameters={"type": "object"})],
        fallback_chain=[("deepseek", "deepseek-reasoner"), ("deepseek", "deepseek-chat")],
    )
    assert resp.content == "ok"
    assert ds.called_models == ["deepseek-chat"]


@pytest.mark.asyncio
async def test_wave2_native_adapters_complete_cleanly(monkeypatch: pytest.MonkeyPatch) -> None:
    captured_requests: list[dict[str, Any]] = []

    async def mock_post(self: Any, url: str, **kwargs: Any) -> httpx.Response:
        captured_requests.append({"url": url, "headers": dict(kwargs.get("headers") or {})})
        req = httpx.Request("POST", url)
        if "cohere.com" in url:
            return httpx.Response(
                200,
                json={"message": {"content": [{"type": "text", "text": "cohere ok"}]}, "usage": {"tokens": {"input_tokens": 5, "output_tokens": 3}}},
                request=req,
            )
        if "openai.azure.com" in url:
            return httpx.Response(
                200,
                json={"choices": [{"message": {"content": "azure ok"}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 4, "completion_tokens": 2}},
                request=req,
            )
        if "amazonaws.com" in url:
            return httpx.Response(
                200,
                json={"output": {"message": {"content": [{"text": "bedrock ok"}]}}, "usage": {"inputTokens": 6, "outputTokens": 2}, "stopReason": "end_turn"},
                request=req,
            )
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": "vertex ok"}]}, "finishReason": "STOP"}], "usageMetadata": {"promptTokenCount": 7, "candidatesTokenCount": 2}},
            request=req,
        )

    monkeypatch.setattr(httpx.AsyncClient, "post", mock_post)

    cohere = CohereAdapter(api_key="co-test")
    assert (await cohere.complete(model="command-a-03-2025", messages=[{"role": "user", "content": "hi"}])).content == "cohere ok"

    azure = AzureOpenAIAdapter(api_key="az-key", base_url="https://demo.openai.azure.com")
    assert (await azure.complete(model="gpt-4o", messages=[{"role": "user", "content": "hi"}])).content == "azure ok"

    bedrock = BedrockAdapter(api_key="AKIATEST:SECRETTEST", region="us-east-1")
    assert (await bedrock.complete(model="anthropic.claude-3-5-sonnet-20241022-v2:0", messages=[{"role": "user", "content": "hi"}])).content == "bedrock ok"
    assert any("AWS4-HMAC-SHA256" in r["headers"].get("Authorization", "") for r in captured_requests if "amazonaws" in r["url"])

    vertex = VertexAIAdapter(api_key="ya29.testtoken", account_id="my-gcp-proj@us-central1")
    assert (await vertex.complete(model="gemini-2.5-flash", messages=[{"role": "user", "content": "hi"}])).content == "vertex ok"


def test_workspace_scoped_registry_builds_wave1_and_wave2_adapters() -> None:
    reg = build_workspace_registry(
        [
            WorkspaceProviderCredential(provider="mistral", api_key="m-key"),
            WorkspaceProviderCredential(provider="cohere", api_key="c-key"),
            WorkspaceProviderCredential(provider="bedrock", api_key="ak:sk", account_id="us-west-2"),
            WorkspaceProviderCredential(provider="lmstudio", api_key="__local_no_key__", base_url="http://localhost:1234/v1"),
        ]
    )
    assert sorted(reg.registered_names()) == ["bedrock", "cohere", "lmstudio", "mistral"]


def test_discovery_cache_roundtrip() -> None:
    cache_discovered_models("mistral", "ws-123", ["codestral-latest", "mistral-large-latest"])
    assert get_cached_discovered_models("mistral", "ws-123") == ["codestral-latest", "mistral-large-latest"]
