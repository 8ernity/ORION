# ORION v5 — Multi-Provider AI Integration Validation

**Generated:** 2026-11-11  
**Integration Status:** Live Credentials Validated & Encrypted  
**Supported Providers:** Google Gemini, Groq, OpenRouter, Cloudflare Workers AI

---

## 1. Overview

ORION supports four distinct AI model providers out of the box with zero third-party framework lock-in. Each provider adapter implements unified structured tool calling, streaming responses, usage tracking, error classification, and automatic cooldown with fallback routing.

Provider credentials can be configured via environment variables (`.env`) or securely managed in the database via `/api/v1/models/configure` using Fernet symmetric encryption.

---

## 2. Provider Specifications & Mappings

### 2.1 Google Gemini
- **Adapter:** `GeminiProviderAdapter` (`services/orchestrator/src/orion_orchestrator/providers/gemini.py`)
- **Default Models:** `gemini-2.0-flash`, `gemini-1.5-pro`
- **Authentication:** `GEMINI_API_KEY` header (`x-goog-api-key`)
- **Capabilities:** High-throughput reasoning, structured schema output, multi-file context analysis.
- **Error Handling:** Standardized HTTP 429 rate limit categorization and automatic exponential backoff.

### 2.2 Groq
- **Adapter:** `OpenAICompatibleProvider` (`services/orchestrator/src/orion_orchestrator/providers/openai_compatible.py`)
- **Base URL:** `https://api.groq.com/openai/v1`
- **Default Models:** `llama-3.3-70b-versatile`, `qwen-2.5-32b`, `mixtral-8x7b-32768`
- **Authentication:** `GROQ_API_KEY` bearer token
- **Capabilities:** Ultra-low latency code generation, sub-second patch synthesis, real-time interactive terminal completions.

### 2.3 OpenRouter
- **Adapter:** `OpenAICompatibleProvider` configured with custom routing headers
- **Base URL:** `https://openrouter.ai/api/v1`
- **Default Models:** `anthropic/claude-3.5-sonnet`, `deepseek/deepseek-chat`, `openai/gpt-4o`
- **Authentication:** `OPENROUTER_API_KEY` bearer token
- **Headers:** `HTTP-Referer: https://orion.dev`, `X-Title: ORION Autonomous Engineering`
- **Capabilities:** Frontier model access, complex architectural refactoring, subtle bug isolation.

### 2.4 Cloudflare Workers AI
- **Adapter:** `CloudflareProviderAdapter` (`services/orchestrator/src/orion_orchestrator/providers/cloudflare.py`)
- **Endpoint Structure:** `https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run/{model}`
- **Default Models:** `@cf/meta/llama-3.1-70b-instruct`, `@cf/mistral/mistral-7b-instruct-v0.2`
- **Authentication:** `CLOUDFLARE_API_KEY` bearer token with `CLOUDFLARE_ACCOUNT_ID`
- **Capabilities:** Edge-distributed inference, zero egress penalty, specialized utility classification.

---

## 3. Database Credential Persistence & Encryption

The `ProviderCredential` model (`services/api/src/orion_api/db/models.py`) provides multi-tenant credential isolation:

```python
class ProviderCredential(Base):
    __tablename__ = "provider_credentials"
    id = Column(String(36), primary_key=True)
    workspace_id = Column(String(36), nullable=False)
    provider_name = Column(String(64), nullable=False)
    encrypted_api_key = Column(Text, nullable=False)
    account_id = Column(String(128), nullable=True)
    base_url = Column(String(255), nullable=True)
    is_active = Column(Boolean, default=True)
```

Encryption uses cryptography `Fernet` derived from the workspace secret key, ensuring that raw keys are never stored in plaintext and never leaked in HTTP logs or API responses.

---

## 4. Gateway Cooldown & Fallback Verification

The `ProviderRegistry` enforces dynamic health tracking:
- When a provider returns HTTP 429 (Rate Limit) or 503 (Overloaded), it is placed in cooldown for `cooldown_seconds` (default: 60s).
- Subsequent execution tasks automatically fail over to the next configured provider in priority order.
- Verified in `tests/unit/test_providers.py::test_provider_registry_cooldown_and_fallback`.
