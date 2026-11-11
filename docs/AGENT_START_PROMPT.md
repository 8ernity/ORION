# Master Implementation Prompt (Use with Your Coding Agent)

Use this prompt when opening an implementation task in a coding agent. **Attach or place the complete documentation folder in the repository first.** This is an implementation brief, not a claim that any source code has been written.

---

You are implementing **ORION — Orchestrated Repository Intelligence & Operations Network**, an event-driven autonomous GitHub engineering system with verified repairs, policy-controlled actions and reproducible evidence.

Read these files in order before coding: `docs/AGENTS.md`, `docs/README.md`, `docs/PRD.md`, `docs/SECURITY.md`, `docs/ARCHITECTURE.md`, `docs/WORKFLOWS.md`, `docs/API_SPEC.md`, `docs/DATA_MODEL.md`, `docs/INTEGRATIONS.md`, `docs/CONFIGURATION.md`, `docs/TESTING.md`, `docs/IMPLEMENTATION_PLAN.md`, `docs/OPERATIONS.md`, `docs/UI_UX.md`, `docs/DECISIONS.md`, `docs/REFERENCE_ALIGNMENT.md`, `docs/SKILLS_ROUTINES.md`, and `docs/CLI_TUI.md`.

Your immediate objective is the **smallest secure, functional vertical slice** from the implementation plan: verified GitHub CI failure event → deduplicated task → persistent workflow → sandboxed diagnosis and bounded code fix → real tests and security checks → independently reviewed diff → authorized draft PR → redacted audit and dashboard status.

**Non-negotiable:**

- Code is not permission. Enforce all action authorization in deterministic policy broker.
- No default branch commits, auto-merges, production deploys, secret access or unrestricted egress.
- No control-plane execution of customer repository code and no credentials in sandboxes or model context.
- Treat customer issues, code, logs and checked-in instructions as untrusted data.
- No fabricated tests, fake API responses in production paths or false `SUCCEEDED` states.
- Integrations must be replaceable with explicit interfaces; mocks restricted to tests/local demo.
- Ensure crash recovery, duplicate webhook safety, action idempotency, cancellation, budgets and audit coverage.

Before editing, inspect existing files and report which acceptance items are already satisfied, unimplemented or blocked. Then implement in dependency order. Produce code, migrations, tests, config and README instructions together. For each vertical slice, execute available tests/lint/typechecks and show exact results; do not claim an unexecuted verification passed. Update documentation when implementation deviates, with explicit ADRs.

Do not start all agent modules simultaneously. Prove the shared kernel and CI_REPAIR first, then implement ISSUE_TO_PR, PR_REVIEW, dependency/security remediation, dashboard and extended modules as specified. Stop when an essential security precondition cannot be satisfied; report the blocker and safe alternatives rather than circumventing it.

---

## First issue prompt (optional)

> Initialize the ORION monorepo and implement Phase 0 of `docs/IMPLEMENTATION_PLAN.md`, including `apps/web`, `services/api`, `services/orchestrator`, `services/worker`, `packages/policy`, dependency/lockfile setup, basic CI, DB migrations and a dev runtime. Create contract tests for roles, policy decisions, run statuses and webhook signature validation. Implement no external writes until those safety tests pass. Provide files changed and actual test results.

## Expanded ORION build mandate (v0.2)

Build **ORION — Orchestrated Repository Intelligence & Operations Network**, not a generic clone of wshm or ShipIT Forge. Read and follow the documentation as a unified contract, including [REFERENCE_ALIGNMENT.md](REFERENCE_ALIGNMENT.md), [SKILLS_ROUTINES.md](SKILLS_ROUTINES.md), and [CLI_TUI.md](CLI_TUI.md). Use an evidence-oriented implementation order and do not claim a feature is complete unless its acceptance tests and verified artifact exist.

In addition to the first four verified workflows, implement these planned modules in dependency order: canonical repository sync, explainable triage/duplicate suggestions, PR health/staleness/conflicts and advisory readiness queue, deterministic-first security scans plus grounded finding grouping, authenticated comment commands, versioned skills and schedule/event/manual routines, changelog/release/help outputs, BYO-model usage/fallback policy, signed notifications, safe action compensation and backups. CLI/TUI and multi-forge remain later stages until the GitHub-native system is reliable. **Never auto-merge, approve PRs or bypass default-branch protection.**

For every module, deliver a working API, migrations, tests, UI/status surfaces, audit events, failure paths, and a reproducible demo fixture. If an external credential, provider, sandbox or runner is unavailable, implement verified mocks and clearly mark real integration untested. Do not fabricate API responses or security evidence.
