# API Contract — ORION (REST + SSE + Webhooks)

**Status:** Approved Specification  
**Base URL:** `/api/v1` (JSON over HTTPS). GitHub webhook intake is `/webhooks/github` and `/api/v1/webhooks/github`.

---

## 1. Conventions

- **Auth:** Secure HttpOnly session cookie or Bearer token. CSRF protection on mutation requests.
- **Tenancy:** Workspace role + repository authorization checked on **every endpoint**, including streams, files, and terminal execution.
- **IDs:** UUID strings for ORION entities; GitHub IDs are stored as numeric fields.
- **Dates:** RFC 3339 UTC. Cursor pagination for collections.
- **Errors:** Standard envelope:
  ```json
  {
    "error": {
      "code": "STRING_ENUM",
      "message": "Human readable detail",
      "request_id": "uuid",
      "details": {}
    }
  }
  ```
- **Concurrency & Idempotency:** Write endpoints accept `Idempotency-Key` headers for safe retries.

---

## 2. Complete Endpoint Inventory

### 2.1 Workspace & Repository Management
| Method | Path | Role | Description |
|---|---|---|---|
| `GET` | `/auth/me` | Viewer+ | Current authenticated user, roles, and accessible workspaces |
| `GET` | `/workspaces/{workspace_id}/repos` | Viewer+ | List enrolled repositories and active workflow settings |
| `GET` | `/repos/{repo_id}/policy` | Viewer+ | Effective policy guardrails, blocked paths, and version |
| `PUT` | `/repos/{repo_id}/policy` | Admin+ | Update validated repository policy; increments version |
| `POST` | `/repos/{repo_id}/enable` | Admin+ | Enable automated triggers and workflows |
| `POST` | `/repos/{repo_id}/disable` | Admin+ | Emergency stop: disable triggers and cancel active tasks |

### 2.2 Interactive Sessions & Conversational Workspace
| Method | Path | Role | Description |
|---|---|---|---|
| `GET` | `/sessions` | Viewer+ | List user's conversation sessions (filter by repo, search title) |
| `POST` | `/sessions` | Maintainer+ | Create a new coding session (title, repo_id, model, mode) |
| `GET` | `/sessions/{session_id}` | Viewer+ | Get session details, execution state, and active sandbox ID |
| `PATCH` | `/sessions/{session_id}` | Maintainer+ | Update session title or metadata |
| `DELETE` | `/sessions/{session_id}` | Maintainer+ | Delete session and release associated sandbox |
| `GET` | `/sessions/{session_id}/messages` | Viewer+ | Retrieve chronological message history |
| `POST` | `/sessions/{session_id}/messages` | Maintainer+ | Send user message / prompt; triggers agent processing loop |
| `GET` | `/sessions/{session_id}/stream` | Viewer+ | SSE stream for real-time tokens, reasoning steps, and tool calls |

### 2.3 Sandbox Filesystem & Git Operations
| Method | Path | Role | Description |
|---|---|---|---|
| `GET` | `/workspaces/{workspace_id}/files` | Viewer+ | Get directory tree structure from sandbox |
| `GET` | `/workspaces/{workspace_id}/files/content` | Viewer+ | Read file contents (`?path=src/main.py`) |
| `PUT` | `/workspaces/{workspace_id}/files/content` | Maintainer+ | Save file edits directly to sandbox filesystem |
| `GET` | `/workspaces/{workspace_id}/git/diff` | Viewer+ | Get live unified git diff against base commit |

### 2.4 Sandbox Terminal Execution
| Method | Path | Role | Description |
|---|---|---|---|
| `POST` | `/workspaces/{workspace_id}/terminal/exec` | Maintainer+ | Run command in sandbox; returns exit_code, stdout, stderr |

### 2.5 Autonomous Tasks & Background Missions
| Method | Path | Role | Description |
|---|---|---|---|
| `GET` | `/tasks` | Viewer+ | List tasks with filters (repo, status, workflow, date) |
| `POST` | `/tasks` | Maintainer+ | Enqueue an autonomous task (CI_REPAIR, ISSUE_TO_PR, etc.) |
| `GET` | `/tasks/{task_id}` | Viewer+ | Task details, run history, and verification artifacts |
| `GET` | `/tasks/{task_id}/events` | Viewer+ | Server-Sent Events stream for task progress |
| `POST` | `/tasks/{task_id}/cancel` | Maintainer+ | Signal task cancellation; gracefully halts sandbox |
| `POST` | `/tasks/{task_id}/retry` | Maintainer+ | Enqueue new run for a terminal task |
| `GET` | `/tasks/{task_id}/artifacts` | Viewer+ | Download verified artifacts (redacted diffs, check logs) |

### 2.6 Approvals & Security Governance
| Method | Path | Role | Description |
|---|---|---|---|
| `GET` | `/approvals` | Approver+ | List pending approvals across repositories |
| `POST` | `/approvals/{approval_id}/decision` | Approver+ | Approve or reject exact action with cryptographic hash |
| `GET` | `/audit-events` | Admin+ | Query tamper-evident audit journal |
| `GET` | `/health/live` | Public | Liveness probe (HTTP 200) |
| `GET` | `/health/ready` | Authenticated | Readiness probe: checks DB, Redis, and Sandbox reachability |
| `POST` | `/webhooks/github` | Webhook | Verified GitHub HMAC webhook receiver |

### 2.7 GitHub App, Installations & Repository Automation
| Method | Path | Role | Description |
|---|---|---|---|
| `GET` | `/auth/github/start` | Public | Begin OAuth with server-side state + PKCE; sets no session |
| `GET` | `/auth/github/callback` | Public | One-time state consumption; sets HttpOnly session cookie only |
| `GET` | `/github/connections` | Viewer+ | Connected GitHub accounts (never exposes tokens) |
| `POST` | `/github/connections/{id}/disconnect` | Admin+ | Revoke a connection and its server-side sessions |
| `GET` | `/github/installations` | Viewer+ | GitHub App installations visible to the caller |
| `POST` | `/github/installations/{id}/bind` | Admin+ | Bind an installation to a workspace |
| `GET` | `/github/installations/{id}/repositories` | Viewer+ | Repositories covered by an installation |
| `POST` | `/github/installations/{id}/sync` | Admin+ | Reconcile tracked repos via a short-lived installation token |
| `POST` | `/repos/{repo_id}/enroll` | Maintainer+ | Enroll a repo with explicit automation consent |
| `PATCH` | `/repos/{repo_id}/automation` | Maintainer+ | Update repair/draft-PR consent, allowed workflows and branches |
| `GET` | `/automation/repositories` | Viewer+ | Read model for the Repository Automation screen |

`GET /tasks/{id}` returns persisted `checks`, `artifacts`, and `result` (including the verified diff and PR URL when delivery succeeded). `GET /tasks/{id}/events?follow=true` keeps the SSE stream open with bounded DB polling; the default historical stream terminates after replay.

---

## 3. Detailed Request/Response Schemas

### 3.1 Create Interactive Session
`POST /api/v1/sessions`
```json
{
  "title": "Fix OAuth Token Refresh Bug",
  "repo_id": "c7c9e0c1-2a6b-4211-a5a8-df9ef787194e",
  "model": "claude-3-5-sonnet-latest",
  "mode": "autonomous",
  "permission_profile": "standard",
  "initial_prompt": "Investigate why token refresh fails after 3600 seconds in auth.py"
}
```
**Response (201 Created):**
```json
{
  "id": "f81d4fae-7dec-11d0-a765-00a0c91e6bf6",
  "workspace_id": "c7c9e0c1-2a6b-4211-a5a8-df9ef787194e",
  "title": "Fix OAuth Token Refresh Bug",
  "repo_id": "c7c9e0c1-2a6b-4211-a5a8-df9ef787194e",
  "model": "claude-3-5-sonnet-latest",
  "mode": "autonomous",
  "status": "active",
  "created_at": "2026-11-10T12:00:00Z",
  "updated_at": "2026-11-10T12:00:00Z"
}
```

### 3.2 Workspace File Tree
`GET /api/v1/workspaces/{workspace_id}/files`
**Response (200 OK):**
```json
{
  "root": "/workspace/repo",
  "files": [
    {
      "name": "src",
      "path": "src",
      "type": "directory",
      "children": [
        {
          "name": "main.py",
          "path": "src/main.py",
          "type": "file",
          "size": 1420,
          "modified": true
        }
      ]
    },
    {
      "name": "README.md",
      "path": "README.md",
      "type": "file",
      "size": 3120,
      "modified": false
    }
  ]
}
```

### 3.3 Workspace Terminal Execution
`POST /api/v1/workspaces/{workspace_id}/terminal/exec`
```json
{
  "command": "pytest tests/test_auth.py -v",
  "timeout_seconds": 60
}
```
**Response (200 OK):**
```json
{
  "exit_code": 0,
  "stdout": "================ test session starts ================\ncollecting ...\ntests/test_auth.py::test_refresh PASSED [100%]\n================ 1 passed in 0.12s ================",
  "stderr": "",
  "duration_ms": 340
}
```

### 3.4 Git Diff Inspection
`GET /api/v1/workspaces/{workspace_id}/git/diff`
**Response (200 OK):**
```json
{
  "base_sha": "a1b2c3d4e5f67890123456789012345678901234",
  "head_sha": "f6e5d4c3b2a10987654321098765432109876543",
  "diff": "diff --git a/src/main.py b/src/main.py\nindex e69de29..495d465 100644\n--- a/src/main.py\n+++ b/src/main.py\n@@ -10,3 +10,4 @@ def refresh_token():\n+    validate_expiry(token)\n"
}
```
