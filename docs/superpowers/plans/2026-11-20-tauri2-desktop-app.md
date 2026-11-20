# ORION Hybrid Desktop Platform (Tauri 2) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a downloadable Windows desktop application (`ORION_Setup.exe` via Tauri 2) that connects to ORION's shared backend with full feature parity, secure system-browser OAuth, and an optional Docker-only local execution agent, while preserving the existing Next.js web application.

**Architecture:** A lightweight Tauri 2 desktop shell (`apps/desktop/src-tauri`) hosting a shared-component frontend (`apps/desktop`) connected via HTTPS/Bearer tokens to the FastAPI backend. Local repository operations and container testing run via a scoped Rust agent communicating with local Docker Desktop, while hosted Celery workers manage continuous 24/7 GitHub monitoring.

**Tech Stack:** Tauri 2 (`@tauri-apps/cli@^2`, `@tauri-apps/api@^2`), Rust (`cargo 1.97.1`), React 19, TypeScript, Next.js 16 (`apps/web`), Vite (for thin desktop static bundle), Tailwind CSS 4, FastAPI backend.

**Spec:** `docs/superpowers/specs/2026-11-20-tauri2-desktop-app-design.md`

## Global Constraints

- Do not package FastAPI, Python, SQLite, or Celery inside the default desktop installer.
- Preserve the existing `apps/web` Next.js application, its server/client components, and existing web routes.
- The installer must not require users to manually install Python, Node.js, or development tools merely to launch the desktop client.
- No arbitrary host command execution: untrusted repository commands execute in hardened Docker containers or are unavailable (fail closed).
- No silent external writes: creating GitHub branches, pushing code, or opening PRs must follow ORION's human approval gate.
- No secrets in application bundles, URLs, log files, JS source, or process arguments.
- Default to configured HTTPS hosted API in distributed builds; loopback `http://127.0.0.1:8000` is explicitly selected for developer mode.

## Review Focus

1. **Missing Docker Desktop on Local Runner:** User attempts local execution when Docker Desktop is closed; system must fail closed, display an explicit error, and offer hosted execution without running anything on the host Windows system.
2. **Malformed or Forged Deep Link:** Malicious app invokes `orion://auth/callback` with invalid or forged state/code; desktop OAuth handler must validate pending attempt correlation, reject forged inputs, and consume one-time state safely.
3. **Zip-Slip / Malicious Archive Extraction:** Private repository snapshot contains `../` or symlink traversal paths; Rust extractor must strictly reject traversal entries and keep files inside the scoped workspace directory.
4. **Backend Target Switching:** Switching between local development and cloud endpoints must purge active session credentials, clear workspace caches, and require re-authentication.
5. **Runtime Session ID Navigation:** Opening an arbitrary runtime session ID in the desktop client must load the session via query parameters (`/workspace?session=<id>`) and recover gracefully without 404.

---

### Task 1: Desktop Shell Setup & Shared Frontend Routing Adapter

**Files:**
- Create: `apps/desktop/package.json`
- Create: `apps/desktop/vite.config.ts`
- Create: `apps/desktop/index.html`
- Create: `apps/desktop/src/main.tsx`
- Create: `apps/desktop/src/router.tsx`
- Modify: `package.json` (add `apps/desktop` to workspaces if monorepo)
- Test: `apps/desktop/tests/router.test.tsx`

**Interfaces:**
- Consumes: `apps/web/src/components/*`, `apps/web/src/lib/api-client.ts`, `apps/web/src/types/contracts.ts`
- Produces: Desktop static entrypoint serving `/` and `/workspace?session=<id>` sharing existing React UI.

- [ ] **Step 1: Write router test for desktop query-based session loading**

```tsx
// apps/desktop/tests/router.test.tsx
import { render, screen } from "@testing-library/react";
import { parseDesktopRoute } from "../src/router";

describe("Desktop Router Adapter", () => {
  it("resolves session id from query params on /workspace", () => {
    const route = parseDesktopRoute("/workspace?session=session-123");
    expect(route.name).toBe("workspace");
    expect(route.sessionId).toBe("session-123");
  });

  it("defaults to dashboard on root path", () => {
    const route = parseDesktopRoute("/");
    expect(route.name).toBe("dashboard");
    expect(route.sessionId).toBeUndefined();
  });
});
```

- [ ] **Step 2: Run test to verify it fails**

Run: `npx vitest run apps/desktop/tests/router.test.tsx`  
Expected: FAIL (files not yet created).

- [ ] **Step 3: Implement `parseDesktopRoute` and Vite desktop host in `apps/desktop`**

Implement Vite + React host importing Tailwind CSS and existing `apps/web` components, with client-side query routing for `/workspace?session=...`.

- [ ] **Step 4: Run test to verify it passes**

Run: `npx vitest run apps/desktop/tests/router.test.tsx`  
Expected: PASS.

- [ ] **Step 5: Verify build succeeds**

Run: `cd apps/desktop && npm run build`  
Expected: Produces static files in `apps/desktop/dist` with 0 errors.

---

### Task 2: Tauri 2 Core Scaffold & Deep-Link Capabilities

**Files:**
- Create: `apps/desktop/src-tauri/Cargo.toml`
- Create: `apps/desktop/src-tauri/tauri.conf.json`
- Create: `apps/desktop/src-tauri/capabilities/default.json`
- Create: `apps/desktop/src-tauri/src/main.rs`
- Create: `apps/desktop/src-tauri/src/lib.rs`
- Test: `apps/desktop/src-tauri/tests/config_test.rs`

**Interfaces:**
- Consumes: Tauri 2 plugins (`single-instance`, `deep-link`, `shell`)
- Produces: Native Windows application binary hosting WebView2 with protocol `orion://` registered.

- [ ] **Step 1: Write integration test for configuration and capabilities**

```rust
// apps/desktop/src-tauri/tests/config_test.rs
#[test]
fn test_tauri_config_defines_orion_protocol() {
    let conf_str = include_str!("../tauri.conf.json");
    let conf: serde_json::Value = serde_json::from_str(conf_str).expect("Valid JSON");
    assert_eq!(conf["identifier"], "com.orion.security.desktop");
    let schemes = conf["plugins"]["deep-link"]["schemes"].as_array().expect("schemes list");
    assert!(schemes.iter().any(|s| s == "orion"));
}
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cargo test --test config_test --manifest-path apps/desktop/src-tauri/Cargo.toml`  
Expected: FAIL.

- [ ] **Step 3: Implement `tauri.conf.json`, `Cargo.toml`, and `lib.rs` with single-instance & deep-link**

Configure Tauri 2 with app identifier `com.orion.security.desktop`, window dimensions `1280x820`, Windows WebView2 bootstrapper, and `orion://` scheme registration.

- [ ] **Step 4: Run test to verify it passes**

Run: `cargo test --test config_test --manifest-path apps/desktop/src-tauri/Cargo.toml`  
Expected: PASS.

---

### Task 3: Backend Profile Manager & Connection Health (Rust + IPC)

**Files:**
- Create: `apps/desktop/src-tauri/src/backend.rs`
- Create: `apps/desktop/src-tauri/src/commands/backend.rs`
- Modify: `apps/desktop/src-tauri/src/lib.rs`
- Test: `apps/desktop/src-tauri/tests/backend_profile_test.rs`

**Interfaces:**
- Consumes: Tauri State (`BackendConfig`)
- Produces: `get_backend_target() -> BackendProfile`, `set_backend_target(url: String) -> Result<BackendProfile, String>`

- [ ] **Step 1: Write unit tests for backend profile validation**

```rust
// apps/desktop/src-tauri/tests/backend_profile_test.rs
use orion_desktop::backend::{validate_backend_url, BackendProfile};

#[test]
fn test_allows_https_and_localhost_only() {
    assert!(validate_backend_url("https://api.orion-security.io").is_ok());
    assert!(validate_backend_url("http://127.0.0.1:8000").is_ok());
    assert!(validate_backend_url("http://localhost:8000").is_ok());
    assert!(validate_backend_url("http://remote-insecure.com").is_err());
}
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cargo test --test backend_profile_test --manifest-path apps/desktop/src-tauri/Cargo.toml`  
Expected: FAIL.

- [ ] **Step 3: Implement `backend.rs` and IPC commands**

Implement URL validation (rejecting non-loopback HTTP), config persistence in Windows local AppData, and IPC commands for getting/setting target profile.

- [ ] **Step 4: Run test to verify it passes**

Run: `cargo test --test backend_profile_test --manifest-path apps/desktop/src-tauri/Cargo.toml`  
Expected: PASS.

---

### Task 4: PKCE OAuth & Deep-Link Protocol Handler (Rust + TypeScript)

**Files:**
- Create: `apps/desktop/src-tauri/src/auth.rs`
- Create: `apps/desktop/src-tauri/src/commands/auth.rs`
- Create: `apps/desktop/src/lib/desktop-auth.ts`
- Modify: `apps/desktop/src-tauri/src/lib.rs`
- Test: `apps/desktop/src-tauri/tests/oauth_deep_link_test.rs`

**Interfaces:**
- Consumes: Tauri `deep-link` events, Windows Credential Manager / DPAPI
- Produces: `start_browser_oauth(provider: String) -> String`, `handle_deep_link_callback(url: String) -> Result<Session, AuthError>`

- [ ] **Step 1: Write tests for deep-link parsing and PKCE verifier correlation**

```rust
// apps/desktop/src-tauri/tests/oauth_deep_link_test.rs
use orion_desktop::auth::{parse_deep_link_url, PendingOAuthState};

#[test]
fn test_parses_valid_callback_and_extracts_code() {
    let url = "orion://auth/callback?code=test-auth-code&state=expected-state-123";
    let res = parse_deep_link_url(url, "expected-state-123").expect("Valid callback");
    assert_eq!(res.code, "test-auth-code");
}

#[test]
fn test_rejects_state_mismatch_forged_callback() {
    let url = "orion://auth/callback?code=attacker-code&state=wrong-state";
    let res = parse_deep_link_url(url, "expected-state-123");
    assert!(res.is_err());
}
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cargo test --test oauth_deep_link_test --manifest-path apps/desktop/src-tauri/Cargo.toml`  
Expected: FAIL.

- [ ] **Step 3: Implement `auth.rs` and deep link handling**

Implement PKCE verifier generation, state correlation storage, system browser opening via `opener` / `tauri-plugin-shell`, callback code extraction, and Windows DPAPI credential storage.

- [ ] **Step 4: Run test to verify it passes**

Run: `cargo test --test oauth_deep_link_test --manifest-path apps/desktop/src-tauri/Cargo.toml`  
Expected: PASS.

---

### Task 5: Backend-Mediated Repository Snapshot & Safe Local Extraction

**Files:**
- Create: `apps/desktop/src-tauri/src/repo_snapshot.rs`
- Create: `apps/desktop/src-tauri/src/commands/repo_snapshot.rs`
- Modify: `apps/desktop/src-tauri/src/lib.rs`
- Test: `apps/desktop/src-tauri/tests/safe_archive_extract_test.rs`

**Interfaces:**
- Consumes: Backend API `/repos/{id}/snapshot?sha={sha}`
- Produces: `prepare_repository_snapshot(repo_id: String, sha: String) -> Result<String, SnapshotError>`

- [ ] **Step 1: Write test for zip-slip and path-traversal rejection**

```rust
// apps/desktop/src-tauri/tests/safe_archive_extract_test.rs
use orion_desktop::repo_snapshot::validate_archive_entry_path;
use std::path::Path;

#[test]
fn test_rejects_zip_slip_and_relative_escapes() {
    let dest_dir = Path::new("C:\\Users\\user\\AppData\\Local\\Orion\\workspaces\\w1");
    assert!(validate_archive_entry_path(dest_dir, "src/main.rs").is_ok());
    assert!(validate_archive_entry_path(dest_dir, "../outside.txt").is_err());
    assert!(validate_archive_entry_path(dest_dir, "C:\\Windows\\System32\\bad.dll").is_err());
    assert!(validate_archive_entry_path(dest_dir, "..\\..\\evil.sh").is_err());
}
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cargo test --test safe_archive_extract_test --manifest-path apps/desktop/src-tauri/Cargo.toml`  
Expected: FAIL.

- [ ] **Step 3: Implement `repo_snapshot.rs` and extraction logic**

Implement authenticated download from the ORION backend, size checks, strict archive path containment (preventing zip-slip and symlink reparse escapes), and storage in `%LOCALAPPDATA%\Orion\snapshots\<repo_id>_<sha>\`.

- [ ] **Step 4: Run test to verify it passes**

Run: `cargo test --test safe_archive_extract_test --manifest-path apps/desktop/src-tauri/Cargo.toml`  
Expected: PASS.

---

### Task 6: Secure Docker-Only Local Runner & Fail-Closed Safety Gate

**Files:**
- Create: `apps/desktop/src-tauri/src/local_execution.rs`
- Create: `apps/desktop/src-tauri/src/commands/local_execution.rs`
- Modify: `apps/desktop/src-tauri/src/lib.rs`
- Test: `apps/desktop/src-tauri/tests/local_execution_test.rs`

**Interfaces:**
- Consumes: `bollard` (Docker Engine API)
- Produces: `check_local_runtime_status() -> RuntimeStatus`, `request_container_execution(grant: TaskGrant) -> Result<ExecutionResult, ExecutionError>`

- [ ] **Step 1: Write unit tests for Docker runtime status and fail-closed gate**

```rust
// apps/desktop/src-tauri/tests/local_execution_test.rs
use orion_desktop::local_execution::{ExecutionEngine, RuntimeStatus};

#[tokio::test]
async fn test_fails_closed_when_docker_unavailable() {
    let engine = ExecutionEngine::new_mock_unavailable();
    let status = engine.check_runtime_status().await;
    assert_eq!(status.docker_available, false);
    
    let exec_res = engine.execute_command("pytest", &[]).await;
    assert!(exec_res.is_err());
    assert_eq!(exec_res.unwrap_err().code(), "LOCAL_SANDBOX_UNAVAILABLE");
}
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cargo test --test local_execution_test --manifest-path apps/desktop/src-tauri/Cargo.toml`  
Expected: FAIL.

- [ ] **Step 3: Implement `local_execution.rs` with `bollard` and resource limits**

Implement Docker socket probe (`check_local_runtime_status`), container execution with capped CPU, memory, no-new-privileges, network-disabled by default, and strict fail-closed error returns when Docker Desktop is absent.

- [ ] **Step 4: Run test to verify it passes**

Run: `cargo test --test local_execution_test --manifest-path apps/desktop/src-tauri/Cargo.toml`  
Expected: PASS.

---

### Task 7: Desktop UI Header, Connection Bar & Local Sandbox Controls

**Files:**
- Create: `apps/desktop/src/components/DesktopHeader.tsx`
- Create: `apps/desktop/src/components/BackendConnectionModal.tsx`
- Create: `apps/desktop/src/components/LocalSandboxIndicator.tsx`
- Modify: `apps/desktop/src/main.tsx`
- Test: `apps/desktop/tests/DesktopHeader.test.tsx`

**Interfaces:**
- Consumes: Tauri IPC (`get_backend_target`, `check_local_runtime_status`)
- Produces: Header with connection state (`CLOUD_CONNECTED`, `LOCAL_BACKEND_CONNECTED`, `DOCKER_UNAVAILABLE`), backend switcher, and local sandbox toggle.

- [ ] **Step 1: Write React testing library test for DesktopHeader**

```tsx
// apps/desktop/tests/DesktopHeader.test.tsx
import { render, screen } from "@testing-library/react";
import { DesktopHeader } from "../src/components/DesktopHeader";

describe("DesktopHeader Component", () => {
  it("renders connection status badge and target backend", () => {
    render(<DesktopHeader backendUrl="https://api.orion.local" dockerAvailable={false} />);
    expect(screen.getByText(/api.orion.local/i)).toBeInTheDocument();
    expect(screen.getByText(/Docker Unavailable/i)).toBeInTheDocument();
  });
});
```

- [ ] **Step 2: Run test to verify it fails**

Run: `npx vitest run apps/desktop/tests/DesktopHeader.test.tsx`  
Expected: FAIL.

- [ ] **Step 3: Implement DesktopHeader and status modals**

Build the header incorporating connection status, window minimize/maximize/close controls, and connection profile selector.

- [ ] **Step 4: Run test to verify it passes**

Run: `npx vitest run apps/desktop/tests/DesktopHeader.test.tsx`  
Expected: PASS.

---

### Task 8: Windows Packaging, NSIS Installer Build & Acceptance Verification

**Files:**
- Create: `docs/DESKTOP_IMPLEMENTATION_REPORT.md`
- Create: `docs/DESKTOP_SECURITY_THREAT_MODEL.md`
- Create: `docs/DESKTOP_WINDOWS_RELEASE_CHECKLIST.md`
- Modify: `package.json` (add root `desktop:build` script)
- Test: Verification matrix execution

**Interfaces:**
- Consumes: `cargo tauri build`
- Produces: `ORION_Setup.exe` (NSIS installer) and release documentation.

- [ ] **Step 1: Add build scripts to root `package.json`**

```json
"desktop:dev": "npm run --prefix apps/desktop dev",
"desktop:build": "npm run --prefix apps/desktop build && cargo tauri build --manifest-path apps/desktop/src-tauri/Cargo.toml"
```

- [ ] **Step 2: Build desktop frontend distribution**

Run: `npm run --prefix apps/desktop build`  
Expected: Generates static assets in `apps/desktop/dist`.

- [ ] **Step 3: Execute `cargo tauri build` to compile the Windows NSIS Installer**

Run: `cargo tauri build --manifest-path apps/desktop/src-tauri/Cargo.toml`  
Expected: Generates `ORION_Setup.exe` in `apps/desktop/src-tauri/target/release/bundle/nsis/`.

- [ ] **Step 4: Execute Full Regression and Quality Gates**

Run:
1. `pytest tests/integration/test_security_monitoring.py`
2. `pytest tests/integration/test_auth_routes.py`
3. `cd apps/web && npm run typecheck && npm run lint`
4. `cargo test --manifest-path apps/desktop/src-tauri/Cargo.toml`  
Expected: ALL test suites PASS with 0 errors.

- [ ] **Step 5: Write Deliverable Documentation**

Generate `docs/DESKTOP_IMPLEMENTATION_REPORT.md`, `docs/DESKTOP_SECURITY_THREAT_MODEL.md`, and `docs/DESKTOP_WINDOWS_RELEASE_CHECKLIST.md` documenting verified acceptance criteria.
