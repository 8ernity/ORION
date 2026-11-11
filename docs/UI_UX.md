# Product Interface & UX Specification — ORION

**Design Objective:** A modern, production-grade autonomous software engineering workspace inspired by **OpenHands** interaction patterns, **Linear-level** visual refinement, and **ShipIT Forge** autonomous repository workflows.

---

## 1. Core Philosophy & Primary Experiences

ORION is **not an administrative dashboard**. It is a complete autonomous AI software engineering platform with two primary user experiences and one administrative mission control center:

1. **Experience A: Minimal AI Homepage (`/`)**  
   A clean, distraction-free entry point for developers to start new coding sessions or resume prior work. Centered around the mantra: *"Let's build something."* with a multi-parameter AI prompt composer.

2. **Experience B: Full AI Engineering Workspace (`/workspace/[sessionId]`)**  
   An IDE-grade, multi-panel engineering environment where the developer and AI agent collaborate: live agent conversation with planning steps and tool calls, repository file tree, Monaco code editor with diff inspection, and a sandbox-backed interactive terminal.

3. **Experience C: Mission Control (`/mission-control`)**  
   The centralized operational cockpit for autonomous background jobs, task boards, human-in-the-loop approval queues, repository policy guardrails, and immutable audit logs.

---

## 2. Visual Direction & Design Tokens

- **Aesthetic:** Dark-first, minimalist, high-density engineering environment. Restrained borders, crisp monospace data, subtle elevation.
- **Rules:** No misleading "AI magic" animations, no flashing neon accents, no synthetic progress tickers. Every indicator maps directly to verifiable backend states.
- **Color Invariant:** Color must never be the only signal; always accompany with icons and semantic text labels.

### Theme Tokens (Dark Mode Default)

```css
:root {
  /* Surface hierarchy */
  --bg-canvas: #111113;
  --bg-surface: #18181b;
  --bg-elevated: #222226;
  --bg-subtle: #27272a;
  
  /* Borders and dividers */
  --border-subtle: #2e2e32;
  --border-strong: #3f3f46;
  
  /* Typography */
  --text-primary: #f4f4f5;
  --text-secondary: #a1a1aa;
  --text-muted: #71717a;
  
  /* Brand and Accent */
  --accent: #8b5cf6;         /* Violet-500 */
  --accent-hover: #7c3aed;   /* Violet-600 */
  --accent-subtle: rgba(139, 92, 246, 0.12);
  
  /* Semantic Status Signals */
  --status-success: #10b981;  /* Emerald-500 */
  --status-warning: #f59e0b;  /* Amber-500 */
  --status-danger: #ef4444;   /* Red-500 */
  --status-info: #3b82f6;     /* Blue-500 */
  
  /* Radii */
  --radius-sm: 6px;
  --radius-md: 8px;
  --radius-lg: 12px;
}
```

---

## 3. Screen Hierarchy & Information Architecture

```text
/                              Minimal AI Homepage (Prompt composer, session resume)
/workspace                     Latest active or default workspace
/workspace/:sessionId          Full AI Engineering Workspace (Conversation, Editor, Terminal)
/mission-control               Operations Cockpit (Task Board, Approvals, Policy, Logs)
/repositories                  Enrolled repositories and GitHub installation management
/settings                      User preferences, model keys, and security controls
```

---

## 4. Experience A: Minimal AI Homepage (`/`)

### 4.1 Collapsible Global Sidebar
- **Header:** ORION brand emblem, workspace name, collapse toggle (`Ctrl+\`).
- **Action:** Primary `+ New Session` button.
- **Navigation Items:**
  - `Workspace` (`/workspace`)
  - `Repositories` (`/repositories`)
  - `Mission Control` (`/mission-control`)
  - `Pull Requests` (`/mission-control?tab=prs`)
  - `Security Center` (`/mission-control?tab=policy`)
  - `Settings` (`/settings`)
- **Conversation History:**
  - Search filter for recent sessions.
  - List of historical sessions with title, target repository, execution state, and relative timestamp.
  - Quick actions: Rename, Delete (with confirmation), Resume.

### 4.2 Central Canvas & Prompt Composer
- **Canvas:** Generous negative space, centered vertically and horizontally.
- **Greeting:** `"Let's build something."` with an understated subtitle: *"Autonomous repository intelligence and engineering workspace."*
- **The Composer:**
  - High-affordance multiline input expanding up to 240px before scrolling.
  - Submit on `Enter` (or `Ctrl+Enter` when configured).
  - Bottom composer toolbar:
    - **Model Selector:** Claude 3.5 Sonnet, GPT-4o, DeepSeek-V3, Local/Ollama.
    - **Repository Selector:** Searchable dropdown of enrolled repositories.
    - **Execution Mode:** `Autonomous Fix`, `Interactive Pair`, `Plan Only`, `Code Review`.
    - **Permission Profile:** `Read-Only`, `Standard (Draft PR)`, `Privileged (Sandbox Exec)`.
  - **Quick Prompt Chips:**
    - `"Diagnose recent CI failure"`
    - `"Implement feature from issue #..."`
    - `"Run security and secret audit"`
    - `"Refactor component tests"`

---

## 5. Experience B: Full AI Engineering Workspace (`/workspace/[sessionId]`)

### 5.1 Desktop Layout Geometry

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

### 5.2 Agent Conversation Panel (Left)
- **Message Rendering:** Full GitHub-Flavored Markdown, highlighted code blocks with one-click copy.
- **Structured Tool Activity:** Tool calls (e.g., `git.checkout`, `file.edit`, `sandbox.exec`) appear as collapsible cards displaying command, duration, and status badge (`ok`, `failed`, `needs_approval`).
- **Planning & Reasoning Steps:** Transparent agent thoughts and planned tasks, distinct from raw user messages.
- **Approval Request Gate:** When an action requires human consent (R2/R3/R4), the card highlights with amber border, exact parameters, risk justification, and explicit buttons: `[Approve Action]` and `[Reject]`.
- **Stream Controls:** Live SSE connection indicator, `Pause`, `Resume`, and `Cancel Task` controls.

### 5.3 File Explorer (Center-Left)
- Nested directory tree fetched live from the session's isolated sandbox.
- Expand/collapse folders, search filter, modified file indicators (`M`, `A`, `D`).
- Clicking a file opens a tab in the Monaco Code Editor.

### 5.4 Monaco Code Editor & Diff Inspector (Center-Right)
- Full Monaco editor integration with language syntax highlighting (TypeScript, Python, JSON, YAML, Go, Rust, Markdown).
- Multi-tab support with active file indicator and unsaved change indicators (`●`).
- **Diff Mode:** Side-by-side or inline unified diff viewer displaying changes proposed or applied by the agent against the base commit.
- Read-only toggle, manual editing support, and `Save to Sandbox` capability.

### 5.5 Integrated Engineering Tabs (Bottom-Right)
- **Terminal:** Interactive sandbox-backed terminal shell. Runs real commands in the isolated workspace with stdout/stderr streaming and ANSI color rendering.
- **Tests:** Structured test runner view showing each test suite, passing/failing status, duration, and exact failure trace.
- **Git Changes:** Staged vs unstaged file list, working branch name, head commit SHA, and one-click draft PR preview.
- **Execution Logs & Traces:** Real-time event log with timestamps, correlation IDs, and secret-redacted payload inspection.
- **App Preview:** Embedded iframe for web applications running inside the sandbox or local port.

---

## 6. Experience C: Mission Control (`/mission-control`)

Preserves and elevates all existing operational tools:
- **Task Board:** Kanban view of autonomous background tasks (`Queued`, `Running`, `Needs Approval`, `Verified`, `Failed`).
- **Approval Queue:** High-priority triage list of pending sensitive operations with argument hashes, policy versions, and expiry countdowns.
- **Policy Guardrails & Editor:** Live visualization of per-repository policy rules, blocked paths, tool permission tiers (R0-R4), and budget limits.
- **Audit Logs:** Immutable audit stream with actor, timestamp, action digest, and tamper-evident verification.

---

## 7. Keyboard Shortcuts & Accessibility

- `Ctrl + Enter` (or `Cmd + Enter`): Send message / trigger agent run.
- `Ctrl + \` (or `Cmd + \`): Toggle left global sidebar.
- `Ctrl + P` (or `Cmd + P`): Quick file search in workspace.
- `Ctrl + ` ` (or `Cmd + ` `): Focus / toggle bottom terminal panel.
- `Escape`: Close modals, dismiss dropdowns, cancel active search.
- **WCAG AA Compliance:** High-contrast text ratios (minimum 4.5:1), visible focus rings on all interactive elements, screen-reader-friendly ARIA landmarks.

---

## 8. Anti-Mock Invariant

1. No fake terminal logs or synthetic execution animations.
2. No fabricated file trees; all directories reflect the actual sandbox or repository filesystem.
3. No simulated green test checks; tests only show passed when `exit_code == 0` is confirmed by the worker.
4. If a service or sandbox is unreachable, the UI surfaces a prominent `DISCONNECTED` or `UNAVAILABLE` banner with actionable reconnect steps.
