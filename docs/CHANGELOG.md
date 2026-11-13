# Documentation Changelog

## v0.4 — 2026-11-13 — Secure autonomous CI-repair hardening

- Added server-side `AuthSession`/`OAuthState` records: signed session tokens carry `sid`, sessions are revocable, OAuth state is single-use, and callback responses no longer return tokens in JSON.
- Bound CSRF to the server-side session with a legacy raw-token fallback; removed the dev-login token from response bodies.
- Completed GitHub App lifecycle: installation bind/sync, suspension/deletion/uninstallation handling, short-lived installation tokens, and private-repository authorization.
- Rewrote the transactional outbox with claim/ack semantics, broker-acknowledged dispatch, exponential backoff, stuck-event reaping, and idempotent at-least-once processing.
- Hardened delivery: changed files and deletions derive only from the sandbox's staged diff; writes require active installation, revalidated permissions, explicit repo consent, non-protected target branch, and non-empty passing checks. Duplicate PR prevention remains enforced.
- Removed fake fixes/verification from CI repair, issue-to-PR, and dependency-update workflows; unreproducible or unverifiable work now ends `BLOCKED`.
- Persisted verification evidence on `runs.checks_json`/`runs.result_json`; Mission Control, workspace verification, `/repositories`, and `/ci-monitor` render only real backend data.
- Added migrations `0003_auth_and_automation_completion` and `0004_run_verification_evidence`; head is `0004_run_evidence`.
- Verification: 159 pytest tests, ruff, mypy (74 files), frontend typecheck and production build all pass. Details in `AUTONOMOUS_CI_REPAIR.md`.

## v0.2 — 2026-11-10 — ORION reference-informed expansion

- Branded the documentation as **ORION — Orchestrated Repository Intelligence & Operations Network**; preserved original system's trusted execution, isolation, checkpointing and audit invariants.
- Added a sourced reference alignment against wshm and ShipIT Forge, explicitly distinguishing behavior inspiration from code reuse.
- Expanded requirements for issue classification, duplicate detection, PR health/staleness, readiness ranking, conflict detection, incremental syncing, secure command parsing, skills/routines, scanner-first review, whole-repo audit, release/history/help outputs, provider usage/fallback, notifications, context export, backup and compensation.
- Added multi-forge interfaces as **P2**, without claiming GitHub/GitLab/Gitea/Azure DevOps parity in initial release.
- Documented strict `no auto-merge/no auto-approve` in V1 and source-provenance requirements for security findings.
- Added API schema, persistence, workflows, security controls, UI routes, fixtures, rollout phases, operations runbooks and source citations for all expanded capabilities.
- Added proposed `SKILLS_ROUTINES.md`, `CLI_TUI.md` and revised model/provider configuration; all remain specification, not shipping code.

## v0.1 — 2026-11-10 — Initial ASEP specification

- Created original implementation documentation: four autonomous flagship workflows, LangGraph-based orchestration, policy-enforced tools, ephemeral sandbox, verification evidence, GitHub App and dashboard.
