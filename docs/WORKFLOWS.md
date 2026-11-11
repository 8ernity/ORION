# Autonomous Workflows & Agent Contracts

**Status:** Proposed behavioral specification · [Architecture](ARCHITECTURE.md) · [Testing](TESTING.md)

## 1. Universal run protocol

Every run receives: `task_id`, `run_id`, `workspace_id`, `installation_id`, `repository_id`, `workflow_type`, triggering resource IDs, `base_commit_sha`, `policy_snapshot_id`, retry/cost/tool budgets and an immutable objective. It produces: final status, plan, artifacts, diff/PR/review reference (when applicable), actual checks and duration/cost ledger.

```mermaid
flowchart TD
  A[Validate task + repo + permissions] --> B[Fetch scoped context]
  B --> C[Plan objective, tools, checks, risk]
  C --> D{Policy allows plan?}
  D -->|No| X[BLOCKED + audit]
  D -->|Approval needed| H[AWAITING_APPROVAL]
  H -->|Approved + unchanged arguments| E[Execute in sandbox]
  H -->|Expired / denied| X
  D -->|Yes| E
  E --> F[Run checks and gather evidence]
  F --> G{All required checks pass?}
  G -->|No; retries remain| C
  G -->|No; budget exhausted| Y[FAILED / BLOCKED with evidence]
  G -->|Yes| I[Independent scope/security review]
  I -->|Rejected| Y
  I -->|Accepted| J[Publish draft PR or authorized review]
  J --> K[SUCCEEDED + external IDs + audit]
```

### Canonical structured plan

```json
{
  "objective": "Fix failing test caused by dependency compatibility",
  "base_commit_sha": "<40-char-sha>",
  "allowed_paths": ["src/**", "tests/**", "package.json", "package-lock.json"],
  "prohibited_paths": [".github/CODEOWNERS", ".env*", "infra/prod/**"],
  "hypotheses": ["API signature changed in library v3"],
  "steps": ["reproduce", "identify minimal patch", "run regression", "review diff"],
  "required_checks": ["unit", "lint", "build", "secret-scan"],
  "max_repair_cycles": 3,
  "target_output": "draft_pull_request",
  "stop_conditions": ["out_of_scope_change", "budget_exhausted", "unsafe_tool_request"]
}
```

Missing fields or unexpected tool output are validation failures, not signals to improvise permissions.

## 2. WF-01 — Issue-to-PR

**Trigger:** manually selected issue, or `issues.opened/labeled` with enabled label (suggested default `ORION:fix`).

**Eligibility:** issue open; repo enabled; author/repo policy satisfied; no existing matching task/PR; scope bounded; user task not asking for prohibited operations.

**Steps:**

1. Fetch issue body/comments (untrusted), repository tree and relevant source via scoped GitHub API.
2. Build minimal requirements and acceptance tests. If ambiguous, create `BLOCKED_NEEDS_CLARIFICATION` reason in `BLOCKED` status, not hallucinated acceptance criteria.
3. Checkout exact default-branch SHA in sandbox; reproduce bug with failing fixture when possible.
4. Modify minimal paths on a task-specific branch; create/adjust regression tests.
5. Run required checks, review scope, perform safety scan, record evidence.
6. Publish **draft PR** with `Fixes #N` only when policy permits; if no reproduction possible, say so and require special review-only policy for publication.

**Success:** draft PR points to validated commit and evidence; task has no unexplained red checks.  
**Fail-safe:** unsupported issue, unclear destructive request, failed tests or out-of-scope edit ends `BLOCKED`/`FAILED`.

## 3. WF-02 — CI failure-to-PR

**Trigger:** `workflow_run.completed` with `conclusion=failure` on permitted branch/workflow (avoid recursion caused by ORION-created PR workflows).

**Steps:**

1. Retrieve workflow run metadata, failed jobs and bounded logs; identify failing SHA and baseline expectations.
2. Reproduce relevant failure in sandbox using permitted commands; compare environment and runner configuration.
3. Classify root cause: source error, test flake, dependency incompatibility, configuration, provider outage, unavailable secret, infrastructure or unknown.
4. **Only** pursue patchable source/test/dependency/config categories with evidence. Flaky/outage/secret-related faults may be reported or escalated, not guessed at.
5. Apply minimal candidate patch; rerun the failing check plus required regression checks.
6. Independent review verifies no test skipping, CI guard weakening, or unrelated workflow bypass.
7. Draft PR with a concise incident explanation and before/after logs.

**Success:** original failure reproduced and required checks pass on patch commit; PR references failing workflow ID.  
**Block:** nonreproducible environment, credentials missing, protected config modifications, failing unrelated checks, exhausted budget.

## 4. WF-03 — Autonomous PR review

**Trigger:** enabled `pull_request.opened/synchronize` or manually requested review.

**Steps:**

1. Read base/head SHAs, changed files, relevant context and existing checks.
2. Run diff-aware static analysis; identify potentially incorrect behavior, security risk, missing tests and maintainability problems.
3. Verify findings with targeted deterministic checks or line-level evidence. Distinguish `confirmed`, `likely`, `informational`.
4. Deduplicate earlier published comments per `(PR, head SHA, finding fingerprint)`.
5. Publish an authorized **review** only when enabled; otherwise retain report in dashboard. Never approve/merge on behalf of human.

**Success:** actionable, evidence-linked report with no fabricated CI result and no comments outside changed lines for inline review.  
**Safety:** do not execute PR code with credentials; checkout untrusted head SHA only in isolated sandbox.

## 5. WF-04 — Dependency update & security remediation

**Trigger:** scheduled scan, GitHub dependency alert (if explicitly subscribed/authorized), or manual task.

**Steps:**

1. Inventory dependency manifests/lockfiles, versions, license/compatibility constraints and advisory evidence.
2. Prioritize exploitable/affected package paths; clearly distinguish advisory match from proven exploitability.
3. Select narrow version bump; run package-manager lockfile update in sandbox through approved egress proxy.
4. Run unit/integration/build, dependency/secret scan and compatibility checks.
5. Prepare draft PR with before/after versions, advisory links, risk, supported evidence and rollback instructions.

**Block:** incompatible major upgrade without approved migration, unavailable scanner registry, unresolved failing tests, dependency requiring unsafe post-install behavior.

## 6. Expanded modules (after core P0)

| Capability | Entry point | Required proof |
|---|---|---|
| Repository intelligence | New repository/index refresh | Commit-scoped index; coverage and retrieval provenance |
| Test engineer | Failure, missing test coverage | New test fails before fix when applicable and passes after |
| Documentation maintainer | Released PR / docs request | Consistency checks and documented evidence for claims |
| Repo hygiene | Periodic maintenance | Diff under narrow scope, all checks green |
| Performance engineer | Benchmarked hotspot | Before/after benchmark on comparable environment + correctness tests |
| Incident diagnostician | Authorized telemetry incident | Time-scoped trace, suspected cause, manual approval for production action |

## 7. Safety states, tool grants and action escalation

- Every workflow operates with an initial scoped `R0`/`R1` grant, then requests `R2` when ready to publish.
- An `R3` action is **denied** in V1, even if model says it is urgent. No self-escalation.
- Before each action: evaluate current installation active state, repo enrollment, actor role, workflow enablement, policy version, exact arguments, approval, spend/time/tool budget.
- Stop on policy ambiguity, repository SHA drift at delivery (rebase/re-verify in a **new bounded cycle** if allowed), secret exposure attempts or unsafe diff.
- Long-running task tasks may be paused for approval and resumed via durable checkpoints, never by asking the model to reconstruct state from a vague narrative.

## 8. Inter-agent coordination

**Specialist nodes are functions, not independent security principals.** Coordinator owns plan and budget; ContextCollector read-only; Executor may call broker; Verifier writes evidence; Critic evaluates; Deliverer can request authorized publication. Parallel work only on isolated snapshots, merged after compatibility checks. No agent can create tokens, modify its own policy or suppress audit logging.

## 9. Definition of verified

A task is `SUCCEEDED` only when: correct target repo and commit are known; policy permits final action; required checks actually ran and passed; test failures/omissions disclosed; diff and scope reviewed; externally published artifact ID confirmed (when required); audit finalized. If human opted for a documentation-only report, the policy and task objective must explicitly allow that alternative.

## 10. WF-05 — Issue classification, duplicate detection and triage (P1)

- **Trigger:** `issues.opened`/edited, approved scheduled sweep, authorized `/orion triage`, or explicit manual task. Reconcile snapshot freshness before action.
- **Inputs:** title/body, author access, issue labels, relevant existing issues, repo conventions and prior verified activity. Untrusted issue text cannot grant privileges.
- **Steps:** eligibility → deterministic spam/missing-fields/duplicate checks → model classification (`bug|feature|question|docs|security|other`) with confidence → risk/priority reason → allowlisted labels and optional missing-info comment after policy check.
- **Outputs:** triage record, duplicate candidates with evidence, suggested labels, priority reason and `applied|suggested|blocked` status. No automatic issue closing.
- **Acceptance:** sample with absent reproduction yields an explanation and a request for missing information; repeated webhook does not duplicate comment/label; low confidence remains suggestion-only.

## 11. WF-06 — PR health and merge-readiness (P1)

- Analyze changed files, check status, required reviews, stale age, base branch drift, probable duplicate PRs and merge conflict status.
- Precedence: required checks/branch protection, conflict status and risk gates **before** any weighted readiness score. Unknown checks never count as passes.
- Scoring may sort a human-facing queue, but `ranked` is not `authorized_to_merge`. Report `READY_FOR_HUMAN_REVIEW|BLOCKED|UNKNOWN|STALE` with each reason and evidence freshness.
- On `synchronize`/new commits invalidate previous review findings and readiness; rerun only policy-enabled checks; do not auto-approve or merge.

## 12. WF-07 — Deterministic-first scan and whole-repository audit (P1; baseline in P0 reviews)

- Run `secrets`, `source` and `infrastructure` scanning and dependency advisory ingestion on an immutable SHA before invoking an LLM.
- Each finding has `(rule_id, fingerprint, evidence, source, location, severity, CWE?, confidence, suppression?)`; group by fingerprint without masking different physical locations.
- Secret values must be masked before storage, model use, notifications and exports.
- Model review can add hypotheses with `source=model`; it cannot upgrade an unverified hypothesis into a confirmed deterministic rule result.
- Repository-wide audits are opt-in, incremental, and resource-limited. Output a grouped report and optional finding issue/draft PR; do not push to default branch.

## 13. WF-08 — Command and mention dispatcher (P1)

Supported initial interface: `/orion fix`, `/orion triage`, `/orion review`, `/orion security`, `/orion secrets`, `/orion audit`, `/orion health`, `/orion queue`, `/orion help`, `/orion run <routine-id>`. Scope commands to issue/PR/repo context and verified GitHub actor. Parse only top-level *human comment* commands at start-of-line, not copied markdown, files or scanner output.

- Commands are **intent**, never authorization; actor role, installation permissions, repo policy and per-command caps are independently checked.
- Rate-limit per actor/repo, ignore bot echo events, and record `command_request_id`/`origin_run_id` to avoid recursive loops.
- `/orion fix` creates a task; it does not synchronously execute through a webhook handler. `/orion help` reads only permitted source and cites real paths.
- Follow-up PR fix commands operate only on ORION-owned branches or specifically approved contributions; default and protected branches are never direct-edit targets.

## 14. WF-09 — Skills and scheduled routines (P1)

- `Skill` is a versioned prompt/procedure + input/output schema + hard tool allowlist. Builtins are trusted, but repository-provided skill files are **untrusted and may only narrow** active policy. Prefer readonly default skill profiles.
- `Routine` attaches skill to one or more `cron|manual|event` triggers and filters. Scheduler resolves timezone to UTC, deduplicates runs, and respects quota and maximum recurrence.
- Examples: nightly failed-check digest (read-only), weekly documentation drift check (draft PR), release note drafting from signed release data (draft PR), stale PR monitoring (comment suggestion), or security audit (report).
- Save exact skill version, effective capabilities, schedule run ID and evidence with each task. See [SKILLS_ROUTINES.md](SKILLS_ROUTINES.md).

## 15. WF-10 — Release documentation, changelog and answers (P1)

- Changelog entries must be sourced from merged commit/PR changes, not fabricated product impact. Release notes use release tag and diff range only.
- Docs refresh writes a **draft PR** with test/format checks and links to source changes.
- `/orion help <question>` returns paths, steps and verification advice from indexed repository files with commit provenance; refuses unsupported claims instead of hallucinating.
- Token budgets apply to large history ranges; skip binary/generated files by policy.

## 16. WF-11 — Backup, restore, revert and notifications (P1)

- Backup: admin-authorized encrypted versioned snapshot of ORION data and config with integrity check; **not** a replacement for GitHub repository backup. Restore: explicit operator, dry run, compatible schema, audit and rollback plan.
- Revert: safe compensating operations for **ORION-owned** labels/comments/check-output where the provider allows; check external object ID and current state first, never blindly delete user activity or overwrite human edits. PR/code changes are reverted via new reviewable PR, not forced history rewrite.
- Notification events include `task.blocked`, `task.completed`, `scan.high`, `approval.requested`, `health.degraded`; delivery signed/retried/deduped with minimal metadata.

## 17. WF-12 — Provider routing, cost and later multi-forge (P1/P2)

- Provider preferences are workspace scoped; fallbacks must be an explicit ordered allowlist satisfying privacy/regional restrictions and max-budget policy. Local models are optional, not assumed equivalent to frontier models.
- Track request tokens, response tokens, cache-read/write if supported, estimated currency cost, fallback attempts and model identity per step. Never claim exact accounting where provider figures are estimated.
- GitHub only in V1. Forge-neutral operations have adapter contracts and unsupported capability outcomes; GitLab/Gitea/Azure DevOps support requires dedicated P2 tests.
