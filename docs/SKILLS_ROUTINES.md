# ORION — Skills, Commands and Routines

**Version:** 0.2 · **Status:** Proposed contract · **Related:** [SECURITY.md](SECURITY.md) · [WORKFLOWS.md](WORKFLOWS.md) · [CONFIGURATION.md](CONFIGURATION.md)

## Why this subsystem exists

A skill is a reusable **bounded procedure** (instructions, typed inputs/outputs, tool allowlist); a routine attaches that skill to a trigger and policy. This takes inspiration from ShipIT Forge's skills/routines while unifying execution with ORION's durable task state and authorization broker.

## Trust and precedence

`system hard-denies > installation grants > server repository policy > authenticated actor role > skill allowed tools > run-specific quota > requested tool`. Effective access is an intersection, never a union. A file committed by a target repo is untrusted and can only narrow grants. Skills are not a safe place for raw webhook secrets, arbitrary shell or third-party API credentials.

- Trusted built-in skills can declare the **maximum** allowed tools for their function; server policy may still remove any of them.
- Repo-provided `.orion/skills/*.yaml` is validated for known skill IDs/schemas, content hash and tightening-only overrides. Never hot-reload into an active task without a new version.
- Routines are enabled by authorized repo maintainers/admins. No unattended write-capable schedule starts merely because a repository includes `cron:` text.
- The broker must recheck policy on each individual tool call and each external write; pausing/restarting never preserves obsolete permission grants.

## Starter skill catalog

| ID | Scope | Typical tools | Output |
|---|---|---|---|
| `triage_issue` | Read issue, similar issues, propose labels | `repo.read`, `issue.search` | `TriageResult` proposal; optional authorized label action |
| `review_diff` | Diff-only PR review | `pr.read`, `scanner.read`, `repo.read` | `ReviewFindings` with valid diff positions |
| `security_audit` | Whole repo bounded scan | `repo.read`, `scanner.run` | Grouped findings with provenance |
| `fix_issue` | Diagnose, patch, test and draft PR | `repo.read`, `sandbox.edit`, `sandbox.test`, `pr.create_draft` | Verified PR or stopped run |
| `ci_repair` | Diagnose check failure and repair owned branch | `checks.read`, `sandbox.edit`, `sandbox.test`, `pr.update_owned_branch` | Verified bounded repair trace |
| `pr_health` | Readiness and conflict overview | `pr.read`, `checks.read`, `repo.read` | Advisory status + blockers |
| `docs_drift` | Compare source and docs | `repo.read`, `sandbox.edit`, `sandbox.test`, `pr.create_draft` | Reviewable docs PR |
| `release_notes` | Explain release range | `repo.read`, `releases.read` | Linked notes and optional draft PR |
| `repo_help` | Source-grounded answers | `repo.read`, `repo.search` | Paths, commands and verification caveats |

`git.merge`, `pr.approve`, `workflow.disable_audit`, `secrets.read_raw`, `host.exec` are not available to skills in V1.

## Typed skill manifest example (proposal)

```yaml
api_version: orion.dev/v1
kind: Skill
id: docs_drift
version: 1
trusted_source: server_builtin
input_schema: DocsDriftRequestV1
output_schema: DocsDriftResultV1
tool_allowlist:
  - repo.read
  - sandbox.edit
  - sandbox.test
  - pr.create_draft
limits: {max_tool_calls: 40, max_replans: 2, max_estimated_usd: 2.0}
requires: {repository_enrolled: true, source_sha_pinned: true}
```

## Routine manifest example (proposal)

```yaml
api_version: orion.dev/v1
kind: Routine
id: weekly_docs_drift
skill_ref: docs_drift@1
enabled: false
triggers:
  - {type: cron, expr: '0 10 * * 1', timezone: UTC}
  - {type: manual, command: '/orion run weekly_docs_drift'}
filters:
  branches: [main]
  only_if_changed: ['src/**', 'docs/**']
limits: {max_runs_per_day: 1, max_concurrent: 1, max_chain_depth: 0}
output: {delivery: draft_pr}
```

**Important:** These are proposed ORION schemas; they are **not** drop-in configuration for wshm, Forge, LangGraph or a CI provider.

## Comment command entry points

| Command | Role/default policy | Behavior |
|---|---|---|
| `/orion triage` | repo maintainer, read-only preview by default | Classified issue with duplicate/missing-info suggestions |
| `/orion fix` | maintainer + write workflow enabled | Starts bounded issue-to-PR task |
| `/orion review` | maintainer/reviewer if read enabled | Changed-lines review and scanner findings |
| `/orion secrets` | maintainer + scan enabled | Deterministic secret scan, redacted report |
| `/orion security` | maintainer + scan enabled | Scan + model-assisted assessment |
| `/orion audit` | admin + repository audit enabled | Bounded whole-repo audit |
| `/orion health` | read role | PR health summary |
| `/orion queue` | read role | Advisory readiness queue |
| `/orion help` | read role | Source-grounded answer |
| `/orion run <id>` | maintainer + routine explicitly enabled | Starts named routine under its policy |

Commands must come from verified human comments, not issue body text or diff content. Parse a strict grammar at start of a new top-level comment; origin suppress bot echo and use per-user/repo rate limits. No `/orion merge` or generic shell commands.

## Scheduler and automation correctness

1. Resolve and persist cron occurrences as UTC instants, retaining displayed local timezone. Track `next_fire_at`, missed-run policy, and last source commit snapshot.
2. Create unique `routine_invocation_key=(routine_id, occurrence_id, repository_id, skill_version)`; dedupe across webhook, poll and scheduler retries.
3. Enforce quotas, strict event filters, separate read/write concurrency and a maximum chain depth of zero for events caused by ORION itself unless a narrowly authorized exception exists.
4. Persist the exact frozen plan, tool grants, actor, model policy and evidence references. Changed policy invalidates outstanding approvals.
5. Results must report `SUCCEEDED|BLOCKED|FAILED|CANCELLED|TIMED_OUT` and link to draft PR/review/scan artifacts; a successful notification alone is never successful execution.

## Required tests

- Repo skill requesting `github.merge` rejected even if the manifest claims to be a system skill.
- Cron schedule, manual command and event arriving for the same semantic work converge to one task or distinct, explainable dedupe keys as configured.
- Comment includes quoted `/orion fix` → no task; unauthorized actor typing `/orion audit` → 403; bot-origin comment → no loop.
- Provider outage and budget exhaustion yield transparent task stop; schedule does not repeatedly retry indefinitely.
- GitHub comment/label writes use idempotency and action ledger; resumed job cannot post twice.
