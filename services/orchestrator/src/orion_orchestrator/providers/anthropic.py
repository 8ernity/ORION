"""Anthropic Claude provider adapter using official Messages API.

Supports Claude 3.5 Sonnet, Claude 3.5 Haiku, and Claude 3 Opus with tool calling,
SSE streaming, and token usage accounting.
"""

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

ANTHROPIC_COST_RATES: dict[str, tuple[float, float]] = {
    "claude-3-5-sonnet": (3.00, 15.00),
    "claude-3-5-haiku": (0.80, 4.00),
    "claude-3-opus": (15.00, 75.00),
}


class AnthropicAdapter:
    """Direct REST adapter for Anthropic Claude Messages API."""

    def __init__(
        self,
        api_key: str | None = None,
        default_model: str = "claude-3-5-sonnet-20241022",
        timeout_s: float = 60.0,
    ) -> None:
        self.name = "anthropic"
        self.api_key = api_key or ""
        self.default_model = default_model
        self.timeout_s = timeout_s
        self.base_url = "https://api.anthropic.com/v1"

    def _get_headers(self) -> dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "anthropic-version": "2023-06-01",
        }
        if self.api_key:
            headers["x-api-key"] = self.api_key
        return headers

    def _classify_error(self, err: httpx.HTTPStatusError | Exception) -> ModelProviderError:
        if isinstance(err, httpx.HTTPStatusError):
            code = err.response.status_code
            text = err.response.text

            if code in (401, 403):
                return ModelProviderError(
                    f"Anthropic authentication failed: {text}",
                    category=ErrorCategory.AUTHENTICATION,
                    status_code=code,
                )
            if code == 429:
                return ModelProviderError(
                    f"Anthropic rate limit exceeded: {text}",
                    category=ErrorCategory.RATE_LIMIT,
                    status_code=code,
                    retryable=True,
                    cooldown_seconds=10.0,
                )
            if code >= 500:
                return ModelProviderError(
                    f"Anthropic server error ({code}): {text}",
                    category=ErrorCategory.SERVER_ERROR,
                    status_code=code,
                    retryable=True,
                    cooldown_seconds=3.0,
                )
            return ModelProviderError(
                f"Anthropic bad request ({code}): {text}",
                category=ErrorCategory.BAD_REQUEST,
                status_code=code,
            )

        if isinstance(err, (httpx.TimeoutException, httpx.ConnectError)):
            return ModelProviderError(
                f"Anthropic network failure: {err}",
                category=ErrorCategory.NETWORK_TIMEOUT,
                retryable=True,
                cooldown_seconds=5.0,
            )

        return ModelProviderError(str(err), category=ErrorCategory.UNKNOWN)

    def _format_tools(self, tools: list[ToolDefinition] | None) -> list[dict[str, Any]] | None:
        if not tools:
            return None
        return [
            {
                "name": t.name,
                "description": t.description,
                "input_schema": t.parameters,
            }
            for t in tools
        ]

    def _format_messages(self, messages: list[dict[str, Any]]) -> tuple[str, list[dict[str, Any]]]:
        system_prompt = ""
        formatted: list[dict[str, Any]] = []

        for m in messages:
            role = m.get("role", "user")
            content = m.get("content", "")

            if role == "system":
                system_prompt += f"{content}\n"
            elif role in ("user", "human"):
                formatted.append({"role": "user", "content": str(content)})
            elif role in ("assistant", "model"):
                tool_calls = m.get("tool_calls") or []
                if tool_calls:
                    blocks: list[dict[str, Any]] = []
                    if content:
                        blocks.append({"type": "text", "text": str(content)})
                    for tc in tool_calls:
                        fn = tc.get("function", {})
                        args = (
                            json.loads(fn.get("arguments", "{}"))
                            if isinstance(fn.get("arguments"), str)
                            else fn.get("arguments", {})
                        )
                        blocks.append(
                            {
                                "type": "tool_use",
                                "id": tc.get("id", "toolu_0"),
                                "name": fn.get("name", ""),
                                "input": args,
                            }
                        )
                    formatted.append({"role": "assistant", "content": blocks})
                else:
                    formatted.append({"role": "assistant", "content": str(content)})
            elif role == "tool":
                formatted.append(
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "tool_result",
                                "tool_use_id": m.get("tool_call_id", "toolu_0"),
                                "content": str(content),
                            }
                        ],
                    }
                )

        return system_prompt.strip(), formatted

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
        url = f"{self.base_url}/messages"
        target_model = model or self.default_model

        system_prompt, formatted_messages = self._format_messages(messages)
        payload: dict[str, Any] = {
            "model": target_model,
            "messages": formatted_messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
        if system_prompt:
            payload["system"] = system_prompt

        formatted_tools = self._format_tools(tools)
        if formatted_tools:
            payload["tools"] = formatted_tools

        headers = self._get_headers()
        timeout = timeout_s or self.timeout_s

        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                res = await client.post(url, json=payload, headers=headers)
                res.raise_for_status()
                data = res.json()

            content_text = ""
            tool_calls: list[ToolCall] = []
            for block in data.get("content", []):
                if block.get("type") == "text":
                    content_text += block.get("text", "")
                elif block.get("type") == "tool_use":
                    tool_calls.append(
                        ToolCall(
                            id=block.get("id", f"call_{len(tool_calls)}"),
                            name=block.get("name", ""),
                            arguments=block.get("input", {}),
                        )
                    )

            usage = data.get("usage", {})
            in_tok = usage.get("input_tokens", 0)
            out_tok = usage.get("output_tokens", 0)

            # Estimate cost
            cost = 0.0
            for prefix, (in_r, out_r) in ANTHROPIC_COST_RATES.items():
                if prefix in target_model.lower():
                    cost = (in_tok / 1_000_000.0 * in_r) + (out_tok / 1_000_000.0 * out_r)
                    break

            finish_reason = data.get("stop_reason") or "stop"
            return ModelResponse(
                content=content_text,
                tool_calls=tool_calls,
                input_tokens=in_tok,
                output_tokens=out_tok,
                estimated_cost_usd=cost,
                finish_reason=finish_reason,
                provider="anthropic",
                model=target_model,
            )

        except Exception as exc:
            raise self._classify_error(exc) from exc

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
        url = f"{self.base_url}/messages"
        target_model = model or self.default_model

        system_prompt, formatted_messages = self._format_messages(messages)
        payload: dict[str, Any] = {
            "model": target_model,
            "messages": formatted_messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "stream": True,
        }
        if system_prompt:
            payload["system"] = system_prompt

        formatted_tools = self._format_tools(tools)
        if formatted_tools:
            payload["tools"] = formatted_tools

        headers = self._get_headers()
        timeout = timeout_s or self.timeout_s

        try:
            async with (
                httpx.AsyncClient(timeout=timeout) as client,
                client.stream("POST", url, json=payload, headers=headers) as response,
            ):
                response.raise_for_status()

                current_tool_id = ""
                current_tool_name = ""
                current_tool_json = ""

                async for line in response.aiter_lines():
                    line = line.strip()
                    if not line or not line.startswith("data: "):
                        continue
                    data_part = line[6:].strip()
                    try:
                        event = json.loads(data_part)
                    except json.JSONDecodeError:
                        continue

                    event_type = event.get("type")

                    if event_type == "content_block_start":
                        block = event.get("content_block", {})
                        if block.get("type") == "tool_use":
                            current_tool_id = block.get("id", "")
                            current_tool_name = block.get("name", "")
                            current_tool_json = ""

                    elif event_type == "content_block_delta":
                        delta = event.get("delta", {})
                        if delta.get("type") == "text_delta":
                            yield StreamChunk(delta_text=delta.get("text", ""))
                        elif delta.get("type") == "input_json_delta":
                            current_tool_json += delta.get("partial_json", "")

                    elif event_type == "content_block_stop":
                        if current_tool_id:
                            try:
                                args = json.loads(current_tool_json or "{}")
                            except json.JSONDecodeError:
                                args = {"raw": current_tool_json}
                            yield StreamChunk(
                                delta_tool_calls=[
                                    ToolCall(
                                        id=current_tool_id,
                                        name=current_tool_name,
                                        arguments=args,
                                    )
                                ]
                            )
                            current_tool_id = ""
                            current_tool_name = ""
                            current_tool_json = ""

                    elif event_type == "message_delta":
                        delta = event.get("delta", {})
                        stop_reason = delta.get("stop_reason")
                        if stop_reason:
                            yield StreamChunk(is_complete=True, finish_reason=stop_reason)

                    elif event_type == "message_stop":
                        yield StreamChunk(is_complete=True, finish_reason="stop")

        except Exception as exc:
            raise self._classify_error(exc) from exc

    async def fetch_remote_models(self) -> list[str]:
        if not self.api_key:
            return self.discover_models()
        async with httpx.AsyncClient(timeout=10.0) as client:
            res = await client.get(f"{self.base_url}/models", headers=self._get_headers())
            res.raise_for_status()
            data = res.json()
            ids = [str(m["id"]) for m in data.get("data", []) if isinstance(m, dict) and m.get("id")]
            return ids or self.discover_models()

    async def test_connection(self, model: str | None = None) -> bool:
        try:
            target = model or self.default_model
            resp = await self.complete(
                model=target,
                messages=[{"role": "user", "content": "ping"}],
                max_tokens=2,
                timeout_s=10.0,
            )
            return bool(resp.content or resp.finish_reason)
        except Exception:
            return False

    def discover_models(self) -> list[str]:
        return [
            "claude-3-5-sonnet-20241022",
            "claude-3-5-haiku-20241022",
            "claude-3-opus-20240229",
        ]
