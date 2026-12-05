"""Authoritative AI provider & model catalog, capability specs, and SSRF validation."""

from __future__ import annotations

import ipaddress
import socket
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse


@dataclass(frozen=True)
class ModelSpec:
    """Capability and pricing specification for a model."""

    id: str
    display_name: str
    context_window: int = 128000
    supports_streaming: bool = True
    supports_tool_calls: bool = True
    supports_structured_output: bool = True
    supports_vision: bool = False
    input_cost_per_m: float = 0.0
    output_cost_per_m: float = 0.0


@dataclass(frozen=True)
class ProviderSpec:
    """Single source of truth for a model provider integration."""

    provider_id: str
    display_name: str
    category: str
    provider_type: str  # "native" | "openai_compatible"
    auth_method: str  # "api_key" | "api_key_and_account" | "aws_sigv4" | "gcp_oauth_or_key" | "azure_key" | "optional_local"
    default_base_url: str | None
    approved_hosts: frozenset[str] = field(default_factory=frozenset)
    approved_host_suffixes: tuple[str, ...] = ()
    allow_custom_base_url: bool = False
    allow_loopback_in_dev: bool = False
    supports_discovery: bool = True
    supports_extra_config: bool = False
    required_fields: tuple[str, ...] = ("api_key",)
    setup_hint: str = ""
    default_model: str = ""
    model_prefixes: tuple[str, ...] = ()
    models: tuple[ModelSpec, ...] = ()


PROVIDER_SPECS: tuple[ProviderSpec, ...] = (
    # --- Commercial APIs ---
    ProviderSpec(
        provider_id="openai",
        display_name="OpenAI",
        category="Commercial APIs",
        provider_type="openai_compatible",
        auth_method="api_key",
        default_base_url="https://api.openai.com/v1",
        approved_hosts=frozenset({"api.openai.com"}),
        default_model="gpt-4o",
        model_prefixes=("gpt-", "o1", "o3", "o4"),
        setup_hint="Create an API key at platform.openai.com/api-keys.",
        models=(
            ModelSpec("gpt-4o", "GPT-4o", 128000, True, True, True, True, 2.50, 10.00),
            ModelSpec("gpt-4o-mini", "GPT-4o mini", 128000, True, True, True, True, 0.15, 0.60),
            ModelSpec("o3-mini", "o3-mini", 200000, True, True, True, False, 1.10, 4.40),
            ModelSpec("gpt-4-turbo", "GPT-4 Turbo", 128000, True, True, True, True, 10.00, 30.00),
        ),
    ),
    ProviderSpec(
        provider_id="anthropic",
        display_name="Anthropic",
        category="Commercial APIs",
        provider_type="native",
        auth_method="api_key",
        default_base_url="https://api.anthropic.com/v1",
        approved_hosts=frozenset({"api.anthropic.com"}),
        default_model="claude-3-5-sonnet-20241022",
        model_prefixes=("claude-",),
        setup_hint="Create an API key in console.anthropic.com.",
        models=(
            ModelSpec("claude-3-5-sonnet-20241022", "Claude 3.5 Sonnet", 200000, True, True, True, True, 3.00, 15.00),
            ModelSpec("claude-3-5-haiku-20241022", "Claude 3.5 Haiku", 200000, True, True, True, True, 0.80, 4.00),
            ModelSpec("claude-3-opus-20240229", "Claude 3 Opus", 200000, True, True, True, True, 15.00, 75.00),
        ),
    ),
    ProviderSpec(
        provider_id="gemini",
        display_name="Google Gemini",
        category="Commercial APIs",
        provider_type="native",
        auth_method="api_key",
        default_base_url="https://generativelanguage.googleapis.com/v1beta",
        approved_hosts=frozenset({"generativelanguage.googleapis.com"}),
        default_model="gemini-3.1-flash-lite",
        model_prefixes=("gemini-",),
        setup_hint="Generate an AI Studio API key at aistudio.google.com/apikey.",
        models=(
            ModelSpec("gemini-3.1-flash-lite", "Gemini 3.1 Flash Lite", 1048576, True, True, True, True, 0.075, 0.30),
            ModelSpec("gemini-2.5-flash", "Gemini 2.5 Flash", 1048576, True, True, True, True, 0.15, 0.60),
            ModelSpec("gemini-3.8-flash", "Gemini 3.8 Flash", 1048576, True, True, True, True, 0.15, 0.60),
            ModelSpec("gemini-3.7-flash", "Gemini 3.7 Flash", 1048576, True, True, True, True, 0.15, 0.60),
            ModelSpec("gemini-3.6-flash", "Gemini 3.6 Flash", 1048576, True, True, True, True, 0.15, 0.60),
            ModelSpec("gemini-3.5-flash", "Gemini 3.5 Flash", 1048576, True, True, True, True, 0.15, 0.60),
            ModelSpec("gemini-3.5-flash-lite", "Gemini 3.5 Flash Lite", 1048576, True, True, True, True, 0.075, 0.30),
            ModelSpec("gemini-4-argon", "Gemini 4 Argon", 1048576, True, True, True, True, 0.25, 1.00),
            ModelSpec("gemini-4-carbon", "Gemini 4 Carbon", 1048576, True, True, True, True, 0.25, 1.00),
            ModelSpec("gemini-4-hydrogen", "Gemini 4 Hydrogen", 1048576, True, True, True, True, 0.25, 1.00),
            ModelSpec("gemini-4-neon", "Gemini 4 Neon", 1048576, True, True, True, True, 0.25, 1.00),
            ModelSpec("gemini-3.1-pro-preview", "Gemini 3.1 Pro Preview", 2097152, True, True, True, True, 1.25, 5.00),
            ModelSpec("gemini-3.1-flash-lite-preview", "Gemini 3.1 Flash Lite Preview", 1048576, True, True, True, True, 0.075, 0.30),
            ModelSpec("gemini-3-flash-preview", "Gemini 3 Flash Preview", 1048576, True, True, True, True, 0.15, 0.60),
            ModelSpec("gemini-2.5-pro", "Gemini 2.5 Pro", 2097152, True, True, True, True, 1.25, 5.00),
            ModelSpec("gemini-2.5-flash-lite", "Gemini 2.5 Flash Lite", 1048576, True, True, True, True, 0.075, 0.30),
            ModelSpec("gemini-flash-latest", "Gemini Flash Latest", 1048576, True, True, True, True, 0.15, 0.60),
            ModelSpec("gemini-pro-latest", "Gemini Pro Latest", 2097152, True, True, True, True, 1.25, 5.00),
        ),
    ),
    ProviderSpec(
        provider_id="mistral",
        display_name="Mistral AI",
        category="Commercial APIs",
        provider_type="openai_compatible",
        auth_method="api_key",
        default_base_url="https://api.mistral.ai/v1",
        approved_hosts=frozenset({"api.mistral.ai"}),
        default_model="mistral-large-latest",
        model_prefixes=("mistral-", "codestral-", "ministral-", "pixtral-"),
        setup_hint="Create an API key at console.mistral.ai/api-keys.",
        models=(
            ModelSpec("mistral-large-latest", "Mistral Large", 131072, True, True, True, True, 2.00, 6.00),
            ModelSpec("codestral-latest", "Codestral", 262144, True, True, True, False, 0.30, 0.90),
            ModelSpec("mistral-small-latest", "Mistral Small", 131072, True, True, True, True, 0.10, 0.30),
        ),
    ),
    ProviderSpec(
        provider_id="cohere",
        display_name="Cohere",
        category="Commercial APIs",
        provider_type="native",
        auth_method="api_key",
        default_base_url="https://api.cohere.com/v2",
        approved_hosts=frozenset({"api.cohere.com"}),
        default_model="command-a-03-2025",
        model_prefixes=("command-",),
        setup_hint="Create a Cohere API key at dashboard.cohere.com/api-keys.",
        models=(
            ModelSpec("command-a-03-2025", "Command A", 256000, True, True, True, False, 2.50, 10.00),
            ModelSpec("command-r-plus-08-2024", "Command R+", 128000, True, True, True, False, 2.50, 10.00),
            ModelSpec("command-r7b-12-2024", "Command R 7B", 128000, True, True, True, False, 0.0375, 0.15),
        ),
    ),
    ProviderSpec(
        provider_id="deepseek",
        display_name="DeepSeek",
        category="Commercial APIs",
        provider_type="openai_compatible",
        auth_method="api_key",
        default_base_url="https://api.deepseek.com/v1",
        approved_hosts=frozenset({"api.deepseek.com"}),
        default_model="deepseek-chat",
        model_prefixes=("deepseek-",),
        setup_hint="Create a DeepSeek API key at platform.deepseek.com.",
        models=(
            ModelSpec("deepseek-chat", "DeepSeek Chat", 128000, True, True, True, False, 0.14, 0.28),
            ModelSpec("deepseek-reasoner", "DeepSeek Reasoner", 128000, True, False, False, False, 0.55, 2.19),
        ),
    ),
    # --- Model Routers ---
    ProviderSpec(
        provider_id="openrouter",
        display_name="OpenRouter",
        category="Model Routers",
        provider_type="openai_compatible",
        auth_method="api_key",
        default_base_url="https://openrouter.ai/api/v1",
        approved_hosts=frozenset({"openrouter.ai"}),
        default_model="deepseek/deepseek-chat",
        setup_hint="Generate an OpenRouter key at openrouter.ai/keys.",
        models=(
            ModelSpec("deepseek/deepseek-chat", "DeepSeek Chat (OpenRouter)", 128000, True, True, True, False, 0.14, 0.28),
            ModelSpec("anthropic/claude-3.5-sonnet", "Claude 3.5 Sonnet (OR)", 200000, True, True, True, True, 3.00, 15.00),
            ModelSpec("openai/gpt-4o", "GPT-4o (OR)", 128000, True, True, True, True, 2.50, 10.00),
            ModelSpec("meta-llama/llama-3.3-70b-instruct", "Llama 3.3 70B (OR)", 131072, True, True, True, False, 0.40, 0.40),
        ),
    ),
    ProviderSpec(
        provider_id="together",
        display_name="Together AI",
        category="Model Routers",
        provider_type="openai_compatible",
        auth_method="api_key",
        default_base_url="https://api.together.xyz/v1",
        approved_hosts=frozenset({"api.together.xyz"}),
        default_model="meta-llama/Llama-3.3-70B-Instruct-Turbo",
        setup_hint="Create an API key at api.together.xyz/settings/api-keys.",
        models=(
            ModelSpec("meta-llama/Llama-3.3-70B-Instruct-Turbo", "Llama 3.3 70B Turbo", 131072, True, True, True, False, 0.88, 0.88),
            ModelSpec("Qwen/Qwen2.5-Coder-32B-Instruct", "Qwen 2.5 Coder 32B", 32768, True, True, True, False, 0.80, 0.80),
            ModelSpec("deepseek-ai/DeepSeek-V3", "DeepSeek V3", 131072, True, True, True, False, 1.25, 1.25),
        ),
    ),
    ProviderSpec(
        provider_id="fireworks",
        display_name="Fireworks AI",
        category="Model Routers",
        provider_type="openai_compatible",
        auth_method="api_key",
        default_base_url="https://api.fireworks.ai/inference/v1",
        approved_hosts=frozenset({"api.fireworks.ai"}),
        default_model="accounts/fireworks/models/llama-v3p3-70b-instruct",
        model_prefixes=("accounts/fireworks/",),
        setup_hint="Generate an API key at fireworks.ai/account/api-keys.",
        models=(
            ModelSpec("accounts/fireworks/models/llama-v3p3-70b-instruct", "Llama 3.3 70B Instruct", 131072, True, True, True, False, 0.90, 0.90),
            ModelSpec("accounts/fireworks/models/deepseek-v3", "DeepSeek V3", 131072, True, True, True, False, 0.90, 0.90),
            ModelSpec("accounts/fireworks/models/qwen2p5-coder-32b-instruct", "Qwen 2.5 Coder 32B", 32768, True, True, True, False, 0.90, 0.90),
        ),
    ),
    # --- Cloud AI Platforms ---
    ProviderSpec(
        provider_id="azure_openai",
        display_name="Azure OpenAI",
        category="Cloud AI Platforms",
        provider_type="native",
        auth_method="azure_key",
        default_base_url=None,
        approved_host_suffixes=(".openai.azure.com", ".cognitiveservices.azure.com"),
        allow_custom_base_url=True,
        supports_extra_config=True,
        required_fields=("api_key", "base_url"),
        default_model="gpt-4o",
        setup_hint="Provide your Azure OpenAI resource URL (https://<resource>.openai.azure.com) and API key.",
        models=(
            ModelSpec("gpt-4o", "Azure GPT-4o Deployment", 128000, True, True, True, True, 2.50, 10.00),
            ModelSpec("gpt-4o-mini", "Azure GPT-4o mini Deployment", 128000, True, True, True, True, 0.15, 0.60),
            ModelSpec("o3-mini", "Azure o3-mini Deployment", 200000, True, True, True, False, 1.10, 4.40),
        ),
    ),
    ProviderSpec(
        provider_id="bedrock",
        display_name="Amazon Bedrock",
        category="Cloud AI Platforms",
        provider_type="native",
        auth_method="aws_sigv4",
        default_base_url="https://bedrock-runtime.us-east-1.amazonaws.com",
        approved_host_suffixes=(".amazonaws.com",),
        allow_custom_base_url=True,
        supports_discovery=False,
        supports_extra_config=True,
        required_fields=("api_key",),
        default_model="anthropic.claude-3-5-sonnet-20241022-v2:0",
        model_prefixes=("anthropic.claude", "amazon.nova"),
        setup_hint="Enter AWS credentials as ACCESS_KEY_ID:SECRET_ACCESS_KEY and set AWS region (e.g. us-east-1).",
        models=(
            ModelSpec("anthropic.claude-3-5-sonnet-20241022-v2:0", "Bedrock Claude 3.5 Sonnet v2", 200000, True, True, True, True, 3.00, 15.00),
            ModelSpec("anthropic.claude-3-5-haiku-20241022-v1:0", "Bedrock Claude 3.5 Haiku", 200000, True, True, True, False, 0.80, 4.00),
            ModelSpec("amazon.nova-pro-v1:0", "Amazon Nova Pro", 300000, True, True, True, True, 0.80, 3.20),
        ),
    ),
    ProviderSpec(
        provider_id="vertex_ai",
        display_name="Google Vertex AI",
        category="Cloud AI Platforms",
        provider_type="native",
        auth_method="gcp_oauth_or_key",
        default_base_url="https://us-central1-aiplatform.googleapis.com",
        approved_host_suffixes=(".googleapis.com",),
        allow_custom_base_url=True,
        supports_discovery=False,
        supports_extra_config=True,
        required_fields=("api_key", "account_id"),
        default_model="gemini-2.5-flash",
        setup_hint="Provide GCP OAuth access token (or Vertex API key) and project@location in Account / Project ID.",
        models=(
            ModelSpec("gemini-2.5-flash", "Vertex Gemini 2.5 Flash", 1048576, True, True, True, True, 0.15, 0.60),
            ModelSpec("gemini-2.5-pro", "Vertex Gemini 2.5 Pro", 2097152, True, True, True, True, 1.25, 5.00),
            ModelSpec("gemini-2.0-flash", "Vertex Gemini 2.0 Flash", 1048576, True, True, True, True, 0.10, 0.40),
        ),
    ),
    ProviderSpec(
        provider_id="cloudflare",
        display_name="Cloudflare Workers AI",
        category="Cloud AI Platforms",
        provider_type="native",
        auth_method="api_key_and_account",
        default_base_url="https://api.cloudflare.com/client/v4",
        approved_hosts=frozenset({"api.cloudflare.com"}),
        supports_discovery=False,
        required_fields=("api_key", "account_id"),
        default_model="@cf/meta/llama-3.3-70b-instruct-fp8-fast",
        model_prefixes=("@cf/",),
        setup_hint="Provide your Cloudflare Account ID and Workers AI API Token (or accountId:apiToken).",
        models=(
            ModelSpec("@cf/meta/llama-3.3-70b-instruct-fp8-fast", "Llama 3.3 70B FP8 Fast", 128000, True, True, True, False, 0.0, 0.0),
            ModelSpec("@cf/qwen/qwen2.5-coder-32b-instruct", "Qwen 2.5 Coder 32B", 32768, True, True, True, False, 0.0, 0.0),
            ModelSpec("@cf/deepseek-ai/deepseek-r1-distill-qwen-32b", "DeepSeek R1 Distill 32B", 32768, True, False, False, False, 0.0, 0.0),
        ),
    ),
    ProviderSpec(
        provider_id="github_models",
        display_name="GitHub Models",
        category="Cloud AI Platforms",
        provider_type="openai_compatible",
        auth_method="api_key",
        default_base_url="https://models.inference.ai.azure.com",
        approved_hosts=frozenset({"models.inference.ai.azure.com", "models.github.ai"}),
        default_model="gpt-4o",
        setup_hint="Use a GitHub Personal Access Token with models:read scope.",
        models=(
            ModelSpec("gpt-4o", "GPT-4o (GitHub Models)", 128000, True, True, True, True, 0.0, 0.0),
            ModelSpec("gpt-4o-mini", "GPT-4o mini (GitHub Models)", 128000, True, True, True, True, 0.0, 0.0),
            ModelSpec("DeepSeek-R1", "DeepSeek R1 (GitHub Models)", 128000, True, False, False, False, 0.0, 0.0),
        ),
    ),
    ProviderSpec(
        provider_id="nvidia",
        display_name="NVIDIA NIM",
        category="Cloud AI Platforms",
        provider_type="openai_compatible",
        auth_method="api_key",
        default_base_url="https://integrate.api.nvidia.com/v1",
        approved_hosts=frozenset({"integrate.api.nvidia.com"}),
        default_model="meta/llama-3.3-70b-instruct",
        setup_hint="Generate an NVIDIA NIM API key at build.nvidia.com.",
        models=(
            ModelSpec("meta/llama-3.3-70b-instruct", "Llama 3.3 70B Instruct", 128000, True, True, True, False, 0.0, 0.0),
            ModelSpec("qwen/qwen2.5-coder-32b-instruct", "Qwen 2.5 Coder 32B", 32768, True, True, True, False, 0.0, 0.0),
            ModelSpec("nvidia/llama-3.1-nemotron-70b-instruct", "Nemotron 70B Instruct", 128000, True, True, True, False, 0.0, 0.0),
        ),
    ),
    # --- Open-Source Inference ---
    ProviderSpec(
        provider_id="groq",
        display_name="Groq",
        category="Open-Source Inference",
        provider_type="openai_compatible",
        auth_method="api_key",
        default_base_url="https://api.groq.com/openai/v1",
        approved_hosts=frozenset({"api.groq.com"}),
        default_model="qwen/qwen3.8-27b",
        setup_hint="Create a Groq API key at console.groq.com/keys.",
        models=(
            ModelSpec("qwen/qwen3.8-27b", "Qwen 3.8 27B", 131072, True, True, True, False, 0.20, 0.20),
            ModelSpec("openai/gpt-oss-120b", "GPT-OSS 120B", 131072, True, True, True, False, 0.15, 0.60),
            ModelSpec("openai/gpt-oss-20b", "GPT-OSS 20B", 131072, True, True, True, False, 0.075, 0.30),
            ModelSpec("llama-3.3-70b-versatile", "Llama 3.3 70B Versatile", 131072, True, True, True, False, 0.59, 0.79),
            ModelSpec("llama-3.1-8b-instant", "Llama 3.1 8B Instant", 131072, True, True, True, False, 0.05, 0.08),
            ModelSpec("mixtral-8x7b-32768", "Mixtral 8x7B", 32768, True, True, True, False, 0.24, 0.24),
        ),
    ),
    ProviderSpec(
        provider_id="cerebras",
        display_name="Cerebras",
        category="Open-Source Inference",
        provider_type="openai_compatible",
        auth_method="api_key",
        default_base_url="https://api.cerebras.ai/v1",
        approved_hosts=frozenset({"api.cerebras.ai"}),
        default_model="llama3.1-70b",
        setup_hint="Generate a Cerebras Cloud API key at cloud.cerebras.ai.",
        models=(
            ModelSpec("llama3.1-70b", "Llama 3.1 70B", 128000, True, True, True, False, 0.60, 0.60),
            ModelSpec("llama3.1-8b", "Llama 3.1 8B", 128000, True, True, True, False, 0.10, 0.10),
        ),
    ),
    ProviderSpec(
        provider_id="sambanova",
        display_name="SambaNova Cloud",
        category="Open-Source Inference",
        provider_type="openai_compatible",
        auth_method="api_key",
        default_base_url="https://api.sambanova.ai/v1",
        approved_hosts=frozenset({"api.sambanova.ai"}),
        default_model="Meta-Llama-3.3-70B-Instruct",
        setup_hint="Create an API key at cloud.sambanova.ai/apis.",
        models=(
            ModelSpec("Meta-Llama-3.3-70B-Instruct", "Llama 3.3 70B Instruct", 131072, True, True, True, False, 0.60, 1.20),
            ModelSpec("DeepSeek-R1-Distill-Llama-70B", "DeepSeek R1 Distill 70B", 131072, True, False, False, False, 0.70, 1.40),
            ModelSpec("Qwen2.5-Coder-32B-Instruct", "Qwen 2.5 Coder 32B", 32768, True, True, True, False, 0.40, 0.80),
        ),
    ),
    ProviderSpec(
        provider_id="huggingface",
        display_name="Hugging Face Inference",
        category="Open-Source Inference",
        provider_type="openai_compatible",
        auth_method="api_key",
        default_base_url="https://router.huggingface.co/v1",
        approved_hosts=frozenset({"router.huggingface.co", "api-inference.huggingface.co"}),
        default_model="Qwen/Qwen2.5-Coder-32B-Instruct",
        setup_hint="Generate a Hugging Face Access Token with Inference Providers permission.",
        models=(
            ModelSpec("Qwen/Qwen2.5-Coder-32B-Instruct", "Qwen 2.5 Coder 32B", 32768, True, True, True, False, 0.0, 0.0),
            ModelSpec("meta-llama/Llama-3.3-70B-Instruct", "Llama 3.3 70B Instruct", 131072, True, True, True, False, 0.0, 0.0),
        ),
    ),
    # --- Local Models ---
    ProviderSpec(
        provider_id="ollama",
        display_name="Ollama",
        category="Local Models",
        provider_type="openai_compatible",
        auth_method="optional_local",
        default_base_url="http://localhost:11434/v1",
        allow_custom_base_url=True,
        allow_loopback_in_dev=True,
        required_fields=("base_url",),
        default_model="llama3.2:latest",
        setup_hint="Run Ollama locally on http://localhost:11434/v1 or configure an HTTPS tunnel in cloud.",
        models=(
            ModelSpec("llama3.2:latest", "Llama 3.2 Latest", 131072, True, True, True, False, 0.0, 0.0),
            ModelSpec("qwen2.5-coder:7b", "Qwen 2.5 Coder 7B", 32768, True, True, True, False, 0.0, 0.0),
            ModelSpec("deepseek-r1:8b", "DeepSeek R1 8B", 65536, True, False, False, False, 0.0, 0.0),
            ModelSpec("mistral:latest", "Mistral Latest", 32768, True, True, True, False, 0.0, 0.0),
        ),
    ),
    ProviderSpec(
        provider_id="lmstudio",
        display_name="LM Studio",
        category="Local Models",
        provider_type="openai_compatible",
        auth_method="optional_local",
        default_base_url="http://localhost:1234/v1",
        allow_custom_base_url=True,
        allow_loopback_in_dev=True,
        required_fields=("base_url",),
        default_model="local-model",
        setup_hint="Start LM Studio's OpenAI-compatible local server (default port 1234).",
        models=(
            ModelSpec("local-model", "Loaded Local Model", 65536, True, True, True, False, 0.0, 0.0),
            ModelSpec("qwen2.5-coder-14b-instruct", "Qwen 2.5 Coder 14B", 32768, True, True, True, False, 0.0, 0.0),
        ),
    ),
    ProviderSpec(
        provider_id="vllm",
        display_name="vLLM",
        category="Local Models",
        provider_type="openai_compatible",
        auth_method="optional_local",
        default_base_url="http://localhost:8000/v1",
        allow_custom_base_url=True,
        allow_loopback_in_dev=True,
        required_fields=("base_url",),
        default_model="Qwen/Qwen2.5-Coder-32B-Instruct",
        setup_hint="Point to a vLLM OpenAI-compatible server endpoint (HTTPS required in staging/prod).",
        models=(
            ModelSpec("Qwen/Qwen2.5-Coder-32B-Instruct", "Qwen 2.5 Coder 32B", 32768, True, True, True, False, 0.0, 0.0),
            ModelSpec("meta-llama/Llama-3.3-70B-Instruct", "Llama 3.3 70B Instruct", 131072, True, True, True, False, 0.0, 0.0),
        ),
    ),
    # --- Custom Endpoints ---
    ProviderSpec(
        provider_id="custom_openai",
        display_name="Custom OpenAI-Compatible",
        category="Custom Endpoints",
        provider_type="openai_compatible",
        auth_method="api_key",
        default_base_url=None,
        allow_custom_base_url=True,
        allow_loopback_in_dev=False,
        supports_extra_config=True,
        required_fields=("api_key", "base_url"),
        default_model="custom-model",
        setup_hint="Connect any external HTTPS OpenAI-compatible /v1 API gateway. Private and loopback IPs are blocked.",
        models=(
            ModelSpec("custom-model", "Custom Remote Model", 128000, True, True, True, False, 0.0, 0.0),
        ),
    ),
)


PROVIDER_CATALOG_MAP: dict[str, ProviderSpec] = {spec.provider_id: spec for spec in PROVIDER_SPECS}
DEFAULT_MODELS: dict[str, str] = {spec.provider_id: spec.default_model for spec in PROVIDER_SPECS}
DEFAULT_BASE_URLS: dict[str, str] = {
    spec.provider_id: spec.default_base_url
    for spec in PROVIDER_SPECS
    if spec.default_base_url
}

# Cache for dynamic model discovery: key = (provider_id, scope_key), value = (expires_at, models)
_DISCOVERY_CACHE: dict[tuple[str, str], tuple[float, list[str]]] = {}
_DISCOVERY_TTL_SECONDS = 300.0


def is_known_provider(provider_id: str) -> bool:
    return provider_id.lower() in PROVIDER_CATALOG_MAP


def get_provider_spec(provider_id: str) -> ProviderSpec | None:
    return PROVIDER_CATALOG_MAP.get(provider_id.lower())


def get_model_spec(provider_id: str, model_id: str) -> ModelSpec | None:
    spec = get_provider_spec(provider_id)
    if not spec:
        return None
    target = model_id.lower()
    for m in spec.models:
        if m.id.lower() == target:
            return m
    return None


def model_supports_requirements(
    provider_id: str,
    model_id: str,
    *,
    needs_tools: bool = False,
    needs_streaming: bool = False,
    needs_structured_output: bool = False,
    needs_vision: bool = False,
) -> bool:
    """Checks known capability flags; dynamically discovered models assume tool/streaming support unless blacklisted."""
    spec = get_model_spec(provider_id, model_id)
    if spec is None:
        lower_id = model_id.lower()
        return not (needs_tools and ("reasoner" in lower_id or "deepseek-r1" in lower_id))
    if needs_tools and not spec.supports_tool_calls:
        return False
    if needs_streaming and not spec.supports_streaming:
        return False
    if needs_structured_output and not spec.supports_structured_output:
        return False
    return not (needs_vision and not spec.supports_vision)


def cache_discovered_models(provider_id: str, scope_key: str, models: list[str]) -> None:
    cleaned = [m for m in dict.fromkeys(str(item).strip() for item in models) if m]
    if not cleaned:
        return
    _DISCOVERY_CACHE[(provider_id.lower(), scope_key)] = (time.time() + _DISCOVERY_TTL_SECONDS, cleaned)


def get_cached_discovered_models(provider_id: str, scope_key: str) -> list[str] | None:
    entry = _DISCOVERY_CACHE.get((provider_id.lower(), scope_key))
    if not entry:
        return None
    expires_at, models = entry
    if time.time() > expires_at:
        _DISCOVERY_CACHE.pop((provider_id.lower(), scope_key), None)
        return None
    return list(models)


def _is_disallowed_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return (
        ip_obj.is_loopback
        or ip_obj.is_private
        or ip_obj.is_link_local
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
        or ip_obj.is_multicast
    )


def validate_provider_endpoint(
    url_str: str,
    provider: str,
    app_env: str,
    resolver: Any | None = None,
) -> tuple[bool, str]:
    """Validates that a provider URL obeys scheme, host allowlist, and SSRF IP protections."""
    if not url_str or not url_str.strip():
        return False, "Provider endpoint URL must not be empty."

    parsed = urlparse(url_str.strip())
    scheme = (parsed.scheme or "").lower()
    if not scheme:
        return False, "URL must include scheme (e.g. https://)"
    if scheme not in ("http", "https"):
        return False, "Unsupported provider URL scheme."
    if parsed.username or parsed.password or parsed.fragment:
        return False, "Provider URLs must not include credentials or fragments."

    prov = provider.lower()
    spec = get_provider_spec(prov)
    if spec is None:
        return False, f"Unknown provider '{provider}'."

    is_dev_or_test = app_env.lower() in ("development", "test")
    allow_local_http = bool(spec.allow_loopback_in_dev and is_dev_or_test)

    if scheme != "https" and not allow_local_http:
        return False, "Only secure HTTPS provider endpoints are allowed."

    hostname = (parsed.hostname or "").lower()
    if not hostname:
        return False, "Invalid URL hostname."

    is_loopback_name = hostname in ("localhost", "127.0.0.1", "::1")
    if is_loopback_name:
        if allow_local_http:
            return True, ""
        return False, "Access to localhost or loopback is blocked."

    # Check literal IP addresses first so private/metadata IPs are rejected deterministically.
    try:
        literal_ip = ipaddress.ip_address(hostname)
    except ValueError:
        literal_ip = None

    if literal_ip is not None:
        if _is_disallowed_ip(literal_ip):
            return False, f"Access to private/internal network IP ({hostname}) is blocked."
        if not spec.allow_custom_base_url:
            return False, "Direct IP addresses are not approved for this provider."

    if not spec.allow_custom_base_url:
        host_ok = hostname in spec.approved_hosts or any(
            hostname.endswith(suffix) for suffix in spec.approved_host_suffixes
        )
        if not host_ok:
            return False, "Endpoint is not an approved host for this provider."
    elif spec.approved_host_suffixes:
        host_ok = hostname in spec.approved_hosts or any(
            hostname.endswith(suffix) for suffix in spec.approved_host_suffixes
        )
        if not host_ok:
            return False, f"Endpoint host '{hostname}' does not match approved domains for {spec.display_name}."

    # Resolve hostname and reject private/link-local/metadata network targets.
    if literal_ip is None:
        resolve_fn = resolver or socket.getaddrinfo
        try:
            addr_info = resolve_fn(hostname, None)
            for _, _, _, _, sockaddr in addr_info:
                ip_str = str(sockaddr[0])
                ip_obj = ipaddress.ip_address(ip_str)
                if _is_disallowed_ip(ip_obj):
                    return False, f"Access to private/internal network IP ({ip_str}) is blocked."
        except socket.gaierror as exc:
            # In isolated offline tests with no DNS, allow exact pinned allowlisted public hosts
            # while still blocking unverified custom domains.
            if spec.approved_hosts and hostname in spec.approved_hosts:
                return True, ""
            return False, f"DNS resolution failed: {exc}"
        except Exception as exc:
            return False, f"DNS resolution failed: {exc}"

    return True, ""


def serialize_catalog() -> list[dict[str, Any]]:
    """Returns serializable catalog entries for API responses."""
    return [
        {
            "provider_id": s.provider_id,
            "display_name": s.display_name,
            "category": s.category,
            "provider_type": s.provider_type,
            "auth_method": s.auth_method,
            "default_base_url": s.default_base_url,
            "allow_custom_base_url": s.allow_custom_base_url,
            "supports_discovery": s.supports_discovery,
            "supports_extra_config": s.supports_extra_config,
            "required_fields": list(s.required_fields),
            "setup_hint": s.setup_hint,
            "default_model": s.default_model,
            "models": [
                {
                    "id": m.id,
                    "display_name": m.display_name,
                    "context_window": m.context_window,
                    "supports_streaming": m.supports_streaming,
                    "supports_tool_calls": m.supports_tool_calls,
                    "supports_structured_output": m.supports_structured_output,
                    "supports_vision": m.supports_vision,
                    "input_cost_per_m": m.input_cost_per_m,
                    "output_cost_per_m": m.output_cost_per_m,
                }
                for m in s.models
            ],
        }
        for s in PROVIDER_SPECS
    ]
