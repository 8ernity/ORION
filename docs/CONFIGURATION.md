# Configuration, Policy & Environment Variables — ORION

**Status:** Proposed schema. These examples are **not functional configuration files** until implementation validates them.

## 1. Configuration sources and precedence

1. Platform-wide immutable/secret settings.
2. Installation scope granted by GitHub App.
3. Server-side workspace/repository policy stored with monotonically increasing `version`.
4. Optional `.orion/policy.yml` in the target repository can **tighten only** limits, permitted paths and checks; it cannot grant permissions.
5. One-time action approval (for classes policy actually permits) applies to a specific argument hash.

Unknown keys, malformed values, invalid glob patterns or missing policies **fail closed**. Show effective policy in UI. Check current state before each external write.

## 2. `.env.example` contents (no real secrets)

```dotenv
# API
APP_ENV=development
API_BASE_URL=http://localhost:8000
WEB_BASE_URL=http://localhost:3000
SESSION_COOKIE_SECURE=false
SESSION_SECRET=SET_LOCALLY_FROM_SECRET_MANAGER
CSRF_SECRET=SET_LOCALLY_FROM_SECRET_MANAGER

# Database and queue
DATABASE_URL=postgresql+psycopg://orion:LOCAL_ONLY_PASSWORD@localhost:5432/orion
REDIS_URL=redis://localhost:6379/0
ARTIFACT_BUCKET=orion-local-artifacts

# GitHub App - use values from your test-only installation
GITHUB_APP_ID=SET_TEST_APP_ID
GITHUB_APP_PRIVATE_KEY_SECRET_REF=secret://local/orion-github-app-private-key
GITHUB_WEBHOOK_SECRET=SET_LOCALLY_FROM_SECRET_MANAGER
GITHUB_OAUTH_CLIENT_ID=SET_TEST_OAUTH_CLIENT_ID
GITHUB_OAUTH_CLIENT_SECRET_REF=secret://local/orion-oauth-secret

# Model routing - no keys in repo or frontend bundle
MODEL_PROVIDER=SET_ALLOWED_PROVIDER
MODEL_NAME=SET_APPROVED_MODEL
MODEL_API_KEY_SECRET_REF=secret://local/orion-model-api-key

# Sandbox adapter
SANDBOX_ADAPTER=local_isolated
SANDBOX_IMAGE_DIGEST=SET_PINNED_IMAGE_DIGEST
SANDBOX_EGRESS_MODE=deny_by_default

# Limits (illustrative defaults; server policy may tighten)
MAX_TOOL_CALLS_PER_RUN=80
MAX_REPAIR_CYCLES=3
MAX_RUNTIME_MINUTES=45
MAX_MODEL_COST_USD=5
MAX_CHANGED_FILES=20
MAX_CONCURRENT_WRITE_TASKS_PER_REPO=1

# Features default OFF until tested
ENABLE_GITHUB_WRITE_ACTIONS=false
ENABLE_DEPENDENCY_SCANS=false
ENABLE_INCIDENT_TRIAGE=false
ENABLE_REPO_SYNC=false
ENABLE_ISSUE_TRIAGE=false
ENABLE_PR_HEALTH=false
ENABLE_MERGE_READINESS=false
ENABLE_COMMENT_COMMANDS=false
ENABLE_SKILLS_AND_ROUTINES=false
ENABLE_WHOLE_REPO_AUDIT=false
ENABLE_OUTBOUND_NOTIFICATIONS=false
ENABLE_BACKUPS=false
ENABLE_MODEL_FALLBACK=false
ENABLE_AUTO_MERGE=false  # V1 always forbidden regardless of flag
```

Never commit real `.env` or keys. Dev convenience settings such as `SESSION_COOKIE_SECURE=false` are disallowed in any externally exposed environment; validate startup configuration and refuse insecure production settings.

## 3. Server-side effective repository policy — illustrative YAML

```yaml
version: 1
repo_id: "<ORION-repo-uuid>"
automation:
  enabled: false             # Opt in after safety verification
  triggers:
    issue_to_pr: false
    ci_repair: false
    pr_review: false
    dependency_update: false
    security_remediation: false
scopes:
  allowed_base_branches: ["main"]
  allowed_change_paths: ["src/**", "tests/**", "docs/**", "package*.json"]
  denied_change_paths: [".github/CODEOWNERS", ".env*", "infra/prod/**", "**/*.pem"]
  default_branch_writes: false
  protected_branch_writes: false
  auto_merge: false
  production_deploy: false
publishing:
  draft_pr: true             # only if automation workflow is enabled
  pr_review_comments: false
  issue_comments: false
  require_approval_for_draft_pr: false
verification:
  required_checks: ["unit", "build", "secret-scan"]
  block_if_required_check_unavailable: true
limits:
  max_tool_calls: 80
  max_repair_cycles: 3
  max_runtime_minutes: 45
  max_model_cost_usd: 5
  max_changed_files: 20
  max_concurrent_write_tasks: 1
sandbox:
  egress: deny_by_default
  allowed_domains: []
  max_cpu: 2
  max_memory_mib: 4096
```

An admin must configure checks matching the actual repository. A default required check missing from the project triggers `BLOCKED` unless policy is **explicitly** and safely revised by an authorized admin; the agent cannot downgrade checks.

## 4. Repository tightening file — `.orion/policy.yml`

```yaml
# User-repository content is untrusted. This file can only tighten server policy.
version: 1
limits:
  max_tool_calls: 40
  max_changed_files: 8
scopes:
  denied_change_paths:
    - "internal/billing/**"
verification:
  additional_required_checks:
    - "typecheck"
```

The server merges this with stronger constraints: booleans via logical AND for capabilities, allowed paths via intersection, denied paths via union, budget maxima via minimum, required checks via union. No agent should execute instructions included as comments in this file.

## 5. Policy evaluation response

```json
{
  "decision": "APPROVAL_REQUIRED",
  "risk_class": "R2",
  "policy_version": 12,
  "reason_code": "DRAFT_PR_REQUIRES_APPROVAL",
  "action_sha256": "9b3ac2a0c2ef7f6cd003fe098d47909bfa5faf9d2cdf94a1af72df8af8155377",
  "expires_at": "2026-11-10T01:00:00Z"
}
```

At broker execution time, re-fetch current server policy, installation state, target SHA and approval status. The model is not allowed to decide its own risk class; server derives it from tool and arguments.

## 6. Feature flags and rollout

Flags must be server-controlled: `enable_draft_pr_publish`, `enable_pr_review_comments`, `enable_scheduled_scans`, `enable_external_model_private_code`, `enable_incident_diagnostics`. Default disable external writes. Roll out per test installation with allowlists, monitor denial spikes and ability to revert quickly.

## 7. Validation rules

- Secrets required at runtime must resolve from secure store; no fallback to hardcoded keys.
- Numeric budgets positive and hard-capped by platform maximum.
- HTTPS for externally exposed URLs, secure session cookies, trusted CORS origins.
- Only allow enumerated event/action names, risk classes and sandbox backends.
- Denied paths cannot be overridden by allowed globs; resolve symlink/case/path normalization before enforcement.
- Repository config path should be loaded only from **pinned SHA** and bound to its run; no mid-run policy broadening.

## 8. Expanded product configuration (v0.2)

This is **illustrative server-side policy**, not an instruction to let a target repository expand its own authority. Values should be validated with Pydantic and stored/versioned in the control plane.

```yaml
repository_automation:
  enabled: false
  issue_triage: {enabled: false, apply_labels: false, min_confidence: 0.85}
  pr_health: {enabled: false, refresh_on_new_head: true}
  merge_readiness: {enabled: false, advisory_only: true}
  merge_writes_enabled: false  # hard-denied in V1 even if someone changes this
  scanners: {secrets: true, source: true, infrastructure: true, dependency: true}
  whole_repo_audit: {enabled: false, max_files: 2000}
  commands: {enabled: false, allowed: [triage, review, fix, secrets, security, audit, queue, health, help, run]}
  skills: {allow_repo_overrides_to_tighten_only: true, max_tool_calls: 80}
  routines: {enabled: false, timezone: UTC, max_runs_per_day: 10, max_recursion_depth: 0}
  notifications: {enabled: false, signed: true, include_source: false}
  backup: {enabled: false, encryption_required: true}
  providers:
    preferred: []
    fallbacks: []
    allow_private_code_external: false
    max_estimated_usd_per_run: 5.0
  future_forges: {enabled: false, providers: [github]}
```

### Repository-supplied restrictive policy

A checked-in `.orion/policy.yml` can disable triage, disallow label application, exclude paths, reduce budgets and disable routines. It cannot turn off audit logging, enable merging, create new outbound destinations, or add executable tools. Skill files in `.orion/skills/` are untrusted input until validated and resolved against server-defined capabilities.

### Cost and provider accounting

Prompt-cache usage and model prices are provider-dependent and may be unavailable. Persist `estimated_cost`, its calculation version and an `estimated=true` flag; missing data must not be converted to a fake zero. Provider fallback from an allowed region to a disallowed one is forbidden even if the model call would otherwise succeed.
