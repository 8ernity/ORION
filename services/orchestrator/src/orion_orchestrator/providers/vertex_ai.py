"""Google Vertex AI native REST adapter for Gemini Publisher models."""

from __future__ import annotations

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


class VertexAIAdapter:
    """Adapter for Google Cloud Vertex AI Publisher Gemini REST API."""

    def __init__(
        self,
        api_key: str | None = None,
        account_id: str | None = None,
        base_url: str | None = None,
        default_model: str = "gemini-2.5-flash",
        timeout_s: float = 60.0,
    ) -> None:
        self.name = "vertex_ai"
        self.api_key = api_key or ""
        self.project_id, self.location = self._parse_project_location(account_id)
        self.base_url = (base_url or f"https://{self.location}-aiplatform.googleapis.com").rstrip("/")
        self.default_model = default_model
        self.timeout_s = timeout_s

    @staticmethod
    def _parse_project_location(account_id: str | None) -> tuple[str, str]:
        raw = (account_id or "").strip()
        if "@" in raw:
            project, loc = raw.split("@", 1)
            return project.strip(), (loc.strip() or "us-central1")
        if "/" in raw:
            project, loc = raw.split("/", 1)
            return project.strip(), (loc.strip() or "us-central1")
        return raw, "us-central1"

    def _get_headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key.startswith("ya29.") or "." in self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        elif self.api_key:
            headers["x-goog-api-key"] = self.api_key
        return headers

    def _classify_error(self, err: httpx.HTTPStatusError | Exception) -> ModelProviderError:
        if isinstance(err, ModelProviderError):
            return err
        if isinstance(err, httpx.HTTPStatusError):
            code = err.response.status_code
            text = err.response.text
            if code in (401, 403):
                return ModelProviderError(f"Vertex AI authentication failed: {text}", ErrorCategory.AUTHENTICATION, code)
            if code == 429:
                return ModelProviderError(
                    f"Vertex AI rate limit exceeded: {text}",
                    ErrorCategory.RATE_LIMIT,
                    code,
                    retryable=True,
                    cooldown_seconds=10.0,
                )
            if code >= 500:
                return ModelProviderError(
                    f"Vertex AI server error ({code}): {text}",
                    ErrorCategory.SERVER_ERROR,
                    code,
                    retryable=True,
                    cooldown_seconds=3.0,
                )
            return ModelProviderError(f"Vertex AI error ({code}): {text}", ErrorCategory.BAD_REQUEST, code)
        if isinstance(err, (httpx.TimeoutException, httpx.ConnectError)):
            return ModelProviderError(
                f"Vertex AI network failure: {err}",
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
        if not self.project_id:
            raise ModelProviderError(
                "Vertex AI requires a GCP project ID (e.g. my-project@us-central1).",
                category=ErrorCategory.BAD_REQUEST,
            )
        target_model = (model or self.default_model).replace("models/", "")
        system_texts: list[str] = []
        contents: list[dict[str, Any]] = []
        for msg in messages:
            role = msg.get("role", "user")
            content = str(msg.get("content") or "")
            if role == "system":
                if content:
                    system_texts.append(content)
                continue
            mapped_role = "model" if role == "assistant" else "user"
            contents.append({"role": mapped_role, "parts": [{"text": content}]})

        payload: dict[str, Any] = {
            "contents": contents,
            "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens},
        }
        if system_texts:
            payload["systemInstruction"] = {"parts": [{"text": "\n".join(system_texts)}]}
        if tools:
            payload["tools"] = [
                {
                    "functionDeclarations": [
                        {"name": t.name, "description": t.description, "parameters": t.parameters}
                        for t in tools
                    ]
                }
            ]

        url = (
            f"{self.base_url}/v1/projects/{self.project_id}/locations/{self.location}"
            f"/publishers/google/models/{target_model}:generateContent"
        )
        try:
            async with httpx.AsyncClient(timeout=timeout_s or self.timeout_s) as client:
                res = await client.post(url, json=payload, headers=self._get_headers())
                res.raise_for_status()
                data = res.json()
        except Exception as exc:
            raise self._classify_error(exc) from exc

        candidates = data.get("candidates") or []
        cand = candidates[0] if candidates else {}
        parts = ((cand.get("content") or {}).get("parts")) or []
        text_parts: list[str] = []
        tool_calls: list[ToolCall] = []
        for idx, part in enumerate(parts):
            if "text" in part:
                text_parts.append(part["text"])
            elif "functionCall" in part:
                fc = part["functionCall"]
                tool_calls.append(
                    ToolCall(id=f"vertex_{idx}", name=fc.get("name", ""), arguments=fc.get("args") or {})
                )
        usage = data.get("usageMetadata") or {}
        in_tok = int(usage.get("promptTokenCount") or 0)
        out_tok = int(usage.get("candidatesTokenCount") or 0)
        return ModelResponse(
            content="\n".join(text_parts),
            tool_calls=tool_calls,
            input_tokens=in_tok,
            output_tokens=out_tok,
            estimated_cost_usd=(in_tok / 1_000_000.0 * 0.15) + (out_tok / 1_000_000.0 * 0.60),
            finish_reason=str(cand.get("finishReason") or "STOP").lower(),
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
        return self.discover_models()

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
        spec = get_provider_spec("vertex_ai")
        return [m.id for m in spec.models] if spec else [self.default_model]
