# ORION v5 — GitHub Broker & Git Data API Validation

**Generated:** 2026-11-11  
**Broker Status:** Complete Git Data API & REST Implementation  
**Verification Level:** Tested with Re-entrant Reconciliation & Mock Verification

---

## 1. Overview

ORION communicates with GitHub via two complementary pathways:
1. **GitHub App Authentication:** Authenticates using an App ID, Private Key (PEM format), and Installation ID to obtain short-lived installation access tokens.
2. **Personal Access Token (PAT):** Fallback for local development or direct user scoping (`GITHUB_TOKEN`).

---

## 2. Real Git Data API Implementation

Previous versions only called the Pull Request creation endpoint, assuming files were magically committed to the remote branch by external tooling. In v5, `RealGitHubBroker` implements the full GitHub Git Data API sequence:

```mermaid
sequenceDiagram
    participant Engine as Orchestrator Engine
    participant Broker as RealGitHubBroker
    participant GH as GitHub REST / Git Data API

    Engine->>Broker: commit_and_push_changes(repo, branch, message, files)
    Broker->>GH: GET /repos/{repo}/git/ref/heads/{branch} (Get Base SHA)
    GH-->>Broker: Base Commit SHA & Base Tree SHA
    loop For each changed file
        Broker->>GH: POST /repos/{repo}/git/blobs (Create Blob)
        GH-->>Broker: Blob SHA
    end
    Broker->>GH: POST /repos/{repo}/git/trees (Create Tree with base_tree)
    GH-->>Broker: New Tree SHA
    Broker->>GH: POST /repos/{repo}/git/commits (Create Commit)
    GH-->>Broker: New Commit SHA
    Broker->>GH: PATCH /repos/{repo}/git/refs/heads/{branch} (Update Branch Ref)
    GH-->>Broker: Ref Updated
    Engine->>Broker: create_draft_pr(repo, title, body, head, base)
    Broker->>GH: POST /repos/{repo}/pulls (Create Draft PR)
    GH-->>Broker: PR #Number & HTML URL
```

### 2.1 Key Implementation Details (`services/worker/src/orion_worker/github_broker.py`)
- **`commit_and_push_changes`:**
  - Iterates over all modified and added files.
  - Creates blobs for file contents.
  - Builds a tree object referencing the base tree SHA to ensure unmodified files remain intact.
  - Generates a cryptographically signed or author-attributed commit object.
  - Updates the branch reference `refs/heads/{branch_name}` with `force=False`.
- **Durable Token Resolution:**
  - `_ensure_token()` is invoked prior to every API call, automatically generating a fresh JWT and exchanging it for an installation token if the current token is near expiry.

---

## 3. Reconciliation & Duplicate Prevention

To survive network disconnects or process restarts during PR creation:
- **`reconcile_existing_pr`:** Queries existing open PRs matching `head={owner}:{branch_name}`. If an existing PR is discovered, ORION links to it rather than crashing with an HTTP 422 "A pull request already exists".
- Verified in `tests/unit/test_github_reconciliation.py::test_lost_response_reconciles_without_duplicate_pr`.

---

## 4. GitHub Health Diagnostics

The `/api/v1/github/health` endpoint (`services/api/src/orion_api/routes/health.py`) performs a live verification:
- Checks if App ID, Private Key, or PAT are set.
- Validates the RSA private key structure if configured.
- Returns `{ "configured": true, "auth_type": "app"|"pat", "healthy": true, "status": "authenticated" }`.
- Frontend displays live green status pill on `/integrations` dashboard dynamically.
