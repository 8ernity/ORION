# Product Requirements Document — ORION

**Version:** 0.3 (Interactive Engineering Workspace & Autonomous Operations)  
**Owner:** Project team  
**Status:** Approved for Implementation  
**Related:** [ARCHITECTURE](ARCHITECTURE.md) · [SECURITY](SECURITY.md) · [UI_UX](UI_UX.md) · [WORKFLOWS](WORKFLOWS.md) · [TESTING](TESTING.md)

---

## 1. Vision and Product Identity

**ORION (Orchestrated Repository Intelligence & Operations Network)** is an **autonomous AI software engineering platform and interactive development environment**. 

It is **not an administrative dashboard**. ORION seamlessly unifies two complementary modes of software engineering:

1. **Interactive Autonomous Engineering:** A developer-facing, OpenHands-inspired workspace where engineers pair with an AI agent to build features, fix bugs, review code, execute terminal commands, edit files in Monaco, and test applications within isolated sandboxes.
2. **Event-Driven Autonomous Background Execution:** A policy-constrained, auditable background kernel that automatically ingests GitHub events (CI failures, issues, PR reviews), isolates execution in ephemeral sandboxes, deterministically verifies patches (`exit_code == 0`), and delivers verified draft PRs under strict human-in-the-loop governance.

### Core User Journeys

#### Journey A: Interactive Developer Session (Homepage & Workspace)
1. Developer opens ORION's minimal homepage (`/`) greeting them with *"Let's build something."*
2. Using the multi-parameter prompt composer, the developer inputs an engineering objective, selects the model, target repository, and execution mode.
3. The platform provisions an isolated sandbox and transitions into the Full AI Engineering Workspace (`/workspace/[sessionId]`).
4. The developer watches the agent plan steps, invoke tools, inspect files, and generate diffs in Monaco. The developer can edit code directly, execute sandbox terminal commands, review test outputs, and approve sensitive tool actions.

#### Journey B: Event-Driven Background Execution (Mission Control)
1. GitHub webhook fires (e.g., CI failure or issue labeled `ORION:fix`).
2. ORION verifies HMAC, deduplicates the event, and checks repository policy guardrails.
3. An orchestrator coordinates specialist agents inside an isolated sandbox, executing tests to reproduce the issue, applying a minimal patch, and verifying that all tests pass (`exit_code == 0`).
4. ORION generates a verified draft PR with complete evidence logs, or halts at human approval gates. Maintainers monitor and manage all background jobs from **Mission Control** (`/mission-control`).

---

## 2. Personas

- **Autonomous Software Engineer / Maintainer:** Wants an intelligent pairing partner that can write code, run terminal commands, execute tests, and produce clean draft PRs without constant micromanagement.
- **Team Lead / Engineering Manager:** Wants deterministic policy controls, approval queues for sensitive operations, budget caps, and visibility into AI actions.
- **Security Engineer:** Demands strict isolation, secret redaction, deterministic tool authorization (R0-R4), zero unvetted network egress, and comprehensive audit trails.
- **Code Reviewer:** Wants high-signal, line-anchored pull request reviews with verifiable evidence, reproducible test logs, and zero synthetic halluncinations.

---

## 3. Goals and Non-Goals

### Goals
- **G1. Interactive Engineering Workspace:** Provide an OpenHands-grade development environment with real-time streaming agent conversation, Monaco code editor, unified diff inspection, sandbox file tree, and interactive terminal shell.
- **G2. Minimal AI Homepage:** Offer a distraction-free entry point (`/`) with a powerful AI prompt composer, model selector, repo switcher, and persistent conversation history.
- **G3. Autonomous Event-Driven Execution:** Automatically handle GitHub-triggered workflows (CI repair, issue-to-PR, security remediation) without manual step-by-step prompting.
- **G4. Deterministic Verification (`exit_code == 0`):** Generate actionable draft PRs backed by reproducible test evidence; never mark checks green unless verified.
- **G5. Security, Isolation & Auditability:** Strict policy engine boundary between LLM output and side-effecting tools (R0-R4 tiers). All repository code runs in isolated sandboxes.
- **G6. Mission Control Cockpit:** Centralize administrative tasks, approval queues, policy guardrails, and audit logs in `/mission-control`.

### Non-Goals for V1
- Unattended deployment to production, approval-free merges, or direct writes to the default branch (`main`/`master`).
- Cross-repository bulk write operations without explicit enrollment per repository.
- Autonomous financial decisions or unrestricted computer/network access.
- Replacing human code ownership or core CI/CD infrastructure.

---

## 4. Features and Priorities

### P0: Foundation, Flagship Workflows & Interactive Workspace
| ID | Requirement | Priority | Acceptance Condition |
|---|---|---|---|
| **WS-01** | **Minimal AI Homepage (`/`)** | P0 | "Let's build something." canvas, multiline composer, model/repo pickers, conversation history resume. |
| **WS-02** | **Full Engineering Workspace (`/workspace/:id`)** | P0 | IDE multi-panel layout: Agent conversation, File Tree, Monaco Editor, Sandbox Terminal, Tabs. |
| **WS-03** | **Interactive Agent Streaming & Reasoning** | P0 | Real-time SSE stream with markdown, tool call cards, reasoning steps, and approval gates. |
| **WS-04** | **Sandbox File Explorer & Monaco Editor** | P0 | Live directory tree, multi-tab Monaco editor, unified diff viewer, save to sandbox. |
| **WS-05** | **Sandbox-Backed Interactive Terminal** | P0 | Real command execution inside isolated sandbox, streaming stdout/stderr with ANSI styling. |
| **WS-06** | **Mission Control Cockpit (`/mission-control`)** | P0 | Dedicated operational UI for Task Board, Approval Queue, Policy Guardrails, and Audit Logs. |
| **CORE-01** | GitHub login, installation linking, repository allowlist | P0 | Non-member receives 403; disabled repo cannot execute tasks. |
| **CORE-02** | Webhook signature verification, deduplication | P0 | Tampered HMAC returns 401; duplicate delivery creates only one task. |
| **CORE-03** | Durable task/run state, checkpoints | P0 | Resumes safely across worker restarts; idempotent ledger. |
| **CORE-04** | Deterministic policy engine and approval gates (R0-R4) | P0 | Disallowed write is blocked at tool boundary regardless of model prompt. |
| **CORE-05** | Isolated disposable sandbox | P0 | No host secrets or GitHub App tokens enter sandbox container. |
| **CORE-06** | Model gateway, quotas, budget caps | P0 | Hard token/dollar budgets; graceful termination on exhausted quota. |
| **CORE-07** | Evidence-based verification (`exit_code == 0`) | P0 | Verification requires real test execution; missing tests reported `not_run`. |
| **WF-01** | Issue-to-PR Flagship Workflow | P0 | Eligible issue produces reproducible tests, scoped patch, and draft PR. |
| **WF-02** | CI Failure-to-PR Flagship Workflow | P0 | Reproduces CI error, generates fix, confirms passing tests, creates draft PR. |

### P1: Repository Intelligence & Automation Extensions
| ID | Requirement | Priority | Acceptance Condition |
|---|---|---|---|
| **OPS-01** | Incremental repository sync and cache | P1 | Webhook+poll replay preserves issue/PR identity; checkpointed cursor. |
| **OPS-02** | Issue triage, labels, and priority | P1 | Explains priority rationale; labels restricted to policy allowlist. |
| **OPS-03** | Duplicate issue & missing info detection | P1 | Suggests duplicates with source citations; does not close issues. |
| **OPS-04** | PR health and conflict analysis | P1 | Scoped diff summary, stale/zombie detection, conflict warnings. |
| **OPS-05** | Advisory merge-readiness queue | P1 | Deterministic gate checks; strictly no autonomous merge in V1. |
| **AGENT-01** | Repository comment commands (`/orion`) | P1 | Gated by author permissions; strictly no shell commands via comments. |
| **AGENT-04** | Deterministic scanners before LLM review | P1 | AST and secret scanners execute before model inference; deduped findings. |

---

## 5. Functional Requirements Deep-Dive

### FR-01 — Interactive Engineering Workspace
- Developer enters prompts in the Homepage Composer or directly within an active session.
- Agent decomposes prompt into structured tasks, tool invocations, and code modifications.
- File explorer pulls directory tree directly from the active sandbox workspace.
- Developer can inspect and edit files in Monaco, view diffs of agent-applied changes, and save back to the sandbox.
- Terminal commands execute within the sandbox environment under strict timeout and resource bounds.

### FR-02 — Autonomous Background Ingestion
- Webhooks received at `/webhooks/github` are HMAC-validated against secret keys.
- Duplicate events are deduplicated via `webhook_deliveries` ledger.
- Eligible tasks are enqueued for background worker processing.

### FR-03 — Policy Engine & Human Approval Gates
- All side-effecting operations are classified into risk tiers: R0 (read-only), R1 (scoped sandbox edit), R2 (test execution), R3 (branch push / draft PR), R4 (sensitive config).
- R3/R4 operations trigger an immutable Approval request, halting agent execution until approved via UI or API.

### FR-04 — Deterministic Verification
- All generated code changes must be validated by running repo-native tests inside the sandbox.
- Only when `exit_code == 0` is achieved may the agent propose a draft pull request.
- No model output or synthetic claim may bypass verification.

---

## 6. Definition of Done
1. All P0 requirements implemented and passing integration tests.
2. Minimal Homepage, Full Engineering Workspace, and Mission Control functional and verified in browser.
3. Zero mock/fabricated execution data on production routes.
4. Single-file Windows launcher (`start.bat`) starts both backend and frontend reliably.
