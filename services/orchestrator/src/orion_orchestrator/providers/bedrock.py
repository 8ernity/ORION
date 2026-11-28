"""Amazon Bedrock Converse API native REST adapter with pure-Python AWS SigV4 signing."""

from __future__ import annotations

import datetime
import hashlib
import hmac
import json
from typing import Any, AsyncGenerator
from urllib.parse import quote, urlparse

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


def _sign(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()


def _sigv4_headers(
    *,
    method: str,
    url: str,
    body_bytes: bytes,
    access_key: str,
    secret_key: str,
    region: str,
    service: str = "bedrock",
    session_token: str | None = None,
) -> dict[str, str]:
    parsed = urlparse(url)
    host = parsed.netloc
    now = datetime.datetime.now(datetime.timezone.utc)
    amz_date = now.strftime("%Y%m%dT%H%M%SZ")
    date_stamp = now.strftime("%Y%m%d")
    payload_hash = hashlib.sha256(body_bytes).hexdigest()

    headers: dict[str, str] = {
        "host": host,
        "x-amz-date": amz_date,
        "x-amz-content-sha256": payload_hash,
    }
    if session_token:
        headers["x-amz-security-token"] = session_token

    canonical_uri = quote(parsed.path or "/", safe="/-_.~")
    canonical_headers = "".join(f"{k}:{headers[k]}\n" for k in sorted(headers))
    signed_headers = ";".join(sorted(headers))
    canonical_request = "\n".join([method, canonical_uri, parsed.query or "", canonical_headers, signed_headers, payload_hash])

    scope = f"{date_stamp}/{region}/{service}/aws4_request"
    string_to_sign = "\n".join(
        ["AWS4-HMAC-SHA256", amz_date, scope, hashlib.sha256(canonical_request.encode("utf-8")).hexdigest()]
    )
    k_date = _sign(("AWS4" + secret_key).encode("utf-8"), date_stamp)
    k_region = _sign(k_date, region)
    k_service = _sign(k_region, service)
    k_signing = _sign(k_service, "aws4_request")
    signature = hmac.new(k_signing, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()

    headers["Authorization"] = (
        f"AWS4-HMAC-SHA256 Credential={access_key}/{scope}, "
        f"SignedHeaders={signed_headers}, Signature={signature}"
    )
    headers["Content-Type"] = "application/json"
    return headers


class BedrockAdapter:
    """Adapter for Amazon Bedrock Converse REST API using AWS SigV4."""

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        region: str | None = None,
        default_model: str = "anthropic.claude-3-5-sonnet-20241022-v2:0",
        timeout_s: float = 60.0,
    ) -> None:
        self.name = "bedrock"
        self.api_key = api_key or ""
        self.region = (region or "us-east-1").strip()
        self.base_url = (base_url or f"https://bedrock-runtime.{self.region}.amazonaws.com").rstrip("/")
        self.default_model = default_model
        self.timeout_s = timeout_s

    def _parse_credentials(self) -> tuple[str, str, str | None]:
        parts = self.api_key.split(":")
        if len(parts) < 2 or not parts[0].strip() or not parts[1].strip():
            raise ModelProviderError(
                "Amazon Bedrock requires credentials in ACCESS_KEY_ID:SECRET_ACCESS_KEY format.",
                category=ErrorCategory.AUTHENTICATION,
            )
        session_token = parts[2].strip() if len(parts) > 2 and parts[2].strip() else None
        return parts[0].strip(), parts[1].strip(), session_token

    def _classify_error(self, err: httpx.HTTPStatusError | Exception) -> ModelProviderError:
        if isinstance(err, ModelProviderError):
            return err
        if isinstance(err, httpx.HTTPStatusError):
            code = err.response.status_code
            text = err.response.text
            if code in (401, 403):
                return ModelProviderError(f"Bedrock authentication failed: {text}", ErrorCategory.AUTHENTICATION, code)
            if code == 429:
                return ModelProviderError(
                    f"Bedrock rate limit exceeded: {text}",
                    ErrorCategory.RATE_LIMIT,
                    code,
                    retryable=True,
                    cooldown_seconds=10.0,
                )
            if code >= 500:
                return ModelProviderError(
                    f"Bedrock server error ({code}): {text}",
                    ErrorCategory.SERVER_ERROR,
                    code,
                    retryable=True,
                    cooldown_seconds=3.0,
                )
            return ModelProviderError(f"Bedrock error ({code}): {text}", ErrorCategory.BAD_REQUEST, code)
        if isinstance(err, (httpx.TimeoutException, httpx.ConnectError)):
            return ModelProviderError(
                f"Bedrock network failure: {err}",
                ErrorCategory.NETWORK_TIMEOUT,
                retryable=True,
                cooldown_seconds=5.0,
            )
        return ModelProviderError(str(err), ErrorCategory.UNKNOWN)

    def _convert_messages(self, messages: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        system_blocks: list[dict[str, Any]] = []
        converse_msgs: list[dict[str, Any]] = []
        for msg in messages:
            role = msg.get("role", "user")
            content = str(msg.get("content") or "")
            if role == "system":
                if content:
                    system_blocks.append({"text": content})
                continue
            if role == "tool":
                converse_msgs.append(
                    {
                        "role": "user",
                        "content": [
                            {
                                "toolResult": {
                                    "toolUseId": msg.get("tool_call_id", "call_0"),
                                    "content": [{"text": content}],
                                }
                            }
                        ],
                    }
                )
                continue
            mapped_role = "assistant" if role == "assistant" else "user"
            converse_msgs.append({"role": mapped_role, "content": [{"text": content}]})
        return system_blocks, converse_msgs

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
        access_key, secret_key, session_token = self._parse_credentials()
        system_blocks, converse_msgs = self._convert_messages(messages)
        payload: dict[str, Any] = {
            "messages": converse_msgs,
            "inferenceConfig": {"maxTokens": max_tokens, "temperature": temperature},
        }
        if system_blocks:
            payload["system"] = system_blocks
        if tools:
            payload["toolConfig"] = {
                "tools": [
                    {
                        "toolSpec": {
                            "name": t.name,
                            "description": t.description,
                            "inputSchema": {"json": t.parameters},
                        }
                    }
                    for t in tools
                ]
            }

        url = f"{self.base_url}/model/{quote(target_model, safe='')}/converse"
        body_bytes = json.dumps(payload).encode("utf-8")
        headers = _sigv4_headers(
            method="POST",
            url=url,
            body_bytes=body_bytes,
            access_key=access_key,
            secret_key=secret_key,
            region=self.region,
            session_token=session_token,
        )

        try:
            async with httpx.AsyncClient(timeout=timeout_s or self.timeout_s) as client:
                res = await client.post(url, content=body_bytes, headers=headers)
                res.raise_for_status()
                data = res.json()
        except Exception as exc:
            raise self._classify_error(exc) from exc

        blocks = ((data.get("output") or {}).get("message") or {}).get("content") or []
        text_parts: list[str] = []
        tool_calls: list[ToolCall] = []
        for idx, block in enumerate(blocks):
            if "text" in block:
                text_parts.append(block["text"])
            elif "toolUse" in block:
                tu = block["toolUse"]
                tool_calls.append(
                    ToolCall(
                        id=tu.get("toolUseId", f"bedrock_{idx}"),
                        name=tu.get("name", ""),
                        arguments=tu.get("input") or {},
                    )
                )

        usage = data.get("usage") or {}
        in_tok = int(usage.get("inputTokens") or 0)
        out_tok = int(usage.get("outputTokens") or 0)
        return ModelResponse(
            content="\n".join(text_parts),
            tool_calls=tool_calls,
            input_tokens=in_tok,
            output_tokens=out_tok,
            estimated_cost_usd=(in_tok / 1_000_000.0 * 3.00) + (out_tok / 1_000_000.0 * 15.00),
            finish_reason=str(data.get("stopReason") or "end_turn").lower(),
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
        spec = get_provider_spec("bedrock")
        return [m.id for m in spec.models] if spec else [self.default_model]
