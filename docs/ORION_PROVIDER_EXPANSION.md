# ORION AI Model Provider Expansion

## Authoritative Provider & Model Catalog

All backend routing, SSRF checks, adapter construction, and API responses share [catalog.py](file:///D:/Projects/ORION/services/orchestrator/src/orion_orchestrator/providers/catalog.py) (`PROVIDER_SPECS`), expanding ORION from 9 providers to 23 providers across 6 categories:

| Category | Providers | Adapter Type |
| --- | --- | --- |
| Commercial APIs | OpenAI, Anthropic, Google Gemini, Mistral AI, Cohere, DeepSeek | Native (`anthropic`, `gemini`, `cohere`) & OpenAI-Compatible |
| Model Routers | OpenRouter, Together AI, Fireworks AI | OpenAI-Compatible |
| Cloud AI Platforms | Azure OpenAI, Amazon Bedrock, Google Vertex AI, Cloudflare Workers AI, GitHub Models, NVIDIA NIM | Native (`azure_openai`, `bedrock`, `vertex_ai`, `cloudflare`) & OpenAI-Compatible |
| Open-Source Inference | Groq, Cerebras, SambaNova Cloud, Hugging Face Inference | OpenAI-Compatible |
| Local Models | Ollama, LM Studio, vLLM | OpenAI-Compatible (`optional_local` in dev/test) |
| Custom Endpoints | Custom OpenAI-Compatible (`custom_openai`) | OpenAI-Compatible (`HTTPS` + SSRF DNS/IP validation) |

## Wave 2 Native Adapters

- [cohere.py](file:///D:/Projects/ORION/services/orchestrator/src/orion_orchestrator/providers/cohere.py): Cohere Chat v2 API (`/v2/chat`) + `/v1/models` discovery.
- [azure_openai.py](file:///D:/Projects/ORION/services/orchestrator/src/orion_orchestrator/providers/azure_openai.py): Azure deployment chat completions (`api-key` auth + `api-version` handling).
- [bedrock.py](file:///D:/Projects/ORION/services/orchestrator/src/orion_orchestrator/providers/bedrock.py): Amazon Bedrock Converse REST API using pure-Python AWS SigV4 signing (`hmac`/`hashlib`, requiring no `boto3` binary dependency).
- [vertex_ai.py](file:///D:/Projects/ORION/services/orchestrator/src/orion_orchestrator/providers/vertex_ai.py): Google Cloud Vertex AI Publisher Gemini REST API supporting Bearer OAuth tokens or API keys with `<project>@<location>` configuration.

## Security, Discovery & Capability Routing

- **SSRF Validation:** `validate_provider_endpoint` blocks loopback, RFC1918 private, link-local, metadata (`169.254.169.254`), multicast, and unapproved hostnames; loopback HTTP is allowed only for local model servers (`ollama`, `lmstudio`, `vllm`) when `APP_ENV` is `development` or `test`.
- **Dynamic Discovery Cache:** `POST /api/v1/models/{provider}/discover` queries live remote model endpoints (`fetch_remote_models`), caches normalized results per workspace for `300s`, and distinguishes `live`, `cache`, and `catalog` sources honestly.
- **Strict Resolution & Capability Filtering:** [agent_runtime.py](file:///D:/Projects/ORION/services/orchestrator/src/orion_orchestrator/agent_runtime.py) resolves explicit `provider:model` specs without coercing unknown vendors to OpenAI, records `provider_used`/`model_used` on `AgentTurnResult`, and [registry.py](file:///D:/Projects/ORION/services/orchestrator/src/orion_orchestrator/providers/registry.py) filters fallback candidates using `model_supports_requirements` (for example excluding non-tool reasoning models when tools are supplied).
- **Unified Settings & Integrations UI:** [ProviderCatalogSection.tsx](file:///D:/Projects/ORION/apps/web/src/components/providers/ProviderCatalogSection.tsx) and [ModelSettings.tsx](file:///D:/Projects/ORION/apps/web/src/components/settings/pages/ModelSettings.tsx) expose category filters, capability filters, dynamic discovery, custom base URL / region / account inputs, encrypted Fernet persistence, and live connection diagnostics.
