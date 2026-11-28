"""Cohere native v2 Chat adapter."""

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


class CohereAdapter:
    """Direct REST adapter for Cohere Chat v2 API."""

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        default_model: str = "command-a-03-2025",
        timeout_s: float = 60.0,
    ) -> None:
        self.name = "cohere"
        self.api_key = api_key or ""
        self.base_url = (base_url or "https://api.cohere.com/v2").rstrip("/")
        self.default_model = default_model
        self.timeout_s = timeout_s

    def _get_headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def _classify_error(self, err: httpx.HTTPStatusError | Exception) -> ModelProviderError:
        if isinstance(err, httpx.HTTPStatusError):
            code = err.response.status_code
            text = err.response.text
            if code in (401, 403):
                return ModelProviderError(f"Cohere authentication failed: {text}", ErrorCategory.AUTHENTICATION, code)
            if code == 429:
                return ModelProviderError(
                    f"Cohere rate limit exceeded: {text}",
                    ErrorCategory.RATE_LIMIT,
                    code,
                    retryable=True,
                    cooldown_seconds=10.0,
                )
            if code >= 500:
                return ModelProviderError(
                    f"Cohere server error ({code}): {text}",
                    ErrorCategory.SERVER_ERROR,
                    code,
                    retryable=True,
                    cooldown_seconds=3.0,
                )
            return ModelProviderError(f"Cohere bad request ({code}): {text}", ErrorCategory.BAD_REQUEST, code)
        if isinstance(err, (httpx.TimeoutException, httpx.ConnectError)):
            return ModelProviderError(
                f"Cohere network failure: {err}",
                ErrorCategory.NETWORK_TIMEOUT,
                retryable=True,
                cooldown_seconds=5.0,
            )
        return ModelProviderError(str(err), ErrorCategory.UNKNOWN)

    def _format_messages(self, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        formatted: list[dict[str, Any]] = []
        for msg in messages:
            role = msg.get("role", "user")
            content = msg.get("content") or ""
            if role == "tool":
                formatted.append(
                    {
                        "role": "tool",
                        "tool_call_id": msg.get("tool_call_id", "call_0"),
                        "content": str(content),
                    }
                )
            elif role == "assistant" and msg.get("tool_calls"):
                formatted.append(
                    {
                        "role": "assistant",
                        "content": str(content),
                        "tool_calls": msg["tool_calls"],
                    }
                )
            else:
                formatted.append({"role": role, "content": str(content)})
        return formatted

    def _format_tools(self, tools: list[ToolDefinition] | None) -> list[dict[str, Any]] | None:
        if not tools:
            return None
        return [
            {
                "type": "function",
                "function": {
                    "name": t.name,
                    "description": t.description,
                    "parameters": t.parameters,
                },
            }
            for t in tools
        ]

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
            "model": target_model,
            "messages": self._format_messages(messages),
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        formatted_tools = self._format_tools(tools)
        if formatted_tools:
            payload["tools"] = formatted_tools

        try:
            async with httpx.AsyncClient(timeout=timeout_s or self.timeout_s) as client:
                res = await client.post(f"{self.base_url}/chat", json=payload, headers=self._get_headers())
                res.raise_for_status()
                data = res.json()
        except Exception as exc:
            raise self._classify_error(exc) from exc

        msg = data.get("message", {})
        parts = msg.get("content") or []
        text = "".join(p.get("text", "") for p in parts if isinstance(p, dict) and p.get("type") == "text")
        tool_calls: list[ToolCall] = []
        for idx, tc in enumerate(msg.get("tool_calls") or []):
            fn = tc.get("function", {})
            raw_args = fn.get("arguments", "{}")
            try:
                parsed_args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
            except json.JSONDecodeError:
                parsed_args = {"raw": str(raw_args)}
            tool_calls.append(ToolCall(id=tc.get("id", f"cohere_call_{idx}"), name=fn.get("name", ""), arguments=parsed_args))

        tokens = (data.get("usage") or {}).get("tokens") or {}
        in_tok = int(tokens.get("input_tokens") or 0)
        out_tok = int(tokens.get("output_tokens") or 0)

        return ModelResponse(
            content=text,
            tool_calls=tool_calls,
            input_tokens=in_tok,
            output_tokens=out_tok,
            estimated_cost_usd=(in_tok / 1_000_000.0 * 2.50) + (out_tok / 1_000_000.0 * 10.00),
            finish_reason=str(data.get("finish_reason", "COMPLETE")).lower(),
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
        if not self.api_key:
            return self.discover_models()
        models_url = self.base_url.replace("/v2", "/v1") + "/models"
        async with httpx.AsyncClient(timeout=10.0) as client:
            res = await client.get(models_url, headers=self._get_headers())
            res.raise_for_status()
            data = res.json()
            ids = [str(m["name"]) for m in data.get("models", []) if isinstance(m, dict) and m.get("name")]
            return ids or self.discover_models()

    async def test_connection(self, model: str | None = None) -> bool:
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                models_url = self.base_url.replace("/v2", "/v1") + "/models"
                res = await client.get(models_url, headers=self._get_headers())
                if res.status_code == 200:
                    return True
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
        spec = get_provider_spec("cohere")
        return [m.id for m in spec.models] if spec else [self.default_model]
