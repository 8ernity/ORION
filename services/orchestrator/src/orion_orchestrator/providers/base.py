"""Base types, error taxonomy, and interfaces for model providers."""

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, AsyncGenerator, Protocol


class ErrorCategory(str, Enum):
    RATE_LIMIT = "rate_limit"
    AUTHENTICATION = "authentication"
    QUOTA_EXHAUSTED = "quota_exhausted"
    NETWORK_TIMEOUT = "network_timeout"
    BAD_REQUEST = "bad_request"
    SERVER_ERROR = "server_error"
    CONTEXT_LENGTH = "context_length_exceeded"
    UNKNOWN = "unknown"


class ModelProviderError(Exception):
    """Base exception for model provider errors with classification."""

    def __init__(
        self,
        message: str,
        category: ErrorCategory = ErrorCategory.UNKNOWN,
        status_code: int | None = None,
        retryable: bool = False,
        cooldown_seconds: float = 0.0,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.category = category
        self.status_code = status_code
        self.retryable = retryable
        self.cooldown_seconds = cooldown_seconds


@dataclass
class ToolDefinition:
    name: str
    description: str
    parameters: dict[str, Any]


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]
    thought_signature: str | None = None


@dataclass
class ModelResponse:
    content: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    reasoning: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    estimated_cost_usd: float = 0.0
    finish_reason: str = "stop"
    provider: str = ""
    model: str = ""


@dataclass
class StreamChunk:
    delta_text: str = ""
    delta_tool_calls: list[ToolCall] = field(default_factory=list)
    delta_reasoning: str = ""
    is_complete: bool = False
    finish_reason: str | None = None


class ProviderAdapter(Protocol):
    """Protocol implemented by all model provider integrations."""

    name: str

    async def complete(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        tools: list[ToolDefinition] | None = None,
        temperature: float = 0.2,
        max_tokens: int = 4096,
        timeout_s: float | None = None,
    ) -> ModelResponse: ...

    def stream(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        tools: list[ToolDefinition] | None = None,
        temperature: float = 0.2,
        max_tokens: int = 4096,
        timeout_s: float | None = None,
    ) -> AsyncGenerator[StreamChunk, None]: ...

    async def test_connection(self, model: str | None = None) -> bool: ...

    def discover_models(self) -> list[str]: ...
