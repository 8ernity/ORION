"""Provider Registry, health management, and fallback router."""

from __future__ import annotations

import logging
import os
import time
from typing import Any, AsyncGenerator

from dotenv import find_dotenv, load_dotenv

from orion_orchestrator.providers.anthropic import AnthropicAdapter
from orion_orchestrator.providers.base import (
    ErrorCategory,
    ModelProviderError,
    ModelResponse,
    ProviderAdapter,
    StreamChunk,
    ToolDefinition,
)
from orion_orchestrator.providers.catalog import (
    DEFAULT_BASE_URLS,
    DEFAULT_MODELS,
    model_supports_requirements,
)
from orion_orchestrator.providers.cloudflare import CloudflareWorkersAIAdapter
from orion_orchestrator.providers.cohere import CohereAdapter
from orion_orchestrator.providers.gemini import GeminiAdapter
from orion_orchestrator.providers.openai_compatible import OpenAICompatibleAdapter

# Ensure .env is loaded into os.environ
load_dotenv(find_dotenv(usecwd=True))

logger = logging.getLogger("orion.providers")


class ProviderRegistry:
    """Central registry and router for all model providers with health tracking and fallback."""

    def __init__(self, include_environment_defaults: bool = True) -> None:
        self._providers: dict[str, ProviderAdapter] = {}
        self._cooldowns: dict[str, float] = {}  # provider_name -> unix timestamp
        self._model_cooldowns: dict[tuple[str, str], float] = {}  # (provider, model) -> unix timestamp
        if include_environment_defaults:
            self._initialize_defaults()

    def _initialize_defaults(self) -> None:
        """Register default adapters configured from environment variables."""
        # OpenAI
        openai_key = os.getenv("OPENAI_API_KEY")
        self.register(
            OpenAICompatibleAdapter(
                name="openai",
                base_url=os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1"),
                api_key=openai_key,
                default_model="gpt-4o",
            )
        )

        # Groq
        groq_key = os.getenv("GROQ_API_KEY")
        self.register(
            OpenAICompatibleAdapter(
                name="groq",
                base_url="https://api.groq.com/openai/v1",
                api_key=groq_key,
                default_model="qwen/qwen3.8-27b",
            )
        )

        # DeepSeek
        deepseek_key = os.getenv("DEEPSEEK_API_KEY")
        self.register(
            OpenAICompatibleAdapter(
                name="deepseek",
                base_url="https://api.deepseek.com/v1",
                api_key=deepseek_key,
                default_model="deepseek-chat",
            )
        )

        # OpenRouter
        openrouter_key = os.getenv("OPENROUTER_API_KEY")
        self.register(
            OpenAICompatibleAdapter(
                name="openrouter",
                base_url="https://openrouter.ai/api/v1",
                api_key=openrouter_key,
                default_model="deepseek/deepseek-chat",
            )
        )

        # Cerebras
        cerebras_key = os.getenv("CEREBRAS_API_KEY")
        self.register(
            OpenAICompatibleAdapter(
                name="cerebras",
                base_url="https://api.cerebras.ai/v1",
                api_key=cerebras_key,
                default_model="llama3.1-70b",
            )
        )

        # Ollama / Local
        ollama_url = os.getenv("OLLAMA_HOST", "http://localhost:11434").rstrip("/")
        self.register(
            OpenAICompatibleAdapter(
                name="ollama",
                base_url=f"{ollama_url}/v1",
                default_model="llama3.2:latest",
            )
        )

        # Google Gemini
        gemini_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
        self.register(
            GeminiAdapter(
                api_key=gemini_key,
                default_model="gemini-3.8-flash",
            )
        )

        # Anthropic
        anthropic_key = os.getenv("ANTHROPIC_API_KEY")
        self.register(
            AnthropicAdapter(
                api_key=anthropic_key,
                default_model="claude-3-5-sonnet-20241022",
            )
        )

        # Cloudflare Workers AI
        cf_account = os.getenv("CLOUDFLARE_ACCOUNT_ID")
        cf_token = os.getenv("CLOUDFLARE_API_TOKEN") or os.getenv("CLOUDFLARE_API_KEY")
        self.register(
            CloudflareWorkersAIAdapter(
                account_id=cf_account,
                api_token=cf_token,
            )
        )

        # Cohere
        cohere_key = os.getenv("COHERE_API_KEY")
        self.register(CohereAdapter(api_key=cohere_key, default_model=DEFAULT_MODELS["cohere"]))

        # Wave 1 OpenAI-compatible env defaults
        wave1_env_keys = {
            "mistral": "MISTRAL_API_KEY",
            "together": "TOGETHER_API_KEY",
            "fireworks": "FIREWORKS_API_KEY",
            "nvidia": "NVIDIA_API_KEY",
            "sambanova": "SAMBANOVA_API_KEY",
            "huggingface": "HUGGINGFACE_API_KEY",
            "github_models": "GITHUB_MODELS_TOKEN",
            "lmstudio": "LMSTUDIO_API_KEY",
            "vllm": "VLLM_API_KEY",
        }
        for prov_id, env_var in wave1_env_keys.items():
            base = DEFAULT_BASE_URLS.get(prov_id, "")
            if base:
                self.register(
                    OpenAICompatibleAdapter(
                        name=prov_id,
                        base_url=base,
                        api_key=os.getenv(env_var),
                        default_model=DEFAULT_MODELS.get(prov_id, "gpt-4o"),
                    )
                )

    def register(self, adapter: ProviderAdapter) -> None:
        self._providers[adapter.name.lower()] = adapter

    def get(self, name: str) -> ProviderAdapter | None:
        return self._providers.get(name.lower())

    def registered_names(self) -> list[str]:
        """Returns provider names currently registered in this registry."""
        return list(self._providers.keys())

    def is_available(self, name: str) -> bool:
        provider = self.get(name)
        if not provider:
            return False
        expiry = self._cooldowns.get(name.lower(), 0.0)
        return time.time() >= expiry

    def is_model_available(self, name: str, model: str) -> bool:
        if not self.is_available(name):
            return False
        expiry = self._model_cooldowns.get((name.lower(), model), 0.0)
        return time.time() >= expiry

    def set_cooldown(self, name: str, seconds: float) -> None:
        expiry = time.time() + max(seconds, 1.0)
        self._cooldowns[name.lower()] = expiry
        logger.warning("Provider %s placed on cooldown for %.1f seconds", name, seconds)

    def set_model_cooldown(self, name: str, model: str, seconds: float) -> None:
        expiry = time.time() + max(seconds, 1.0)
        self._model_cooldowns[(name.lower(), model)] = expiry
        logger.warning("Model %s/%s placed on cooldown for %.1f seconds", name, model, seconds)

    def list_providers(self) -> list[dict[str, Any]]:
        now = time.time()
        results: list[dict[str, Any]] = []
        for name, adapter in self._providers.items():
            cooldown_until = self._cooldowns.get(name, 0.0)
            in_cooldown = cooldown_until > now
            models = adapter.discover_models()
            results.append(
                {
                    "name": name,
                    "available": not in_cooldown,
                    "cooldown_remaining_s": max(0.0, cooldown_until - now) if in_cooldown else 0.0,
                    "models": models,
                }
            )
        return results

    async def complete_with_fallback(
        self,
        *,
        primary_provider: str,
        primary_model: str,
        messages: list[dict[str, Any]],
        tools: list[ToolDefinition] | None = None,
        fallback_chain: list[tuple[str, str]] | None = None,
        temperature: float = 0.2,
        max_tokens: int = 4096,
        timeout_s: float = 60.0,
    ) -> ModelResponse:
        """Attempt primary provider and automatically route to fallback chain on retryable failure."""
        candidates = [(primary_provider, primary_model)]
        if fallback_chain:
            needs_tools = bool(tools)
            filtered = [
                (p, m)
                for p, m in fallback_chain
                if model_supports_requirements(p, m, needs_tools=needs_tools)
            ]
            candidates.extend(filtered)

        last_error: Exception | None = None

        for prov_name, mod_name in candidates:
            if not self.is_model_available(prov_name, mod_name):
                logger.info("Skipping %s/%s (currently in cooldown)", prov_name, mod_name)
                continue

            adapter = self.get(prov_name)
            if not adapter:
                continue

            per_timeout = min(timeout_s, 15.0) if fallback_chain else timeout_s
            try:
                logger.info("Executing completion on %s/%s", prov_name, mod_name)
                resp = await adapter.complete(
                    model=mod_name,
                    messages=messages,
                    tools=tools,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    timeout_s=per_timeout,
                )
                return resp
            except ModelProviderError as mpe:
                last_error = mpe
                if mpe.category in (
                    ErrorCategory.AUTHENTICATION,
                    ErrorCategory.QUOTA_EXHAUSTED,
                    ErrorCategory.RATE_LIMIT,
                ):
                    if mpe.cooldown_seconds > 0:
                        self.set_cooldown(prov_name, mpe.cooldown_seconds)
                elif mpe.cooldown_seconds > 0 or mpe.category in (
                    ErrorCategory.SERVER_ERROR,
                    ErrorCategory.NETWORK_TIMEOUT,
                    ErrorCategory.BAD_REQUEST,
                ):
                    self.set_model_cooldown(prov_name, mod_name, max(mpe.cooldown_seconds, 30.0))
                if not mpe.retryable and len(candidates) == 1:
                    raise
                logger.warning(
                    "Model %s/%s failed with %s (%s). Attempting fallback...",
                    prov_name,
                    mod_name,
                    mpe.category,
                    mpe.message,
                )
            except Exception as exc:
                last_error = exc
                logger.warning("Model %s/%s encountered unexpected error: %s", prov_name, mod_name, exc)
                self.set_model_cooldown(prov_name, mod_name, 15.0)

        if last_error:
            raise last_error
        raise RuntimeError("No available provider in fallback chain")

    async def stream_with_fallback(
        self,
        *,
        primary_provider: str,
        primary_model: str,
        messages: list[dict[str, Any]],
        tools: list[ToolDefinition] | None = None,
        fallback_chain: list[tuple[str, str]] | None = None,
        temperature: float = 0.2,
        max_tokens: int = 4096,
        timeout_s: float = 60.0,
    ) -> AsyncGenerator[StreamChunk, None]:
        """Stream response with immediate failover if connection fails before first chunk."""
        candidates = [(primary_provider, primary_model)]
        if fallback_chain:
            candidates.extend(fallback_chain)

        for prov_name, mod_name in candidates:
            if not self.is_model_available(prov_name, mod_name):
                continue

            adapter = self.get(prov_name)
            if not adapter:
                continue

            yielded_any = False
            try:
                async for chunk in adapter.stream(
                    model=mod_name,
                    messages=messages,
                    tools=tools,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    timeout_s=timeout_s,
                ):
                    yielded_any = True
                    yield chunk
                return
            except Exception as exc:
                if isinstance(exc, ModelProviderError):
                    if exc.category in (
                        ErrorCategory.AUTHENTICATION,
                        ErrorCategory.QUOTA_EXHAUSTED,
                        ErrorCategory.RATE_LIMIT,
                    ):
                        if exc.cooldown_seconds > 0:
                            self.set_cooldown(prov_name, exc.cooldown_seconds)
                    else:
                        self.set_model_cooldown(prov_name, mod_name, max(exc.cooldown_seconds, 30.0))
                # If we already sent chunks to client, we cannot cleanly switch providers mid-stream
                if yielded_any:
                    raise
                logger.warning("Stream failed on %s before chunks. Trying next candidate...", prov_name)


# Singleton instance
_GLOBAL_REGISTRY: ProviderRegistry | None = None


def get_provider_registry() -> ProviderRegistry:
    global _GLOBAL_REGISTRY
    if _GLOBAL_REGISTRY is None:
        _GLOBAL_REGISTRY = ProviderRegistry()
    return _GLOBAL_REGISTRY
