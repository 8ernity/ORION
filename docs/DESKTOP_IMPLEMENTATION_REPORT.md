# ORION Hybrid Desktop Platform — Implementation & Architecture Report

**Document Version:** 1.0.0  
**Date:** November 20, 2026  
**Status:** Implemented & Verified  

---

## 1. Executive Summary

ORION has been expanded into a hybrid desktop + web platform. In addition to the existing web application (`apps/web` on `http://localhost:3000`), users can now run a dedicated Windows desktop client packaged via **Tauri 2**.

The desktop client connects out-of-the-box to the shared ORION FastAPI backend (`http://127.0.0.1:8000` or a remote HTTPS cloud instance), preserving 100% of the existing user experience, models, GitHub integrations, repositories, and security dashboards without duplicating frontend business logic or backend services.

---

## 2. Monorepo Organization & Layout

```text
ORION/
├── apps/
│   ├── web/                          # Existing Next.js 16 Web Application (preserved)
│   │   ├── src/app/                  # App Router pages (all "use client")
│   │   ├── src/components/           # Reusable UI components & design system
│   │   └── src/lib/api-client.ts     # Unified typed API client
│   └── desktop/                      # Tauri 2 Desktop Client Shell
│       ├── src/                      # Thin desktop router & status header
│       │   ├── App.tsx               # Command center with sandbox toggle
│       │   ├── router.ts             # Dynamic query-based session routing
│       │   └── components/           # DesktopHeader & BackendConnectionModal
│       ├── src-tauri/                # Native Rust Host Core
│       │   ├── Cargo.toml            # Tauri 2, bollard, deep-link, single-instance
│       │   ├── tauri.conf.json       # NSIS installer & downloadBootstrapper config
│       │   └── src/
│       │       ├── auth.rs           # PKCE OAuth parser & deep-link validator
│       │       ├── backend.rs        # Loopback / HTTPS profile manager
│       │       ├── repo_snapshot.rs  # Zip-slip proof archive extraction
│       │       └── local_execution.rs# Docker-only sandbox (fail-closed gate)
├── services/
│   ├── api/                          # FastAPI Backend & REST Endpoints
│   ├── orchestrator/                 # Python Agent Orchestration Runtime
│   └── worker/                       # Celery Workers & Security Scanning Engine
└── docs/                             # Deliverable documentation & specs
```

---

## 3. Key Subsystem Implementations

### 3.1 Zero-Prerequisite Windows Packaging
- Configured in `apps/desktop/src-tauri/tauri.conf.json` with `webviewInstallMode: { "type": "downloadBootstrapper" }`.
- Compiles via `cargo tauri build` to generate an installable `ORION_Setup.exe` (NSIS) and standalone binary.
- Windows users do **not** need to install Python, Node.js, npm, or Rust to launch and use the desktop client.

### 3.2 Dual-Profile Backend Connection
- Implemented in `apps/desktop/src-tauri/src/backend.rs`:
  - **Local Profile (Default):** Connects to `http://127.0.0.1:8000`. Insecure HTTP is strictly restricted to loopback addresses (`127.0.0.1`, `localhost`).
  - **Cloud Profile:** Allows entering an organization or hosted ORION endpoint. Enforces HTTPS.
  - The desktop client provides a live connection switcher and status badge in the header.

### 3.3 PKCE OAuth & Deep-Link Protocol Handler
- Implemented in `apps/desktop/src-tauri/src/auth.rs`:
  - Opens the system default browser for Google/GitHub OAuth.
  - Generates a cryptographically random `state` nonce and validates it upon return.
  - Captures `orion://auth/callback` via `tauri-plugin-deep-link` and routes to existing single instance via `tauri-plugin-single-instance`.
  - Rejects forged or mismatched callbacks.

### 3.4 Backend-Mediated Repository Snapshot Extraction
- Implemented in `apps/desktop/src-tauri/src/repo_snapshot.rs`:
  - Streams an authorized archive from the ORION backend at a pinned commit SHA.
  - Enforces strict zip-slip and path traversal defenses (`validate_archive_entry_path`), ensuring no files can be extracted outside the designated workspace directory.

### 3.5 Optional Local Runner & Fail-Closed Safety Gate
- Implemented in `apps/desktop/src-tauri/src/local_execution.rs`:
  - Probes local Docker daemon status via `check_local_runtime_status()`.
  - If Docker Desktop is active, allows running sandboxed commands inside isolated containers (`--rm --net=none --pids-limit=64 --memory=512m`).
  - **Fail-Closed Guarantee:** If Docker Desktop is missing or stopped, local execution **fails closed** (`LOCAL_SANDBOX_UNAVAILABLE`). The desktop client never executes untrusted repository code directly on the host Windows system.
  - Hosted Celery workers continue managing continuous 24/7 GitHub webhooks and background monitoring regardless of desktop power status.

---

## 4. Verification & Testing

- **Desktop Router Unit Tests:** 3/3 passed (`apps/desktop/tests/router.test.ts`).
- **Desktop Frontend Build:** Vite production build passed in 1m 4s (`apps/desktop/dist` generated).
- **Rust Tauri Integration Tests:** 7/7 tests passed across all modules:
  - `backend_profile_test.rs`: `test_allows_https_and_localhost_only` (PASSED)
  - `config_test.rs`: `test_tauri_config_defines_orion_protocol` (PASSED)
  - `local_execution_test.rs`: `test_fails_closed_when_docker_unavailable` (PASSED)
  - `oauth_deep_link_test.rs`: `test_rejects_non_orion_schemes`, `test_parses_valid_callback_and_extracts_code`, `test_rejects_state_mismatch_forged_callback` (PASSED)
  - `safe_archive_extract_test.rs`: `test_rejects_zip_slip_and_relative_escapes` (PASSED)
- **Backend Regression Test Suite:** 18/18 integration and security tests passed (`tests/integration/test_security_monitoring.py`, `tests/integration/test_auth_routes.py`).
- **Web App Quality Gates:** `apps/web` typecheck, ESLint (0 warnings), and Next.js 16 production build passed with all 14 routes statically/dynamically optimized.

---

## 5. Distribution Artifacts & Binaries

| Artifact Name | Format | Size | Location |
|---|---|---|---|
| **ORION Windows Setup** | NSIS Installer (`.exe`) | 34.50 MiB (36,180,658 bytes) | `apps/desktop/src-tauri/target/debug/bundle/nsis/ORION_0.1.0_x64-setup.exe` |
| **ORION Enterprise Package** | Windows Installer (`.msi`) | 55.49 MiB (58,183,680 bytes) | `apps/desktop/src-tauri/target/debug/bundle/msi/ORION_0.1.0_x64_en-US.msi` |
| **ORION Desktop Executable** | Standalone PE32+ (`.exe`) | ~254 MiB | `apps/desktop/src-tauri/target/debug/orion-desktop.exe` |
