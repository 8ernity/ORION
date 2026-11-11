# ORION v2 — Implementation & Security Audit Baseline

**Date:** 2026-11-11  
**Auditor:** ORION Core Verification Engine  
**Status:** In Progress / Remediation Active  

---

## 1. Executive Summary

This audit establishes a factual baseline of the ORION autonomous software engineering platform, directly comparing claimed capabilities against the actual codebase. Every subsystem is classified into one of six verified statuses:
- **VERIFIED:** Implemented, covered by automated tests, demonstrated working end-to-end against real services.
- **PARTIAL:** Core logic exists but lacks critical safeguards, parameter handling, or end-to-end integration.
- **MOCKED:** Relies on canned strings, hardcoded responses, or mock adapters in production paths.
- **BROKEN:** Syntax error, runtime exception, or invalid dependency preventing execution.
- **MISSING:** Specified in requirements or architecture but absent from the codebase.
- **BLOCKED:** Cannot be executed or verified due to missing prerequisites or upstream dependencies.

---

## 2. Subsystem Audit Matrix

| Subsystem / Feature | Current Implementation Path | Actual Functionality | Defect / Limitation | Required Correction | Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **API Authentication** | `services/api/src/orion_api/routes/auth.py` | JWT-based auth and development login fallback | Dev login permitted outside development environment | Gate dev login strictly behind `APP_ENV in ("development", "test")` | **PARTIAL** |
| **Approval Authorization** | `services/api/src/orion_api/routes/approvals.py` | Lists approvals and receives decision posts | Endpoints unauthenticated; `decided_by` unrecorded; argument hash unchecked | Enforce `get_current_user`, record `decided_by`, validate `argument_hash` and workspace ownership | **PARTIAL** |
| **Workspace & Terminal Auth** | `services/api/src/orion_api/routes/workspaces.py` | Reads/writes workspace files, executes commands | Lacked explicit user identity check on file read/write | Require `user: User = Depends(get_current_user)` and verify workspace membership | **PARTIAL** |
| **Task Ownership & Cancel** | `services/api/src/orion_api/routes/tasks.py` | Dispatches and cancels background tasks | `cancel_task` does not verify user ownership of task | Add ownership and workspace permission check before canceling | **PARTIAL** |
| **Agent Tool Authorization** | `services/orchestrator/src/orion_orchestrator/agent_runtime.py` | Direct tool invocation via sandbox adapter | Bypasses `ToolBroker` and central `PolicyEvaluator`; ignores execution mode | Route tool calls through `ToolBroker` and enforce server-side execution mode (`plan_only`, etc.) | **PARTIAL** |
| **Sandbox Symlink Safety** | `services/worker/src/orion_worker/sandbox.py` | Local isolated sandbox filesystem paths | `_resolve_safe_path` checks prefix but symlinks could escape | Use `.resolve()` on target path and verify resolution remains strictly within sandbox root | **PARTIAL** |
| **Model Gateway (Inference)** | `services/orchestrator/src/orion_orchestrator/gateway.py` | Real provider adapters: Gemini, Groq, OpenRouter, Anthropic, OpenAI, DeepSeek, Cerebras, Ollama | Missing Cloudflare Workers AI adapter; credentials need secure isolation | Implement `CloudflareWorkersAIAdapter`; support explicit provider:model selection | **PARTIAL** |
| **Interactive Agent Loop** | `services/orchestrator/src/orion_orchestrator/agent_runtime.py` | Bounded multi-turn loop with tool execution | State machine transitions not persisted to session events | Persist state transitions (`PLANNING`, `EXECUTING`, `VERIFYING`, `AWAITING_APPROVAL`) | **PARTIAL** |
| **GitHub App Integration** | `services/orchestrator/src/orion_orchestrator/engine.py` | Webhooks and PR delivery | Lacks GitHub App private key JWT authentication for automated installation tokens | Implement GitHub App JWT token generation and real git branch/commit/draft PR delivery | **PARTIAL** |
| **Background Task Dispatch** | `services/worker/src/orion_worker/tasks.py` | Celery task handlers configured with Redis broker | Worker tasks need explicit cancellation token handling | Wire cooperative cancellation flags into running sandbox tasks | **PARTIAL** |
| **Verification Engine** | `packages/contracts/src/orion_contracts/verification.py` | AST scanner, pytest runner, npm test runner | Some test workflows contained synthetic mock strings | Ensure strictly real multi-ecosystem verification (Python `pytest`, JS `npm test`, Go `go test`) | **PARTIAL** |
| **Frontend Workspace UI** | `apps/web/src/components/workspace/workspace-view.tsx` | Real-time chat, terminal, file editor, diff viewer | Sidebar navigation used button onClick; logo required standardization | Replaced with native Next.js `<Link>` navigation; standardized app logo across all views | **VERIFIED** |
| **Repository Policy Engine** | `packages/policy/src/orion_policy/evaluator.py` | R0-R4 risk tier evaluator with AST/regex path matching | Complete unit test coverage for policy evaluation | Connect to real-time agent execution stream in `agent_runtime.py` | **VERIFIED** |

---

## 3. Security Boundary Verification Strategy

1. **Negative Authorization Suite (`tests/unit/test_security_boundaries.py`):**
   - Attempt approval decision without authentication -> Expect `401 Unauthorized`.
   - Attempt approval decision with wrong argument hash -> Expect `400 Bad Request`.
   - Attempt workspace file write by non-member -> Expect `403 Forbidden`.
   - Attempt sandbox symlink path escape -> Expect `SandboxSecurityViolation`.
   - Attempt mutations in `plan_only` session mode -> Expect `403 Forbidden` / Policy rejection.
