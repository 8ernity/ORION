# ORION v0.3 — Critical Desktop Integration, Repository Access & Security Repair Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Repair desktop account synchronization, backend connectivity, GitHub repository analysis, Tauri window controls/navigation, container execution, continuous security monitoring, and CI pipelines so ORION Web and Desktop operate as a synchronized, secure platform.

**Architecture:** 
1. Replace insecure loopback user synchronization with a cryptographically secure, one-time code / PKCE desktop authentication pairing flow that never leaks tokens in URLs or browser history.
2. Establish a single authoritative Backend Profile identifying API URL, environment, user, workspace, and instance, eliminating unsafe port switching.
3. Replace fake README fallbacks and swallowed checkout errors with authenticated GitHub App / OAuth repository snapshots materialized at verified commit SHAs.
4. Implement a dark-themed frameless title bar with working window controls in Tauri desktop, connect real runtime health status to the UI, and sandbox local execution inside Docker.
5. Fix CI workspace lockfile invocation and verify the complete test suite.

**Tech Stack:** FastAPI, SQLAlchemy (Async), Supabase Auth, Tauri 2 (Rust), React 19 / Next.js 16, Tailwind CSS, Docker.

**Spec:** User specification `ORION v0.3 — Critical Desktop Integration, Repository Access & Security Repair`.

## Global Constraints
- Do not put access tokens in deep-link fragments, query parameters, logs or browser history.
- Remove `/auth/desktop/sync-local` entirely; local processes must not impersonate users.
- Never switch backend ports dynamically based on arbitrary HTTP 200 responses.
- Never use fake repository README fallbacks or hardcoded commit identifiers; failed checkouts must fail closed.
- Real Docker container sandboxing for local execution; no uncontained privileged host execution.
- Preserve existing credentials, databases, and migrations.

## Review Focus
1. **Unauthenticated Local Impersonation:** Attempting to call `/auth/desktop/sync-local` or unauthenticated pairing must be rejected with HTTP 404/403/401; no auto-binding.
2. **Token Leakage:** Deep-link callbacks and URLs must not contain `access_token` fragments or plain credentials.
3. **Ghost Repository Scans:** Security scans and sessions on repos without verified snapshots must mark status `FAILED` with real errors, never generating synthetic vulnerability findings against fake READMEs.
4. **Backend Desynchronization:** Desktop and web must point to the same authoritative API host, workspace, and SQLite/PostgreSQL database without port drift.
5. **CI Lockfile Resolution:** `npm ci --prefix apps/web` must succeed without `EUSAGE`.

---

### Task 1: Remove Insecure Desktop Sync & Implement Cryptographic Desktop Session Pairing

**Files:**
- Modify: `services/api/src/orion_api/routes/auth.py`
- Modify: `apps/web/src/lib/api-client.ts`
- Modify: `apps/web/src/components/auth/AuthGate.tsx`
- Modify: `apps/desktop/src-tauri/src/auth.rs`
- Test: `tests/integration/test_auth_routes.py`

- [ ] Remove `@router.post("/desktop/sync-local")` from `services/api/src/orion_api/routes/auth.py`.
- [ ] Implement secure desktop pairing endpoints:
  - `POST /auth/desktop/pairing/initiate`: Generates a high-entropy, short-lived `pairing_id` and cryptographically secure challenge.
  - `POST /auth/desktop/pairing/authorize`: Authenticated user in system browser approves the pairing request.
  - `POST /auth/desktop/pairing/exchange`: Desktop redeems the approved pairing using its client secret/verifier; returns an authenticated session and immediately invalidates the pairing record.
- [ ] Update `auth.rs` in Tauri to use cryptographically secure random bytes for state and verifiers (`getrandom` / `rand`).
- [ ] Update `AuthGate.tsx` to remove the insecure "Connect with Local Session" button and replace it with the external browser PKCE / pairing flow.
- [ ] Add integration tests in `test_auth_routes.py` verifying `/auth/desktop/sync-local` is gone and unauthorized processes cannot pair.

---

### Task 2: Implement Authoritative Backend Connection Profile & Eliminate Port Hunting

**Files:**
- Modify: `apps/desktop/src-tauri/src/backend.rs`
- Modify: `apps/desktop/src/components/BackendConnectionModal.tsx`
- Modify: `apps/desktop/src/App.tsx`
- Modify: `apps/web/src/lib/api-client.ts`
- Modify: `start.bat` & `start-desktop.bat`
- Test: `apps/desktop/src-tauri/tests/backend_profile_test.rs`

- [ ] Remove candidate port switching (`["http://127.0.0.1:8001", "8000", "8002"]`) from `apps/web/src/lib/api-client.ts`.
- [ ] Remove dynamic `/health/live` port jumping from `apps/desktop/src/App.tsx`.
- [ ] Standardize the authoritative default port to `http://127.0.0.1:8001` (matching `start.bat` and `start-desktop.bat`).
- [ ] Extend `BackendProfile` in `backend.rs` to store API URL, environment, and backend instance validation.
- [ ] Ensure `api-client.ts` throws descriptive connection and authentication errors instead of returning empty arrays `[]` on failure.

---

### Task 3: Fix Direct GitHub Repository Snapshot Retrieval & Analysis

**Files:**
- Modify: `services/api/src/orion_api/services/security_service.py`
- Modify: `services/api/src/orion_api/routes/sessions.py`
- Modify: `services/api/src/orion_api/routes/repositories.py` (or add snapshot route)
- Modify: `services/worker/src/orion_worker/repo_checkout.py`
- Modify: `apps/desktop/src-tauri/src/repo_snapshot.rs`
- Modify: `apps/desktop/src-tauri/Cargo.toml`
- Test: `tests/integration/test_security_service.py` / `tests/integration/test_repo_snapshot.py`

- [ ] Remove fake README.md fallback in `services/api/src/orion_api/services/security_service.py:79-90`. Fail closed with descriptive error if checkout fails.
- [ ] In `services/api/src/orion_api/routes/sessions.py`, remove `except Exception: pass` around repository snapshot resolution; bubble real errors to the user.
- [ ] Implement backend endpoint `GET /api/v1/repos/{repo_id}/snapshot?sha={sha}` returning the authorized tarball/archive stream using GitHub App installation credentials.
- [ ] Add `flate2` and `tar` to `apps/desktop/src-tauri/Cargo.toml`.
- [ ] In `apps/desktop/src-tauri/src/repo_snapshot.rs`, actually unpack archive members into `target_dir`, validating all member paths with `validate_archive_entry_path`.
- [ ] If no repository is selected in a session, present repository selection instead of claiming repo is available.

---

### Task 4: Complete Tauri Desktop Title Bar, Window Controls & Navigation

**Files:**
- Modify: `apps/desktop/src-tauri/tauri.conf.json`
- Modify: `apps/desktop/src-tauri/capabilities/default.json`
- Modify: `apps/desktop/src/components/DesktopHeader.tsx`
- Modify: `apps/desktop/src/App.tsx`
- Modify: `apps/desktop/src/router.ts`

- [ ] In `apps/desktop/src-tauri/tauri.conf.json`, configure `"decorations": false` to remove native white/Windows chrome.
- [ ] Ensure window permissions (`core:window:allow-minimize`, `allow-maximize`, `allow-close`, `allow-start-dragging`) are enabled in `capabilities/default.json`.
- [ ] Enhance `DesktopHeader.tsx` to provide custom drag region (`data-tauri-drag-region`), ORION branding, backend status badge, and window controls (minimize, maximize/restore, close).
- [ ] Include `DesktopHeader` in `App.tsx` so desktop has a seamless dark title bar without double headers.
- [ ] Verify sidebar navigation, chat/work modes, session switching, and routes work smoothly in desktop.

---

### Task 5: Dynamic Sandbox Health & Secure Local Container Execution

**Files:**
- Modify: `apps/web/src/components/layout/sidebar.tsx`
- Modify: `apps/desktop/src-tauri/src/local_execution.rs`
- Test: `tests/unit/test_sidebar_health.py` or frontend test

- [ ] In `sidebar.tsx`, replace static "Isolated Sandbox Online" with dynamic health indicator checking actual backend readiness and Docker availability.
- [ ] In `apps/desktop/src-tauri/src/local_execution.rs`, update `execute_command` to mount the verified repository snapshot (`--volume <snapshot>:/workspace:ro`), run non-root, set `--pids-limit=64`, `--memory=512m`, `--net=none`.
- [ ] If Docker is unavailable, return structured error offering hosted execution.

---

### Task 6: Repair CI GitHub Actions Workflow & Verification

**Files:**
- Modify: `.github/workflows/ci.yml`

- [ ] Update `.github/workflows/ci.yml` to use `npm ci --prefix apps/web` (and `--prefix apps/web` for frontend scripts) so npm avoids `EUSAGE` workspace conflicts.
- [ ] Run Ruff, Mypy, Pytest, frontend build, and Alembic migrations locally to verify all checks pass.
- [ ] Document all results and prepare final report.
