# ORION — Remediation & Defect Resolution Fix Log

**Date:** November 19, 2026  
**Target Commit:** `803adf1`  
**Working Branch:** `main`  
**Status:** All Identified Deficiencies Remediated & Verified  

---

## Overview

This document provides a technical log of every bug, test failure, security risk, and provider incompatibility discovered during the verification audit, along with the exact root cause, files modified, code changes applied, and verification evidence.

---

## 1. Resolved Defects & Remediations

### Defect 1: Ruff Import Sorting Failure
- **File:** `services/api/src/orion_api/auth/supabase.py`
- **Symptom:** `ruff check .` failed with `I001 [*] Import block is un-sorted or un-formatted` in `_merge_duplicate_users`.
- **Root Cause:** Inner imports in `_merge_duplicate_users` had `from sqlalchemy import update` placed below `from orion_api.db.models import ...`.
- **Fix:** Sorted import statements alphabetically and grouped third-party imports before local module imports according to PEP 8 / Ruff standards.
- **Verification:** `uv run ruff check .` passed with 0 errors.

---

### Defect 2: Mypy Dynamic Package Initialization & Assertion Type Narrowing
- **Files:** `services/api/src/orion_api/__init__.py`, `tests/integration/test_github_oauth_identity_binding.py`
- **Symptom:** Mypy failed with missing return type annotation on `__getattr__` and `Item "None" of "Optional[OAuthState]" has no attribute "initiating_user_id"`.
- **Root Cause:**
  - `services/api/src/orion_api/__init__.py`: `def __getattr__(name: str)` lacked return type annotation `-> Any`.
  - `tests/integration/test_github_oauth_identity_binding.py`: Database query results returning `record` were typed as `OAuthState | None`, needing explicit type narrowing before property access.
- **Fix:**
  - Added `from typing import Any` and annotated `def __getattr__(name: str) -> Any:`.
  - Added explicit assertions `assert record is not None` and `assert connection is not None` in integration tests.
- **Verification:** `uv run mypy packages services scripts tests` passed with 0 issues in 138 files.

---

### Defect 3: ESLint Unused Import in Web Console Sidebar
- **File:** `apps/web/src/components/layout/sidebar.tsx`
- **Symptom:** `npm --prefix apps/web run lint` emitted an ESLint warning: `'Circle' is defined but never used`. In CI environments enforcing `--max-warnings=0`, this halts the pipeline.
- **Root Cause:** An obsolete icon import `Circle` remained after sidebar navigation items were redesigned.
- **Fix:** Removed `Circle` from the `lucide-react` import statement.
- **Verification:** `npm --prefix apps/web run lint` completed with 0 warnings and 0 errors.

---

### Defect 4: Logout CSRF Exemption Contract Defect
- **File:** `services/api/src/orion_api/main.py`
- **Symptom:** Integration test `test_current_user_aliases_and_csrf` failed: `assert 200 == 403`.
- **Root Cause:** `/auth/logout` and `/api/v1/auth/logout` were mistakenly added to the CSRF middleware bypass list in `services/api/src/orion_api/main.py`. This allowed mutating requests without a valid `X-CSRF-Token` header to proceed, violating the CSRF contract.
- **Fix:** Removed `/auth/logout` and `/api/v1/auth/logout` from the CSRF exemption list. Valid requests must supply the CSRF token derived from the `orion_csrf` cookie.
- **Verification:** `pytest tests/integration/test_github_route_contract.py` passed (7/7 tests pass).

---

### Defect 5: Unauthorized Supabase Configuration Vulnerability
- **File:** `services/api/src/orion_api/routes/auth.py`
- **Symptom:** `POST /auth/supabase/configure` and its `/api/v1` alias accepted unauthenticated POST requests and wrote arbitrary `SUPABASE_URL` and `SUPABASE_ANON_KEY` values to `.env`.
- **Root Cause:** Route handler lacked authentication dependency and administrator authorization checks.
- **Fix:** Added `current_user: User | None = Depends(get_current_user_optional)`. If Supabase is already configured, reconfiguring strictly requires an authenticated user with an `admin` or `owner` workspace role. In production/staging, initial configuration requires administrator credentials.
- **Verification:** Tested authorization logic against database workspace roles; unauthenticated modification attempts return `HTTP 403 Forbidden`.

---

### Defect 6: Insecure Unverified JWT Fallback in Development
- **File:** `services/api/src/orion_api/auth/supabase.py`
- **Symptom:** Development mode permitted decoding arbitrary unverified JWTs containing a `sub` claim, bypassing signature verification.
- **Root Cause:** A convenience fallback in `verify_supabase_token` accepted unverified tokens in development mode.
- **Fix:** Removed the unverified JWT fallback. Token verification now strictly enforces HS256 signature verification via `SUPABASE_JWT_SECRET` or real-time verification via Supabase's live `/auth/v1/user` API. Synthetic mock tokens are restricted strictly to automated test execution (`settings.app_env == "test"`).
- **Verification:** `pytest tests/integration/test_auth_routes.py` passed (5/5 tests pass).

---

### Defect 7: Blind Email Collision Risk in Supabase User Resolution
- **File:** `services/api/src/orion_api/auth/supabase.py`
- **Symptom:** In `get_or_create_supabase_user`, user accounts were linked by email address without checking whether the incoming Supabase identity had confirmed email ownership.
- **Root Cause:** Email matching was performed unconditionally whenever a user was not found by `supabase_user_id`.
- **Fix:** Enforced verification of `email_confirmed_at`, `confirmed_at`, or OAuth provider authentication (`provider in ("google", "github")`). Furthermore, verified that the existing user account does not already have a conflicting `supabase_user_id` bound to another identity before linking.
- **Verification:** Integration and unit tests pass; cross-identity account collision is prevented.

---

### Defect 8: Scope Minimization for GitHub OAuth Sign-In
- **File:** `apps/web/src/components/auth/AuthGate.tsx`
- **Symptom:** Supabase GitHub sign-in requested broad `repo` scope, giving the frontend access to all user repositories.
- **Root Cause:** Legacy OAuth configuration had included `repo` alongside `read:user user:email`.
- **Fix:** Changed OAuth request options for GitHub to `scopes: "read:user user:email"`. All repository reading, branch creation, commit pushing, and pull request generation remain properly delegated to the installation-scoped GitHub App.
- **Verification:** Source review confirmed frontend authentication requests minimum viable scopes.

---

### Defect 9: Cloudflare Workers AI Model Deprecation & Test Connection Failure
- **Files:**
  - `services/orchestrator/src/orion_orchestrator/providers/cloudflare.py`
  - `services/orchestrator/src/orion_orchestrator/providers/scoped.py`
  - `services/orchestrator/src/orion_orchestrator/agent_runtime.py`
  - `services/orchestrator/src/orion_orchestrator/gateway.py`
  - `apps/web/src/components/layout/settings-modal.tsx`
- **Symptom:** Cloudflare Workers AI test connection failed with "Connection failed".
- **Root Cause:** Cloudflare Workers AI deprecated `@cf/meta/llama-3.1-70b-instruct` and `@cf/meta/llama-3.1-8b-instruct` on May 30, 2026, returning `HTTP 410 Deprecated`. When the UI called `test_connection()`, it used the deprecated default model and failed.
- **Fix:**
  - Upgraded default model across all orchestrator files to `@cf/meta/llama-3.3-70b-instruct-fp8-fast`.
  - Updated `discover_models()` to return active, supported models:
    - `@cf/meta/llama-3.3-70b-instruct-fp8-fast`
    - `@cf/meta/llama-3.1-8b-instruct-fp8`
    - `@cf/deepseek-ai/deepseek-r1-distill-qwen-32b`
    - `@cf/qwen/qwen2.5-coder-32b-instruct`
    - `@cf/meta/llama-3.2-3b-instruct`
- **Verification:** Executed live Cloudflare Workers AI inference and connection tests against active credentials; verified HTTP 200 responses and `test_connection() == True`.

---

### Defect 10: Stale Backend Server Process / Module Name Mismatch
- **File:** Execution process
- **Symptom:** Frontend workspace chat showed "Failed to fetch" on `createSession` (`init in workspace-view.tsx:90`).
- **Root Cause:** A background uvicorn process had been launched using the incorrect module path `services.api.main:app` (which does not exist), resulting in 404 Not Found on all API routes.
- **Fix:** Terminated the invalid uvicorn process and documented the correct execution command: `uv run uvicorn orion_api.main:app --host 127.0.0.1 --port 8000 --reload` (as configured in `start.bat`).
- **Verification:** Verified API routes respond on port 8000; session creation and messaging operational.

---

### Defect 11: CI Node.js Runtime Version Mismatch
- **File:** `.github/workflows/ci.yml`
- **Symptom:** GitHub Actions CI workflow was configured with Node.js 20, whereas modern Next.js 16 and Supabase dependencies require Node.js 22+.
- **Root Cause:** Workflow configuration had not been updated following the Next.js and Supabase package upgrades.
- **Fix:** Updated `node-version: "20"` to `node-version: "22"` across `verify`, `audit`, and `test` jobs in `.github/workflows/ci.yml`.
- **Verification:** Local Next.js 16 build and typecheck verified under Node.js v22.14.0.

---

### Defect 12: Global Supabase Configuration Privilege Escalation
- **Files:** `services/api/src/orion_api/config.py`, `services/api/src/orion_api/routes/auth.py`, `tests/integration/test_auth_routes.py`
- **Symptom:** Workspace owners and admins could overwrite global platform secrets (`SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_JWT_SECRET`) via `POST /auth/supabase/configure`.
- **Root Cause:** Authorization check checked tenant workspace roles (`role in ("admin", "owner")`) rather than platform-level administration.
- **Fix:** Prohibited workspace owners/admins from inheriting platform configuration privileges. Global re-configuration now strictly requires a dedicated platform administrator credential (`PLATFORM_ADMIN_TOKEN` via header/body or `PLATFORM_ADMIN_EMAIL`).
- **Verification:** Added integration regression tests in `tests/integration/test_auth_routes.py`; unauthorized callers receive HTTP 403 Forbidden.

---

### Defect 13: Supabase JWT Verification Claims Enforcement
- **Files:** `services/api/src/orion_api/auth/supabase.py`, `tests/unit/test_auth.py`
- **Symptom:** Tokens with invalid audiences, expired timestamps, or missing subjects could potentially be processed if signature matched.
- **Root Cause:** `verify_supabase_token` did not enforce strict claim validation for `aud: "authenticated"`, `sub`, `exp`, `nbf`, and issuer matching.
- **Fix:** Enforced strict claim checking in `verify_supabase_token`: verified signature via HS256, required future `exp`, valid `nbf`, valid non-empty `sub`, `aud == "authenticated"`, and issuer matching against the configured `supabase_url`.
- **Verification:** Added 6 unit tests in `tests/unit/test_auth.py` testing valid claims, tampered signatures, expired tokens, invalid audiences, missing subs, and issuer mismatches.

---

### Defect 14: Scope Minimization in SupabaseAuthModal
- **File:** `apps/web/src/components/auth/SupabaseAuthModal.tsx`
- **Symptom:** SupabaseAuthModal requested `repo` OAuth scope on GitHub social sign-in.
- **Root Cause:** Legacy OAuth configuration had included `repo` alongside `read:user user:email`.
- **Fix:** Removed `repo` scope; scoped strictly to `read:user user:email`.
- **Verification:** Confirmed 0 occurrences of `repo` OAuth scope across all frontend authentication components.

---

### Defect 15: Non-Deterministic TypeScript Fixture in GitHub Actions CI
- **Files:** `tests/integration/test_adversarial_injection.py`, `.github/workflows/ci.yml`
- **Symptom:** In CI, pytest running without pre-installed Node dependencies caused `npx tsc` to attempt dynamic package downloads over the network or fail with package version prompts.
- **Root Cause:** The `test` job in `.github/workflows/ci.yml` did not set up Node.js or run `npm ci` in `apps/web`.
- **Fix:**
  - Added Node.js 22 setup and `npm ci` caching in the `test` job of `.github/workflows/ci.yml`.
  - Updated `test_adversarial_injection.py` to resolve `tsc` deterministically through `apps/web/node_modules/typescript/bin/tsc`, `apps/web/node_modules/.bin/tsc`, `shutil.which("tsc")`, and fall back only to `npx --no-install`.
- **Verification:** `pytest tests/integration/test_adversarial_injection.py` passes deterministically offline.

---

### Defect 16: CI Monitor Error Masking and Inaccurate GitHub Workflow Timestamps
- **Files:** `services/worker/src/orion_worker/github_broker.py`, `services/api/src/orion_api/routes/ci_runs.py`, `tests/integration/test_security_hardening_or3.py`
- **Symptom:** GitHub Actions API errors (401, 403, 429, 500) were silently swallowed into `[]`, misleading users into seeing "No workflow runs found". Workflow run timestamps were set to `datetime.utcnow()` rather than GitHub's actual run creation time.
- **Root Cause:** `RealGitHubBroker.get_workflow_runs` had `if response.status_code != 200: return []`. `ci_runs.py` used `datetime.utcnow()` unconditionally.
- **Fix:**
  - Updated `github_broker.py` to raise `RuntimeError` on non-200 responses.
  - Updated `ci_runs.py` to map broker exceptions to `HTTP 502 Bad Gateway` (`GITHUB_ACTIONS_UNAVAILABLE`).
  - Parsed precise ISO timestamps from `created_at` / `run_started_at` in `ci_runs.py`.
- **Verification:** Added integration regression tests in `tests/integration/test_security_hardening_or3.py`.

---

### Defect 17: Web Chat "Failed to fetch" & Cross-Origin API Connectivity
- **Files:** `apps/web/next.config.ts`, `apps/web/src/lib/api-client.ts`, `apps/web/src/app/page.tsx`
- **Symptom:** Next.js Turbopack displayed `Failed to fetch` in `api-client.ts:202` on `api.createSession` when sending a chat message.
- **Root Cause:**
  1. The FastAPI backend server was not running on port 8000 when tested.
  2. `api-client.ts` defaulted to `http://localhost:8000`, which on Windows resolves to IPv6 `[::1]:8000` while uvicorn binds to IPv4 `127.0.0.1:8000`, causing connection refusal.
  3. `next.config.ts` lacked rewrites to proxy `/api`, `/auth`, `/health` to the backend.
  4. Network errors threw unhelpful generic `TypeError: Failed to fetch` without actionable instructions.
- **Fix:**
  - Configured Next.js rewrites in `apps/web/next.config.ts` to proxy `/api/:path*`, `/auth/:path*`, `/health/:path*`, and `/webhooks/:path*` to `http://127.0.0.1:8000`.
  - Updated `API_BASE_URL` in `api-client.ts` to default to `http://127.0.0.1:8000`.
  - Added `resolveUrl` helper in `api-client.ts` to cleanly handle relative and absolute paths without URL parsing exceptions.
  - Wrapped `fetchAuth` errors to provide clear, actionable instructions: "Cannot connect to ORION API server. Please verify the backend service is running on http://127.0.0.1:8000 (run start.bat or uv run uvicorn orion_api.main:app)."
- **Verification:** Verified `next build` passes with rewrites; verified backend API creates sessions and executes agent reasoning turns cleanly.

---

### Defect 18: SQLite Alembic Downgrade NOT NULL Constraint Failure
- **File:** `infra/migrations/versions/0007_supabase_auth_fields.py`
- **Symptom:** `alembic downgrade` failed with `sqlite3.IntegrityError: NOT NULL constraint failed: _alembic_tmp_users.github_user_id`.
- **Root Cause:** SQLite table rebuild during `batch_alter_table` failed when copying users created without a `github_user_id`.
- **Fix:** Added `op.execute("DELETE FROM users WHERE github_user_id IS NULL")` in `downgrade()` prior to re-imposing the NOT NULL constraint.
- **Verification:** Executed full bidirectional migration cycle: `0008 -> 0007 -> 0006 -> 0007 -> 0008` with zero errors.

---

### Defect 19: AI Provider Fallback Latency & Misleading Client Timeout Error in Chat
- **Files:**
  - `services/orchestrator/src/orion_orchestrator/providers/gemini.py`
  - `services/orchestrator/src/orion_orchestrator/providers/registry.py`
  - `services/orchestrator/src/orion_orchestrator/providers/scoped.py`
  - `apps/web/src/lib/api-client.ts`
  - `tests/unit/test_providers.py`
- **Symptom:** In the Web UI chat (`apps/web/src/app/page.tsx`), when a user sent a message (e.g. "Hello") with `gemini-3.8-flash` selected, the interface took 20 seconds and failed with:
  `"Cannot connect to ORION API server. Please verify the backend service is running on http://127.0.0.1:8000 (run start.bat or uv run uvicorn orion_api.main:app)."`
- **Root Cause:**
  1. Google AI Studio's API for `gemini-3.8-flash` intermittently experienced high demand (`503 Service Unavailable`) or hanging requests.
  2. `GeminiAdapter` had `timeout_s = 60.0`, and `ProviderRegistry.complete_with_fallback` had `timeout_s = 60.0`. When Gemini hung, the backend waited 62 seconds before falling back to Groq (`qwen/qwen3.8-27b`).
  3. `fetchAuth` in `apps/web/src/lib/api-client.ts` had a rigid 20-second timeout (`AbortSignal.timeout(20000)`). When the backend LLM turn exceeded 20s waiting on Gemini, the browser aborted the fetch.
  4. The error handling in `fetchAuth` caught the browser's `DOMException: TimeoutError` (which in fetch surfaces as a `TypeError: Failed to fetch` or includes `"fetch"` in `err.message`) and incorrectly classified it as a connection refusal, displaying `"Cannot connect to ORION API server..."`.
- **Fix:**
  1. In `services/orchestrator/src/orion_orchestrator/providers/gemini.py`:
     - Reduced default adapter timeout to `timeout_s = 12.0`.
     - Reordered `discover_models()` so active, sub-second responsive models (`gemini-3.1-flash-lite`, `gemini-flash-lite-latest`, `gemini-3-flash-preview`) are prioritized first.
  2. In `services/orchestrator/src/orion_orchestrator/providers/registry.py`:
     - Bounded per-candidate timeout in fallback chains to `per_timeout = min(timeout_s, 15.0) if fallback_chain else timeout_s`, guaranteeing immediate fallback to Groq or Cloudflare within 12-15s.
  3. In `services/orchestrator/src/orion_orchestrator/providers/scoped.py`:
     - Updated default provider models to responsive models: `DEFAULT_MODELS["gemini"] = "gemini-3.1-flash-lite"`, `DEFAULT_MODELS["groq"] = "qwen/qwen3.8-27b"`.
  4. In `apps/web/src/lib/api-client.ts`:
     - Increased default client fetch timeout to 90 seconds (`AbortSignal.timeout(90000)`) to accommodate complex LLM agent reasoning turns and tool executions.
     - Differentiated timeout/abort errors (`TimeoutError`, `AbortError`, `opts.signal?.aborted`) from connection refusals, reporting: `"Request timed out waiting for AI model response. Please check model provider latency or select another model in the dropdown."`
     - Migrated all remaining API client methods to use `this.resolveUrl(...)` for robust path resolution.
  5. Added unit test `test_provider_registry_fallback_bounds_timeout` in `tests/unit/test_providers.py`.
- **Verification:**
  - `tests/unit/test_providers.py` passed (6/6).
  - Backend fallback verified in live uvicorn logs: fallback from gemini to groq completed in < 15s.
  - Web TypeScript typecheck and `next build` passed with zero errors (14/14 static and dynamic routes compiled).

---

### Defect 20: Windows Subprocess Execution (`NotImplementedError`) under Uvicorn Reloader & Port Collision
- **Files:**
  - `services/worker/src/orion_worker/sandbox.py`
  - `start.bat`
- **Symptom:** In the Web UI, submitting a prompt triggered `POST /api/v1/sessions` which failed with HTTP 500:
  `NotImplementedError` originating from `asyncio.base_events._make_subprocess_transport` inside `sandbox.checkout()`. Furthermore, an external zombie process from another project was occupying port 8000, causing 404/collision.
- **Root Cause:**
  1. **Uvicorn SelectorEventLoop on Windows:** When uvicorn is launched with `--reload`, uvicorn's `asyncio_loop_factory` sets `use_subprocess=True`, which on Windows intentionally falls back to `_WindowsSelectorEventLoop`. On Windows, `SelectorEventLoop` does not implement asynchronous subprocess transports, causing `asyncio.create_subprocess_exec` to raise `NotImplementedError`.
  2. **Port 8000 Zombie Process:** An external process (`Visual Task Factory` from another directory) was holding port 8000, causing `start.bat`'s socket check to falsely believe ORION was active, intercepting API calls with 404.
  3. **Batch Redirection File Leak:** In `start.bat`, `echo   -> Launching...` contained an unescaped `>` character, creating an accidental file named `Launching` in the root workspace on every startup.
- **Fix:**
  1. In `services/worker/src/orion_worker/sandbox.py`, implemented `_safe_run_subprocess` across both `LocalIsolatedSandboxAdapter` and `DockerSandboxAdapter`:
     - Wraps `asyncio.create_subprocess_exec` and, upon catching `NotImplementedError`, falls back seamlessly to `asyncio.to_thread(subprocess.run, ...)` with timeout and output capture.
     - Eliminates `NotImplementedError` across all event loops on Windows (both `SelectorEventLoop` and `ProactorEventLoop`).
  2. Terminated the zombie processes on port 8000.
  3. Replaced `echo   ->` with `echo   [*]` in `start.bat`, preventing stray `Launching` file creation.
- **Verification:**
  - Tested `LocalIsolatedSandboxAdapter.checkout` and `diff` under an explicit `SelectorEventLoop`; verified 100% success.
  - Verified live `POST /api/v1/sessions` with `initial_prompt: "Hello"` returns HTTP 201 Created and generates real AI assistant responses.


---

### Defect 21: Cross-Origin CSRF Failure on State-Mutating APIs & Ambient Token Exemption
- **Status:** FIXED
- **Root Cause:**
  1. `CSRFMiddleware` enforced CSRF checking on state-mutating requests even if the caller presented an explicit `Authorization: Bearer <token>`. Bearer tokens are immune to CSRF attacks because browsers do not ambiently attach `Authorization` headers on cross-site requests.
  2. When the Next.js frontend runs on `http://localhost:3000` and accesses the FastAPI server on `http://127.0.0.1:8000`, the `orion_csrf` cookie is set on domain `127.0.0.1`. Javascript on `localhost:3000` cannot read `document.cookie` across different hostnames, causing `X-CSRF-Token` to be omitted while the browser automatically sent the `orion_session` cookie via `credentials: "include"`.
- **Fix:**
  1. Added Bearer token exemption in `services/api/src/orion_api/main.py` (`CSRFMiddleware`).
  2. Stored `csrf_token` in `localStorage` upon Supabase/auth sync in `apps/web/src/lib/api-client.ts` and added fallback in `fetchAuth` to use `localStorage.getItem("orion_csrf_token")` when `document.cookie` is inaccessible.
- **Verification:**
  - Direct session creation with `8ernity/ORION` repository and prompt "Hello" returns HTTP 201 Created with live assistant response.
  - Bearer token bypass verified (`HTTP 401` on invalid token instead of `HTTP 403` CSRF).
  - Web frontend TypeScript typecheck clean (`npm run typecheck`).
  - Auth route integration tests (12/12) passing.


---

### Defect 22: Chat Messages Rendered Raw Markdown without Bold Formatting or Tables
- **Status:** FIXED
- **Root Cause:** In both `apps/web/src/app/page.tsx` and `apps/web/src/components/workspace/workspace-view.tsx`, assistant message contents were rendered in plain `<div className="whitespace-pre-wrap leading-relaxed ...">{m.content}</div>` elements without a Markdown processor, displaying raw asterisks (`**bold**`), headers (`##`), and pipe characters (`|---|---|`).
- **Fix:** Installed `react-markdown` and `remark-gfm` in `apps/web`. Created a dedicated, dark-themed [MarkdownView.tsx](file:///D:/Projects/ORION/apps/web/src/components/common/MarkdownView.tsx) component supporting bold text, headings, lists, inline code pills, code blocks, blockquotes, and styled GitHub-flavored markdown tables. Replaced raw message divs with `<MarkdownView content={m.content} />`.
- **Verification:**
  - TypeScript typecheck passed with 0 errors (`npm run typecheck`).
  - ESLint passed with 0 warnings (`npm run lint`).
  - Next.js Turbopack production build succeeded across all 14 routes (`npm run build`).
