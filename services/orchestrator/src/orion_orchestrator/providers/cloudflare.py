"""Cloudflare Workers AI adapter implementing ProviderAdapter."""

from __future__ import annotations

import json
import logging
import os
from typing import Any, AsyncGenerator

import httpx

from orion_orchestrator.providers.base import (
    ErrorCategory,
    ModelProviderError,
    ModelResponse,
    ProviderAdapter,
    StreamChunk,
    ToolCall,
    ToolDefinition,
)

logger = logging.getLogger("orion.providers.cloudflare")


class CloudflareWorkersAIAdapter(ProviderAdapter):
    """Adapter for Cloudflare Workers AI using the OpenAI-compatible v1 chat/completions endpoint."""

    def __init__(
        self,
        name: str = "cloudflare",
        account_id: str | None = None,
        api_token: str | None = None,
        default_model: str = "@cf/meta/llama-3.3-70b-instruct-fp8-fast",
        timeout_s: float = 60.0,
    ) -> None:
        self.name = name
        raw_acct = account_id.strip() if account_id else None
        if not raw_acct or raw_acct == "default":
            raw_acct = os.getenv("CLOUDFLARE_ACCOUNT_ID")
        self.account_id = raw_acct
        self.api_token = (
            (api_token.strip() if api_token else None)
            or os.getenv("CLOUDFLARE_API_TOKEN")
            or os.getenv("CLOUDFLARE_API_KEY")
        )
        self.default_model = default_model
        self.timeout_s = timeout_s

    def _get_base_url(self) -> str:
        acct = self.account_id or "default"
        return f"https://api.cloudflare.com/client/v4/accounts/{acct}/ai/v1"

    def _classify_error(self, status_code: int, detail: str) -> ModelProviderError:
        text = detail.lower()
        if status_code == 429 or "rate limit" in text:
            return ModelProviderError(
                f"Cloudflare rate limit exceeded: {detail}",
                category=ErrorCategory.RATE_LIMIT,
                status_code=status_code,
                retryable=True,
                cooldown_seconds=30.0,
            )
        if status_code in (401, 403) or "unauthorized" in text or "authentication" in text:
            return ModelProviderError(
                f"Cloudflare authentication failed: {detail}",
                category=ErrorCategory.AUTHENTICATION,
                status_code=status_code,
                retryable=False,
            )
        return ModelProviderError(
            f"Cloudflare error ({status_code}): {detail}",
            category=ErrorCategory.SERVER_ERROR if status_code >= 500 else ErrorCategory.BAD_REQUEST,
            status_code=status_code,
            retryable=status_code >= 500,
        )

    @staticmethod
    def _sanitize_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        sanitized: list[dict[str, Any]] = []
        for m in messages:
            sm = dict(m)
            if sm.get("content") is None:
                sm["content"] = ""
            sanitized.append(sm)
        return sanitized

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
        """Executes completion request against Cloudflare Workers AI."""
        if not self.api_token or not self.account_id:
            raise ModelProviderError(
                "Cloudflare Workers AI credentials missing (CLOUDFLARE_ACCOUNT_ID, CLOUDFLARE_API_TOKEN)",
                category=ErrorCategory.AUTHENTICATION,
                retryable=False,
            )

        target_model = model or self.default_model
        url = f"{self._get_base_url()}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.api_token}",
            "Content-Type": "application/json",
        }

        payload: dict[str, Any] = {
            "model": target_model,
            "messages": self._sanitize_messages(messages),
            "temperature": temperature,
            "max_tokens": max_tokens,
        }

        if tools:
            payload["tools"] = [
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

        timeout = timeout_s or self.timeout_s
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                res = await client.post(url, json=payload, headers=headers)
                if res.status_code >= 400:
                    raise self._classify_error(res.status_code, res.text)

                data = res.json()
                choice = data.get("choices", [{}])[0]
                msg = choice.get("message", {})
                content = msg.get("content", "") or ""
                usage = data.get("usage", {})

                # Parse tool calls
                raw_tool_calls = msg.get("tool_calls") or []
                parsed_tool_calls: list[ToolCall] = []
                for tc in raw_tool_calls:
                    fn = tc.get("function", {})
                    fn_args = fn.get("arguments", {})
                    if isinstance(fn_args, str):
                        try:
                            fn_args = json.loads(fn_args)
                        except Exception:
                            fn_args = {}
                    parsed_tool_calls.append(
                        ToolCall(
                            id=tc.get("id") or f"call_{len(parsed_tool_calls)}",
                            name=fn.get("name", ""),
                            arguments=fn_args,
                        )
                    )

                in_tokens = usage.get("prompt_tokens", 0)
                out_tokens = usage.get("completion_tokens", 0)
                # Cloudflare Neurons pricing: roughly $0.0002 per 1k tokens
                cost = (in_tokens + out_tokens) / 1000.0 * 0.0002

                return ModelResponse(
                    content=content,
                    tool_calls=parsed_tool_calls,
                    input_tokens=in_tokens,
                    output_tokens=out_tokens,
                    estimated_cost_usd=cost,
                    finish_reason=choice.get("finish_reason", "stop"),
                    provider=self.name,
                    model=target_model,
                )
        except httpx.TimeoutException as exc:
            raise ModelProviderError(
                f"Cloudflare Workers AI request timed out: {exc}",
                category=ErrorCategory.NETWORK_TIMEOUT,
                retryable=True,
            ) from exc
        except httpx.RequestError as exc:
            raise ModelProviderError(
                f"Cloudflare Workers AI connection error: {exc}",
                category=ErrorCategory.SERVER_ERROR,
                retryable=True,
            ) from exc

    def stream(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        tools: list[ToolDefinition] | None = None,
        temperature: float = 0.2,
        max_tokens: int = 4096,
        timeout_s: float | None = None,
    ) -> AsyncGenerator[StreamChunk, None]:
        """Streams completion chunks from Cloudflare Workers AI."""

        async def _generator() -> AsyncGenerator[StreamChunk, None]:
            if not self.api_token or not self.account_id:
                raise ModelProviderError(
                    "Cloudflare Workers AI credentials missing",
                    category=ErrorCategory.AUTHENTICATION,
                    retryable=False,
                )

            target_model = model or self.default_model
            url = f"{self._get_base_url()}/chat/completions"
            headers = {
                "Authorization": f"Bearer {self.api_token}",
                "Content-Type": "application/json",
            }
            payload: dict[str, Any] = {
                "model": target_model,
                "messages": self._sanitize_messages(messages),
                "temperature": temperature,
                "max_tokens": max_tokens,
                "stream": True,
            }
            if tools:
                payload["tools"] = [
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

            timeout = timeout_s or self.timeout_s
            try:
                async with (
                    httpx.AsyncClient(timeout=timeout) as client,
                    client.stream("POST", url, json=payload, headers=headers) as resp,
                ):
                    if resp.status_code >= 400:
                        body = await resp.aread()
                        raise self._classify_error(resp.status_code, body.decode("utf-8", errors="replace"))

                    async for line in resp.aiter_lines():
                        if not line or not line.startswith("data:"):
                            continue
                        data_str = line[5:].strip()
                        if data_str == "[DONE]":
                            break
                        try:
                            chunk_json = json.loads(data_str)
                            choice = chunk_json.get("choices", [{}])[0]
                            delta = choice.get("delta", {})
                            delta_text = delta.get("content", "") or ""
                            finish_reason = choice.get("finish_reason")

                            yield StreamChunk(
                                delta_text=delta_text,
                                is_complete=finish_reason is not None,
                                finish_reason=finish_reason,
                            )
                        except json.JSONDecodeError:
                            continue
            except Exception as exc:
                if isinstance(exc, ModelProviderError):
                    raise
                raise ModelProviderError(
                    f"Cloudflare stream error: {exc}", category=ErrorCategory.SERVER_ERROR
                ) from exc

        return _generator()

    async def test_connection(self, model: str | None = None) -> bool:
        """Tests live connectivity to Cloudflare Workers AI."""
        if not self.api_token or not self.account_id:
            logger.warning("Cloudflare connection test failed: api_token or account_id missing")
            return False
        try:
            resp = await self.complete(
                model=model or self.default_model,
                messages=[{"role": "user", "content": "ping"}],
                max_tokens=10,
                timeout_s=10.0,
            )
            return bool(resp.content or resp.finish_reason)
        except Exception as exc:
            logger.warning("Cloudflare connection test failed: %s", exc)
            return False

    def discover_models(self) -> list[str]:
        """Returns catalog of supported Cloudflare Workers AI models."""
        return [
            "@cf/meta/llama-3.3-70b-instruct-fp8-fast",
            "@cf/meta/llama-3.1-8b-instruct-fp8",
            "@cf/deepseek-ai/deepseek-r1-distill-qwen-32b",
            "@cf/qwen/qwen2.5-coder-32b-instruct",
            "@cf/meta/llama-3.2-3b-instruct",
        ]
