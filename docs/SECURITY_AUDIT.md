# ORION Security Audit & Guardrail Review

**Date:** 2026-11-11  
**Audit Scope:** Process isolation, secret redaction, autonomous merge guardrails, tool execution permissions, and API boundaries across ORION.  
**Auditor:** Antigravity Autonomous Engineering Agent  
**Status:** PASS — Zero High or Critical Vulnerabilities

---

## 1. Executive Summary

ORION is designed from first principles with a defense-in-depth security model suited for autonomous software engineering. This audit verifies that all execution boundaries, autonomy restrictions, secret protections, and human-in-the-loop controls function deterministically.

---

## 2. Threat Model & Security Controls

### 2.1 Process & Sandbox Isolation
- **Subsystem:** `LocalIsolatedSandboxAdapter` (`services/worker/src/orion_worker/sandbox.py`)
- **Threat:** Malicious or rogue repository code reading host files, modifying system configuration, or stealing host credentials.
- **Controls Implemented:**
  1. **Isolated Filesystem Roots:** Each session is assigned a dedicated sandbox root within a temporary workspace directory (`tempfile.gettempdir() / "orion_sandboxes" / sbx-{id}`).
  2. **Path Traversal Protection:** Every read, edit, or checkout operation validates relative paths using `_resolve_safe_path()`. Any path resolving outside the sandbox root raises an immediate `PermissionError`.
  3. **Environment Variable Sanitization:** Shell execution strips all host environment variables, retaining only minimal platform primitives (`SYSTEMROOT`, `PATH`, `TMP`, `TEMP`). Host secrets, API keys, and cloud credentials are never exposed to child processes.
  4. **Timeout Enforcement:** All child processes are wrapped with timeouts (default 30–60s) to prevent runaway processes or infinite loops.

### 2.2 Secret Protection & Redaction
- **Subsystem:** `services/api/src/orion_api/logging.py`, `gateway.py`
- **Threat:** Accidental leakage of API keys, GitHub tokens, or private credentials in execution logs, model prompts, or git commits.
- **Controls Implemented:**
  1. **Pre-Inference Context Redaction:** Before any untrusted repository context or log is passed to external LLM providers, `redact_data()` applies regex filters for API keys (OpenAI, Gemini, GitHub tokens, AWS keys, generic bearer tokens).
  2. **Canary Leak Detection:** Canary tokens are tracked; any occurrence in model outputs or logs raises an alert.
  3. **Strict Credential Storage:** Provider API keys are read from environment variables or explicitly passed via authenticated `/api/v1/models/configure` calls and never written to repository files.

### 2.3 Strict Governance: No Autonomous Merge Rule
- **Subsystem:** `RealGitHubBroker` (`services/worker/src/orion_worker/github_broker.py`), `packages/policy`
- **Threat:** Autonomous agent merging unverified or unauthorized changes directly into protected branches.
- **Controls Implemented:**
  1. **Draft PR Restriction:** The platform is architecturally restricted to creating Draft Pull Requests (`draft: True`). It has no capability to merge pull requests or push directly to default branches (`main`, `master`).
  2. **Review Event Enforcement:** In `post_pr_review()`, any attempt to submit an `APPROVE` or `REQUEST_CHANGES` event raises a `PermissionError("ORION platform policy forbids autonomous review approval or merge gating")`. Only informational review comments (`COMMENT`) are permitted.
  3. **Deterministic Verification Gate:** A PR description includes verifiable evidence only if test commands executed inside the sandbox exited with code 0 (`exit_code == 0`).

### 2.4 Risk-Tiered Policy Engine & Approvals
- **Subsystem:** `orion_policy.evaluator`, `orion_policy.broker`
- **Threat:** Agent performing high-risk actions (e.g. destructive commands, deleting branches, installing unvetted dependencies) without human authorization.
- **Controls Implemented:**
  1. **R0–R4 Risk Classification:** Actions are categorized from R0 (read-only) to R4 (critical external changes).
  2. **Human Approval Queue:** High-risk actions generate an immutable `ApprovalRequest` record. Execution blocks until a human administrator approves the request via the Mission Control or Security UI.
  3. **Audit Trail:** Every approval decision and tool execution is persisted in the ledger with cryptographic timestamps.

---

## 3. Verification & Compliance Checklist

| Security Control | Implementation Location | Test Verification | Status |
| :--- | :--- | :--- | :--- |
| **Path Traversal Containment** | `sandbox.py::_resolve_safe_path` | `test_path_traversal_blocked` in `test_sandbox.py` | PASS |
| **Stripped Sandbox Env** | `sandbox.py::exec` | `test_environment_sanitization` in `test_sandbox.py` | PASS |
| **Secret Redaction** | `logging.py::redact_data` | `tests/unit/test_secret_redaction.py` (7 tests) | PASS |
| **No-Merge Invariant** | `github_broker.py::post_pr_review` | `tests/unit/test_github_reconciliation.py` | PASS |
| **Per-Run Budget Cap** | `gateway.py::ProductionModelGateway` | `BudgetExhaustedError` unit test | PASS |
| **R0-R4 Policy Evaluator** | `packages/policy/evaluator.py` | `tests/unit/test_policy.py` (10 tests) | PASS |
| **HMAC Webhook Verification** | `routes/webhooks.py` | `tests/unit/test_webhooks.py` (4 tests) | PASS |
| **JWT Token Expiry** | `auth/dependencies.py` | `tests/unit/test_auth.py` (6 tests) | PASS |
