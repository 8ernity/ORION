# ORION Security Hardening, Reliability & Cloud Readiness Remediation Report

- **Branch:** `feat/hardening-cloud-readiness`
- **Base Commit SHA:** `b042296b8c32f26507aa3945d415b8b2c0c259cf`

---

## 1. Summary of Implemented Remediations

### Phase 1 — Authentication, Desktop Pairing, CSRF & HTML Security
- **Hardened Desktop Pairing Lifecycle (`services/api/src/orion_api/routes/auth.py`, `apps/web/src/components/auth/AuthGate.tsx`, `apps/web/src/lib/api-client.ts`, `apps/web/src/components/auth/AuthProvider.tsx`):**
  - Removed arbitrary pending-pairing fallback in `complete_pending_desktop_pairing`: `pairing_id` is now mandatory and validated as a canonical UUID (`_parse_pairing_uuid`).
  - Bound initiating clients via a server-generated `client_secret` (stored only as a SHA-256 hash alongside `client_challenge` in `OAuthState.code_verifier`) and enforced single-use, constant-time validation of `client_secret`, PKCE `client_nonce` SHA-256 preimage, and browser `one_time_code` during `/auth/desktop/pairing/exchange`.
  - Replaced non-atomic ORM updates with conditional atomic SQL `UPDATE ... RETURNING` in `_atomic_authorize_pairing` and `exchange_desktop_pairing` to block concurrent redemption races and cross-account pairing overwrites (`409`).
  - Updated `AuthGate.tsx` to include `?pairing_id=<id>` in desktop SSO `redirectTo`, listen for Tauri `deep-link-received` callbacks, and support manual one-time code submission while removing unauthenticated polling without `code`. Updated `signOut()` to clear `orion_desktop_session_token` and `orion_csrf_token`.
- **Eliminated HTML/JS Injection & Enforced CSRF (`services/api/src/orion_api/routes/auth.py`, `services/api/src/orion_api/main.py`):**
  - Escaped user display name/email with `html.escape`, passed pairing/CSRF context via `json.dumps` in non-executable `<script type="application/json">` data blocks, replaced inline `onclick` handlers with `addEventListener`, and added per-request CSP nonces + `Cache-Control: no-store` on `/auth/desktop/pairing` and `/auth/callback` as well as `_start_port_forwarder`.
  - Narrowed `CSRFMiddleware` exemptions in `main.py` so cookie-authenticated browser pairing routes (`/auth/desktop/pairing/authorize`, `/auth/desktop/pairing/complete-pending`) enforce double-submit CSRF tokens while `/initiate` and `/exchange` remain exempted for non-cookie handshakes.
- **Strengthened Supabase JWT & Token Boundaries (`services/api/src/orion_api/auth/supabase.py`, `services/api/src/orion_api/auth/dependencies.py`):**
  - Enforced protected header `alg == "HS256"` checks in `verify_hs256_signature`, added asymmetric `RS256` / `ES256` JWKS verification via `/auth/v1/.well-known/jwks.json`, required `sub`, `exp`, `nbf`, `aud == "authenticated"`, non-spoofed exact `iss == f"{supabase_url}/auth/v1"`, and `role in (None, "authenticated")`.
  - Capped in-memory verified-token cache entries to `min(now + CACHE_TTL_SECONDS, token_exp)` with expired-entry pruning.
  - Restricted `sb_mock_` tokens in `dependencies.py` strictly to `settings.app_env == "test"`.
  - Regenerated the OpenAPI schema (`packages/contracts/generated/openapi.json`).

### Phase 2 — Static Analysis, Dependency Audits & CI Hardening
- Configured `explicit_package_bases = true` and `mypy_path` in `pyproject.toml`, and resolved all 63+ pre-existing strict `mypy` errors across 21+ Python files (`scripts/start_monitoring.py`, `workflows/`, `routes/`, `sandbox.py`, `tasks.py`, `engine.py`, `cli.py`, `tests/`).
- Resolved all 7 moderate `minimatch` advisories in `apps/web` (`npm audit fix --prefix apps/web`) and verified `apps/desktop` runtime dependencies carry 0 vulnerabilities.
- Tightened `apps/web` audit gating in `.github/workflows/ci.yml` (`--audit-level=moderate`) and added a `desktop-windows` job running `npm run build`, `npm run test`, and `cargo test --tests` with pinned action SHAs.

### Phase 3 — Honest Security Scanners, Tool Runners & Fixture Classification
- Renamed built-in pattern/heuristic scanners honestly in `services/worker/src/orion_worker/security_scanner.py` (`orion-secret-patterns`, `orion-dependency-heuristic`, `orion-workflow-analyzer`) while preserving `"native-ast"` and `"native-heuristic"`.
- Added real CLI execution adapters for `gitleaks`, `semgrep`, `pip-audit`, and `npm audit --package-lock-only` in `SecurityScanningEngine._run_external_tools` with `CREATE_NO_WINDOW` flags on Windows and explicit per-tool status reporting (`completed`, `skipped`, `unavailable`, `error`) inside `coverage["tools"]`.
- Classified synthetic/placeholder credentials in tests and markdown docs (`_is_synthetic_secret_match`) as `severity="info"` (`[SYNTHETIC_TEST_FIXTURE]`) rather than `critical`, while still redacting secrets cleanly (including Slack webhooks and DB connection URIs).

### Phase 4 & 5 — Desktop Snapshot Streaming, Docker Isolation, CSP & API Target Safety
- **`apps/desktop/src-tauri/src/repo_snapshot.rs`:** Replaced full-archive RAM buffering (`resp.bytes()`) with chunked streaming to temporary files, enforced max download size (`150 MiB`), max extracted file count (`20,000`), max uncompressed size (`512 MiB`), identifier validation, header SHA mismatch rejection, atomic staging-to-target rename, and real UNIX UTC timestamps.
- **`apps/desktop/src-tauri/src/local_execution.rs`:** Added `--cap-drop=ALL`, `--security-opt=no-new-privileges`, `--cpus=1`, `--user=65534:65534`, a 60-second execution timeout with `docker rm -f` cleanup, and 64 KiB output truncation.
- **`apps/desktop/src-tauri/tauri.conf.json`:** Removed `'unsafe-eval'` and wildcard `wss://*` from desktop CSP while adding `object-src 'none'`, `base-uri 'self'`, and `frame-ancestors 'none'`.
- **`apps/web/src/lib/api-client.ts`, `apps/desktop/src/App.tsx`, `apps/desktop/src/components/BackendConnectionModal.tsx`:** Removed silent `8000 <-> 8001` fallback probing/rewriting, added ORION `/health/live` identity validation before switching targets, displayed an explicit target-change warning banner, and cleared desktop auth sessions (`signOut()`) when switching backends.

### Phase 6, 7 & 8 — Background Monitoring & Render Staging Readiness
- Added `normalize_database_url()` in `services/api/src/orion_api/config.py` and wired it into `services/api/src/orion_api/db/session.py` and `infra/migrations/env.py` for managed `postgres://` / `postgresql://` URIs.
- Updated `Settings.validate_production_security()` for both `staging` and `production`, decoupling `ENABLE_SANDBOX_EXECUTION=false` startup from Docker while still failing closed on non-Docker adapters when sandbox execution is enabled.
- Added automatic TLS SSL options for `rediss://` brokers and exponential retry backoff (`min(300, 15 * 2^retries)`) in `services/worker/src/orion_worker/tasks.py`.
- Removed hardcoded staging/prod fallback secrets in `infra/docker-compose.yml`, updated `apps/web/Dockerfile` to `node:22-alpine`, and created `docs/ORION_RENDER_STAGING_DEPLOYMENT.md`.

---

## 2. Verification Results (Executed After Final Edits)

| Check | Command | Outcome |
| :--- | :--- | :--- |
| Lint | `uv run ruff check .` | Passed (`All checks passed!`) |
| Typecheck (Python) | `uv run mypy packages services scripts tests` | Passed (`0` issues across 157 files) |
| OpenAPI Contract | `uv run python scripts/export_openapi.py --check` | Passed (`exit 0`) |
| Python Vulnerability Audit | `uv run --with pip-audit pip-audit --desc --strict` | Passed (`No known vulnerabilities found`) |
| Python Tests + Coverage | `uv run pytest -v --cov=packages --cov=services --cov-report=term-missing` | **290 passed, 0 failed** (61% total; `security_scanner.py` 84%, `repo_checkout.py` 85%, `monitoring.py` 80%, `session.py` 91%, `crypto.py` 87%) |
| DB Migration Round-Trip | `alembic upgrade head -> downgrade base -> upgrade head` (temp SQLite) | Passed (`exit 0`) |
| Rust Release Binary Build | `cargo build --release --manifest-path apps/desktop/src-tauri/Cargo.toml` | Built cleanly (`orion-desktop.exe`) |
| Rust Integration Tests | `cargo test --release --manifest-path apps/desktop/src-tauri/Cargo.toml --test ...` (6 suites) | **11 passed, 0 failed** (`backend_profile_test`: 1, `config_test`: 1, `local_execution_test`: 2, `oauth_deep_link_test`: 3, `safe_archive_extract_test`: 2, `settings_test`: 2) |
| Desktop EXE Smoke Launch | Launched `orion-desktop.exe` cleanly on Windows | Launched & remained active before test shutdown |
| Desktop Frontend Tests | `npm run test --prefix apps/desktop` | **7 passed, 0 failed** (2 files) |
| Web Typecheck & Lint | `npm run typecheck --prefix apps/web` / `npm run lint --prefix apps/web` | Passed (`0` errors, `0` warnings) |
| Web Production Build | `npm run build --prefix apps/web` | Passed (`15/15` routes compiled) |
| Web & Desktop Runtime Audit | `npm audit --prefix apps/web --audit-level=moderate` / `npm audit --omit=dev --prefix apps/desktop --audit-level=moderate` | **0 vulnerabilities** (`apps/web`; `apps/desktop` runtime deps) |

---

## 3. Environment Scope & Constraints Notes
- All checks ran on Windows 11 locally without modifying live `orion.db` user data or `orion-postgres-staging`, and without pushing commits or opening PRs.
- External CLIs (`gitleaks`, `semgrep`, `pip-audit` subprocess inside scanner) and live Render staging deployment (`orion-postgres-staging`, Render Web/Worker containers, and live OAuth callback round-trips on hosted URLs) were verified via mocked transports/unit/integration tests locally rather than provisioning live Render services.
- Note on `apps/desktop` `devDependencies`: `vitest@2.1.9` development tooling reports 6 upstream dev-only advisories (`esbuild`, `tinypool`, `@vitest/mocker`) requiring a breaking `vitest@5` upgrade; `npm audit --omit=dev` (shipped bundle dependencies) has 0 vulnerabilities.
