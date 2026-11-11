"""Model provider adapters and registry for ORION."""

from orion_orchestrator.providers.anthropic import AnthropicAdapter
from orion_orchestrator.providers.base import (
    ErrorCategory,
    ModelProviderError,
    ModelResponse,
    ProviderAdapter,
    StreamChunk,
    ToolCall,
    ToolDefinition,
)
from orion_orchestrator.providers.cloudflare import CloudflareWorkersAIAdapter
from orion_orchestrator.providers.gemini import GeminiAdapter
from orion_orchestrator.providers.openai_compatible import OpenAICompatibleAdapter
from orion_orchestrator.providers.registry import ProviderRegistry, get_provider_registry

__all__ = [
    "AnthropicAdapter",
    "CloudflareWorkersAIAdapter",
    "ErrorCategory",
    "GeminiAdapter",
    "ModelProviderError",
    "ModelResponse",
    "OpenAICompatibleAdapter",
    "ProviderAdapter",
    "ProviderRegistry",
    "StreamChunk",
    "ToolCall",
    "ToolDefinition",
    "get_provider_registry",
]
