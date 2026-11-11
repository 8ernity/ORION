# ORION Remaining Issues & Future Roadmap

This document provides a transparent engineering audit of known limitations, deferred improvements, and next-phase architecture targets for ORION.

---

## 1. Sandbox Execution Plane

- **Current Implementation**:
  - `LocalIsolatedSandboxAdapter` provides single-node filesystem isolation in Windows/Linux temporary directories (`tempfile.gettempdir() / "orion_sandboxes" / sbx-{id}`).
  - Environment variables are stripped (`SYSTEMROOT`, `PATH` only), preventing API key leakage into sandboxed processes.
  - Commands run with path boundaries preventing traversal beyond the session workspace.
- **Production Target (Future Phase)**:
  - For distributed, multi-tenant cloud deployments, replace the local subprocess adapter with containerized gVisor / Firecracker / Docker sandboxes managed via a daemonized agent pool.
  - Persistent volume snapshots mounted via remote cloud storage (e.g. AWS EFS / GCP Filestore).

---

## 2. Terminal PTY vs Subprocess Execution

- **Current Implementation**:
  - Terminal tab in the Engineering Console executes atomic shell commands via `POST /api/v1/workspaces/{id}/terminal/exec` returning `stdout`, `stderr`, and `exit_code`.
- **Production Target (Future Phase)**:
  - For interactive programs (e.g. `vim`, `htop`, interactive REPLs), integrate full WebSocket PTY streaming via `xterm.js` and `pypty` / Docker exec stream.

---

## 3. GitHub OAuth Credential Storage

- **Current Implementation**:
  - Local development authentication provides mock / dev-bypass tokens (`dev-user-01`).
  - Production OAuth flow exists in `services/api/src/orion_api/routes/auth.py` requiring `GITHUB_CLIENT_ID` and `GITHUB_CLIENT_SECRET`.
- **Production Target (Future Phase)**:
  - In-browser GitHub App installation wizard with fine-grained repository permissions and KMS-encrypted credential storage.

---

## 4. Autonomous Merge Governance

- **Current Implementation**:
  - In strict compliance with safety requirements, all automated branches create **Draft Pull Requests** only.
  - Zero autonomous merges or automatic approvals are permitted in V1.
- **Production Target (Future Phase)**:
  - Configurable tier-based merge policies where low-risk documentation updates can be auto-merged only when 100% of policy checks and CI tests pass.
