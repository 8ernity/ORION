# ORION Hybrid Desktop Platform — Revised, Implementation-Ready Design Specification

**Project:** ORION — Windows Desktop + Web Platform  
**Target:** Tauri 2 desktop application using the existing Next.js / React functionality and shared FastAPI/Celery platform  
**Revision:** 2.0 — design corrections and security gates  
**Date:** 20 November 2026  
**Source:** `2026-11-20-tauri2-desktop-app-design.md` in the user-provided design ZIP  
**Design status:** **Approved direction; implementation must satisfy the acceptance gates in this document.**  
**Scope:** Design and implementation instructions. This document does not claim an EXE has been built or tested.

---

## 0. Executive decisions and corrections

Retain the original design's primary objectives: one ORION product, a lightweight Tauri 2 Windows client, existing web interface maintained, central FastAPI API and GitHub App, hosted Celery automation that survives desktop shutdown, and an optional Rust-controlled local execution capability. **Do not package FastAPI, Python, SQLite, or Celery inside the default desktop installer.**

The original document left multiple critical integrations under-specified or assumed their compatibility. This revision resolves the decisions as follows:

| Original gap / assumption | Revised mandatory decision |
| --- | --- |
| `orion://auth/callback` redirects directly into the desktop | Implement full system-browser OAuth with PKCE, an existing pending login attempt, validated callback parameters, one-time code exchange, Tauri single-instance handling, and OS-protected storage; do not send tokens in deep-link URLs. |
| Static-export the entire Next.js App Router tree | **Do not assume this works.** Inventory and test routes first. The current `/workspace/[sessionId]` route is incompatible with naive arbitrary-ID static export. Keep Next.js for web and use a **thin desktop static entrypoint sharing existing components and API/domain logic** if the existing tree cannot export cleanly. |
| A private repository can simply be cloned by Rust | Authenticate through the existing backend and GitHub App; use a workspace-authorized snapshot proxy or deliberately brokered repo-scoped read mechanism. Never ship the GitHub App private key or long-lived GitHub credentials. |
| Rust can execute commands once a folder is selected | Tauri IPC is privileged. Define command-level capabilities, validated workspaces and task grants, and **Docker-only execution for untrusted project commands**. No host-execution fallback. |
| Windows 10/11 always has WebView2 | Detect/provision WebView2 with Tauri's supported installer options. Promise no Python/Node prerequisite for the **client**, not zero network/Docker requirements for every feature. |
| Backend defaults to `http://127.0.0.1:8000` | **Default to the configured HTTPS hosted API in distributed builds.** Loopback is explicitly selected for development/local-service mode. Never silently redirect credentials to another backend. |
| Web and desktop can reuse cookie auth identically | Separate **transport** while preserving identity and RBAC: web may keep server-side HttpOnly cookies and CSRF; desktop should use a reviewed Bearer-token/session exchange design suitable for the WebView origin. |
| Local/hosted execution sync is “optional” | Define a formal execution-location contract, task ownership, authorization, evidence publication, cancellation, and offline semantics. |
| Installer size/idle RAM numbers are guaranteed | Treat numbers as hypotheses and measure signed installer size, startup, memory, resource consumption and WebView2 provisioning on clean VMs. |
| Choose placement of Tauri files later | Place native host in `apps/desktop/src-tauri`; place desktop-only routing/bootstrap code in `apps/desktop` or a thin `apps/desktop-ui` package; extract genuinely shared components into existing/shared packages without duplicating functionality. |

### Non-negotiable safety boundaries

- **No silent external writes:** creating GitHub branches, pushing code, opening PRs, changing repository permissions, or triggering remote workflows must follow ORION's consent and human-approval policy.
- **No bypass of platform identity:** logging into the desktop must not implicitly grant access to repositories, workspaces, or the local filesystem.
- **No false 24/7 claims:** hosted monitoring works only when the hosted API, webhook receiver, queue, scheduler, database, and workers are deployed and healthy.
- **No arbitrary host command execution:** untrusted repository commands execute in hardened Docker containers or are unavailable.
- **No duplicate Python orchestration implementation:** preserve the existing FastAPI orchestrator, policy engine, model gateway, and Celery workflow ownership.
- **No secrets in application bundles, URLs, log files, JS source, or process arguments.**

---

## 1. Architecture and deployment topology

```mermaid
flowchart TD
  U[User]
  U --> D[Tauri 2 Desktop: WebView2 + Rust host]
  U --> W[Existing Next.js Web App]
  D -->|HTTPS + validated Bearer identity| API[Shared FastAPI API]
  W -->|HTTPS + web auth/session| API
  API --> DB[(PostgreSQL in hosted deployments)]
  API --> Q[Redis + Celery workers + scheduler]
  Q --> GH[GitHub App / APIs / Webhooks]
  API --> GH
  D --> LA[Optional Local Rust Runner]
  LA -->|Strictly scoped IPC| DC[Docker Sandbox]
  LA -->|Authenticated task status + evidence| API
```

**Authoritative backend:** workspace membership, organization boundaries, repository permissions, GitHub App credentials, models, automation policy, human approval, task state, audit history, and remote workflow results remain server-side.

**Desktop local authority:** end-user-selected local folders, local file views, and container execution are managed on the user's machine; desktop-local approval and backend policy both apply. The Rust process never claims to be a global platform administrator merely because it is installed.

**Two connection profiles:**

1. **Hosted — production/beta default:** user selects an official, pinned ORION HTTPS backend; hosted monitoring continues when desktop is closed.
2. **Local backend — explicit developer profile:** `http://127.0.0.1:8000` is allowed only with loopback restrictions and a clear indication that background tasks may stop with the PC.

A distributed installer **must not default silently to localhost**. A first-run configuration screen may offer Hosted / Local Development when required; it must not accept arbitrary insecure HTTP remote URLs.

---

## 2. Repository and source layout

Recommended monorepo structure:

```text
apps/
  web/                         # Existing Next.js web app (preserved)
    src/app/
    src/components/
    src/lib/
  desktop/                     # Desktop integration: Tauri commands and bootstrap
    package.json
    src-tauri/
      Cargo.toml
      tauri.conf.json
      capabilities/
      src/
        main.rs
        auth.rs
        backend.rs
        repo_snapshot.rs
        local_execution.rs
        policy.rs
    src/                        # Only desktop bootstrap / routing adapters
packages/
  desktop-shared/              # Optional shared auth/API/route interfaces; extract only as needed
  ...                          # Existing packages preserved
services/
  api/                         # Existing FastAPI services (preserved)
  worker/                      # Existing Celery workers (preserved)
```

**Maintain a single set of UI components and core business/API logic.** A thin desktop bootstrap/router is allowed; maintaining a second copy of settings, workspace, security, and repository UI is not.

Before changing the structure, inspect all `apps/web` imports (notably `next/navigation`, `next/image`, SSR-sensitive APIs, CSS dependencies and dynamic routes) and identify what can be reused as-is versus what needs a minimal adapter.

---

## 3. Frontend build and routing — resolved plan

### 3.1 The actual static-export constraint

Next.js static export (`output: 'export'`) does **not** support arbitrary dynamic App Router paths lacking build-time `generateStaticParams()` support, as well as server-only features such as rewrites, redirects, middleware/proxy, request-derived cookies, and Server Actions. The original ORION web app includes `/workspace/[sessionId]`: session IDs are created at runtime and cannot meaningfully be enumerated at build time.

**Do not try to “fix” this by generating empty params and assume arbitrary desktop session URLs will work.** A normal web production build succeeding is not evidence that desktop static export succeeds.

### 3.2 Chosen compatibility strategy

1. **Preserve `apps/web` Next.js App Router and its existing web URLs.**
2. **Create a minimal desktop static bootstrap/route shell**, hosted by Tauri, that imports the same ORION UI components, hooks, typed API client, workspace view and design tokens. A Vite + React Router shell is acceptable for this *thin host only* if it avoids rewriting the existing Next.js application. This is not a second product/UI.
3. Desktop session URLs use a known statically served page plus query state, for example `/workspace?session=<opaque-id>`, with the session loaded from FastAPI at runtime. Do **not** embed arbitrary session IDs into static build filenames.
4. Share a router abstraction (`navigate`, `getCurrentSessionId`, `openExternal`) so the same workspace component works under Next.js web routing and desktop client routing.
5. Use explicit HTTPS API calls rather than relying on Next.js rewrites in desktop mode. Maintain consistent API contracts.
6. Keep image handling and assets compatible with Tauri's bundled frontend. Avoid any server-only Next.js image optimizers in the desktop shell.
7. If a direct static export of the unchanged Next.js tree is demonstrably successful **including direct/reload navigation to every required desktop route**, the builder may simplify to one static Next build. Otherwise, use the thin shared-component shell above.

**Mandatory proof:** A clean production build of both web and desktop; starting desktop with no Node or Next.js server; opening a dynamically created workspace, reloading it, switching routes, and restoring the last session all work.

---

## 4. Secure Supabase / GitHub OAuth for Windows — complete design

### 4.1 Chosen method

Use **system-browser authorization with Tauri deep linking** at the final handoff, backed by **Supabase Authorization Code + PKCE**. This is separate from the GitHub App's repository access.

The installed Tauri application registers the `orion://` protocol and the `single-instance` plugin. On Windows, deep links can start another process; the single-instance integration must forward the URL to the running application and focus its window. Handle both cold starts (`get_current`) and an already-running app (`on_open_url`). Register the single-instance plugin first and use its supported `deep-link` feature.

### 4.2 Exact OAuth sequence

1. User chooses **Continue with Google** or **Continue with GitHub** (and later Microsoft if configured).
2. Desktop creates an **ephemeral pending OAuth attempt**: unique opaque ID/state correlation, intended provider, creation/expiry time, initiating user context if linking, and a PKCE verifier retained in the **same trusted desktop auth client** that will perform code exchange. Reject concurrent ambiguous flows or bind each flow to its own ID.
3. Supabase client uses **PKCE**, an explicit allowlisted desktop `redirectTo`, and a provider-specific authentication request. Initiate the authorization in the **system browser**, never an embedded credential-entry WebView.
4. Google/GitHub sends its provider callback to Supabase's existing HTTPS callback (`https://<project>.supabase.co/auth/v1/callback`). **Do not change the provider's callback to the custom `orion://` scheme.**
5. Supabase redirects the browser to the **allowlisted** `orion://auth/callback` return URL with a short-lived **authorization code**, relevant flow identifier, or error; it must not carry access or refresh tokens.
6. Tauri receives the deep link, parses and validates **scheme**, **host**, **path**, allowed query keys, expected provider/flow correlation, pending attempt, single-use status and expiry. Treat the deep-link payload as untrusted.
7. The **same desktop PKCE-capable client** completes Supabase code exchange (`exchangeCodeForSession` or current SDK equivalent with the correct flow/verifier association). Never attempt to use the external browser's session storage as if it were shared with Tauri.
8. Reuse the established ORION backend identity/session synchronization or validated Bearer JWT flow. The backend must still verify the Supabase identity and enforce workspace RBAC.
9. Persist refresh credentials, if any, through a **Rust-backed OS-protected credential store** (Windows Credential Manager / DPAPI-based implementation), not raw `localStorage`, plaintext JSON, `.env`, logs, or URLs. Use a supported storage adapter where required by the Supabase client. Keep access tokens in memory when practical and refresh securely.
10. Consume and erase the pending attempt and verifier, clear sensitive callback state from UI/history, refresh account/workspace UI, and present an explicit success/failure state.

**Security cases:** wrong/forged callback, replayed code, verifier mismatch, expired or malformed attempt, malicious `orion://` source, sign-out during redirect, user/account switch, duplicate callbacks, browser cancellation, second app instance, refresh-token rotation, backend outage, and protocol-registration failure.

**Windows caveat:** Custom URI schemes can be claimed by another program. PKCE, single-use correlation, short-lived codes, and secure verifier storage reduce the impact. Evaluate a system-browser **loopback redirect on a randomly allocated `127.0.0.1` port** as a documented fallback, with strict loopback binding and per-attempt state. Do not ship a fixed unauthenticated listener.

### 4.3 Supabase and provider configuration

- Keep the existing Supabase OAuth callback configured in Google/GitHub's developer portals.
- In Supabase Authentication → URL Configuration, allowlist only the necessary desktop callback and explicit web/development callback URLs. Avoid a broad production wildcard.
- Ensure the exact URL shape supported by Supabase for the actual code/flow parameters is tested, including any redirect query parameters.
- GitHub **sign-in** requests minimal scopes (`read:user`, `user:email` as necessary); repository management belongs to ORION's GitHub App.
- Do not embed any Supabase service-role key, GitHub OAuth client secret, GitHub App private key, or platform administrator credentials in the desktop application. A Supabase **publishable/anon** client key may be public; treat its URL/project association as configuration, not a credential that grants authority.
- Ensure Google and GitHub account linking does not silently merge incompatible existing ORION identities; require verified ownership and explicit linking flows.

### 4.4 Desktop API authentication vs web cookies

The existing web frontend may continue using HttpOnly `orion_session` cookies with CSRF enforcement. A bundled WebView served from a Tauri origin is not the same origin as a hosted FastAPI service: **do not assume SameSite=Lax cookies will be sent correctly for desktop API writes.**

For desktop, prefer `Authorization: Bearer <short-lived, verified token>` over TLS and a backend authentication dependency that already verifies Supabase identity. If a dedicated ORION desktop session exchange is required, it must be short-lived, bound to the verified Supabase principal, revocable, and audited. Implement a consistent token refresh and logout sequence for both desktop and cloud sessions.

- Backend CORS: allow **only tested, exact** Tauri application origins (development vs bundled Windows may differ) plus legitimate web origins; no wildcard with credentialed requests.
- Reject bearer tokens with wrong issuer/audience/subject/expiration or incorrect signing material.
- Never forward a session bearer token to an arbitrary configured backend or a newly entered untrusted URL.
- Protect device registration and sensitive actions with per-user authorization; local Tauri capability is not a replacement for backend RBAC.
- Verify behavior over real Windows WebView2; do not rely on browser-only localhost tests.

---

## 5. GitHub App integration and private repository access

### 5.1 Preserve identity separation

| Concern | Owner |
| --- | --- |
| Sign in with GitHub | Supabase OAuth login |
| Connect GitHub identity and verify ownership | Existing ORION API GitHub OAuth/linking |
| Select installed repositories and permissions | ORION GitHub App and authenticated backend |
| Mint GitHub installation access tokens | **Backend only** |
| Read private repository source for local work | Backend-authorized, narrowly scoped snapshot transfer |
| Create branch/draft PR | Existing protected ORION broker, with explicit consent/approval |

Never place the GitHub App private key in the Windows executable. GitHub installation tokens are short-lived and permission-scoped; the backend remains the authority for minting/refreshing them.

### 5.2 Selected private-repository checkout design

Preferred route for desktop local work:

1. Desktop requests a snapshot for a **selected repository ID and immutable commit SHA** under an authenticated ORION workspace.
2. Backend verifies the principal's current workspace membership, GitHub installation binding, repository authorization and required `Contents: read` permission.
3. Backend obtains the snapshot from GitHub with its installation-scoped credential and streams the allowed archive to the authenticated desktop session; **never forward the raw App private key or a global long-lived PAT**.
4. Rust verifies size and hash metadata, stores the archive in a per-user application data workspace, safely extracts it, and records the pinned SHA. Reject absolute paths, `..`, escaping symlinks/hardlinks, device entries, decompression bombs and unexpected external submodules.
5. The local runner uses this prepared checkout. Fresh status is linked to the pinned SHA; switching branch requires a new authorized resolution.
6. Store no credentials in `.git/config`, remote URLs, subprocess arguments, patch diffs, or terminal history. Clear temporary private code according to an explicit retention policy.

Optional future optimization: a separately reviewed, narrowly scoped, short-lived Git transport credential mediated by the backend; **not** a broad credential sent to JavaScript or shell arguments.

Privacy: inform the user whether a selected repository snapshot traverses the hosted ORION backend or is analyzed locally; respect organizational restrictions on source copying and retention.

### 5.3 GitHub event delivery

24/7 monitoring remains server-side. Use an HTTPS-reachable webhook receiver, validated HMAC, transactional outbox, Celery workers and scheduler, deduplication, backoff, installation lifecycle handling, and repository-scoped consent. A Windows laptop is **not** the webhook receiver for hosted mode.

---

## 6. Local Rust execution agent: enforceable security model

### 6.1 Minimal IPC surface

Implement a versioned, typed interface; names below are recommended contracts:

```text
check_local_runtime_status() -> capabilities, docker_state, git_state, version
select_local_workspace() -> opaque_workspace_handle (user-approved picker)
prepare_repository_snapshot(repo_id, pinned_sha) -> local_workspace_handle
read_workspace_file(handle, normalized_relative_path) -> bytes/text metadata
list_workspace_files(handle, normalized_relative_path) -> entries
get_workspace_diff(handle) -> sanitized diff
request_container_execution(task_grant, handle, argv, limits) -> execution_id
cancel_container_execution(execution_id) -> status
subscribe_execution_events(execution_id) -> bounded progress stream
get_backend_target() -> safe backend profile and connection state
set_backend_target(profile_id or approved HTTPS URL) -> validated result
```

Do not expose generic `execute_shell(command: string)`, raw Docker API socket access, unrestricted filesystem plugins, or arbitrary external URL opening to untrusted web content.

Only the app's trusted local window may call privileged commands. Define minimal Tauri 2 `capabilities/*.json` grants by window and plugin; use a strict Content Security Policy; disable remote-origin Tauri IPC access and navigation to untrusted sites within the privileged WebView. Open OAuth pages externally using a restricted system-browser opener.

### 6.2 Workspace containment and Docker execution

- User selects permitted local workspace roots via an OS picker; store a scoped opaque handle rather than trusting a string path supplied on every invocation.
- Resolve and re-check canonical paths before file operations. Detect symlink/junction/reparse-point escapes; reject drive/UNC path tricks and path traversal. Prevent TOCTOU-sensitive operations where feasible.
- Never trust repository README, scripts, workflow YAML, or LLM-generated commands as authority to execute privileged host operations.
- For tests, linting, builds and arbitrary code: run in a **dedicated Docker container**, not a host subprocess. If Docker Desktop / the daemon is unavailable, return `LOCAL_SANDBOX_UNAVAILABLE` and offer hosted execution only when authorized and available.
- Pin approved container images by digest; impose CPU, RAM, PID and execution-time limits; drop capabilities; set no-new-privileges; use non-root UID when possible; isolate networking (disabled by default); mount only the relevant workspace or a prepared snapshot and scratch directory.
- Do not mount the Docker socket into the sandbox, use privileged containers, pass host environment secrets, or let the LLM choose arbitrary volume mounts and Docker CLI flags.
- Distinguish read-only snapshot access from intended writable scratch changes; apply user-approved patches back through an audited copy step rather than exposing all host files as writable mounts.
- Treat the Rust agent as a **local orchestration bridge**, not as a replacement for ORION's Python reasoning/model/approval engine.
- Redact credentials from stdout/stderr, and apply caps to log size, event rates, artifact sizes, and retention. Security-sensitive failures must fail closed.
- Validate Docker Windows/WSL2 support on real supported machines and document that Docker Desktop may require user installation and configuration for local containers.

### 6.3 Approval, permissions and audit

The backend must authorize each remote-synchronized action by workspace member, repository, task mode, policy, approved capability and expiry. The local agent independently validates the approved local workspace and requested operation.

A UI button labeled **Run locally** is not sufficient authorization for an external GitHub write. Local execution may produce proposed patches, but GitHub branch creation/push/PR delivery continues through the backend broker and existing human approval flow.

Log a sanitized action record with `task_id`, `workspace_id`, `repo_id`, `commit_sha`, device identifier, execution location, policy decision, outcome, artifact hashes and timestamps. Never log raw access tokens or private source file contents by default.

---

## 7. Task routing and local–hosted coordination contract

### 7.1 One authoritative task model

Define server-owned values such as:

```text
task_id, workspace_id, repo_id, requested_commit_sha,
execution_location: hosted | local,
requested_by_user_id, authorized_device_id?,
mode: read_only | plan_only | interactive | autonomous,
policy_version, approval_checkpoint?, lease_id?,
status, progress, cancellation_requested,
check_evidence[], artifact_hashes[], created_at, updated_at
```

**Routing rules:**

- `hosted` tasks: backend owns the queue, lease, retry, sandbox, logging and GitHub writes. They continue when the desktop is closed.
- `local` tasks: require user opt-in, device registration, valid task grant, matching workspace and a currently connected local Rust agent. They pause or fail visibly when the device is offline.
- Never silently migrate a local task to the hosted runtime, or vice versa, because that can change where private source code is copied or executed. Require explicit consent for any migration.
- Both modes produce comparable structured progress, actual test evidence and artifact metadata; they do **not** claim equivalent isolation without testing.
- Lease ownership, idempotency and cancellation are enforced. A stale/offline local device cannot later upload an unauthorized patch or commit after its permission has expired.
- Backend verifies device/task identity for uploaded outcomes and treats local result claims as untrusted until matched against recorded execution evidence. For high-impact external writes, rerun required verification in an authorized trusted environment.

### 7.2 Device identity

On first successful desktop login, register a user-owned device with a generated asymmetric public key; keep its private key in OS-protected storage. Device registration is tied to the authenticated account, and the backend must support revoke/list devices and expire scoped task grants.

This is additional task authorization, not an authentication bypass. Do not use a permanent shared device API key.

### 7.3 Failure and offline states

Expose distinct UI statuses: `CLOUD_CONNECTED`, `LOCAL_BACKEND_CONNECTED`, `API_OFFLINE`, `GITHUB_UNAVAILABLE`, `WORKER_OFFLINE`, `DOCKER_UNAVAILABLE`, `LOCAL_TASK_PAUSED`, `AUTH_REQUIRED`, and `INSUFFICIENT_PERMISSIONS`. Never render successful monitoring merely because the desktop UI loaded.

When offline, allow explicitly designed cached read-only views and local files only when user consent and credential security allow it. Do not claim hosted operations completed without server acknowledgments.

---

## 8. Backend configuration, networking and security

1. **Hosted API:** HTTPS only, valid TLS certificates, explicit environment separation (dev / staging / production), strict allowed origins and token audience checks. Prefer one canonical hosted API URL configured at build time or from a signed/admin-approved environment profile.
2. **Local API:** `http://127.0.0.1:8000` only if deliberately selected; bind to loopback. Do not re-enable permissive development mock authentication on an exposed network.
3. **Backend switching:** before switching, clear/revoke current desktop login as appropriate, validate new endpoint identity, confirm environment, clear tenant-scoped cache, and reauthenticate. Never carry tokens from backend A to backend B.
4. **CSRF:** maintain CSRF checks for cookie-authenticated web operations. Desktop bearer requests do not automatically need a copied cookie-CSRF flow, but they must reject credential-in-URL and cross-origin/privileged-IPC abuse.
5. **Secrets:** protect Supabase reconfiguration with **platform-administrator** authority, not merely owner/admin in any user-created workspace. Never expose a global setup endpoint to ordinary accounts.
6. **Endpoint safety:** desktop-supplied URLs are not arbitrary server fetch destinations; validate scheme, host, redirect behavior and loopback/private IP rules to prevent SSRF and credential forwarding.
7. **Operational components:** hosted database, Redis, Celery workers, scheduler and HTTPS webhook receiver must be managed separately and health-checked. If using PostgreSQL in hosted multi-user mode, validate migrations and connection pooling. Existing SQLite may remain for controlled local development only.
8. **Observability:** monitor login failures, OAuth callback errors, GitHub token expiry, worker queue latency, Docker failures, security violations and user-visible service status without logging sensitive payloads.

---

## 9. Windows packaging, WebView2, updates and data handling

### 9.1 Distributable format

**Primary deliverable:** an installable Windows **NSIS** `ORION_Setup.exe` (optionally MSI), containing the Tauri host and static desktop frontend assets. The installer must **not** require the user to install Python, Node.js, Rust, uv or npm merely to launch the client.

**Optional secondary deliverable:** portable `ORION.exe` after verifying asset bundling and protocol registration. A portable EXE is not equivalent to an installer: Windows protocol registration, updates, WebView2 availability and uninstallation differ. Do not advertise it as fully portable until tested.

### 9.2 WebView2 strategy

Use Tauri's supported Windows WebView2 installer mode:

- Network-connected beta: `downloadBootstrapper` or `embedBootstrapper` after testing clean Windows 10/11 VMs.
- Offline-install distribution (if required): `offlineInstaller`, accepting a substantially larger installer.
- Never use `skip` as the general distribution default unless a managed fleet guarantees the runtime is already present.

A WebView2-based app depends on the WebView2 Runtime. Windows 10/11 distribution commonly includes it, but the setup must handle missing/damaged installations. **Do not promise a fixed 10–15 MB installed package size.** Measure Windows artifact sizes on the selected build configuration.

### 9.3 Code signing and updates

- Stable app identifier: `com.orion.security.desktop` (confirm ownership/naming before publishing).
- Use appropriate Windows Authenticode signing for public distribution where possible; document unsigned-beta SmartScreen behavior rather than bypassing security warnings.
- Configure Tauri's supported **signed update** mechanism if auto-update is enabled; updates must originate from trusted HTTPS endpoints and be authenticity-checked before applying.
- Test install, clean uninstall, app update, rollback/recovery, duplicate launch and deep-link dispatch on clean Windows test VMs.
- Store user app data under the appropriate OS app data directory. Credentials belong in OS credential storage; private repository snapshots have documented retention and explicit cleanup controls.
- Uninstallation must explain whether local caches and user-created workspaces are preserved or deleted; never silently erase external working repositories.

### 9.4 Performance

Measure, rather than assume: setup size; installed disk size; cold/warm launch time; idle/working memory; WebView2 startup; task-event CPU; private snapshot transfer duration; retry behavior; and behavior on a typical Windows 10/11 PC.

---

## 10. Phased implementation plan

**Phase 0 — Inventory and safety baseline**

- Verify current branch/worktree; do not reset unrelated changes.
- Inventory existing frontend dynamic routes, Next-only imports, API-auth behavior, webhooks, policy controls, repository snapshot code and execution options.
- Record existing web build/tests and security issues. Fix any critical auth/authorization defects before exposing a hosted desktop API.

**Phase 1 — Desktop static shell**

- Create `apps/desktop` Tauri host and thin frontend bootstrap reusing existing UI modules and contracts.
- Implement desktop route adapter, launch/close behavior, backend profile selector and connection health.
- Build an installable Windows prototype that does **not** start Node or Python.

**Phase 2 — Secure desktop login**

- Implement system-browser PKCE OAuth, `orion://auth/callback`, single-instance dispatch, secure storage, backend Bearer identity and logout/refresh.
- Test Google and GitHub login; retain web login behavior and preserve GitHub App installation permissions.
- Add loopback auth fallback only after a separate threat-model review and test.

**Phase 3 — Authorized repo workspace**

- Add backend-mediated repo snapshot at a pinned SHA; integrate local file view and diff.
- Verify private/public repo RBAC, revocation, safe archive handling and cleanup.

**Phase 4 — Optional local runner**

- Implement narrow Rust IPC and Docker-only sandbox, task authorization and cancellation.
- Keep LLM orchestration/policy and remote GitHub writes under existing backend services.
- Test untrusted fixture execution and isolated evidence reporting.

**Phase 5 — Host coordination and distribution**

- Add device registration, task routing, offline states, per-device revocation, audit and progress streaming.
- Verify 24/7 hosted monitoring with desktop fully closed.
- Build/sign installer, validate WebView2 provisioning and publish measured release artifacts after approval.

Stop at a documented, safe partial milestone when necessary. Do not claim an unimplemented phase is complete.

---

## 11. Required verification matrix and evidence

Every item must be independently marked **PASS — LIVE**, **PASS — AUTOMATED**, **PARTIAL**, **FAIL**, **BLOCKED**, or **NOT IMPLEMENTED**, and accompanied by exact test commands, timestamps, commit/build ID and sanitized logs.

| Area | Required acceptance test |
| --- | --- |
| Browser web regression | Existing Next.js web build, login, routes, session creation and GitHub flows still work. |
| Desktop offline launch | Fresh Windows 10/11 VM launches installed ORION without user-installed Python/Node. |
| WebView2 | Runtime present, absent, repair and supported installer mode tested. |
| Desktop routing | Open arbitrary real runtime session ID, reload and recover without 404. |
| OAuth | Google/GitHub system browser → Supabase → deep link → desktop logged in on a clean machine. |
| OAuth abuse | Forged/replayed/expired callbacks, wrong verifier, account switch, duplicate instance, cancel and crash recovery fail safely. |
| Token security | No refresh/access token or App secret in URL, localStorage, stdout, logs, process args or installer contents. |
| Backend profile | Hosted HTTPS default, opt-in loopback, no tokens forwarded on backend switch. |
| Web+desktop account | Same authorized account/workspaces appear; wrong user cannot access another user's repositories. |
| GitHub scope | No broad `repo` scope for normal sign-in; GitHub App operations remain correctly permission-scoped. |
| Private repo | Authorized private repo snapshot loads; unauthorized one is denied and not cached. |
| Archive security | Zip-slip, symlink/reparse-point escape, oversized archives, malicious paths, invalid SHA and revoked access blocked. |
| Local Docker | Real approved container runs lint/test with resource caps and no host secret access. |
| Docker off | Clear unavailable state; **no** hidden host fallback. |
| IPC authorization | Untrusted origin cannot invoke privileged Rust commands or read arbitrary host paths. |
| Local/hosted routing | Correct task location, user consent, per-device authorization, cancel/offline/retry behavior. |
| GitHub writes | No push or PR without existing repo consent and required approval. |
| Hosted monitoring | Push webhook processed while desktop closed; worker status and alerts visible after relaunch. |
| Release | Windows installer, signing state, update/reinstall/uninstall, protocol handling and clean VM proof. |
| Quality | Ruff, mypy, pytest, frontend lint, typecheck, web build, desktop build, audit and migrations pass in relevant environments. |

A **successful Tauri build alone** does not establish that OAuth, repository permissions, Docker, the API, or 24/7 monitoring function correctly.

### Evidence packet for each live test

```text
Test ID:
Code commit / desktop build version:
Environment (Windows build, WebView2 version, Docker, hosted backend):
Prerequisites / permissions:
Steps executed:
Observed result (redacted logs and screenshots, IDs as appropriate):
PASS / FAIL / BLOCKED:
Known limitations:
Fix applied and exact retest result:
```

Use a dedicated authorized disposable repository for any external write or adversarial test. No automatic GitHub push, PR, workflow trigger, deployment or permission change without user approval.

---

## 12. Required documentation and deliverables

1. This revised specification committed to `docs/superpowers/specs/2026-11-20-tauri2-desktop-app-design.md` **after review/approval**; do not overwrite the original without explicit instruction.
2. `docs/DESKTOP_IMPLEMENTATION_REPORT.md`: architecture, route compatibility findings, changed files, real build commands, test outcomes, limitations, security decisions.
3. `docs/DESKTOP_SECURITY_THREAT_MODEL.md`: OAuth/deep-link hijack, PKCE storage, XSS/WebView IPC, private repo handling, backend switching, Docker and local filesystem boundaries, device-task grants.
4. `docs/DESKTOP_WINDOWS_RELEASE_CHECKLIST.md`: clean VM tests, WebView2 strategy, installer artifacts, signing/update status, installation/uninstallation and actual size/performance measurements.
5. Working **Windows NSIS installer** and versioned desktop app built from the same repository, only when all build requirements have been satisfied. Provide genuine artifact paths; never claim deliverables were produced if they were not.
6. Web app and backend functionality unchanged except deliberate, tested integrations and necessary security remediation.

---

## 13. Final release gate

The Tauri desktop project may be labeled **READY FOR CONTROLLED DESKTOP BETA** only when:

- Desktop can install and launch on a clean supported Windows machine without Python/Node prerequisites.
- Google and GitHub OAuth authenticate through system browser and return safely to an existing/running desktop instance.
- Session storage, logout and backend switching are secure and verified.
- A runtime-created workspace/session opens reliably in the packaged desktop app.
- GitHub App private repo access is limited to authorized installations, and no permanent GitHub secrets are shipped.
- Local execution is Docker-isolated, subject to policy and device/user authorization, and disabled safely when Docker is unavailable.
- Web and desktop both pass regression tests and use consistent identity, workspace and backend authorization.
- Hosted background monitoring continues with desktop closed, as tested on a real reachable hosted deployment; otherwise clearly mark it **BLOCKED** rather than claiming 24/7 readiness.
- Windows WebView2 provisioning, installer behavior, native deep links and update/signing posture have been tested.
- Open critical/high security issues are resolved or explicitly block release.

Any outstanding live integration must be labeled **BLOCKED** or **PARTIAL** with rationale, not silently described as production ready.

---

## 14. Official references consulted for design corrections

- Tauri 2 — Deep Linking: https://v2.tauri.app/plugin/deep-linking/
- Tauri 2 — Single Instance: https://v2.tauri.app/plugin/single-instance/
- Tauri 2 — Windows Installer / WebView2: https://v2.tauri.app/distribute/windows-installer/
- Tauri 2 — Configuration and capabilities: https://v2.tauri.app/reference/config/
- Next.js — Static Exports and unsupported features: https://nextjs.org/docs/app/guides/static-exports
- Supabase — PKCE Flow: https://supabase.com/docs/guides/auth/sessions/pkce-flow
- Supabase — Redirect URLs and deep linking: https://supabase.com/docs/guides/auth/redirect-urls
- GitHub — Installation access tokens: https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/generating-an-installation-access-token-for-a-github-app

> These links document framework capabilities and constraints. ORION-specific functions, routing, permissions, and runtime health must still be validated against the actual current repository and deployed environment.
