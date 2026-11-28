"""Google Gemini provider adapter via official Generative Language REST API.

Supports Gemini 2.0 Flash, Gemini 1.5 Pro, and Gemini 1.5 Flash with tool calling,
streaming (SSE), and token usage telemetry.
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

GEMINI_COST_RATES: dict[str, tuple[float, float]] = {
    "gemini-2.0-flash": (0.10, 0.40),
    "gemini-1.5-flash": (0.075, 0.30),
    "gemini-1.5-pro": (1.25, 5.00),
}


class GeminiAdapter:
    """Direct REST adapter for Google Gemini Generative Language API."""

    def __init__(
        self,
        api_key: str | None = None,
        default_model: str = "gemini-3.1-flash-lite",
        timeout_s: float = 12.0,
    ) -> None:
        self.name = "gemini"
        self.api_key = api_key or ""
        self.default_model = default_model
        self.timeout_s = timeout_s
        self.base_url = "https://generativelanguage.googleapis.com/v1beta"

    def _get_headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["x-goog-api-key"] = self.api_key
        return headers

    def _classify_error(self, err: httpx.HTTPStatusError | Exception) -> ModelProviderError:
        if isinstance(err, httpx.HTTPStatusError):
            code = err.response.status_code
            text = err.response.text

            if code in (401, 403):
                return ModelProviderError(
                    f"Gemini authentication failed: {text}",
                    category=ErrorCategory.AUTHENTICATION,
                    status_code=code,
                )
            if code == 429:
                return ModelProviderError(
                    f"Gemini rate limit exceeded: {text}",
                    category=ErrorCategory.RATE_LIMIT,
                    status_code=code,
                    retryable=True,
                    cooldown_seconds=10.0,
                )
            if code >= 500:
                return ModelProviderError(
                    f"Gemini server error ({code}): {text}",
                    category=ErrorCategory.SERVER_ERROR,
                    status_code=code,
                    retryable=True,
                    cooldown_seconds=3.0,
                )
            return ModelProviderError(
                f"Gemini bad request ({code}): {text}",
                category=ErrorCategory.BAD_REQUEST,
                status_code=code,
            )

        if isinstance(err, (httpx.TimeoutException, httpx.ConnectError)):
            return ModelProviderError(
                f"Gemini network failure: {err}",
                category=ErrorCategory.NETWORK_TIMEOUT,
                retryable=True,
                cooldown_seconds=5.0,
            )

        return ModelProviderError(str(err), category=ErrorCategory.UNKNOWN)

    def _format_request(
        self,
        messages: list[dict[str, Any]],
        tools: list[ToolDefinition] | None,
        temperature: float,
        max_tokens: int,
    ) -> dict[str, Any]:
        system_instruction: dict[str, Any] | None = None
        contents: list[dict[str, Any]] = []

        for m in messages:
            role = m.get("role", "user")
            content = m.get("content", "")

            if role == "system":
                system_instruction = {"parts": [{"text": str(content)}]}
            elif role in ("user", "human"):
                contents.append({"role": "user", "parts": [{"text": str(content)}]})
            elif role in ("assistant", "model"):
                parts: list[dict[str, Any]] = []
                if content:
                    parts.append({"text": str(content)})
                tool_calls = m.get("tool_calls") or []
                for tc in tool_calls:
                    fn = tc.get("function", {})
                    fn_name = fn.get("name", "")
                    fn_args = fn.get("arguments", "{}")
                    parts.append({"text": f"[Action: {fn_name}({fn_args})]"})
                if parts:
                    contents.append({"role": "model", "parts": parts})
            elif role == "tool":
                tool_name = m.get("name", "unknown_tool")
                tool_text = str(content)
                if len(tool_text) > 8000:
                    tool_text = tool_text[:8000] + "\n...[truncated]"
                contents.append(
                    {
                        "role": "user",
                        "parts": [
                            {
                                "text": f"[Tool Result for {tool_name}]:\n{tool_text}"
                            }
                        ],
                    }
                )

        payload: dict[str, Any] = {
            "contents": contents,
            "generationConfig": {
                "temperature": temperature,
                "maxOutputTokens": max_tokens,
            },
        }
        if system_instruction:
            payload["systemInstruction"] = system_instruction

        if tools:
            payload["tools"] = [
                {
                    "functionDeclarations": [
                        {
                            "name": t.name,
                            "description": t.description,
                            "parameters": t.parameters,
                        }
                        for t in tools
                    ]
                }
            ]

        return payload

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
        # Strip models/ prefix if present
        clean_model = target_model.replace("models/", "")
        url = f"{self.base_url}/models/{clean_model}:generateContent"

        payload = self._format_request(messages, tools, temperature, max_tokens)
        headers = self._get_headers()
        timeout = timeout_s or self.timeout_s

        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                res = await client.post(url, json=payload, headers=headers)
                res.raise_for_status()
                data = res.json()

            candidates = data.get("candidates", [])
            content_text = ""
            tool_calls: list[ToolCall] = []
            finish_reason = "stop"

            if candidates:
                cand = candidates[0]
                finish_reason = cand.get("finishReason", "stop").lower()
                content_obj = cand.get("content", {})
                parts = content_obj.get("parts", [])
                for part in parts:
                    if "text" in part:
                        content_text += part["text"]
                    if "functionCall" in part:
                        fc = part["functionCall"]
                        tool_calls.append(
                            ToolCall(
                                id=f"call_{len(tool_calls)}",
                                name=fc.get("name", ""),
                                arguments=fc.get("args", {}),
                            )
                        )

            usage = data.get("usageMetadata", {})
            in_tok = usage.get("promptTokenCount", 0)
            out_tok = usage.get("candidatesTokenCount", 0)
            rates = GEMINI_COST_RATES.get(clean_model, (0.10, 0.40))
            cost = (in_tok / 1_000_000.0 * rates[0]) + (out_tok / 1_000_000.0 * rates[1])

            return ModelResponse(
                content=content_text,
                tool_calls=tool_calls,
                input_tokens=in_tok,
                output_tokens=out_tok,
                estimated_cost_usd=cost,
                finish_reason=finish_reason,
                provider="gemini",
                model=clean_model,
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
        target_model = model or self.default_model
        clean_model = target_model.replace("models/", "")
        url = f"{self.base_url}/models/{clean_model}:streamGenerateContent?alt=sse"

        payload = self._format_request(messages, tools, temperature, max_tokens)
        headers = self._get_headers()
        timeout = timeout_s or self.timeout_s

        try:
            async with (
                httpx.AsyncClient(timeout=timeout) as client,
                client.stream("POST", url, json=payload, headers=headers) as response,
            ):
                response.raise_for_status()

                async for line in response.aiter_lines():
                    line = line.strip()
                    if not line or not line.startswith("data: "):
                        continue
                    data_part = line[6:].strip()
                    try:
                        data = json.loads(data_part)
                    except json.JSONDecodeError:
                        continue

                    candidates = data.get("candidates", [])
                    if not candidates:
                        continue
                    cand = candidates[0]
                    finish_reason = cand.get("finishReason")
                    parts = cand.get("content", {}).get("parts", [])

                    delta_text = ""
                    delta_tools: list[ToolCall] = []

                    for part in parts:
                        if "text" in part:
                            delta_text += part["text"]
                        if "functionCall" in part:
                            fc = part["functionCall"]
                            delta_tools.append(
                                ToolCall(
                                    id=f"call_{len(delta_tools)}",
                                    name=fc.get("name", ""),
                                    arguments=fc.get("args", {}),
                                )
                            )

                    yield StreamChunk(
                        delta_text=delta_text,
                        delta_tool_calls=delta_tools,
                        is_complete=finish_reason is not None,
                        finish_reason=finish_reason.lower() if finish_reason else None,
                    )

        except Exception as exc:
            raise self._classify_error(exc) from exc

    async def fetch_remote_models(self) -> list[str]:
        if not self.api_key:
            return self.discover_models()
        async with httpx.AsyncClient(timeout=10.0) as client:
            res = await client.get(f"{self.base_url}/models", headers=self._get_headers())
            res.raise_for_status()
            data = res.json()
            ids = [
                str(m.get("name", "")).replace("models/", "")
                for m in data.get("models", [])
                if isinstance(m, dict) and m.get("name") and "gemini" in str(m.get("name", "")).lower()
            ]
            return ids or self.discover_models()

    async def test_connection(self, model: str | None = None) -> bool:
        try:
            target = (model or self.default_model).replace("models/", "")
            resp = await self.complete(
                model=target,
                messages=[{"role": "user", "content": "ping"}],
                max_tokens=2,
                timeout_s=25.0,
            )
            return bool(resp.content or resp.finish_reason)
        except Exception:
            return False

    def discover_models(self) -> list[str]:
        return [
            "gemini-3.1-flash-lite",
            "gemini-flash-lite-latest",
            "gemini-3-flash-preview",
            "gemini-3.8-flash",
            "gemini-flash-latest",
        ]
