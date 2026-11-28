"""OpenAI-compatible model provider adapter.

Supports OpenAI, Groq, DeepSeek, OpenRouter, Cerebras, Cloudflare Workers AI,
Ollama, and local inference servers using the standard /chat/completions schema.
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

# Approximate cost per million tokens (prompt / completion) in USD
COST_RATES: dict[str, tuple[float, float]] = {
    # OpenAI
    "gpt-4o": (2.50, 10.00),
    "gpt-4o-mini": (0.15, 0.60),
    "o1": (15.00, 60.00),
    "o3-mini": (1.10, 4.40),
    # Groq
    "llama-3.3-70b-versatile": (0.59, 0.79),
    "llama-3.1-8b-instant": (0.05, 0.08),
    "mixtral-8x7b-32768": (0.24, 0.24),
    # DeepSeek
    "deepseek-chat": (0.14, 0.28),
    "deepseek-reasoner": (0.55, 2.19),
    # Cerebras
    "llama3.1-70b": (0.60, 0.60),
    "llama3.1-8b": (0.10, 0.10),
    # Ollama / local
    "ollama": (0.0, 0.0),
    "local": (0.0, 0.0),
}


class OpenAICompatibleAdapter:
    """Adapter for any API providing an OpenAI-compatible /chat/completions endpoint."""

    def __init__(
        self,
        name: str,
        base_url: str,
        api_key: str | None = None,
        default_model: str = "gpt-4o",
        custom_headers: dict[str, str] | None = None,
        timeout_s: float = 60.0,
    ) -> None:
        self.name = name
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key or ""
        self.default_model = default_model
        self.timeout_s = timeout_s
        self.custom_headers = custom_headers or {}

    def _get_headers(self) -> dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) ORION/1.0",
            **self.custom_headers,
        }
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def _estimate_cost(self, model: str, prompt_tokens: int, completion_tokens: int) -> float:
        # Match prefix or exact model name
        for key, (in_rate, out_rate) in COST_RATES.items():
            if key in model.lower():
                return (prompt_tokens / 1_000_000.0 * in_rate) + (completion_tokens / 1_000_000.0 * out_rate)
        return 0.0

    def _classify_error(self, err: httpx.HTTPStatusError | Exception) -> ModelProviderError:
        if isinstance(err, httpx.HTTPStatusError):
            code = err.response.status_code
            text = err.response.text
            retry_after = err.response.headers.get("retry-after")
            cooldown = float(retry_after) if retry_after and retry_after.isdigit() else 0.0

            if code in (401, 403):
                return ModelProviderError(
                    f"Authentication failed for {self.name}: {text}",
                    category=ErrorCategory.AUTHENTICATION,
                    status_code=code,
                )
            if code == 429:
                category = (
                    ErrorCategory.QUOTA_EXHAUSTED
                    if "quota" in text.lower() or "insufficient_quota" in text.lower()
                    else ErrorCategory.RATE_LIMIT
                )
                return ModelProviderError(
                    f"Rate limit or quota hit on {self.name}: {text}",
                    category=category,
                    status_code=code,
                    retryable=True,
                    cooldown_seconds=cooldown or 5.0,
                )
            if code == 400 and ("context_length" in text.lower() or "maximum context" in text.lower()):
                return ModelProviderError(
                    f"Context length exceeded on {self.name}: {text}",
                    category=ErrorCategory.CONTEXT_LENGTH,
                    status_code=code,
                )
            if code >= 500:
                return ModelProviderError(
                    f"Server error from {self.name} ({code}): {text}",
                    category=ErrorCategory.SERVER_ERROR,
                    status_code=code,
                    retryable=True,
                    cooldown_seconds=3.0,
                )
            return ModelProviderError(
                f"Bad request to {self.name} ({code}): {text}",
                category=ErrorCategory.BAD_REQUEST,
                status_code=code,
            )

        if isinstance(err, (httpx.TimeoutException, httpx.ConnectError)):
            return ModelProviderError(
                f"Network failure connecting to {self.name}: {err}",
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
        url = f"{self.base_url}/chat/completions"
        target_model = model or self.default_model

        payload: dict[str, Any] = {
            "model": target_model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        formatted_tools = self._format_tools(tools)
        if formatted_tools:
            payload["tools"] = formatted_tools
            payload["tool_choice"] = "auto"

        headers = self._get_headers()
        timeout = timeout_s or self.timeout_s

        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                res = await client.post(url, json=payload, headers=headers)
                res.raise_for_status()
                data = res.json()

            choice = data.get("choices", [{}])[0]
            msg = choice.get("message", {})
            content = msg.get("content") or ""
            reasoning = msg.get("reasoning_content") or msg.get("reasoning")
            finish_reason = choice.get("finish_reason") or "stop"

            # Parse tool calls if present
            tool_calls: list[ToolCall] = []
            raw_tools = msg.get("tool_calls") or []
            for rt in raw_tools:
                fn = rt.get("function", {})
                fn_name = fn.get("name", "")
                raw_args = fn.get("arguments", "{}")
                args = json.loads(raw_args) if isinstance(raw_args, str) else (raw_args or {})
                tool_calls.append(
                    ToolCall(
                        id=rt.get("id", f"call_{len(tool_calls)}"),
                        name=fn_name,
                        arguments=args,
                    )
                )

            usage = data.get("usage", {})
            in_tok = usage.get("prompt_tokens", 0)
            out_tok = usage.get("completion_tokens", 0)
            cost = self._estimate_cost(target_model, in_tok, out_tok)

            return ModelResponse(
                content=content,
                tool_calls=tool_calls,
                reasoning=reasoning,
                input_tokens=in_tok,
                output_tokens=out_tok,
                estimated_cost_usd=cost,
                finish_reason=finish_reason,
                provider=self.name,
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
        url = f"{self.base_url}/chat/completions"
        target_model = model or self.default_model

        payload: dict[str, Any] = {
            "model": target_model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": True,
        }
        formatted_tools = self._format_tools(tools)
        if formatted_tools:
            payload["tools"] = formatted_tools
            payload["tool_choice"] = "auto"

        headers = self._get_headers()
        timeout = timeout_s or self.timeout_s

        try:
            async with (
                httpx.AsyncClient(timeout=timeout) as client,
                client.stream("POST", url, json=payload, headers=headers) as response,
            ):
                response.raise_for_status()

                # Accumulate multi-part tool call JSON in streaming mode
                accumulated_tools: dict[int, dict[str, Any]] = {}

                async for line in response.aiter_lines():
                    line = line.strip()
                    if not line or not line.startswith("data: "):
                        continue
                    data_part = line[6:].strip()
                    if data_part == "[DONE]":
                        yield StreamChunk(is_complete=True, finish_reason="stop")
                        break

                    try:
                        chunk = json.loads(data_part)
                    except json.JSONDecodeError:
                        continue

                    choices = chunk.get("choices", [])
                    if not choices:
                        continue

                    choice = choices[0]
                    delta = choice.get("delta", {})
                    delta_text = delta.get("content") or ""
                    delta_reasoning = delta.get("reasoning_content") or delta.get("reasoning") or ""
                    finish_reason = choice.get("finish_reason")

                    # Tool calls deltas
                    delta_calls: list[ToolCall] = []
                    raw_tools = delta.get("tool_calls") or []
                    for rt in raw_tools:
                        idx = rt.get("index", 0)
                        if idx not in accumulated_tools:
                            accumulated_tools[idx] = {
                                "id": rt.get("id", f"call_{idx}"),
                                "name": rt.get("function", {}).get("name", ""),
                                "arguments": "",
                            }
                        fn = rt.get("function", {})
                        if fn.get("name"):
                            accumulated_tools[idx]["name"] = fn["name"]
                        if fn.get("arguments"):
                            accumulated_tools[idx]["arguments"] += fn["arguments"]

                    if finish_reason == "tool_calls" or (finish_reason and accumulated_tools):
                        for _idx, call_data in accumulated_tools.items():
                            try:
                                parsed_args = json.loads(call_data["arguments"] or "{}")
                            except json.JSONDecodeError:
                                parsed_args = {"raw": call_data["arguments"]}
                            delta_calls.append(
                                ToolCall(
                                    id=call_data["id"],
                                    name=call_data["name"],
                                    arguments=parsed_args,
                                )
                            )
                        accumulated_tools.clear()

                    yield StreamChunk(
                        delta_text=delta_text,
                        delta_tool_calls=delta_calls,
                        delta_reasoning=delta_reasoning,
                        is_complete=finish_reason is not None,
                        finish_reason=finish_reason,
                    )

        except Exception as exc:
            raise self._classify_error(exc) from exc

    async def fetch_remote_models(self) -> list[str]:
        """Query the remote OpenAI-compatible /models endpoint when available."""
        async with httpx.AsyncClient(timeout=10.0) as client:
            res = await client.get(f"{self.base_url}/models", headers=self._get_headers())
            res.raise_for_status()
            data = res.json()
            items = data.get("data") if isinstance(data, dict) else data
            if isinstance(items, list):
                ids = [str(item["id"]) for item in items if isinstance(item, dict) and item.get("id")]
                if ids:
                    return list(dict.fromkeys(ids))
        return self.discover_models()

    async def test_connection(self, model: str | None = None) -> bool:
        """Check availability by querying models list or sending a minimal prompt."""
        try:
            # Try listing models first
            async with httpx.AsyncClient(timeout=10.0) as client:
                res = await client.get(f"{self.base_url}/models", headers=self._get_headers())
                if res.status_code == 200:
                    return True

            # Fallback to minimal completion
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
        """Return popular or recognized models for this provider from the central catalog."""
        from orion_orchestrator.providers.catalog import get_provider_spec

        spec = get_provider_spec(self.name.lower())
        if spec and spec.models:
            return [m.id for m in spec.models]
        if "groq" in self.name.lower():
            return ["qwen/qwen3.8-27b", "llama-3.3-70b-versatile", "llama-3.1-8b-instant"]
        if "ollama" in self.name.lower() or "local" in self.name.lower():
            return ["llama3.2:latest", "qwen2.5-coder:7b", "deepseek-r1:8b", "mistral:latest"]
        return [self.default_model] if self.default_model else ["gpt-4o", "gpt-4o-mini"]
