# Integration Contracts — ORION

**Purpose:** Safe, replaceable boundaries for GitHub, LLM providers, code sandboxes and verification tools. Reference [SECURITY.md](SECURITY.md) for mandatory permissions.

## 1. GitHub integration model

Use a **GitHub App** for repository automation; human sign-in is a separate GitHub OAuth web authorization flow. Users select installations and repos during onboarding. Each installation must be revalidated when receiving webhooks and before writes.

### Minimum events to consider

| GitHub event | Action / filter | ORION workflow |
|---|---|---|
| `issues` | `opened` or `labeled` with explicit allowed label | `ISSUE_TO_PR` |
| `workflow_run` | `completed` with `conclusion=failure` on eligible branch | `CI_REPAIR` |
| `pull_request` | `opened` or `synchronize` | `PR_REVIEW` |
| `installation`, `installation_repositories` | install/remove/add/remove | Refresh grants, cancel now-unscoped work |
| `push` (optional) | monitored manifest changes | Schedule dependency review (not direct write) |

A dependency alert workflow can use scheduled read-only polling or additional GitHub events only after supported payloads and permissions are checked against current GitHub docs.

### Permission mapping (verify during registration)

- `Contents: Read` for source checkout/metadata; `Contents: Write` only if necessary for creating a task branch/commit.
- `Pull requests: Read` for PR context; `Pull requests: Write` to publish draft PRs and authorized reviews.
- `Issues: Read` for issue context; `Issues: Write` only if issue comments/status updates are enabled.
- `Actions: Read` for GitHub Actions workflow runs and logs where required.
- `Metadata: Read` is implicitly part of many App operations.
- **Do not request** admin, secrets, organization-wide, workflow-edit or deployment permissions by default. GitHub's current endpoint-specific requirements must be checked before final App configuration.

### Webhook ingestion algorithm

1. Read bounded raw bytes; enforce content type and body size limit.
2. Validate `sha256=` HMAC with the configured webhook secret and constant-time comparison.
3. Check delivery GUID, GitHub event header and parsed payload shape.
4. Validate installation/repository mapping and current enrollment.
5. Insert delivery record transactionally; on conflict, ack and do not duplicate.
6. Evaluate enabled trigger and semantic key, insert unique task, enqueue durable pointer.
7. Return promptly (target <2s, absolute requirement governed by GitHub webhook processing window).

### GitHub write broker

Public methods should be narrow: `get_repo_snapshot`, `get_issue_context`, `get_pr_diff`, `get_workflow_logs`, `create_task_branch`, `push_task_commit`, `create_draft_pr`, `publish_review`, `get_pr_by_branch`. Each re-checks repo and scope; each write emits an audit entry and uses action ledger reconciliation. **No generic “execute arbitrary GitHub API request” tool exposed to LLM.**

## 2. Model gateway

Provider-neutral interface:

```python
class ModelGateway(Protocol):
    async def complete_structured(
        self,
        *,
        purpose: str,
        schema_name: str,
        trusted_instructions: str,
        untrusted_context: list[dict],
        run_id: str,
        token_limit: int,
    ) -> dict: ...
```

- Default to a primary model with configured fallback; fallback may be disallowed for privacy/cost/regional reasons.
- Validate outputs with strict Pydantic schemas, reject unknown fields in side-effect requests, retry schema repair only within budget.
- Track tokens, latency and estimated USD cost per call; enforce per-run limits at gateway.
- Explicitly document which provider receives private source data; keep API keys in gateway only, never in contexts or logs.
- Set maximum repository snippet sizes and apply secret redaction. Do not send full repository indiscriminately.
- Distinct planning/reviewing model instances do not replace independent tool-based validation.

## 3. Sandbox adapter

Required interface:

```python
class SandboxAdapter(Protocol):
    async def create(self, run_id: str, image_digest: str, limits: dict) -> str: ...
    async def checkout(self, sandbox_id: str, repo_snapshot_ref: str, sha: str) -> None: ...
    async def exec(self, sandbox_id: str, argv: list[str], cwd: str, timeout_s: int) -> dict: ...
    async def diff(self, sandbox_id: str) -> str: ...
    async def collect_artifact(self, sandbox_id: str, path: str) -> str: ...
    async def destroy(self, sandbox_id: str) -> None: ...
```

The reference implementation may use restricted Docker locally and a separate managed sandbox provider in production. Every adapter must prove: no privileged mounts, no ambient long-lived credentials, no default external egress, limits on compute/time/files, clean teardown on cancel/crash. Avoid relying on containerization alone for malicious multi-tenant isolation without a separate security evaluation.

## 4. Test and scanner adapters

Plugin contracts:

- `detect_project`: framework/language/package manager and permitted commands (read-only detection; never auto-execute package scripts in control plane).
- `run_check(check_name, sandbox_id, command_spec)`: command, exit code, bounded stdout/stderr artifact, duration, environment fingerprint.
- `scan_dependencies`: manifests + package inventories + advisory references, with timestamp and scanner version.
- `scan_secrets`: report detected patterns without persisting actual secret values.
- `scan_diff`: changed-path policy and unsafe-content checks.

Allowed check state: `pending|running|passed|failed|not_run|timed_out`. Publish exact tool versions in evidence. Tool unavailable = `not_run`, not `passed`.

## 5. Provider failure and rate limit strategy

- GitHub API rate limits: honor retry/secondary limit responses and headers; backoff, queue, mark source unavailable if necessary.
- LLM provider timeout: retry only transient failure, with capped backoff and total cost budget.
- Sandbox outage: preserve task context and mark `BLOCKED` if no safe alternate is configured.
- Dependency registry inaccessible: no lockfile guesswork. Mark `BLOCKED` with reason.
- Third-party result mismatched to requested SHA: reject and retry read; never apply changes against unspecified head.

## 6. Integration contract tests

Mock GitHub App server/fixtures must cover invalid HMAC, duplicate deliveries, revoked installation, permission mismatch, stale PR head, rate limit, successful PR response lost, and comment deduplication. Sandbox tests need network egress denial, secret canaries, max process time and idempotent destroy. Model gateway tests need malformed structured response, cost cap, fallback forbidden and injected untrusted context.

## 7. Authoritative docs

See [SOURCES.md](SOURCES.md) for GitHub webhook verification/handling, LangGraph checkpointing and OWASP guidance. Validate exact SDK versions and API permissions during implementation; published docs are not a guarantee every feature is included in all service plans.

## 8. Expanded integrations and adapter boundary (v0.2)

### Repository sync and Git provider neutrality

- `GitHubAdapter` implements issue/PR/check/commit/read/write through the GitHub App; webhook events and periodic reconciliation feed the same canonical `RepoEvent` identity. Use conditional requests and rate-limit headers when supported.
- Canonical objects have `(provider, provider_host, installation_id, repository_external_id, object_kind, object_external_id, updated_at, version_sha)`; no bare numeric ID is globally unique.
- Planned GitLab/Gitea/Azure DevOps adapters implement capability discovery and provider-specific auth in P2; never pretend GitHub's branch protection, check-run or inline review semantics are universal.

### Security and CI evidence integration

- Scanner adapters: secret detection, source patterns/SAST, IaC policy scanning, dependency advisories and approved SARIF. Normalized findings must preserve scanner provenance and exact commit/file/range. Deduplicate at `(repo, commit, scanner_rule, fingerprint)` while retaining multiple locations.
- `workflow_run`/`check_run` errors and logs are fetched through scoped broker, bounded and redacted. CI repair is confined to agent-owned branches unless explicit policy allows otherwise.
- Scanner results precede model review where applicable; deep audit only with per-repo enablement.

### Provider gateways and feedback

- Model gateway exposes `invoke(request, allowed_providers, allowed_regions, budget) -> ModelResult` with usage/caching metadata; strict schema and provenance are mandatory for downstream tool calls.
- Fallback chains require explicit consent, category/data policy matching and per-provider redaction. Avoid assuming cache hits, quality or price guarantees across providers.
- Outbound notifications use signed, scoped webhooks; optional Slack/Discord/Teams connectors must be configured independently and tested for payload minimization.

### Interface contracts

- Dashboard, CLI, future TUI and webhooks **share REST/API and policy checks**. A TUI or CLI local mode must never directly write GitHub through raw credentials when attached to the ORION control plane.
- Exports/reverts/backups route through signed admin operations and action ledger. Source data is identified by external object IDs and SHA, allowing reconciliation after a crash.
