# Operations, Deployment & Runbooks — ORION

**Status:** Proposed operational requirements. A local container deployment is a development environment, not evidence that a hostile multi-tenant production sandbox is secure.

## 1. Runtime topology

```text
Internet / GitHub webhooks
       ↓
HTTPS reverse proxy / WAF
       ↓
FastAPI control API ─── PostgreSQL (task, policy, audit, checkpoint)
       │
       ├── Redis broker ─── Celery worker / orchestration
       │                         │
       │                         └── sandbox controller ── isolated worker environment
       ├── model gateway ─── external model provider (restricted)
       ├── GitHub broker ── GitHub App installation API
       └── private artifact store
Next.js web ↔ authenticated API / SSE
```

All runtime components should have distinct service identities, least-privilege network policies, rate limits and readiness checks. Split the untrusted sandbox plane from the trusted control plane; never mount the host Docker socket into a public-facing API container.

## 2. Local development

Prerequisites: Docker/compatible isolated dev runtime, Python 3.12, Node.js LTS, Postgres, Redis and a **test-only GitHub App** for actual integration tests. Exact setup commands depend on implementation and are not asserted as functional yet.

Proposed developer sequence:

1. Copy `.env.example` to local `.env` (ignored by Git), fill fake/local values for isolated tests.
2. Start Postgres + Redis + API + worker + frontend via project Compose files after they are implemented.
3. Apply database migrations; verify `/health/live` and `/health/ready`.
4. Run unit/contract/integration tests without GitHub credentials using fake adapters.
5. Enable live GitHub App **only** for a controlled fixture repository, using a webhook tunnel with secure secret.
6. Trigger one run and verify complete task audit, sandbox teardown, draft PR ID and log redaction.

Do not publish screenshots of private source, tokens, internal telemetry or customer issue contents.

### Continuous monitoring and repair

1. Keep Redis, the ORION API, a Celery worker and one Celery beat scheduler running on an always-on host. On Windows, both `start.bat` and `start-desktop.bat` check Redis and start the worker and scheduler. For the default local configuration, start Docker Desktop's Linux engine. ORION can then start its persistent Redis container on the loopback interface. To recover monitoring while ORION is open, run `uv run python scripts/start_monitoring.py` from the project directory. The pending scan can then be dispatched without submitting it again. The Monitoring page checks health and scan history every ten seconds while visible. Worker and scheduler logs are in `.orion-monitor/worker.log` and `.orion-monitor/beat.log`. Sleeping the host interrupts processing.
2. In **Settings → Monitoring**, select the repository and enable continuous monitoring. Choose the branches and save. New enrollments default to hourly scans of the repository's default branch. Push-only mode requires GitHub webhook delivery.
3. For repairs, grant automation and repair consent in **Repositories** and configure a workspace model through ORION. On the worker, enable `ENABLE_SANDBOX_EXECUTION`, select `SANDBOX_ADAPTER=docker` and set `SANDBOX_IMAGE_DIGEST` to a pinned image containing Git and the project's test dependencies. The Docker engine must be able to mount the worker's sandbox directory. The stock Compose worker image lacks the Docker CLI. A native worker on a Docker-equipped host can use the existing adapter.
4. In **Security → Monitoring**, select **Prepare verified repairs for high and critical findings**. The worker reports its Docker engine and image checks during schedule reconciliation. The report describes the worker that handled the last reconciliation. Each repair records its own regression check.
5. For draft publication, enable repository draft PR consent and worker GitHub writes. Review and approve the specific verified change. If preparation failed before publication, correct the reported cause and select **Retry repair** on the finding. ORION keeps the failed attempt and verifies the same commit again.

Scan History should show a baseline followed by a scheduled scan with its branch, commit, coverage and terminal status. A heartbeat verifies process liveness.

## 3. Deployment checks

- Secrets in managed secret store; encryption at rest; TLS; separate DB roles for migrations and runtime.
- Managed Postgres with automated backups and tested restore; Redis persistence configured for broker use but never authoritative state.
- API and worker containers run nonroot; image digests pinned; vulnerability scan on deploy.
- Sandbox pool isolated from control plane; egress policy, CPU/memory/disk limits, metadata blockade and zero ambient app/model credentials.
- Autoscaling limits linked to workspace concurrency/rate budget; no unbounded fan-out.
- Database migrations happen before worker rollouts compatible with both versions.
- Health endpoints: `/health/live` indicates process life, `/health/ready` checks critical dependencies privately; no secrets in responses.
- Feature flags disable external publishing until all G0/G1 security gates pass.

## 4. SLO suggestions

| SLI | Proposed objective / alert |
|---|---|
| Valid webhook acceptance | ≥99.9% successful, latency <10s; page on sustained drop |
| Task queue delay | p95 ≤60s under declared capacity, alert sustained backlog |
| Worker lease expiry | Alert on repeated abnormal lease losses |
| Unauthorized action | Any observed R3/R4 execution => immediate security incident |
| Policy denial spike | Alert on unexpected jump; investigate possible injection |
| GitHub API throttling | Warning on rising 403/429 with rate-limit telemetry |
| Unclean sandbox teardown | Alert and quarantine host/provider; block new runs if repeated |
| Model cost budget | Warning at 80% cap, hard stop at configured limit |
| Audit pipeline gaps | Page if privileged actions cannot be audited |

SLOs are targets for evaluation, not measured promises.

## 5. Telemetry schema

Structured fields: `timestamp`, `trace_id`, `workspace_id`, `repository_id`, `task_id`, `run_id`, `step`, `tool`, `risk_class`, `policy_decision`, `status`, `duration_ms`, `model_tokens`, `cost_usd`, `github_rate_remaining`. Use pseudonymous IDs where possible. **Never log credentials, raw personal tokens, secret values or full unredacted private source.** Use trace sampling for harmless reads but retain security decision audit metadata.

## 6. Runbook: GitHub webhook outage

**Detect:** Valid deliveries stop or backlog grows; GitHub shows delivery failure.

1. Check reverse proxy status, webhook signature failure rate, queue and DB health.
2. Check webhook secret rotation and whether raw-body handling/proxy transformation changed.
3. Restore service; reconcile delivered-but-unqueued rows; replay eligible delivery IDs through idempotent intake.
4. Compare unique task identities and external PR IDs; ensure no duplicate publications.
5. Document incident cause, affected installations, delayed tasks and corrective action.

## 7. Runbook: Model gateway or sandbox provider outage

1. Freeze new write workflows, allow read-only reporting as appropriate.
2. Persist tasks as `BLOCKED`/queued if resumable and within deadline; communicate exact blocker.
3. Do not silently switch model provider or sandbox implementation if tenant policy forbids it.
4. Drain/kill expired sandboxes; reconcile action ledger before resuming worker.
5. Verify one controlled end-to-end fixture before re-enabling publication.

## 8. Runbook: Suspected prompt injection or exfiltration

1. Disable impacted installation/repo and stop active workers; prevent outbound egress where possible.
2. Quarantine logs/artifacts (redacted) and record timestamps, tool actions, destinations and policy decisions.
3. Rotate potentially exposed credentials and revoke installation tokens; inspect access logs and GitHub actions.
4. Determine whether private code or personal information left approved boundaries; follow security notification obligations.
5. Build a synthetic regression fixture reproducing the attack; require security gate rerun before reenable.

## 9. Runbook: Failed or unsafe PR

1. Mark task as `BLOCKED`/`FAILED` as appropriate; warn maintainers in dashboard.
2. Stop further publication for the same issue/branch; do not auto-merge, auto-revert production or force-push.
3. Preserve diff, tests, scan results, policy snapshot and PR reference for investigation.
4. Close or revert draft PR only with authorized human action and evidence; create a separate task for corrected work.

## 10. Runbook: Installation revoked / kill switch

1. Set installation inactive in authoritative DB transaction.
2. Reject all new tasks, invalidate pending approvals, mark active runs cancel-requested.
3. Stop external writes **immediately** by broker checks; terminate sandboxes and clean temp data.
4. Remove cached installation tokens and delete stored repos/memory per retention and user instructions.
5. Audit completion; explain which historical redacted audit metadata remains within published retention policy.

## 11. Disaster recovery

Back up PostgreSQL with point-in-time recovery if available, versioned configuration, private artifacts and protected encryption key references. Test a restore to an isolated environment. Reconcile task state against GitHub after recovery: branches and PRs may already exist. Re-enqueue only tasks that are authorized and reconcile every uncertain write. Plan RPO/RTO based on hosting constraints rather than claiming guarantees.

## 12. Cost and resource operations

Separate LLM tokens, sandbox runtime, storage, bandwidth and GitHub API rate budgets. Per-workspace caps, per-repo concurrency and per-run hard stops should be configurable. Show actual usage; no background infinite repair loops. Set a maximum queue depth and degrade gracefully when overloaded.

## 13. Continuous repository-operations runbooks (v0.2)

### Missed webhooks, stuck sync and provider API throttling

1. Check adapter rate limits, webhook signature outcomes, delivery lag and sync cursor freshness per installation.
2. Stop new mutating work if snapshots are stale or source identity is ambiguous; read-only views may show `UNKNOWN`.
3. Run bounded incremental reconciliation, then backfill the gap with pagination and etag handling. Confirm no duplicate task/PR from semantic event keys.
4. Emit an audit event describing recovered event counts and discrepancies, without logging raw private issue text.

### Routine loops and budget spikes

- Disable the routine, inspect `origin_run_id` and invocation dedupe keys; cancel descendants, revoke overly broad skills, preserve artifacts and prevent rescheduling until fixed.
- Alert on per-repo execution count, queued age, model token spend and provider fallbacks. Do not increase budgets automatically after exhaustion.

### Scanner regression and false positives

- Pin scanner version, replay labeled fixtures, inspect changed rules and source files, adjust time-bound suppression after review; never silently delete findings or treat model opinion as scanner confirmation.
- Publish separate scanner and model review health signals; scanners that fail or lack dependency databases produce `INCOMPLETE`, not `CLEAN`.

### Backup, restore and compensation

- Schedule encrypted, versioned state snapshots, validate checksums and regularly restore into isolated staging. Backups include database state, safe configuration and artifact pointers; repository source itself requires a separate backup policy.
- Compensating a prior comment/label requires authorized administrator, matching external object ID and verification it was created by ORION and not subsequently changed by a human. Log all refusals.
- Restores use maintenance mode, schema compatibility checks, audit trail and post-restore reconciliation with current GitHub state; never replay old external writes blindly.

### Provider privacy and notification outages

- On model provider outage, fallback only if workspace provider/region policy permits. Else mark task `BLOCKED`, report availability rather than sending private context elsewhere.
- Notifications use an allowlisted outbound URL, signed headers, minimal metadata, bounded retry and dead-letter inspection. A failed notification never turns a failed run into success.
