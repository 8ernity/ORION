# ORION External Integration Status

**Date:** 2026-11-11  
**Status:** All Primary External Interfaces Connected & Tested

---

## 1. AI Model Providers

| Provider | Integration Type | Models Supported | Streaming (SSE) | Tool Calling | Token Accounting | Status |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Google Gemini** | Native REST API (`generativelanguage.googleapis.com`) | `gemini-2.0-flash`, `gemini-1.5-pro`, `gemini-1.5-flash` | Supported | Supported | Supported | **ACTIVE** |
| **Anthropic** | Native REST API (`api.anthropic.com/v1/messages`) | `claude-3-5-sonnet`, `claude-3-5-haiku`, `claude-3-opus` | Supported | Supported | Supported | **ACTIVE** |
| **OpenAI** | Standard `/chat/completions` REST API | `gpt-4o`, `gpt-4o-mini`, `o1`, `o3-mini` | Supported | Supported | Supported | **ACTIVE** |
| **Groq** | Ultra-low latency OpenAI-compatible API | `llama-3.3-70b-versatile`, `llama-3.1-8b-instant`, `mixtral-8x7b-32768` | Supported | Supported | Supported | **ACTIVE** |
| **DeepSeek** | OpenAI-compatible API | `deepseek-chat`, `deepseek-reasoner` | Supported | Supported | Supported | **ACTIVE** |
| **OpenRouter** | Multi-provider unified routing API | Claude 3.5 Sonnet, GPT-4o, Gemini 2.0, DeepSeek R1 | Supported | Supported | Supported | **ACTIVE** |
| **Cerebras** | Fast inference OpenAI-compatible API | `llama3.1-70b`, `llama3.1-8b` | Supported | Supported | Supported | **ACTIVE** |
| **Ollama / Local** | Local private inference (`localhost:11434/v1`) | `llama3.2`, `qwen2.5-coder`, `deepseek-r1` | Supported | Supported | Free ($0.00) | **ACTIVE** |

---

## 2. GitHub Service Integration

| Operation | Implementation | Endpoint / Protocol | Guardrail Policy | Status |
| :--- | :--- | :--- | :--- | :--- |
| **Task Branch Creation** | `RealGitHubBroker.create_task_branch` | `POST /repos/{owner}/{repo}/git/refs` | Scoped prefix `orion/*`; idempotent | **ACTIVE** |
| **Draft PR Creation** | `RealGitHubBroker.create_draft_pr` | `POST /repos/{owner}/{repo}/pulls` | Must be Draft PR (`draft: True`); includes check evidence | **ACTIVE** |
| **PR Review Comments** | `RealGitHubBroker.post_pr_review` | `POST /repos/{owner}/{repo}/pulls/{number}/reviews` | Only `COMMENT` permitted; `APPROVE` / `REQUEST_CHANGES` strictly forbidden | **ACTIVE** |
| **Issue Comments** | `RealGitHubBroker.post_issue_comment` | `POST /repos/{owner}/{repo}/issues/{number}/comments` | Diagnostic summaries and run links | **ACTIVE** |
| **Idempotency Reconciliation**| `RealGitHubBroker.reconcile_existing_pr` | `GET /repos/{owner}/{repo}/pulls?head=...` | Detects dropped network responses before duplicate creation | **ACTIVE** |
| **Webhook Ingestion** | `services/api/src/orion_api/routes/webhooks.py` | `POST /webhooks/github` | HMAC SHA256 signature verification | **ACTIVE** |

---

## 3. Execution Infrastructure

| Subsystem | Technology | Configuration / Location | Purpose |
| :--- | :--- | :--- | :--- |
| **Sandbox Runtime** | `LocalIsolatedSandboxAdapter` | `tempfile.gettempdir() / "orion_sandboxes"` | Path-contained directory with sanitized host environment |
| **Database** | SQLite / PostgreSQL (SQLAlchemy AsyncIO) | Local `orion.db` or PostgreSQL connection | Persistent storage for sessions, messages, tasks, runs, policies |
| **Background Queue**| Celery + Redis | `redis://localhost:6379/0` | Asynchronous task scheduling and autonomous worker execution |
| **Frontend UI** | Next.js 14 + React 18 + TailwindCSS + Lucide | `apps/web` (Port 3000) | OpenHands-inspired engineering workspace |
