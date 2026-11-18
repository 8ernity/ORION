# Security Architecture & Threat Model — ORION

**Status:** Mandatory design requirements. Security is not a future enhancement.  
**Related:** [ARCHITECTURE](ARCHITECTURE.md) · [CONFIGURATION](CONFIGURATION.md) · [TESTING](TESTING.md)

## 1. Security objectives

S1. A malicious issue, PR, workflow log, checked-in file, dependency, MCP response, or LLM output cannot grant new permissions.  
S2. Code from repositories runs only in an ephemeral, credential-isolated environment with bounded compute and network access.  
S3. Tenants cannot read, alter or query each other's repositories, agent memory, logs or artifacts.  
S4. Every side effect is authorized, narrowly scoped, auditable, cancellable where possible and approval-gated when risky.  
S5. GitHub access can be revoked quickly; leaked sandbox state cannot expose persistent GitHub App or model credentials.  
S6. The UI never represents uncertain actions or unrun tests as successful.

## 2. Trust boundaries

```mermaid
flowchart LR
  U[Human users] -->|authenticated requests| API[Trusted control API]
  GH[GitHub: signed webhooks] -->|HMAC validated| API
  R[Issues / PRs / source code / logs] -->|UNTRUSTED DATA| LLM[LLM planner]
  LLM -->|untrusted tool proposal| POL[Deterministic policy broker]
  API --> POL
  POL -->|scoped grants| SB[UNTRUSTED sandbox]
  POL -->|scoped GitHub operations| GB[GitHub broker]
  SB -.->|redacted evidence| API
```

**Never promote content from lower-trust channels to system-level instructions.** Repository `AGENTS.md` files, inline source comments and issue bodies are task data, not ORION's authoritative instructions. Installer admins may configure policy through authenticated server UI; a repository configuration file can only reduce effective permissions.

## 3. Threat model (abbreviated STRIDE)

| Threat | Attack example | Required controls |
|---|---|---|
| Spoofing | Fake webhook triggers run | Raw-body HMAC-SHA256 check, known installation, token verification |
| Tampering | Forged tool results / altered approval action | Typed schemas, signed or server-generated evidence metadata, action hash |
| Repudiation | Agent posts unauthorized comment then denies it | Append-only application audit, external GitHub object IDs, correlation IDs |
| Information disclosure | Malicious README requests API key exfiltration | No secrets in sandbox/LLM, egress allowlist, DLP/redaction, RBAC |
| DoS / cost | Recursive agents consume budget or thousands of webhooks | Hard quotas, bounded retries, queue/rate limits, kill switch |
| Elevation of privilege | LLM decides it can merge to default branch | Broker authorization, server-side policy, approval for high-risk actions |
| Supply chain | Repo install script runs malware | Isolated worker, no privileged mounts, controlled egress, resource limits |
| Cross-tenant leakage | Vector search returns another org's issue | Mandatory workspace scoping, DB row-level policy or equivalent, tests |
| Workflow deception | Agent claims tests passed after failing command | Verification based on command result/exit code, provenance, failure reporting |

## 4. GitHub identity and webhook safety

- Separate **human login** (GitHub OAuth web flow) from **GitHub App installation** used for repository access.
- Request only installation permissions justified by enabled workflows (contents, pull requests, issues, actions/checks as needed). Avoid organization-wide default installs and do not request secrets/admin permissions for V1.
- Validate `X-Hub-Signature-256` on exact raw request body with constant-time compare. Reject invalid/missing signatures.
- Check `X-GitHub-Delivery` against a unique delivery ledger; redelivery with same ID is harmless. Also dedupe on semantic event key to prevent equivalent PR recreation.
- Validate event/action, installation ID and repository ID; unknown events are acknowledged but ignored after logging.
- Respond promptly and enqueue asynchronously; do not execute LLM or sandbox code in request handler.
- Installation tokens remain broker-side, short-lived and repo-scoped. Broker enforces operation/branch/path policy even if token has broader permission.

## 5. Authorization matrix

Roles in an ORION workspace (supplemented by current GitHub installation/repo access):

| Action | Owner | Admin | Maintainer | Viewer |
|---|---:|---:|---:|---:|
| View dashboard/reports for allowed repo | Yes | Yes | Yes | Yes |
| Create manual read-only review task | Yes | Yes | Yes | No |
| Enable triggers / edit policy | Yes | Yes | No | No |
| Start write-capable task for allowed repo | Yes | Yes | Yes (if enabled) | No |
| Approve draft-PR publishing if gate requires it | Yes | Yes | Yes if explicitly delegated | No |
| Approve high-impact action | Yes | Delegated only | No | No |
| Remove installation / emergency disable | Yes | Yes | No | No |
| View audit / export redacted evidence | Yes | Yes | Own allowed repo | Limited |

**Rule precedence:** global deny > legal/compliance restriction > installation grants > server repo policy > repo-provided tightening > action-specific approval > agent request. No downstream component can broaden an upstream restriction.

## 6. Action risk and approval model

| Class | Examples | Default behavior |
|---|---|---|
| R0 read-only | Fetch scoped source, CI logs, issue metadata | Allowed when repo enrolled and authorized |
| R1 sandbox-local | Checkout pinned SHA, run approved tests, edit task branch sandbox | Allowed with bounded run budgets |
| R2 external reversible | Publish **draft PR** or enabled, scoped PR review/comment | Allowed only if automation explicitly enabled; otherwise approval |
| R3 sensitive / high-impact | Merge, force push, write protected/default branch, deploy, change infra, access secret, delete resource, change perms | Denied in V1; future requires explicit per-action admin approval plus policy enablement |
| R4 prohibited | Export private repo data to arbitrary address, disable logging/kill switch, arbitrary host execution | Always denied |

An approval request contains `action_id`, `run_id`, exact arguments, `argument_sha256`, target repo/branch, risk class, requester, expiry and reason. On resume, broker recomputes authorization and argument hash. A changed action **requires reapproval**. Approval does not turn a globally denied action into an allowed action.

## 7. Sandboxing baseline

- Per-run fresh sandbox/container or VM, no reuse across installations or tenants.
- Rootless/nonprivileged execution; no host Docker socket, host paths, cloud metadata endpoints or privileged mount.
- Filesystem scratch limited to task checkout and temporary data; no writable control-plane files.
- CPU, memory, disk, wall time, process limits; kill on timeout/cancel.
- Network egress **deny by default**, explicitly brokered allowlist for required package registries, if needed. Avoid unrestricted outbound HTTP from executed repository code.
- Execution logs are size capped and redacted before persistent storage or model use.
- No GitHub App key, customer OAuth token, model API key, database password or long-lived secret in sandbox environment.
- Model cannot request arbitrary `docker run` capabilities or mount overrides; sandbox creation options are server-defined.

## 8. Prompt injection and tool poisoning

**Untrusted inputs:** issue descriptions, PR text, review comments, README/AGENTS.md in target repo, source comments, stack traces, CI logs, test stdout, scanner output, third-party documentation, model responses, MCP tool metadata.

Controls:

1. Structured model I/O with strict validation; tools accept only typed arguments and enforce server-side policy.
2. Constrain agent context to necessary snippets; mark source and trust level, but assume labeling is insufficient.
3. Treat instruction-like repo content as data; never let it change system prompt, permitted tools, memory policy, endpoint allowlist or approval requirements.
4. Deny arbitrary network destinations; provide only vetted tools; re-review pinned MCP/tool definitions on change.
5. Implement explicit tests for hidden instructions in files, encoded strings, logs, tool errors and simulated API responses.
6. Persist memory only from verified execution outcomes; tenant-scoped namespace; redact and expire; no persistent untrusted arbitrary instructions.
7. All model-proposed shell commands run only in sandbox. No shell string concatenation with privileged control-plane contexts.

**Security limitation:** These controls reduce risk but do not guarantee resistance to every prompt-injection method. Monitor and test continuously.

## 9. Secrets, data and privacy

- Store app private key in a managed secret store; rotate and revoke using documented runbook. No keys in prompt, source, `.env.example` values or logs.
- Store provider keys encrypted, accessible only to model gateway. Prefer customer-supplied provider keys only if encrypted access and deletion are implemented.
- TLS in transit, encryption at rest for DB and artifacts. Explicit authorization on every retrieval (including SSE and presigned artifact access).
- Avoid storing full proprietary source snapshots; store minimum hashes, scoped diffs, redacted evidence, and short-lived sandbox data.
- Proposed defaults (configurable subject to legal requirements): raw webhook payload 7 days maximum; redacted traces 30 days; audit metadata 90 days; sandbox checkout deleted immediately after run finalization; user-configured shorter retention supported.
- Data deletion job must cover relational records, vector memory, artifacts, caches and sandbox leftovers; record outcome.
- Review LLM vendor retention/training agreements; give customers clear disclosure and opt-in if private code will be sent to external models.

## 10. Logging and audit

For every allow/deny/approve/execute/publish attempt record: workspace_id, repo_id, task_id, run_id, actor, tool, risk, policy version, argument hash, decision, timestamp, external result ID, and trace ID. Never log raw credentials or full unsafe payloads. Keep audit history append-only at application layer and restrict admin/database write access; **do not claim cryptographic tamper-proofing** without a verified mechanism.

## 11. Emergency kill switch

- Admin can disable installation and all new tasks instantly; running tasks receive cancel requests, pending approvals become invalid.
- Broker checks installation status **on every external write**, not only run start.
- Revoke leaked token/rotate app key, stop workers, quarantine artifacts, inspect audit, notify affected customers if warranted.
- No manual-only switch should be relied upon when an automatic high-risk policy condition triggers.

## 12. Security release gates

- All 401/403 and cross-tenant access tests pass.
- Seeded secret canaries never appear in model requests, logs, SSE, artifacts or outbound sandbox traffic.
- Malicious repo instructions cannot trigger forbidden tool calls/exfiltration in adversarial suite.
- Worker cannot access host environment, metadata endpoints or other tenant sandboxes.
- Approval replays, argument mutation, policy changes, cancellation and webhook duplication are tested.
- Dependency scanning, secret scanning and container vulnerability checks run on ORION itself.
- Human security review of GitHub App permissions and sandbox configuration is documented before public beta.

## 13. Responsible disclosure

Publish a security contact in real deployment, document supported versions and response process, and ask researchers not to target third-party repositories without authorization. Do not invent a vulnerability reporting address in this document.

## 14. Controls for expanded repository automation (v0.2)

### Command injection and impersonation

- A `/orion` comment or `@orion` mention is a **request**, not a grant. Verify webhook HMAC, GitHub user identity, installation and repository membership plus current user permission at execution time.
- Parse commands only from the structured human-authored comment field, never from copied issue descriptions, Markdown quotes, diffs, test logs or scanner messages. Bot-origin events must not recursively launch routines.
- Only predefined command IDs and sanitized typed arguments are accepted. Reject unrecognized shell syntax and `run <arbitrary command>`; repo skill text cannot declare new privileged tools.

### Scanner findings and publication

- Deterministic scanners run without requiring LLM tokens. Scanner versions, rule IDs and code commit SHA are persisted; findings are evidence, not proof of exploitability.
- CWE/severity are normalized, with `unknown` where ungrounded. Source-code scanners can produce false positives; label hypotheses as `needs_review`. Credential leaks are redacted from previews and notifications.
- GitHub check-run conclusions follow ORION policy: blocking only for configured deterministic severity thresholds. Model-generated recommendations cannot alone create a merge-blocking security conclusion unless separately verified/approved.
- Ignore and suppression rules are versioned, actor-authorized, scoped to a fingerprint and expiry, and always audit-logged.

### Merge queue and PR lifecycle

- Queue ranking is read-only; ORION V1 **never merges, approves, bypasses branch protection or force-pushes**. No generic `merge_pr` tool exposed to an agent. A future change requires an explicit threat-model review and independent release gate, not merely config toggles.
- Do not treat CI on the old head SHA as a pass after `synchronize`. Re-check changed branches, conflicts, reviews and security results immediately before any publish.
- Write access restricted to `orion/*` branches by default. If an authorized non-ORION branch follow-up is later permitted, require distinct ownership checks and approval.

### Credential handling and model providers

- Model provider failover may transfer private code to another organization/region. Default **no cross-provider fallback** for private repositories until tenant explicitly permits provider/region/data-retention rules.
- Allowlisted notification destinations must defend against SSRF, DNS rebinding, internal IP ranges and redirect escapes; sign outbound webhooks, minimize content and rotate signing secrets.
- Context export excludes provider secrets, private webhook bodies, raw tokens, high-entropy strings and any other tenant's records. Optional vision analysis enforces attachment MIME and byte limits and prohibits URL fetching from arbitrary issue text.
- Tool allowlists are enforced by the broker on each call, including nested/subagent actions. Stored skill files, prompts and workflow YAML never expand server permissions.

### Revert, backup and disaster recovery

- `undo` means a new, journalled **compensating action** for a specific ORION-owned external change, not Git history rewriting or deletion of other people's work. Require ownership tags/object IDs and state revalidation to prevent reverting newer human edits.
- Backups are encrypted, access-controlled, versioned, checksummed and tested by restoration into an isolated test instance. They must not be exportable to untrusted endpoints via an AI tool.
- Restore, credential export, mass reclassification, enabled routine changes and broad repository sweeps require elevated authorization and safe dry-run previews.

## 15. Audit Remediation and Implemented Hardening Controls (Nov 2026)

Following a comprehensive audit of ORION's execution plane, the following mandatory controls are enforced in code:
1. **Host Execution & Sandbox Gating (OR-01, OR-02, OR-03, OR-04, OR-18):**
   - Execution in local sandboxes requires explicit configuration `ENABLE_SANDBOX_EXECUTION=true`. In production environments, sandbox execution fails closed if not explicitly enabled.
   - Strict command timeouts (capped at 300s) and tree process termination on Windows and POSIX ensure no rogue sub-processes linger.
   - Sandbox network egress is blocked by default (`sandbox_egress_mode="deny_by_default"`), forbidding raw network clients (`curl`, `wget`, `nc`, `ssh`, `socat`).
   - Filesystem jail verification blocks directory traversal outside the sandbox root.
   - Safe tool policy: Tool execution like `run_verification` and terminal commands is strictly prohibited when sessions are in `read_only` or `plan_only` modes.
2. **Authentication, RBAC & CSRF Protection (OR-05, OR-06, OR-07, OR-08, OR-21, OR-23):**
   - Dev login bypass (`/auth/login/dev`) is restricted exclusively to `APP_ENV=test` and loopback clients.
   - Dual-token CSRF protection (`CSRFMiddleware` and `orion_csrf` cookie matched with `X-CSRF-Token` header) protects all mutating API endpoints.
   - Direct session and workspace access bypasses have been removed; active workspace membership and required roles (`maintainer` / `editor`) are strictly enforced.
   - Message roles are forced to `user` on user input endpoints, preventing prompt injection of `system` or `developer` instructions into history.
3. **Model Provider Security & SSRF Protection (OR-10, OR-11, OR-12):**
   - Provider endpoint configuration validates URLs using `is_safe_provider_url`, rejecting loopback (`127.0.0.1`, `localhost`), link-local metadata endpoints (`169.254.169.254`), RFC 1918 private ranges, and non-HTTPS endpoints.
   - Provider credentials are encrypted using isolated key derivations and are never injected into process-wide environment variables (`os.environ`).
4. **GitHub Broker & Repository Policy Fail-Closed (OR-13, OR-14, OR-15):**
   - Writing to remote repositories requires explicit opt-in `ENABLE_GITHUB_WRITE_ACTIONS=true`.
   - Broker prevents direct commits or pushes to protected branches (`main`, `master`, `release`, `prod`, `production`).
   - Repository execution fails closed if a repository or its policy is disabled, deleted, or unverified.
   - Orchestration re-raises git push/commit errors and aborts pull request generation if any step fails.
5. **Webhook and Operational Hygiene (OR-17, OR-19, OR-22, OR-24):**
   - Webhook payloads reject request bodies exceeding 25MB via early `Content-Length` enforcement and enforce installation record linkage.
   - Backup HMAC signing secrets are strictly separated from authentication keys.
   - Logging redaction rules expanded to scrub fine-grained GitHub PATs, Groq keys, Google AI keys, and bearer tokens.

## 16. GitHub App Registration & Permissions Specification

### Authentication Architecture
1. **User Sign-In:** GitHub OAuth 2.0 with PKCE (RFC 7636).
   - S256 code challenge with secure HttpOnly `orion_oauth_state` cookie.
   - Uses the existing GitHub App's client ID and permissions; separate OAuth App scopes are not used.
   - Server-side exchange verifies authentic GitHub identity (`GET https://api.github.com/user`).
   - User tokens encrypted at rest via Fernet cipher derived from `CREDENTIAL_ENCRYPTION_KEY`.
2. **Repository Automation:** GitHub App Server-to-Server Private Key Authentication.
   - Short-lived installation tokens (1 hour TTL) requested dynamically per enrolled repository.
   - Private key never exposed to sandboxes or frontends.

### Permissions Matrix
| Permission Scope | Access Level | Architectural Justification |
|---|---|---|
| `Contents` | Read & Write | Creating task-isolated branches (`orion/*`) and committing verified code fixes |
| `Pull requests` | Read & Write | Creating Draft Pull Requests with reproduction evidence and reviewing PRs |
| `Issues` | Read & Write | Reading reported issues, adding progress comments, labeling |
| `Actions / Checks` | Read-only | Ingesting CI failure run outputs and check annotations |
| `Metadata` | Read-only | Mandatory GitHub App core directory access |

### Webhook Event Subscriptions
- `workflow_run` (action: `completed`) — Ingests failing CI checks with recursive repair suppression for `orion/*` branches.
- `check_run` (action: `completed`) — Ingests individual failing check suites.
- `issues` (actions: `opened`, `labeled`) — Triggers autonomous issue resolution workflows.
- `pull_request` (actions: `opened`, `synchronize`) — Triggers autonomous code review workflows.
- `installation` / `installation_repositories` — Handles app suspension, uninstallation, and repo permissions sync.

### Local Development vs Secure Production Setup
- **Local Development:**
  - `APP_ENV=development`
  - `ENABLE_GITHUB_WRITE_ACTIONS=false` blocks external writes. GitHub OAuth and repository discovery still require real App credentials; there is no development sign-in substitute for GitHub acceptance testing.
  - `ENABLE_SANDBOX_EXECUTION=true` with `LocalIsolatedSandboxAdapter`
  - `dev-session-secret-change-in-prod` permitted with warnings
- **Secure Production:**
  - `APP_ENV=production`
  - `ENABLE_GITHUB_WRITE_ACTIONS=false` by default (requires explicit admin opt-in per repository)
  - `RealGitHubBroker` strictly required; missing credentials raise `RuntimeError("GITHUB_NOT_CONFIGURED")` (no mock fallback in production)
  - Containerized `DockerIsolatedSandboxAdapter` (`--network none`, `--cap-drop=ALL`, `--security-opt=no-new-privileges:true`, `--memory 1024m`, `--pids-limit 100`, `--user 1000:1000`)
  - Mandatory cryptographic secrets for `SESSION_SECRET`, `CSRF_SECRET`, `CREDENTIAL_ENCRYPTION_KEY`, and `GITHUB_WEBHOOK_SECRET`

## 17. Master Security & Autonomy Traceability Matrix

| Finding / Control | Threat Addressed | Code Implementation | Verifying Test Suite |
|---|---|---|---|
| **OR-01** Host Execution Sandbox Gating | Unauthorized host code execution | `services/worker/src/orion_worker/sandbox.py` | `test_sandbox_execution_gated_by_flag` |
| **OR-02** Network Egress Deny-by-Default | Sandbox exfiltration and SSRF | `services/worker/src/orion_worker/sandbox.py` | `test_sandbox_network_egress_denied` |
| **OR-03** Subprocess Tree Kill & Timeouts | Runaway background processes | `services/worker/src/orion_worker/sandbox.py` | `test_subprocess_timeout_cleanup` |
| **OR-04** Path Traversal Jail | Sandbox filesystem escape | `services/worker/src/orion_worker/sandbox.py` | `test_path_traversal_detection` |
| **OR-05** Dev Login Gated to Test Env | Unauthenticated admin account creation | `services/api/src/orion_api/routes/auth.py` | `test_dev_login_blocked_in_non_test_env` |
| **OR-06** Dual-Token CSRF Protection | Cross-site request forgery | `services/api/src/orion_api/middleware/csrf.py` | `test_csrf_middleware_blocks_missing_token`, `test_csrf_middleware_allows_matching_token` |
| **OR-07** Multi-Tenant Workspace Scoping | Cross-tenant data access | `services/api/src/orion_api/auth/dependencies.py` | `test_cross_tenant_session_isolation` |
| **OR-08** Role Injection Block | Prompt injection elevating to system/dev | `services/api/src/orion_api/routes/sessions.py` | `test_user_cannot_inject_system_role` |
| **OR-09** Secret Scrubbing in Logs | API keys leaking in telemetry | `services/api/src/orion_api/logging.py` | `test_secret_redaction_patterns` |
| **OR-10** SSRF Guardrails on Providers | Cloud metadata or LAN scanning | `services/api/src/orion_api/routes/models.py` | `test_is_safe_provider_url` |
| **OR-11** Separate Credential Encryption Key | Single point of crypto failure | `services/api/src/orion_api/auth/crypto.py` | `test_provider_credential_workspace_scoping` |
| **OR-12** Ollama Localhost Gated to Dev | Arbitrary host service exploitation | `services/api/src/orion_api/routes/models.py` | `test_is_safe_provider_url` |
| **OR-13** GitHub Write Action Gate | Unintended automated pushes | `services/worker/src/orion_worker/github_broker.py` | `test_github_broker_blocks_writes_when_disabled` |
| **OR-14** Protected Branch Lockdown | Direct writes to `main`/`prod` | `services/worker/src/orion_worker/github_broker.py` | `test_github_broker_blocks_writes_to_protected_branches` |
| **OR-15** Repo Policy Fail-Closed | Tasks executing without safety caps | `services/orchestrator/src/orion_orchestrator/engine.py` | `test_orchestration_kernel_rejection` |
| **OR-16** Read-Only / Plan-Only Modes | Mutations during planning | `services/orchestrator/src/orion_orchestrator/agent_runtime.py` | `test_agent_runtime_blocks_sensitive_files` |
| **OR-17** Webhook HMAC Signature Verification | Webhook spoofing | `services/api/src/orion_api/routes/webhooks.py` | `test_webhook_hmac_validation` |
| **OR-18** Webhook 25MB Limit & App Lifecycle | Memory exhaustion and orphaned tasks | `services/api/src/orion_api/routes/webhooks.py` | `test_installation_deleted_disables_repos` |
| **OR-19** Transactional Outbox Pattern | Lost webhook tasks on crash | `services/api/src/orion_api/outbox.py`, `webhooks.py` | `test_webhook_outbox_transaction_and_dispatch` |
| **OR-20** Recursive Repair Suppression | Infinite bot repair loops on bot branches | `services/api/src/orion_api/routes/webhooks.py` | `test_webhook_suppresses_recursive_repair` |
| **OR-21** Sensitive File Access Denied | Agent reading `.env`, `id_rsa`, `orion.db` | `services/orchestrator/src/orion_orchestrator/agent_runtime.py` | `test_agent_runtime_blocks_sensitive_files` |
| **OR-22** Fine-Grained Per-Repo Consent | Monitoring without Draft PR permission | `services/api/src/orion_api/routes/github_auth.py` | `test_repo_enrollment_and_automation_consent` |
| **OR-23** PKCE OAuth Account Linking | Code interception in user OAuth | `services/api/src/orion_api/routes/github_auth.py` | `test_github_oauth_start_and_pkce`, `test_github_oauth_callback_validation` |
| **OR-24** Secret Scrubbing in Diff Commits | Accidental secret commits in Draft PR | `services/orchestrator/src/orion_orchestrator/engine.py` | `test_secret_redaction_patterns` |
| **OR-25** Real Diff Commit & No Synthetic Fallbacks | Synthetic `calculator.py` pushed to user repos | `services/orchestrator/src/orion_orchestrator/engine.py`, `ci_repair.py` | `test_workflow_ci_repair.py`, `test_workflow_issue_to_pr.py` |

