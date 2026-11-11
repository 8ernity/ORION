"""Cloudflare Workers AI adapter implementing ProviderAdapter."""

from __future__ import annotations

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
    ToolDefinition,
)

logger = logging.getLogger("orion.providers.cloudflare")


class CloudflareWorkersAIAdapter(ProviderAdapter):
    """Adapter for Cloudflare Workers AI using the OpenAI-compatible v1 or direct run endpoints."""

    def __init__(
        self,
        name: str = "cloudflare",
        account_id: str | None = None,
        api_token: str | None = None,
        default_model: str = "@cf/meta/llama-3.1-70b-instruct",
        timeout_s: float = 60.0,
    ) -> None:
        self.name = name
        self.account_id = account_id or os.getenv("CLOUDFLARE_ACCOUNT_ID")
        self.api_token = api_token or os.getenv("CLOUDFLARE_API_TOKEN")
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
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }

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

                return ModelResponse(
                    content=content,
                    input_tokens=usage.get("prompt_tokens", 0),
                    output_tokens=usage.get("completion_tokens", 0),
                    estimated_cost_usd=0.0001,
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
                is_complete=True,
                finish_reason=resp.finish_reason,
            )

        return _generator()

    async def test_connection(self, model: str | None = None) -> bool:
        """Tests live connectivity to Cloudflare Workers AI."""
        if not self.api_token or not self.account_id:
            return False
        try:
            resp = await self.complete(
                model=model or self.default_model,
                messages=[{"role": "user", "content": "ping"}],
                max_tokens=10,
                timeout_s=10.0,
            )
            return bool(resp.content)
        except Exception:
            return False

    def discover_models(self) -> list[str]:
        """Returns catalog of supported Cloudflare Workers AI models."""
        return [
            "@cf/meta/llama-3.1-70b-instruct",
            "@cf/meta/llama-3.1-8b-instruct",
            "@cf/meta/llama-3.3-70b-instruct",
            "@cf/qwen/qwen2.5-72b-instruct",
            "@cf/deepseek-ai/deepseek-r1-distill-qwen-32b",
        ]
