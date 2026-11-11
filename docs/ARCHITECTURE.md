# System Architecture — ORION

**Status:** Approved Architecture. See [PRD](PRD.md), [SECURITY](SECURITY.md), [DATA_MODEL](DATA_MODEL.md), [API_SPEC](API_SPEC.md), [UI_UX](UI_UX.md).

---

## 1. Overview

ORION uses an event-driven control plane, durable execution plane, interactive workspace session plane, and isolated sandbox plane. The **policy engine** is a mandatory enforcement point between LLM output and every side-effecting tool. GitHub App installation credentials remain in the control plane and are brokered into narrow approved GitHub operations; they are never injected wholesale into repository code execution.

```mermaid
flowchart TD
  subgraph User Interfaces
    HP[Minimal AI Homepage /]
    WS[Engineering Workspace /workspace/:id]
    MC[Mission Control /mission-control]
    CLI[ORION CLI / TUI]
  end

  subgraph Control Plane [services/api]
    API[FastAPI Control API]
    WI[Webhook Intake: HMAC / dedupe]
    SS[Session & Conversation Service]
    FS[Workspace FS & Terminal Service]
  end

  subgraph Execution & Orchestration
    OR[LangGraph Orchestrator]
    MG[Model Gateway: Anthropic / OpenAI / Ollama]
    PE[Policy Engine: R0-R4 Risk Tiers]
    TB[Tool & Action Broker]
  end

  subgraph State & Persistence
    DB[(PostgreSQL / SQLite Source of Truth)]
    CP[(LangGraph Checkpoints)]
    AL[(Immutable Action & Audit Ledger)]
    Q[Redis / Celery Queue]
  end

  subgraph Ephemeral Execution Plane
    SB[Local / Container Sandboxes]
    TM[Sandbox Terminal Runner]
    EV[Verification Evidence: exit_code==0]
    GB[GitHub Broker: Draft PRs]
  end

  HP --> API
  WS --> API
  MC --> API
  CLI --> API

  API --> SS
  API --> FS
  API --> DB
  API --> Q
  WI --> DB
  WI --> Q

  SS --> DB
  FS --> SB
  FS --> TM

  Q --> OR
  OR <--> CP
  OR --> MG
  OR --> PE
  PE -->|approved scoped action| TB
  TB --> SB
  TB --> GB
  SB --> EV
  EV --> DB
  TB --> AL
```

---

## 2. Component Responsibilities

| Component | Responsibility | Must Not Do |
|---|---|---|
| `apps/web` | Interactive AI workspace, Monaco editor, sandbox terminal, minimal homepage, mission control | Decide tool permissions or hold private keys |
| `services/api` | Auth/session, interactive workspace FS/terminal APIs, webhook intake, REST/SSE | Execute untrusted repository code in API process |
| `services/orchestrator` | Task planning, LangGraph state, specialist agent coordination, step budgeting | Perform side effects outside policy broker |
| `packages/policy` | Deterministic action risk checks (R0-R4) and approvals | Trust model-generated assertions of permission |
| `services/worker` | Lease tasks, manage sandboxes, collect evidence, enforce resource limits | Share filesystem/container state across tenants |
| `github-broker` | Obtain short-lived installation tokens, enforce repo/operation/branch scope, publish draft PRs | Expose raw installation token to model or sandbox |
| `model-gateway` | Per-request provider routing, token controls, redaction, cost accounting | Treat model text as authority |
| `artifact-store` | Redacted logs/diffs/check results, retention, and retrieval | Persist secrets or raw unbounded tool output |
| `PostgreSQL / SQLite` | Sessions, conversations, messages, workspaces, installations, policies, runs, approvals, audit | Run executable code from user data |
| `Redis + Celery` | Delivery and backpressure for background missions | Be system of record for task lifecycle |

---

## 3. Technology Stack

- **Web Frontend:** Next.js (App Router), TypeScript, Tailwind CSS, Monaco Editor, Lucide icons, SSE event stream.
- **API & Control Plane:** Python 3.11+, FastAPI, Pydantic, SQLAlchemy, Alembic, Uvicorn.
- **Agent Orchestration:** LangGraph, custom state graph checkpointer, model gateway (Claude 3.5 Sonnet, GPT-4o, DeepSeek, Local Ollama).
- **Execution & Sandboxing:** `LocalIsolatedSandboxAdapter` / Docker ephemeral containers with strict timeouts, capped memory, and non-root user.
- **Persistence:** PostgreSQL (production) / SQLite via aiosqlite (zero-dependency development); Redis + Celery for background jobs.
- **Verification Engine:** Repo-native test runners (pytest, npm test, cargo test, go test), AST linter, secret scanner, diff verifier.

---

## 4. Domain & Task Lifecycle

A `Task` is the requested outcome. Each `Run` is an execution attempt, not a duplicate task. Canonical run statuses:

```text
RECEIVED → VALIDATING → QUEUED → PLANNING → EXECUTING
                                            ↓
                         AWAITING_APPROVAL ←┤
                                            ↓
                                        VERIFYING ↔ EXECUTING
                                            ↓
                                         REVIEWING
                                            ↓
                                         DELIVERING
                                            ↓
                                         SUCCEEDED
Any nonterminal → BLOCKED | FAILED | CANCELLED | TIMED_OUT
```

- `BLOCKED`: missing authorization, unreproducible fixture, unavailable tool, required approval expired, or incompatible requirements.
- `FAILED`: tool or verification definitively failed after bounded retries.
- `CANCELLED`: explicit user or admin cancellation.
- `TIMED_OUT`: hard wall-clock limit reached.
- `SUCCEEDED`: required objective and configured checks complete, with delivery artifact or approved output.
- Transitions are validated centrally; terminal status cannot silently revert. A user may initiate a **new run** from a terminal task using explicit retry semantics.

---

## 5. Sequence: CI Repair & Verification

```mermaid
sequenceDiagram
  participant GH as GitHub
  participant W as Webhook API
  participant DB as Postgres
  participant Q as Worker
  participant G as LangGraph
  participant P as Policy Broker
  participant S as Sandbox
  GH->>W: check_run / workflow_run failure
  W->>W: verify signature + event eligibility
  W->>DB: persist unique delivery and task
  W->>Q: enqueue task ID
  W-->>GH: 202 (fast acknowledgment)
  Q->>G: begin/resume run
  G->>P: request read/clone scope
  P->>S: checkout pinned SHA
  G->>S: reproduce failure, inspect bounded logs
  G->>P: propose scoped patch command
  P->>S: authorized edit/test action
  S-->>G: patch + test output + exit status (exit_code==0)
  G->>P: request draft PR publication
  P->>GH: create branch / draft PR with idempotency reconciliation
  GH-->>P: PR number and URL
  G->>DB: SUCCEEDED + evidence + audit
```

---

## 6. Interactive Workspace Architecture & Execution Session Plane

ORION provides an IDE-grade interactive engineering workspace modeled after the proven interaction patterns of **OpenHands**, paired with the visual polish of **Linear**.

```text
+---------------------------------------------------------------------------------------+
| Top Bar: [ORION] [Repo: owner/repo] [Branch: fix-ci] [Model: Sonnet] [Status: Active] |
+------------------------------------+--------------------------------------------------+
| AGENT CONVERSATION PANEL (35-45%)   | ENGINEERING WORKSPACE (55-65%)                   |
|                                    | +----------------------------------------------+ |
| - Message history (User & Agent)   | | File Tree   | Monaco Code Editor (Tabs, Diff)| |
| - Markdown & syntax-highlighting   | | - src/      | Tab 1: app.py   Tab 2: Diff    | |
| - Collapsible tool call cards      | |   app.py    | Line numbers, gutter, minimap  | |
| - Step planning & progress meters  | +-------------+--------------------------------+ |
| - Verification check summaries     | | BOTTOM TABS: Terminal | Tests | Git | Logs   | |
| - Approval gates (R1-R4 buttons)   | | $ pytest tests/test_api.py                   | |
| - Interactive chat composer        | | 100 passed in 2.34s                          | |
+------------------------------------+--------------------------------------------------+
| Bottom Status Bar: Sandbox ID | Git Commit SHA | Model Spend | Event Stream Connected |
+---------------------------------------------------------------------------------------+
```

### 6.1 Interactive vs. Autonomous Background Separation

| Dimension | Interactive Workspace (`/workspace/:id`) | Background Missions (`/mission-control`) |
|---|---|---|
| **Trigger** | User prompt in Homepage or Workspace composer | Webhook event (CI fail, issue) or schedule |
| **Pacing** | Conversational, step-by-step, human in the loop | Autonomous loop with bounded retries |
| **File Editing** | Live Monaco editor + agent proposals + manual edits | Automated sandbox edits + patch collection |
| **Terminal** | Real-time sandbox CLI shell with command execution | Headless automated verification script execution |
| **Output** | Workspace changes, direct file saves, draft PR | Draft PR with evidence and audit records |
| **Policy** | Identical R0-R4 policy engine enforcement | Identical R0-R4 policy engine enforcement |

### 6.2 Workspace File System & Sandbox Bridge
- The file explorer and Monaco editor communicate with the active sandbox via dedicated REST endpoints:
  - `GET /api/v1/workspaces/{id}/files`: Recursive file tree structure with directory/file node types.
  - `GET /api/v1/workspaces/{id}/files/content?path=...`: File text content and metadata.
  - `PUT /api/v1/workspaces/{id}/files/content`: Write/save changes back to the isolated sandbox filesystem.
  - `GET /api/v1/workspaces/{id}/git/diff`: Live `git diff` against the working branch base commit.
  - `POST /api/v1/workspaces/{id}/terminal/exec`: Execute commands directly within the sandbox, returning exit codes, stdout, and stderr.

---

## 7. Tool Contracts & Policy Engine

Every tool invocation is a typed envelope:

```json
{
  "run_id": "uuid",
  "action_id": "uuid",
  "tool": "sandbox.exec",
  "arguments": {"argv": ["pytest", "-q"], "cwd": "/workspace/repo", "timeout_s": 120},
  "policy_snapshot_id": "uuid",
  "requested_by": "orchestrator",
  "input_commit_sha": "40-char-commit-sha"
}
```

Response: `status` (`ok|denied|needs_approval|error|timeout`), `evidence_artifact_id`, `exit_code` if applicable, `redacted_summary`, `duration_ms`. Shell commands are strictly executed as `argv` arrays inside the sandbox.

---

## 8. Anti-Mocking & Verification Invariants

1. **No Fake Progress:** Every displayed agent reasoning step, tool invocation, and log entry corresponds to real backend execution.
2. **Deterministic Verification:** No patch is marked verified unless `exit_code == 0` is returned by the verification runner.
3. **Draft PRs Only:** Autonomous direct commits to default branches or direct merges are strictly prohibited in V1.
4. **Single Launcher:** Complete development environment is launched via a single Windows batch script (`start.bat`).
