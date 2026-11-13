# Autonomous CI Repair Hardening

This document records the security and reliability work completed on the
`feat/autonomous-ci-repair-hardening` branch. It is evidence-backed: every claim
below maps to code, migrations, tests, or a reproducible quality-gate command.

## What changed

### 1. Authentication and session security

- `auth_sessions` and `oauth_states` tables (migration `0003_auth_automation`).
- Signed session tokens now carry a server-side `sid`; every authenticated request
  resolves that row and rejects missing, revoked, or expired sessions.
- Session revocation is immediate (`logout`, GitHub disconnect, account deletion).
- OAuth start persists a single-use `state` plus PKCE verifier server-side.
  The callback consumes the state once, rejects replay, and validates the redirect
  URI against a server-side allowlist.
- Session and CSRF cookies are HttpOnly/SameSite; CSRF is bound to the server-side
  session ID rather than a client-controlled value.
- The dev-login response no longer returns a session token in JSON.
- Revoking a GitHub account connection revokes every live ORION session for that user.

### 2. GitHub App installation lifecycle

- Installation bind/sync endpoints use short-lived installation tokens only.
- `installation` and `installation_repositories` webhooks update suspension,
  deletion, and repository availability.
- Sync reconciles tracked repositories; repositories removed from the installation
  are disabled, never silently deleted.
- Delivery re-checks installation `active`/`suspended_at` and `contents:write` +
  `pull_requests:write` immediately before any external write.

### 3. Reliable transactional outbox

- Events are claimed (`PROCESSING` + `locked_by`/`locked_at`), published, and only
  marked `DISPATCHED` after an explicit broker acknowledgement.
- Retries use `available_at` backoff; a reaper releases stuck claims.
- No broker in production is a hard error; test/dev use an explicit no-op ack.
- Delivery is at-least-once and idempotent: duplicate PR creation is reconciled by
  branch/PR lookup before writing.

### 4. Genuine repair pipeline

CI repair now requires the exact failing run, job, logs, and head SHA. It checks out
that exact commit, reproduces the failure, applies a scoped fix, executes real
checks, and only then delivers. Key fail-closed rules:

- No discovered verification command → `BLOCKED`.
- Reproduction that does not fail → `BLOCKED` (nothing to repair).
- No staged git diff → `NO_GENUINE_CHANGES`.
- Any non-passing check → `UNVERIFIED_DELIVERY`.
- Missing repository consent (`enable_repair`, `enable_draft_pr`) → blocked.
- Default/protected target branch → `PROTECTED_BRANCH`.
- Missing installation or permissions → `INSTALLATION_INACTIVE` /
  `INSUFFICIENT_GITHUB_PERMISSIONS`.
- GitHub writes are disabled unless `ENABLE_GITHUB_WRITE_ACTIONS=true`.
- No auto-merge, deploy, or approve path exists.

The sandbox fail-closes to Docker in production. The local adapter exists for tests
and development only; production startup/selection rejects it.

### 5. Persisted verification evidence

- `runs.checks_json` and `runs.result_json` (migration `0004_run_evidence`) store
  the checks that actually executed and the delivery result (draft PR number/URL).
- Mission Control renders only persisted checks, hashed artifacts, and delivery
  results. All placeholder `VERIFIED`/tamper-evident claims were removed.

### 6. Operator UI

New or completed screens, all reading real API data:

- `/repositories` — Repository Automation: monitoring, diagnosis, repair, Draft PR,
  approval requirement, model/runtime/cost/attempts, workflow and branch scope,
  emergency disable.
- `/ci-monitor` — Autonomous CI Monitor: real workflow runs, failure state, exact
  SHA, repair trigger, active repair tasks, auto-refresh.
- `/mission-control` — real policy values, persisted checks/artifacts/delivery
  result, live SSE task events.
- `/integrations` — GitHub connections, installation permission grants, repository
  sync, real automation toggles, provider credentials.
- `/workspace` — verification tab now lists commands actually executed in the
  sandbox; no pre-marked passing checks.

## API additions

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/automation/repositories` | Full repository automation consent read model |
| `POST` | `/api/v1/github/installations/{id}/sync` | Reconcile installation repositories |
| `POST` | `/api/v1/github/installations/{github_id}/bind` | Bind installation after App setup |
| `PATCH` | `/api/v1/repos/{id}/automation` | Update all automation controls (Admin+) |
| `GET` | `/api/v1/tasks/{id}` | Now returns `checks`, `artifacts`, `result` |
| `GET` | `/api/v1/tasks/{id}/events?follow=true` | Live SSE polling until terminal |

## Migrations

Apply in order:

```bash
alembic upgrade head
```

- `0003_auth_automation` — auth sessions, OAuth state, workspace tables,
  automation columns, failure context, outbox claim/backoff columns.
- `0004_run_evidence` — `runs.checks_json`, `runs.result_json`.

Both are idempotent and support databases bootstrapped with
`Base.metadata.create_all`.

## Verification evidence

Executed on the feature branch:

| Gate | Result |
|---|---|
| `pytest -q` | 159 passed |
| `ruff check services packages tests infra` | All checks passed |
| `mypy services packages` | Success: no issues in 74 source files |
| `alembic upgrade head` (empty DB) | `0004_run_evidence (head)` |
| `alembic upgrade head` (existing 0003 DB) | `0004_run_evidence (head)` |
| `npm run typecheck` | Passed |
| `npm run build` | Passed (13 routes) |

## Configuration

Required for production:

```env
APP_ENV=production
DATABASE_URL=postgresql+psycopg://...
REDIS_URL=redis://...
SESSION_SECRET=<secret manager>
CSRF_SECRET=<secret manager>
SESSION_COOKIE_SECURE=true
API_BASE_URL=https://api.example.com
WEB_BASE_URL=https://app.example.com
GITHUB_APP_ID=<app id>
GITHUB_APP_PRIVATE_KEY=<pem>            # or GITHUB_PRIVATE_KEY_PATH
GITHUB_WEBHOOK_SECRET=<secret manager>
GITHUB_OAUTH_CLIENT_ID=<oauth client id>
GITHUB_OAUTH_CLIENT_SECRET=<oauth secret>
SANDBOX_ADAPTER=docker
SANDBOX_IMAGE_DIGEST=sha256:<pinned>
SANDBOX_EGRESS_MODE=deny_by_default
ENABLE_GITHUB_WRITE_ACTIONS=true        # only after review
```

GitHub App permissions: repository **Contents: read/write**, **Pull requests:
read/write**, **Actions: read**, **Metadata: read**. Webhook events:
`workflow_run`, `installation`, `installation_repositories`, `issues`,
`pull_request`.

## Unresolved limitations

1. **No live GitHub E2E run in this environment.** GitHub App credentials,
   a real installation, and network access were not available. The exact-SHA
   checkout, live run/job/log fetch, and draft-PR write paths are covered by unit
   and integration tests with fakes, not by a real customer repository run.
2. **Production sandbox image** must be pinned and hardened externally. This branch
   fails closed but does not build/publish the runner image.
3. **Artifact bytes are not persisted.** Artifacts store `storage_key` and SHA-256
   only; a hosted object store and retrieval endpoint are not implemented.
4. **SSE is single-process polling.** It does not use Redis pub/sub; multi-replica
   deployments rely on database polling and should add a shared event bus.
5. **Outbox broker** requires Redis/Celery; this branch validates the contract but
   does not load-test production throughput.
6. **No independent penetration test or production deployment.** Treat this as a
   reviewed, test-backed candidate, not a production declaration.

## Readiness assessment

Suitable for: internal staging, security review, and controlled canary against a
non-critical repository with GitHub App credentials and Docker isolation.

Not yet suitable for: unattended production rollout, multi-tenant SaaS at scale, or
customer repositories without the limitations above being closed and independently
audited.
