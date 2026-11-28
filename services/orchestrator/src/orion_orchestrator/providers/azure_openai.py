"""Azure OpenAI native deployment adapter."""

from __future__ import annotations

import json
from typing import Any, AsyncGenerator

import httpx

from orion_orchestrator.providers.base import (
    ErrorCategory,
    ModelProviderError,
    ModelResponse,
    StreamChunk,
    ToolCall,
    ToolDefinition,
)
from orion_orchestrator.providers.catalog import get_provider_spec


class AzureOpenAIAdapter:
    """Adapter for Azure OpenAI deployments using api-key auth and deployment paths."""

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        api_version: str = "2024-10-21",
        default_model: str = "gpt-4o",
        timeout_s: float = 60.0,
    ) -> None:
        self.name = "azure_openai"
        self.api_key = api_key or ""
        self.base_url = (base_url or "").rstrip("/")
        self.api_version = api_version
        self.default_model = default_model
        self.timeout_s = timeout_s

    def _get_headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["api-key"] = self.api_key
        return headers

    def _deployment_url(self, deployment: str) -> str:
        if not self.base_url:
            raise ModelProviderError(
                "Azure OpenAI resource base_url is required.",
                category=ErrorCategory.BAD_REQUEST,
            )
        base = self.base_url
        if "/openai/deployments/" in base:
            return f"{base}?api-version={self.api_version}" if "api-version=" not in base else base
        return f"{base}/openai/deployments/{deployment}/chat/completions?api-version={self.api_version}"

    def _classify_error(self, err: httpx.HTTPStatusError | Exception) -> ModelProviderError:
        if isinstance(err, ModelProviderError):
            return err
        if isinstance(err, httpx.HTTPStatusError):
            code = err.response.status_code
            text = err.response.text
            if code in (401, 403):
                return ModelProviderError(f"Azure OpenAI authentication failed: {text}", ErrorCategory.AUTHENTICATION, code)
            if code == 429:
                return ModelProviderError(
                    f"Azure OpenAI rate limit exceeded: {text}",
                    ErrorCategory.RATE_LIMIT,
                    code,
                    retryable=True,
                    cooldown_seconds=10.0,
                )
            if code >= 500:
                return ModelProviderError(
                    f"Azure OpenAI server error ({code}): {text}",
                    ErrorCategory.SERVER_ERROR,
                    code,
                    retryable=True,
                    cooldown_seconds=3.0,
                )
            return ModelProviderError(f"Azure OpenAI error ({code}): {text}", ErrorCategory.BAD_REQUEST, code)
        if isinstance(err, (httpx.TimeoutException, httpx.ConnectError)):
            return ModelProviderError(
                f"Azure OpenAI network failure: {err}",
                ErrorCategory.NETWORK_TIMEOUT,
                retryable=True,
                cooldown_seconds=5.0,
            )
        return ModelProviderError(str(err), ErrorCategory.UNKNOWN)

    async def complete(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        tools: list[ToolDefinition] | None = None,
        temperature: float = 0.2,
        max_tokens: int = 4096,
        timeout_s: float | None = None,
    ) -> ModelResponse:
        target_model = model or self.default_model
        payload: dict[str, Any] = {
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if tools:
            payload["tools"] = [
                {
                    "type": "function",
                    "function": {"name": t.name, "description": t.description, "parameters": t.parameters},
                }
                for t in tools
            ]
        try:
            url = self._deployment_url(target_model)
            async with httpx.AsyncClient(timeout=timeout_s or self.timeout_s) as client:
                res = await client.post(url, json=payload, headers=self._get_headers())
                res.raise_for_status()
                data = res.json()
        except Exception as exc:
            raise self._classify_error(exc) from exc

        choices = data.get("choices") or []
        choice = choices[0] if choices else {}
        msg = choice.get("message") or {}
        tool_calls: list[ToolCall] = []
        for idx, tc in enumerate(msg.get("tool_calls") or []):
            fn = tc.get("function") or {}
            raw_args = fn.get("arguments", "{}")
            try:
                args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
            except json.JSONDecodeError:
                args = {"raw": str(raw_args)}
            tool_calls.append(ToolCall(id=tc.get("id", f"az_{idx}"), name=fn.get("name", ""), arguments=args))

        usage = data.get("usage") or {}
        in_tok = int(usage.get("prompt_tokens") or 0)
        out_tok = int(usage.get("completion_tokens") or 0)
        return ModelResponse(
            content=msg.get("content") or "",
            tool_calls=tool_calls,
            input_tokens=in_tok,
            output_tokens=out_tok,
            estimated_cost_usd=(in_tok / 1_000_000.0 * 2.50) + (out_tok / 1_000_000.0 * 10.00),
            finish_reason=choice.get("finish_reason") or "stop",
            provider=self.name,
            model=target_model,
        )

    async def stream(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        tools: list[ToolDefinition] | None = None,
        temperature: float = 0.2,
        max_tokens: int = 4096,
        timeout_s: float | None = None,
    ) -> AsyncGenerator[StreamChunk, None]:
        resp = await self.complete(
            model=model,
            messages=messages,
            tools=tools,
            temperature=temperature,
            max_tokens=max_tokens,
            timeout_s=timeout_s,
        )
        yield StreamChunk(
            delta_text=resp.content,
            delta_tool_calls=resp.tool_calls,
            is_complete=True,
            finish_reason=resp.finish_reason,
        )

    async def fetch_remote_models(self) -> list[str]:
        if not self.base_url or not self.api_key:
            return self.discover_models()
        url = f"{self.base_url}/openai/models?api-version={self.api_version}"
        async with httpx.AsyncClient(timeout=10.0) as client:
            res = await client.get(url, headers=self._get_headers())
            res.raise_for_status()
            data = res.json()
            ids = [str(item["id"]) for item in data.get("data", []) if isinstance(item, dict) and item.get("id")]
            return ids or self.discover_models()

    async def test_connection(self, model: str | None = None) -> bool:
        try:
            resp = await self.complete(
                model=model or self.default_model,
                messages=[{"role": "user", "content": "ping"}],
                max_tokens=2,
                timeout_s=10.0,
            )
            return bool(resp.content or resp.finish_reason)
        except Exception:
            return False

    def discover_models(self) -> list[str]:
        spec = get_provider_spec("azure_openai")
        return [m.id for m in spec.models] if spec else [self.default_model]
