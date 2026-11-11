# Implementation Roadmap & Work Breakdown — ORION

**Status:** Updated for OpenHands Workspace Reconstruction & Full Integration  
**Owner:** Engineering Team  
**Related:** [PRD](PRD.md) · [ARCHITECTURE](ARCHITECTURE.md) · [UI_UX](UI_UX.md) · [IMPLEMENTATION_AUDIT](IMPLEMENTATION_AUDIT.md)

---

## 1. Operating Strategy

Building a production-grade autonomous software engineering platform requires a disciplined vertical-slice approach:
1. Establish a verified foundation: deterministic policy, isolated sandbox execution, and tamper-evident audit.
2. Complete the flagship autonomous background workflows (CI repair, issue-to-PR) with deterministic verification (`exit_code == 0`).
3. Reconstruct the frontend into an OpenHands-inspired interactive workspace (Minimal AI Homepage + Full IDE Engineering Workspace) backed by real sandbox filesystem, Monaco editor, and terminal execution APIs.
4. Relocate administrative tools into a dedicated Mission Control cockpit.

---

## 2. Phase Breakdown

### Phase 0 — Repository Foundation & Core Tooling (VERIFIED)
| ID | Deliverable | Status | Verification Evidence |
|---|---|---|---|
| P0-01 | Monorepo layout, uv lockfiles, ruff, mypy, pytest baseline | DONE | 100 passing unit/integration tests (`pytest`) |
| P0-02 | Docker infrastructure (PostgreSQL 17, Redis 7) & SQLite zero-dependency fallback | DONE | Live docker compose healthy; local SQLite verified |
| P0-03 | Shared policy schemas & contracts | DONE | `packages/policy` types validated |
| P0-04 | Secret redaction, structured logging & correlation IDs | DONE | Canary injection tests pass |

### Phase 1 — Identity, Policy Engine & Webhook Intake (VERIFIED)
| ID | Deliverable | Status | Verification Evidence |
|---|---|---|---|
| P1-01 | User authentication & workspace tenancy RBAC | DONE | `services/api/routes/auth.py` |
| P1-02 | GitHub App installation mapping & repository enrollment | DONE | `services/api/routes/repos.py` |
| P1-03 | Server-side repository policy guardrails (R0-R4 tiers) | DONE | Policy engine enforcement tested |
| P1-04 | Signed HMAC webhook receiver & delivery deduplication ledger | DONE | `webhooks/github` live verified with HMAC sha256 |
| P1-05 | Task database queue & Celery/Redis dispatcher | DONE | `services/worker/tasks.py` |

### Phase 2 — Autonomous Execution Kernel & Isolation (VERIFIED)
| ID | Deliverable | Status | Verification Evidence |
|---|---|---|---|
| P2-01 | LangGraph state machine & PostgreSQL checkpointer | DONE | Checkpoints resume across restarts |
| P2-02 | Model gateway with quota & cost accounting | DONE | Multi-provider fallback tested |
| P2-03 | Isolated sandbox adapter (`LocalIsolatedSandboxAdapter`) | DONE | `services/worker/sandbox.py` checkout, edit, diff, exec |
| P2-04 | Action broker & idempotent action ledger | DONE | Replay deduplication verified |
| P2-05 | Deterministic verification runner (`exit_code == 0`) | DONE | Tests required before draft PR |
| P2-06 | Human approval gates for R2/R3/R4 operations | DONE | Cryptographic argument hash approval |

### Phase 3 — Flagship Autonomous Workflows (VERIFIED)
| ID | Deliverable | Status | Verification Evidence |
|---|---|---|---|
| P3-01 | `CI_REPAIR` end-to-end workflow | DONE | Reproduces failure, applies patch, verifies, draft PR |
| P3-02 | `ISSUE_TO_PR` workflow | DONE | Evaluates issue, scopes patch, verifies checks |
| P3-03 | Autonomous PR Review & Security Scanning | DONE | Deterministic scanners before review |

### Phase 4A — Interactive Workspace Backend APIs (ACTIVE)
| ID | Deliverable | Status | Implementation Details |
|---|---|---|---|
| P4A-01 | Session & Message Persistence Models | DONE | `Session`, `Message`, and `TerminalCommand` DB schemas |
| P4A-02 | Interactive Session REST & SSE APIs | DONE | `/api/v1/sessions` CRUD, `/api/v1/sessions/{id}/messages` |
| P4A-03 | Workspace Sandbox File System API | DONE | `/api/v1/workspaces/{id}/files` & `/files/content` |
| P4A-04 | Sandbox Terminal Shell Execution API | DONE | `/api/v1/workspaces/{id}/terminal/exec` |
| P4A-05 | Git Diff & Staging API | DONE | `/api/v1/workspaces/{id}/git/diff` |

### Phase 4B — OpenHands Frontend Reconstruction (ACTIVE)
| ID | Deliverable | Status | Implementation Details |
|---|---|---|---|
| P4B-01 | Global Collapsible Navigation Shell | IN PROGRESS | Logo, New Session, Search, Workspaces, Repos, Mission Control, History |
| P4B-02 | Minimal AI Homepage (`/`) | IN PROGRESS | "Let's build something.", multiline composer, model/repo pickers |
| P4B-03 | Full Engineering Workspace (`/workspace/[sessionId]`) | IN PROGRESS | Multi-panel IDE layout: Chat, Monaco Editor, Sandbox Terminal, Tabs |
| P4B-04 | Mission Control Operations Cockpit (`/mission-control`) | IN PROGRESS | Dedicated administrative Task Board, Approvals, Policy, Logs |
| P4B-05 | Design Tokens & Responsive Dark Theme | IN PROGRESS | Linear/OpenHands visual refinement (#111113, #18181b, #8b5cf6) |

### Phase 5 — Verification & End-to-End Delivery
| ID | Scenario | Verification Method |
|---|---|---|
| P5-01 | Scenario A: Interactive Coding & Pairing | User prompt in homepage → workspace created → agent edits file → verified in terminal |
| P5-02 | Scenario B: Automated CI Failure Repair | Webhook delivered → task enqueued → sandbox fixes issue → draft PR proposed |
| P5-03 | Scenario C: Background Mission Execution | Background task monitored in Mission Control |
| P5-04 | Scenario D: Human Approval Gate | R3 action pauses execution → approved in UI → resumes |
| P5-05 | Scenario E: Graceful Failure & Recovery | Command failure reported transparently with exact exit code and stderr |
| P5-06 | Scenario F: File Explorer & Monaco Save | Edit file in Monaco → saved to sandbox → verified via terminal |
