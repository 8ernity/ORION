# ORION Security Hardening and Architecture Remediation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Remediate all 25 critical, high, and medium security vulnerabilities identified in the ORION master audit prompt (`ORION_Security_Audit_and_Master_Fix_Prompt.md`) to establish true isolation, defense-in-depth authorization, and fail-closed operational guarantees on branch `security/orion-hardening`.

**Architecture:** Layered security posture redesigning the trust boundaries across API control plane, orchestrator runtime, worker execution, and frontend client. Eliminates host-process sandbox escapes, creator RBAC bypasses, unauthenticated dev impersonation, CSRF vulnerabilities, credential cross-pollution, and unverified GitHub side-effects.

**Tech Stack:** Python 3.11, FastAPI, SQLAlchemy (Async), Pydantic v2, Celery, Redis, Next.js / TypeScript, Pytest / Pytest-asyncio.

**Spec:** `D:\Downloads\ORION_Security_Audit_and_Master_Fix_Prompt.md`

## Global Constraints
- Target branch: `security/orion-hardening` (never push directly to `main` without explicit approval).
- Never stage, log, or disclose live credentials or local `.env` values.
- All policy checks, membership verifications, and role enforcements must fail closed.
- Default `ENABLE_GITHUB_WRITE_ACTIONS=false` and default `ENABLE_SANDBOX_EXECUTION=false` unless explicit isolation is verified.
- No client-supplied roles (`system`, `developer`, `assistant`) accepted from untrusted inputs.

## Review Focus
1. Creator privilege bypass: Verify that downgraded or removed workspace members cannot access or control sessions they originally created.
2. Tool execution bypass: Verify that in `read_only` or `plan_only` modes, neither `terminal_exec` nor `run_verification` can execute commands on the host.
3. Path traversal & symlink escape: Verify that file tools (`read_file`, `write_file`, `list_directory`) cannot access files outside the sandbox root.
4. CSRF & CORS: Verify that state-changing cookie-authenticated requests fail without a valid CSRF token, and CORS only allows configured origins.
5. GitHub side effects: Verify that disabling a repository or failing a commit/push stops PR creation immediately without fake success reporting.

---

## Phase 0 — Containment & Secrets Hygiene (OR-01, OR-02, OR-15, OR-16)

### Task 1: Environment & Repository Hygiene (OR-01, OR-16)
**Files:**
- Modify: `.gitignore`
- Modify: `infra/docker-compose.yml`
- Modify: `services/api/src/orion_api/config.py`
- Test: `tests/unit/test_config_security.py`

- [ ] Step 1: Ensure `.gitignore` explicitly excludes `.env`, `.env.*`, `orion.db`, `*.db`, `*.sqlite3`, and sensitive backup files.
- [ ] Step 2: In `infra/docker-compose.yml`, remove exposed host ports for PostgreSQL (5432) and Redis (6379), switch default `APP_ENV` from `development` to `production` for production profiles, and remove hardcoded secrets.
- [ ] Step 3: In `config.py`, ensure default `enable_github_write_actions=False` and `session_cookie_secure=True` when `app_env != 'test'`.
- [ ] Step 4: Write test `test_config_security.py` verifying default safe values and `.env` ignore rules.

---

## Phase 1 — Authentication, RBAC & CSRF Protection (OR-03, OR-04, OR-05, OR-06, OR-07, OR-17, OR-23)

### Task 2: Remove Auto-Login & Dev Impersonation Gate (OR-03)
**Files:**
- Modify: `apps/web/src/lib/api-client.ts`
- Modify: `services/api/src/orion_api/routes/auth.py`
- Test: `tests/unit/test_auth_security.py`

- [ ] Step 1: In `apps/web/src/lib/api-client.ts`, remove automatic retry/login to `/auth/login/dev` on 401 responses.
- [ ] Step 2: In `routes/auth.py`, strictly disable `/auth/login/dev` when `app_env != "test"`. Return 403 Forbidden with `DEV_AUTH_DISABLED`.
- [ ] Step 3: Write test verifying `/auth/login/dev` is inaccessible in development/production modes.

### Task 3: Mount Central CSRF & Restrict CORS (OR-04, OR-17)
**Files:**
- Modify: `services/api/src/orion_api/main.py`
- Modify: `services/api/src/orion_api/auth/dependencies.py`
- Modify: `apps/web/src/lib/api-client.ts`
- Test: `tests/unit/test_csrf_cors.py`

- [ ] Step 1: In `main.py`, replace `allow_origins=["*"]` with explicit configured origins (`settings.web_base_url` or `settings.allowed_origins`).
- [ ] Step 2: Mount CSRF protection middleware on mutating requests (`POST`, `PUT`, `PATCH`, `DELETE`), exempting only `/webhooks/github` (verified via HMAC-SHA256) and test auth endpoints.
- [ ] Step 3: In `apps/web/src/lib/api-client.ts`, parse `orion_csrf` cookie and attach `X-CSRF-Token` header on state-changing requests.
- [ ] Step 4: Write negative tests verifying state-changing requests without CSRF token are rejected with 403.

### Task 4: Fix Workspace RBAC & Eliminate Creator Bypass (OR-05, OR-06, OR-23)
**Files:**
- Modify: `services/api/src/orion_api/routes/sessions.py`
- Modify: `services/api/src/orion_api/routes/workspaces.py`
- Modify: `services/api/src/orion_api/routes/tasks.py`
- Test: `tests/unit/test_rbac_sessions.py`

- [ ] Step 1: In `routes/sessions.py` and `routes/workspaces.py`, remove the bypass `if session.created_by == current_user.id`. Always require active `WorkspaceMember` lookup and role check.
- [ ] Step 2: In `routes/sessions.py:create_session`, reject `workspace_id=None` or placeholder `"default-workspace"`. Require an existing workspace where the caller is a member with at least `editor` role.
- [ ] Step 3: In `routes/tasks.py:create_task`, reject task creation if caller role is `viewer`. Require `editor` or `maintainer`.
- [ ] Step 4: Write test verifying downgraded/removed creator receives 403 when trying to access or execute in session.

### Task 5: Sanitize User Message Roles & Prevent Prompt Injection (OR-07)
**Files:**
- Modify: `services/api/src/orion_api/routes/sessions.py`
- Modify: `services/orchestrator/src/orion_orchestrator/agent_runtime.py`
- Test: `tests/unit/test_message_roles.py`

- [ ] Step 1: In `routes/sessions.py:add_message`, force incoming message `role` to `"user"`. Reject client-supplied `system`, `developer`, `assistant`, or `tool`.
- [ ] Step 2: In `agent_runtime.py`, ensure stored messages are validated before feeding to model providers.
- [ ] Step 3: Write test attempting to inject role `"system"` or `"developer"` and verify server forces role to `"user"`.

---

## Phase 2 — Sandbox Hardening & Safe Tool Execution (OR-02, OR-08, OR-09, OR-15)

### Task 6: Sandbox Isolation Gate & Process Tree Containment (OR-02, OR-15)
**Files:**
- Modify: `services/worker/src/orion_worker/sandbox.py`
- Modify: `services/api/src/orion_api/config.py`
- Test: `tests/unit/test_sandbox_hardening.py`

- [ ] Step 1: In `config.py`, introduce `enable_sandbox_execution` (default False unless explicitly enabled).
- [ ] Step 2: In `sandbox.py`, enforce `enable_sandbox_execution` check; fail closed if disabled.
- [ ] Step 3: In `LocalIsolatedSandboxAdapter.exec`, enforce process tree kill on timeout, validate working directory containment, strip dangerous environment variables, and deny execution when `sandbox_egress_mode="deny"`.
- [ ] Step 4: Add path jail checks ensuring execution commands cannot inspect host `/etc/` or parent directories.
- [ ] Step 5: Write unit tests verifying timeout process tree kill, path restriction, and execution gate.

### Task 7: Central Tool Policy & Path Traversal Prevention (OR-08)
**Files:**
- Modify: `services/orchestrator/src/orion_orchestrator/agent_runtime.py`
- Modify: `packages/policy/src/orion_policy/evaluator.py`
- Test: `tests/unit/test_agent_runtime_security.py`

- [ ] Step 1: In `agent_runtime.py`, block `run_verification` when mode is `read_only` or `plan_only`.
- [ ] Step 2: Implement `safe_resolve_path(root: Path, target: str) -> Path` that resolves symlinks and strictly validates `resolved.is_relative_to(root)`.
- [ ] Step 3: Apply `safe_resolve_path` to `read_file`, `write_file`, and `list_directory`.
- [ ] Step 4: Write negative tests verifying `../` traversal, symlink escapes, and `run_verification` execution in `read_only` mode are blocked.

### Task 8: SSRF Protection for Model Provider Endpoints (OR-09)
**Files:**
- Modify: `services/api/src/orion_api/routes/models.py`
- Test: `tests/unit/test_models_ssrf.py`

- [ ] Step 1: In `routes/models.py:test_provider_connectivity`, validate `base_url` against allowed HTTPS provider schemes and domains.
- [ ] Step 2: Block loopback (`127.0.0.1`, `localhost`), private RFC 1918 IPs, link-local metadata (`169.254.169.254`), and non-HTTPS protocols.
- [ ] Step 3: Write tests verifying requests to `http://localhost`, `http://169.254.169.254`, and internal IPs are rejected with 400 Bad Request.

---

## Phase 3 — Credential Scope & GitHub Write Safety (OR-10, OR-11, OR-12, OR-13, OR-14)

### Task 9: Provider Configuration Authorization & Credential Isolation (OR-10, OR-11)
**Files:**
- Modify: `services/api/src/orion_api/routes/models.py`
- Modify: `services/api/src/orion_api/config.py`
- Test: `tests/unit/test_models_credentials.py`

- [ ] Step 1: In `routes/models.py:configure_provider`, remove nonexistent `user.role` check. Check caller's `WorkspaceMember.role` (admin/maintainer) for the targeted workspace.
- [ ] Step 2: Separate credential encryption key from session secret (`CREDENTIAL_ENCRYPTION_KEY`).
- [ ] Step 3: Stop mutating process-global `os.environ` upon credential configuration. Store credentials in database scoped to tenant workspace.
- [ ] Step 4: Write tests verifying non-admin workspace member cannot configure providers, and global `os.environ` remains untouched.

### Task 10: Fail-Closed GitHub Broker & Policy Sorting (OR-12, OR-13, OR-14)
**Files:**
- Modify: `services/worker/src/orion_worker/tasks.py`
- Modify: `services/orchestrator/src/orion_orchestrator/engine.py`
- Modify: `services/worker/src/orion_worker/github_broker.py`
- Test: `tests/unit/test_worker_github_safety.py`

- [ ] Step 1: In `worker/tasks.py`, sort `RepoPolicy` by `version.desc()` and verify `repo.enabled == True` before execution. Fail closed if disabled.
- [ ] Step 2: In `github_broker.py`, enforce `ENABLE_GITHUB_WRITE_ACTIONS` at the broker boundary. If False, throw `PermissionError`.
- [ ] Step 3: In `orchestrator/engine.py`, fail task if git commit or push fails. Do NOT call `create_draft_pr` or report `SUCCEEDED` when push fails.
- [ ] Step 4: Require valid repo snapshot and exact commit verification; remove placeholder fixture fallbacks in production paths.
- [ ] Step 5: Write tests verifying disabled repo halts task, push failure halts PR creation, and write actions fail closed.

---

## Phase 4 — Reliability, Auditability & Hygiene (OR-18, OR-19, OR-20, OR-21, OR-22, OR-24, OR-25)

### Task 11: Webhook Streaming Limits & Installation Linkage (OR-18)
**Files:**
- Modify: `services/api/src/orion_api/routes/webhooks.py`
- Test: `tests/unit/test_webhook_hardening.py`

- [ ] Step 1: Check `Content-Length` header against 25MB before reading entire request body into memory.
- [ ] Step 2: Match incoming webhook installation ID against active `Installation` records linked to the repository. Reject orphaned or unlinked events.
- [ ] Step 3: Write tests verifying oversize webhooks and unlinked installations are rejected.

### Task 12: Distributed Locking & Stream Reliability (OR-19, OR-21)
**Files:**
- Modify: `services/orchestrator/src/orion_orchestrator/locking.py`
- Modify: `services/api/src/orion_api/routes/sessions.py`
- Test: `tests/unit/test_locking_streams.py`

- [ ] Step 1: In `locking.py`, reject local locking fallback in production environment (`app_env == 'production'`); require valid Redis lock.
- [ ] Step 2: In `routes/sessions.py`, remove unreachable return statement at lines 237-250.
- [ ] Step 3: Replace mock 5-ping loop in SSE stream with real async event generator tied to session task updates.

### Task 13: Least-Privilege Health & Secret Redaction (OR-20, OR-24)
**Files:**
- Modify: `services/api/src/orion_api/routes/health.py`
- Modify: `services/api/src/orion_api/logging.py`
- Test: `tests/unit/test_health_logging.py`

- [ ] Step 1: In `routes/health.py`, make public `/health` return minimal `{"status": "ok"}` without calling GitHub API or disclosing internal tokens.
- [ ] Step 2: Move diagnostic health details to `/health/diagnostics` requiring authentication and admin rights.
- [ ] Step 3: In `logging.py`, expand regex redaction patterns for Anthropic, OpenAI, Groq, Google, and GitHub token formats.
- [ ] Step 4: Write tests verifying unauthenticated `/health` discloses no secrets or GitHub account data.

### Task 14: Documentation & CI Hardening (OR-25)
**Files:**
- Modify: `.github/workflows/ci.yml`
- Modify: `docs/SECURITY.md`
- Modify: `docs/ARCHITECTURE.md`
- Modify: `README.md`

- [ ] Step 1: In `.github/workflows/ci.yml`, add security scanning job (e.g. bandit, secret scanning, or safety checks).
- [ ] Step 2: Update `docs/SECURITY.md` and documentation to accurately describe implemented security controls and boundaries.
