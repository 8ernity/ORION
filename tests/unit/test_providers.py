"""Unit tests for model provider adapters and ProviderRegistry."""

import json
from typing import Any

import httpx
import pytest
from orion_orchestrator.providers.anthropic import AnthropicAdapter
from orion_orchestrator.providers.base import (
    ErrorCategory,
    ModelProviderError,
    ToolDefinition,
)
from orion_orchestrator.providers.gemini import GeminiAdapter
from orion_orchestrator.providers.openai_compatible import OpenAICompatibleAdapter
from orion_orchestrator.providers.registry import ProviderRegistry


@pytest.mark.asyncio
async def test_openai_compatible_complete_and_tool_call(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test OpenAICompatibleAdapter parsing text response and tool calls."""
    expected_response = {
        "id": "chatcmpl-123",
        "choices": [
            {
                "finish_reason": "tool_calls",
                "message": {
                    "role": "assistant",
                    "content": "I will inspect the file.",
                    "tool_calls": [
                        {
                            "id": "call_abc",
                            "type": "function",
                            "function": {
                                "name": "read_file",
                                "arguments": json.dumps({"path": "src/main.py"}),
                            },
                        }
                    ],
                },
            }
        ],
        "usage": {"prompt_tokens": 120, "completion_tokens": 45},
    }

    adapter = OpenAICompatibleAdapter(
        name="test_openai",
        base_url="https://api.openai.com/v1",
        api_key="sk-test",
    )

    async def mock_async_post(*args: Any, **kwargs: Any) -> httpx.Response:
        req = httpx.Request("POST", "https://api.openai.com/v1/chat/completions")
        return httpx.Response(200, json=expected_response, request=req)

    monkeypatch.setattr(httpx.AsyncClient, "post", mock_async_post)

    tools = [
        ToolDefinition(
            name="read_file",
            description="Read file contents",
            parameters={"type": "object", "properties": {"path": {"type": "string"}}},
        )
    ]

    resp = await adapter.complete(
        model="gpt-4o",
        messages=[{"role": "user", "content": "Check the code"}],
        tools=tools,
    )

    assert resp.content == "I will inspect the file."
    assert len(resp.tool_calls) == 1
    assert resp.tool_calls[0].name == "read_file"
    assert resp.tool_calls[0].arguments == {"path": "src/main.py"}
    assert resp.input_tokens == 120
    assert resp.output_tokens == 45
    assert resp.estimated_cost_usd > 0


@pytest.mark.asyncio
async def test_openai_compatible_error_classification(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test rate limit 429 error mapped to RATE_LIMIT category."""

    async def mock_async_post(*args: Any, **kwargs: Any) -> httpx.Response:
        request = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
        return httpx.Response(
            429,
            text="Rate limit reached for model",
            headers={"retry-after": "12"},
            request=request,
        )

    monkeypatch.setattr(httpx.AsyncClient, "post", mock_async_post)

    adapter = OpenAICompatibleAdapter(name="groq", base_url="https://api.groq.com/openai/v1")

    with pytest.raises(ModelProviderError) as exc_info:
        await adapter.complete(
            model="llama-3.3-70b",
            messages=[{"role": "user", "content": "Hello"}],
        )

    err = exc_info.value
    assert err.category == ErrorCategory.RATE_LIMIT
    assert err.retryable is True
    assert err.cooldown_seconds == 12.0


@pytest.mark.asyncio
async def test_gemini_adapter_complete(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test GeminiAdapter format parsing and functionCall."""
    gemini_payload = {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {"text": "Refactoring function now."},
                        {
                            "functionCall": {
                                "name": "terminal_exec",
                                "args": {"command": "pytest tests/"},
                            }
                        },
                    ]
                },
                "finishReason": "STOP",
            }
        ],
        "usageMetadata": {
            "promptTokenCount": 200,
            "candidatesTokenCount": 50,
        },
    }

    async def mock_gemini_post(*args: Any, **kwargs: Any) -> httpx.Response:
        req = httpx.Request(
            "POST", "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent"
        )
        return httpx.Response(200, json=gemini_payload, request=req)

    monkeypatch.setattr(httpx.AsyncClient, "post", mock_gemini_post)

    adapter = GeminiAdapter(api_key="test-key")
    resp = await adapter.complete(
        model="gemini-2.0-flash",
        messages=[{"role": "user", "content": "Run tests"}],
    )

    assert resp.content == "Refactoring function now."
    assert len(resp.tool_calls) == 1
    assert resp.tool_calls[0].name == "terminal_exec"
    assert resp.tool_calls[0].arguments == {"command": "pytest tests/"}
    assert resp.input_tokens == 200


@pytest.mark.asyncio
async def test_anthropic_adapter_complete(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test AnthropicAdapter message formatting and tool parsing."""
    anthropic_payload = {
        "id": "msg_123",
        "type": "message",
        "role": "assistant",
        "content": [
            {"type": "text", "text": "Analyzing AST."},
            {
                "type": "tool_use",
                "id": "toolu_xyz",
                "name": "write_file",
                "input": {"path": "src/fix.py", "content": "x = 1\n"},
            },
        ],
        "stop_reason": "tool_use",
        "usage": {"input_tokens": 300, "output_tokens": 60},
    }

    async def mock_anthropic_post(*args: Any, **kwargs: Any) -> httpx.Response:
        req = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
        return httpx.Response(200, json=anthropic_payload, request=req)

    monkeypatch.setattr(httpx.AsyncClient, "post", mock_anthropic_post)

    adapter = AnthropicAdapter(api_key="test-key")
    resp = await adapter.complete(
        model="claude-3-5-sonnet-20241022",
        messages=[{"role": "user", "content": "Fix the bug"}],
    )

    assert resp.content == "Analyzing AST."
    assert len(resp.tool_calls) == 1
    assert resp.tool_calls[0].name == "write_file"
    assert resp.tool_calls[0].arguments == {"path": "src/fix.py", "content": "x = 1\n"}
    assert resp.finish_reason == "tool_use"


@pytest.mark.asyncio
async def test_provider_registry_cooldown_and_fallback() -> None:
    """Test fallback to secondary provider when primary fails with retryable error."""
    registry = ProviderRegistry()

    class FailingAdapter:
        name = "fail_prov"

        async def complete(self, **kwargs: Any) -> Any:
            raise ModelProviderError(
                "Overloaded", category=ErrorCategory.RATE_LIMIT, retryable=True, cooldown_seconds=60.0
            )

        def discover_models(self) -> list[str]:
            return ["m1"]

    class SuccessAdapter:
        name = "fallback_prov"

        async def complete(self, **kwargs: Any) -> Any:
            from orion_orchestrator.providers.base import ModelResponse

            return ModelResponse(
                content="Fallback succeeded",
                provider="fallback_prov",
                model="fallback-m2",
            )

        def discover_models(self) -> list[str]:
            return ["fallback-m2"]

    registry.register(FailingAdapter())  # type: ignore[arg-type]
    registry.register(SuccessAdapter())  # type: ignore[arg-type]

    resp = await registry.complete_with_fallback(
        primary_provider="fail_prov",
        primary_model="m1",
        messages=[{"role": "user", "content": "test"}],
        fallback_chain=[("fallback_prov", "fallback-m2")],
    )

    assert resp.content == "Fallback succeeded"
    assert resp.provider == "fallback_prov"
    # Verify primary provider was marked in cooldown
    assert registry.is_available("fail_prov") is False


@pytest.mark.asyncio
async def test_provider_registry_fallback_bounds_timeout() -> None:
    """Verify that when a fallback chain is present, individual candidate timeout is bounded to <= 15.0s."""
    registry = ProviderRegistry()
    observed_timeouts: list[float] = []

    class TimeoutTrackingAdapter:
        name = "tracking_prov"

        async def complete(self, **kwargs: Any) -> Any:
            observed_timeouts.append(kwargs.get("timeout_s", 0.0))
            from orion_orchestrator.providers.base import ModelResponse

            return ModelResponse(
                content="Timeout checked",
                provider="tracking_prov",
                model="model-1",
            )

        def discover_models(self) -> list[str]:
            return ["model-1"]

    registry.register(TimeoutTrackingAdapter())  # type: ignore[arg-type]

    await registry.complete_with_fallback(
        primary_provider="tracking_prov",
        primary_model="model-1",
        messages=[{"role": "user", "content": "test"}],
        fallback_chain=[("tracking_prov", "model-1")],
        timeout_s=60.0,
    )

    assert len(observed_timeouts) == 1
    # Bounded to 15.0s even though caller asked for 60.0s
    assert observed_timeouts[0] == 15.0


@pytest.mark.asyncio
async def test_gemini_fetch_remote_models_filters_and_ranks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Gemini discovery keeps generateContent text/tool models and drops TTS/image/robotics variants."""
    payload = {
        "models": [
            {"name": "models/gemini-3.5-flash-lite", "supportedGenerationMethods": ["generateContent"]},
            {"name": "models/gemini-3.8-flash", "supportedGenerationMethods": ["generateContent"]},
            {"name": "models/gemini-4-argon", "supportedGenerationMethods": ["generateContent"]},
            {"name": "models/gemini-2.5-flash-preview-tts", "supportedGenerationMethods": ["generateContent"]},
            {"name": "models/gemini-3-pro-image", "supportedGenerationMethods": ["generateContent"]},
            {"name": "models/gemini-robotics-er-2-preview", "supportedGenerationMethods": ["generateContent"]},
            {"name": "models/gemini-embedding-001", "supportedGenerationMethods": ["embedContent"]},
        ]
    }

    async def mock_get(*args: Any, **kwargs: Any) -> httpx.Response:
        req = httpx.Request("GET", "https://generativelanguage.googleapis.com/v1beta/models")
        return httpx.Response(200, json=payload, request=req)

    monkeypatch.setattr(httpx.AsyncClient, "get", mock_get)

    adapter = GeminiAdapter(api_key="test-gemini-key")
    discovered = await adapter.fetch_remote_models()

    assert discovered == ["gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-4-argon"]


def test_gemini_format_request_uses_native_function_calls() -> None:
    """Signed model tool calls map to functionCall/functionResponse; preflight reads stay clean user context."""
    adapter = GeminiAdapter(api_key="test-gemini-key")
    payload = adapter._format_request(
        messages=[
            {"role": "user", "content": "Inspect app.py"},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "call_1",
                        "type": "function",
                        "thought_signature": "sig-123",
                        "function": {"name": "read_file", "arguments": '{"path": "app.py"}'},
                    }
                ],
            },
            {"role": "tool", "name": "read_file", "tool_call_id": "call_1", "content": "ok = True"},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "preflight_1",
                        "type": "function",
                        "function": {"name": "github_read_file", "arguments": '{"path": "README.md"}'},
                    }
                ],
            },
            {"role": "tool", "name": "github_read_file", "tool_call_id": "preflight_1", "content": "# Doc"},
            {"role": "user", "content": "Summarize it warmly"},
        ],
        tools=None,
        temperature=0.2,
        max_tokens=1024,
    )

    contents = payload["contents"]
    assert contents[1]["role"] == "model"
    assert contents[1]["parts"][0]["functionCall"] == {"name": "read_file", "args": {"path": "app.py"}}
    assert contents[1]["parts"][0]["thoughtSignature"] == "sig-123"
    assert contents[2]["role"] == "user"
    assert contents[2]["parts"][0]["functionResponse"] == {"name": "read_file", "response": {"result": "ok = True"}}
    assert "[Source context from github_read_file]:" in contents[2]["parts"][1]["text"]
    assert contents[2]["parts"][2] == {"text": "Summarize it warmly"}


def test_gemini_catalog_includes_latest_models() -> None:
    """Static catalog exposes current Gemini 3.x and 4.x models alongside 2.5 series."""
    from orion_orchestrator.providers.catalog import get_provider_spec

    spec = get_provider_spec("gemini")
    assert spec is not None
    ids = [m.id for m in spec.models]
    assert "gemini-3.1-flash-lite" in ids
    assert "gemini-3.5-flash-lite" in ids
    assert "gemini-3.8-flash" in ids
    assert "gemini-4-argon" in ids


@pytest.mark.asyncio
async def test_model_cooldown_does_not_block_sibling_models() -> None:
    """Transient 503/timeout cooldown on one model must not block sibling models on the same provider."""
    from orion_orchestrator.providers.base import ErrorCategory, ModelProviderError, ModelResponse

    registry = ProviderRegistry()
    attempted_models: list[str] = []

    class SiblingRoutingAdapter:
        name = "gemini"

        async def complete(self, **kwargs: Any) -> Any:
            model = str(kwargs.get("model"))
            attempted_models.append(model)
            if model == "gemini-4-hydrogen":
                raise ModelProviderError(
                    "Model experiencing high demand",
                    category=ErrorCategory.SERVER_ERROR,
                    status_code=503,
                    retryable=True,
                    cooldown_seconds=3.0,
                )
            return ModelResponse(content="ok", provider="gemini", model=model)

        def discover_models(self) -> list[str]:
            return ["gemini-4-hydrogen", "gemini-3.1-flash-lite"]

    registry.register(SiblingRoutingAdapter())  # type: ignore[arg-type]

    resp = await registry.complete_with_fallback(
        primary_provider="gemini",
        primary_model="gemini-4-hydrogen",
        messages=[{"role": "user", "content": "hi"}],
        fallback_chain=[("gemini", "gemini-3.1-flash-lite")],
    )

    assert resp.model == "gemini-3.1-flash-lite"
    assert attempted_models == ["gemini-4-hydrogen", "gemini-3.1-flash-lite"]
    assert not registry.is_model_available("gemini", "gemini-4-hydrogen")
    assert registry.is_model_available("gemini", "gemini-3.1-flash-lite")
