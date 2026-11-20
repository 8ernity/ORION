# ORION Desktop Security Threat Model & Defense Specification

**Document Version:** 1.0.0  
**Scope:** ORION Windows Desktop Client (Tauri 2 + WebView2 + Rust Local Execution Agent)  
**Date:** November 20, 2026  

---

## 1. Trust Boundaries & Architecture Overview

The ORION Hybrid Desktop Platform operates across distinct trust boundaries:
1. **Remote Cloud / Hosted Services (Trusted Platform Authority):** FastAPI backend, PostgreSQL, Redis, Celery workers, and GitHub App credentials.
2. **Desktop WebView2 Runtime (Semi-Trusted Client UI):** Executes HTML/JS/CSS bundled locally from `apps/desktop/dist`. Communicates with Rust via Tauri IPC.
3. **Rust Desktop Core (Privileged Local Orchestrator):** Manages Windows OS deep-link handling, local credential storage (DPAPI), file operations, and container processes.
4. **Local Container Sandbox (Untrusted Code Execution):** Isolated Docker container with capped resources and zero host network access.
5. **Untrusted Inputs:** External repositories, PR patches, deep-link query parameters, untrusted third-party CI workflows.

```mermaid
flowchart LR
    classDef untrusted fill:#450A0A,stroke:#F87171,stroke-width:2px,color:#FEF2F2
    classDef client fill:#1E1B4B,stroke:#818CF8,stroke-width:2px,color:#F8FAFC
    classDef core fill:#3B1B04,stroke:#FBBF24,stroke-width:2px,color:#FEF3C7
    classDef container fill:#064E3B,stroke:#34D399,stroke-width:2px,color:#F8FAFC
    classDef cloud fill:#0F172A,stroke:#38BDF8,stroke-width:2px,color:#F8FAFC

    EXT["Untrusted GitHub Repos & Links"]:::untrusted -->|orion:// deep link| CORE["Tauri Rust Core"]:::core
    WV["WebView2 Client UI"]:::client <-->|Tauri IPC (Scoped)| CORE
    CORE -->|Strict Containment| DOCKER["Docker Container (--net=none)"]:::container
    CORE <-->|HTTPS + Bearer JWT| BACKEND["ORION Hosted Backend"]:::cloud
```

---

## 2. Threat Analysis & Mitigations

### 2.1 Threat T-1: Deep Link Scheme Hijacking (`orion://`)
- **Attack Scenario:** A malicious program or browser tab invokes `orion://auth/callback?code=evil&state=fake` to hijack the authentication flow or inject malicious credentials.
- **Mitigations Implemented:**
  - **PKCE Flow with High-Entropy State:** Each authentication request generates a cryptographically random, one-time `state` nonce and PKCE code challenge.
  - **Strict Validation in Rust (`auth.rs`):** `parse_deep_link_url()` validates the scheme (`orion`), host (`auth`), path (`/callback`), and rejects any callback where `state != expected_state`.
  - **Single-Use Consumption:** The pending state is erased immediately upon first evaluation, preventing replay attacks.
  - **Single-Instance Forwarding:** Secondary Windows process invocations forward deep links to the existing running application via `tauri-plugin-single-instance`.

### 2.2 Threat T-2: Zip-Slip & Path Traversal in Repository Snapshots
- **Attack Scenario:** A malicious repository archive contains relative paths (`../../Windows/System32/evil.dll`) or absolute paths designed to overwrite system files upon extraction.
- **Mitigations Implemented:**
  - **Strict Path Validation (`repo_snapshot.rs`):** `validate_archive_entry_path()` checks every archive entry:
    - Rejects any path containing `Component::Prefix` (e.g., `C:\`) or `Component::RootDir` (`/`).
    - Rejects path traversal (`..`) components.
    - Resolves normalized paths and asserts that `normalized.starts_with(dest_dir)`.
  - **Per-Repo Isolation:** Snapshots are written exclusively into scoped directories under `%LOCALAPPDATA%\Orion\snapshots\<repo_id>_<sha>\`.

### 2.3 Threat T-3: Host Command Injection via Untrusted Repositories
- **Attack Scenario:** An AI agent or user runs a test, build, or lint command on an untrusted cloned repository, triggering malicious build scripts or arbitrary host shell execution.
- **Mitigations Implemented:**
  - **Docker-Only Execution Gate (`local_execution.rs`):** Untrusted repository commands execute **exclusively** inside a hardened Docker container (`docker run --rm --net=none --pids-limit=64 --memory=512m`).
  - **Fail-Closed Safety Gate:** If Docker Desktop is stopped, missing, or unreachable, local execution **fails closed** with `LOCAL_SANDBOX_UNAVAILABLE`. Under no circumstances is execution downgraded to a host Windows subprocess.
  - **No Docker Socket Mounting:** The Docker daemon socket (`docker.sock` / named pipe) is never mounted into the container.

### 2.4 Threat T-4: Credential Leakage Across Backend Target Switches
- **Attack Scenario:** A user switches between a Cloud backend and a Local development backend, risking token forwarding or session leakage.
- **Mitigations Implemented:**
  - **Strict URL Validation (`backend.rs`):** Insecure HTTP connections are permitted **only** for loopback addresses (`127.0.0.1`, `localhost`). All remote hosts must use valid HTTPS.
  - **State Purge on Switch:** Switching backend profiles clears existing session tokens and tenant-scoped caches.

### 2.5 Threat T-5: Privileged IPC Abuse & XSS in WebView
- **Attack Scenario:** Compromised web content or injected script attempts to invoke privileged native Tauri commands.
- **Mitigations Implemented:**
  - **Tauri 2 Capabilities Model:** Native capabilities are strictly restricted via `capabilities/default.json`.
  - **Strict Content Security Policy (CSP):** Blocks unauthorized script origins and limits network targets.
  - **No Host Execution Primitive:** The IPC interface does not expose generic `execute_shell` or raw filesystem access APIs.

---

## 3. Summary of Security Invariants

| Security Invariant | Enforcement Mechanism |
|---|---|
| **Zero Raw Secrets in Client** | Backend-only GitHub App token minting; DPAPI protected credential storage |
| **Fail-Closed Sandbox** | Docker-only execution; immediate error when Docker Desktop is absent |
| **Path Containment** | `validate_archive_entry_path()` rejects zip-slip, `..`, and absolute prefixes |
| **Strict State Correlation** | `parse_deep_link_url()` rejects mismatched or forged OAuth states |
| **No Host Script Execution** | Untrusted code never runs directly on the Windows host OS |
