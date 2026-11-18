# GitHub integration

ORION uses one shared GitHub App per deployment. The server owner registers it
once through `/setup/github`; users then connect their own GitHub accounts and
install the shared App. OAuth identifies a user; installation consent grants
repository access. Users do not edit configuration files or provide App secrets.

## One-time setup without editing .env

Start ORION with `start.bat`; it opens the private administrator setup link in
your browser after the dashboard is ready (and prints it in the terminal).
Once configured, it opens Integrations instead. To generate a new link, run
`uv run python scripts/github_setup.py` on the server. Links expire in one hour;
generating a new link invalidates previous links and unfinished registration flows.
Only the server owner can mint a link. Workspace ownership does not grant permission
to replace the deployment's shared App.

The wizard posts a manifest to GitHub. Choose a unique App name and approve creation.
GitHub returns a temporary code to `/api/v1/admin/github/setup/callback`.
ORION requires the expiring, single-use server state and the same browser's HttpOnly
cookie before exchanging that code with GitHub. The server saves the credentials
encrypted, never returns them to the browser, and refuses to overwrite an existing App.
No `.env` or plaintext PEM files are written. API and worker processes load the stored
configuration without restarting. Setup completion does not claim OAuth or repository
access succeeded; continue through the real connection and installation steps below.

The default store is `data/github-setup`, ignored by git. Windows uses user-bound DPAPI:
run API, worker, and setup command under the same OS account. POSIX uses a mode-0600
Fernet key in a mode-0700 directory. Back up the store securely; losing it loses access
to stored credentials. Multi-instance deployments must share a durable store and the
same service identity; set `ORION_GITHUB_SETUP_DIR` for its location. This is a local
deployment store, not a distributed secrets manager. Existing encrypted account tokens
remain readable; new tokens use a separately generated key protected by the store.

The manifest enables public installation, requests read permissions by default, and
requests contents/pull-request write only if GitHub writes are enabled. Localhost
setup omits webhook configuration and event subscriptions altogether: GitHub rejects
a localhost hook URL even if marked inactive. For automatic CI events, configure a reachable HTTPS webhook
and enable delivery in the GitHub App settings. Deployment security settings such as
HTTPS, session secrets, allowed origins and production sandbox configuration remain
the server operator's responsibility.

If conversion fails after GitHub created the App, keep that App. Generate a new owner
setup link and select **Use existing App**. From GitHub's App settings, supply its
App ID, Client ID, client secret and private-key PEM in the protected form. If the
secret/key from registration was lost, generate replacements in that same App's
settings; never paste credentials into chat. The server verifies the App identity
with GitHub before encrypting the credentials. The client secret is verified during
the subsequent OAuth connection. An empty webhook secret is permitted for local
setup without webhooks; webhook intake still rejects missing secrets. The form
cannot replace an already configured App, requires the owner capability and exact
Origin, and validation errors never echo secret inputs.

The manifest callback cannot be replayed. Existing manually
configured deployments keep the configuration path below and cannot be overwritten
through the wizard.

Recovery verification on 2026-11-18: 13 setup/recovery tests passed, including owner
authorization, secret-input redaction, App identity mismatch/rejection, encrypted
storage and overwrite prevention. Callback tests cover a missing webhook secret for
local setup. Ruff, Mypy, frontend TypeScript/ESLint and contract checks passed. GitHub
HTTP fixtures test handling only; importing the user's actual App and completing OAuth
and repository synchronization still require the owner to enter the App credentials.

## Alternative: existing App configuration (server owner only)

Set these privately in the repository's ignored `.env` (see `.env.example`):

- `GITHUB_APP_ID`: numeric App ID.
- `GITHUB_APP_SLUG`: slug from the existing App's GitHub URL.
- `GITHUB_CLIENT_ID` and `GITHUB_CLIENT_SECRET`: the **GitHub App** client credentials,
  not credentials from a separate OAuth App.
- `GITHUB_PRIVATE_KEY_PATH`: path to its unencrypted RSA PEM, or
  `GITHUB_APP_PRIVATE_KEY`: the PEM itself. Keep the file out of git and restrict
  filesystem access to the service account.
- `GITHUB_WEBHOOK_SECRET`: same value in the App's webhook settings.
- `CREDENTIAL_ENCRYPTION_KEY`: persistent Fernet key. Generate once using
  `uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`.
  Save it privately; changing it makes previously stored tokens unreadable.
- Strong, persistent `SESSION_SECRET` and `CSRF_SECRET`.

Never paste these secrets into chat or commit them. The obsolete `*_SECRET_REF`
examples are not a working local secret manager integration.

Use `API_BASE_URL=http://localhost:8000`, `WEB_BASE_URL=http://localhost:3000`,
`ALLOWED_ORIGINS=["http://localhost:3000"]` and `SESSION_COOKIE_SECURE=false` for
local HTTP. Use HTTPS and secure cookies in production. Do not mix `localhost`
and `127.0.0.1`: host-only session and CSRF cookies will not be shared.

## Existing GitHub App settings

| Setting | Local value |
| --- | --- |
| Homepage | `http://localhost:3000` |
| User authorization callback | `http://localhost:8000/api/v1/auth/github/callback` |
| Setup URL | `http://localhost:8000/api/v1/github/installations/callback?redirect=true` |
| Webhook receiver | `/webhooks/github` on a public HTTPS forwarder to port 8000 |

The health response supplies URLs derived from actual backend settings. GitHub
cannot deliver webhooks directly to localhost. Keep authorization and installation
as separate steps (do not enable authorization during installation, which replaces
GitHub's setup redirect). Grant contents and pull requests write permissions for
repair, Actions read for CI evidence, and metadata read. Subscribe to installation,
installation_repositories and workflow_run events. Additional features may require
additional permissions. Read-only synchronization itself does not require write
permissions or `ENABLE_GITHUB_WRITE_ACTIONS=true`.

## Canonical routes and version checks

All frontend authentication uses `/api/v1/auth/*`. Legacy `/auth/me`,
`/auth/logout`, and `/auth/login/dev` remain compatibility aliases, hidden from
OpenAPI. GitHub health is public at `/api/v1/github/health`; it exposes diagnostic
messages, never credentials. A successful configuration check is not a successful
GitHub login. Signed-in health verifies the App and current GitHub identity live.
Installation counts are limited to the caller's workspaces.

`manifest-form`, `manifest-callback` and `configure` are intentionally absent.
They are replaced by owner-authorized `/api/v1/admin/github/setup/start` and
`/api/v1/admin/github/setup/callback`. Normal connection controls never ask users for secrets.

Run `uv run python scripts/export_openapi.py` after changing API contracts. This
regenerates OpenAPI and the frontend's health type/auth path constants. CI runs
the same script with `--check` to reject drift. The health contract is `github-v1`;
the UI and launcher explicitly reject an older running API.

Close an old ORION API terminal before running `start.bat` from this checkout.
The launcher applies migrations and starts this checkout's services; it will report
an incompatible process already on port 8000 instead of silently accepting it.

## Live acceptance procedure

1. Complete the one-time owner wizard (or configure an existing App), then open
   `/integrations`. Connect GitHub and complete GitHub's real authorization screen.
2. Confirm the callback redirects to integrations, `/api/v1/auth/me` returns the
   personal workspace and GitHub health verifies both account and App.
3. Select an owner/admin workspace and Install GitHub App. Choose only repositories
   intended for ORION, including a public/private repository if testing both.
4. Confirm the setup callback binds that installation once, synchronizes repositories,
   and redirects to integrations. Check names and privacy flags against GitHub.
5. Refresh repositories from the installation card; confirm GitHub errors are surfaced
   and do not clear the stored list. Repository discovery is paginated and limited
   to the intersection of installation and caller access. Enrollment is separate
   from discovery; synchronization does not turn on automated writes.
6. Confirm logout invalidates the session, an untrusted Origin fails CORS and missing
   CSRF tokens prevent installation/sync POST requests.

Automated tests with test identities validate route contracts and security rules;
they are **not** evidence that a real GitHub authorization or installation succeeded.

## Setup wizard verification on 2026-11-17

- All 7 setup security tests passed, including actual Windows DPAPI encryption,
  persisted credential loading, legacy token compatibility, capability expiry,
  browser binding, and concurrent callback replay prevention.
- All 24 existing GitHub/auth/route-contract regressions also passed after the wizard
  changes (31 targeted tests total). Tests used the test-only IOCP wakeup adapter
  described below; production networking was not altered.
- The conversion success/error tests use HTTP fixtures; they do not establish that
  a real GitHub App was created or that a user authorized repository access.
- Ruff, Mypy (135 source files), frontend TypeScript and ESLint, and regenerated
  contract checks passed.
- Live network requests from this execution environment failed with Windows socket
  access denied; the browser view could not attach. Real GitHub registration, OAuth,
  App installation and public/private repository acceptance remain pending.
- In a later browser check, the running dashboard successfully loaded owner-authorized
  setup and submitted the manifest to GitHub, which displayed its real sign-in screen.
  The user must sign in and approve registration before callback and repository
  acceptance can be verified. The integration entry point now leads to setup instead
  of attempting OAuth while the App is unconfigured.

The callback now distinguishes exchange, response-validation and encrypted-storage
failures without logging credentials. Local webhook-free registrations no longer
require a webhook secret in the conversion response. These changes do not recover
credentials discarded by an earlier failed conversion; use the existing-App form.

## Earlier endpoint verification on 2026-11-17

- 24 targeted GitHub/auth/route-contract regressions passed. Because this execution
  environment blocks Python's Windows loopback socketpair, these ran with a local,
  test-only IOCP wakeup adapter; application networking was not modified.
- Ruff, Mypy (131 source files), and the generated-contract drift check passed.
- Direct in-process requests against the real local configuration returned health
  200 (`not_configured`), current-user 401, OAuth start 503 (missing credentials),
  and invalid callback 400. No real GitHub exchange was replaced with a success response.
- Live acceptance is pending: App ID, client ID/secret, private key, and dedicated
  credential encryption key are absent locally. Uvicorn cannot start in this agent
  environment because its Windows event-loop socketpair stalls. Run the launcher
  from a normal local terminal after setting the private configuration.
- A complete production build and full-suite pass are not claimed: a build attempt
  exhausted memory and the broader test attempt did not finish. The frontend dev
  server started, but a subsequent browser connection timed out; it was stopped
  after the check.
