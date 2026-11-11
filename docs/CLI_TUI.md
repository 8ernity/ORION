# ORION — CLI and TUI Interface Specification

**Version:** 0.2 · **Priority:** P2 · **Status:** Planned, not implemented

The proposed terminal interface borrows wshm's useful CLI/TUI/dashboard parity while retaining ORION's API and policy broker. It **must not** become a privileged alternative route to GitHub or to the sandbox.

## Suggested command syntax (not actual installed commands)

```text
orion auth login
orion repos list
orion repos sync <repo> [--dry-run]
orion issues list <repo> [--label bug]
orion issues triage <repo>#<n> [--apply] [--json]
orion prs health <repo>#<n> [--json]
orion prs queue <repo> [--json]
orion prs review <repo>#<n> [--dry-run]
orion security scan <repo> [--scope diff|repo]
orion tasks list [--status running]
orion tasks show <task-id> [--events]
orion tasks cancel <task-id>
orion routines list
orion routines run <id> [--dry-run]
orion usage [--repo <repo>] [--since 2026-11-01]
orion context export <repo> [--redacted]
orion actions compensate <action-id> [--dry-run]
orion backups create [--dry-run]
orion tui
```

## Behavioral contracts

- `--dry-run` is the default for potentially mutating triage, scans that publish findings, and compensation previews; `--apply` never overrides server policy.
- `--json` produces stable typed objects with `schema_version`, status, IDs and explicit error codes. Human-readable output distinguishes verified, estimated, incomplete and stale values.
- OAuth device/code flow or short-lived user sessions authenticate the CLI; no terminal-controlled GitHub App private key or long-lived installation token is required.
- An offline/cache mode is **read-only** and always displays data freshness. Never queue offline writes while showing misleading 'completed' status.
- All requests use the documented REST/control API; command aliases are adapters, not alternate orchestration logic.

## Proposed TUI screens

`Overview` (repositories, run/queue counts) · `Issues` (triage, duplicate reasons) · `PRs` (risk, checks, conflicts, readiness) · `Tasks` (live steps and evidence) · `Security` (findings) · `Usage` (tokens/cost) · `Settings` (read-only policy display).

TUI statuses, budgets and policy decisions must match the dashboard and backend. Keyboard shortcuts always confirm sensitive actions with a durable API-side approval where required; a terminal prompt alone is not a security gate.

## Acceptance fixtures

1. Viewer account cannot triage with `--apply` or trigger scans across unauthorized repos.
2. Duplicate `tasks cancel` and `repos sync` requests are idempotent and share backend task identity.
3. TUI shows stale snapshot as stale, required-check unknown as `UNKNOWN`, and readiness score as advisory.
4. Loss of network keeps previous results read-only; no false success notification.
5. Redacted token, secret, code snippets and audit access are controlled just like web/API routes.
