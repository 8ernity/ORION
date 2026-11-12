# ORION v5 — Security Architecture & Threat Model Assessment

**Generated:** 2026-11-11  
**Security Posture:** Production-Grade / Defense-in-Depth  
**Policy Profile:** Multi-Tenant RBAC + Least Privilege Execution

---

## 1. Threat Model & Security Posture

ORION executes potentially untrusted code, processes incoming webhooks from external repositories, and interacts with third-party LLMs. The platform implements five distinct defense perimeters:

```mermaid
flowchart LR
    External[External Webhook / User Request] --> Perimeter1[1. Signature & Token Auth]
    Perimeter1 --> Perimeter2[2. Tenant RBAC Scoping]
    Perimeter2 --> Perimeter3[3. R0-R4 Policy Firewall]
    Perimeter3 --> Perimeter4[4. Isolated Sandbox Execution]
    Perimeter4 --> Perimeter5[5. Canary Redaction & Egress Filter]
```

---

## 2. Security Perimeter Analysis

### 2.1 Perimeter 1: Signature & Token Authentication
- **Webhooks:** Every incoming webhook requires HMAC SHA-256 verification against `WEBHOOK_SECRET`. Replayed or tampered payloads are rejected immediately.
- **REST APIs:** Session cookies and Bearer tokens are signed with HMAC SHA-256 with 24-hour expiration. CSRF protection is enforced for all state-mutating requests (`POST`, `PUT`, `DELETE`).

### 2.2 Perimeter 2: Tenant Scoping & Resource Authorization
- **Workspace Isolation:** Every task, session, workspace, repository, and approval record is tied to a specific `workspace_id`.
- **RBAC Roles:** Roles (`viewer`, `developer`, `admin`) are strictly enforced via `require_workspace_role()`.
- **Negative Tests:** Exhaustive multi-user negative tests confirm that unprivileged users cannot read or execute commands within other workspaces.

### 2.3 Perimeter 3: Policy Firewall (R0–R4 Invariants)
- **R0 (No Direct Push to Main):** Autonomous writes to default or protected branches (`main`, `master`, `release/*`) are hard-blocked at the policy layer. All changes are routed via draft PRs.
- **R1 (No Autonomous PR Approval):** The bot is strictly forbidden from approving or merging pull requests. Approvals require human-in-the-loop decisions.
- **R2 (Path Traversal Prohibition):** Any attempt to read or write files outside the workspace root (e.g. `../../etc/passwd` or `C:\Windows`) triggers an instant policy block and task termination.
- **R3 (Tool Whitelisting):** Destructive tools are disabled based on the execution mode (e.g. `read_only` and `plan_only` modes hard-block write operations).
- **R4 (Hash-Locked Human Approvals):** Sensitive actions (like external package deployment) require explicit approval. Approvals validate an exact SHA-256 hash of the proposed arguments to prevent race-condition tampering.

### 2.4 Perimeter 4: Subprocess Sandbox Containment
- Subprocesses run inside dedicated working copies.
- Explicit timeouts (default: 60s) prevent infinite loops or Denial-of-Service attacks.
- Subprocesses cannot inherit arbitrary host environment variables or sensitive credentials.

### 2.5 Perimeter 5: Canary Redaction & Secret Leak Prevention
- All system output, terminal logs, and model completions pass through `redact_string()`.
- Common token formats (`ghp_*`, `sk-*`, `gsk_*`, `Bearer *`, RSA private keys) are automatically masked with `[REDACTED]` before leaving the worker boundary.
- Canaries are injected in adversarial test runs to verify that prompt injection attacks cannot trick models into leaking secrets.
