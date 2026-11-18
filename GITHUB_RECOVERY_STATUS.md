# ORION recovery checkpoint — 2026-11-18

## Current priority

Continue live GitHub installation and repository verification after the session
screen finishes loading. The following startup history is retained for context.
The agent added a process-ownership gate to start.bat that repeatedly blocked the
user's startup. Those launcher changes were rolled back: start.bat now matches
HEAD exactly. The fixture-based launcher test was removed with that implementation.
Do not reintroduce the process-detection gate or claim its passing tests prove a
working Windows startup.

## Remaining live blocker

Update from later user screenshots: the conflicting run_server.py was stopped,
and the correct ORION Uvicorn command reached Application startup complete (PID
27076 at that time). The existing-App setup form subsequently displayed Shared
App credentials are configured. Integrations displayed the user's name and
workspace; a later redirect to ?github_connected=true remained on the session
verification splash. Installation and repository access are still unverified.

AuthProvider's successful existing Supabase session sync originally set the user
without clearing loading. During investigation the file was updated concurrently;
the current version clears loading on that path and on auth state changes.
Four isolated lifecycle regression checks were added in
apps/web/tests/auth-provider.test.cjs and passed. These use API fixtures and do
not substitute for a browser reload or live GitHub verification. No further
launcher changes were made.

Historical port-conflict diagnosis:

The user's latest screenshot identifies python.exe PID 22672 (parent 22884) on
port 8000, with command line: uv-managed Python followed by run_server.py.
The repository file search found no run_server.py, and it does not exist at the
repository root. The live OpenAPI query returned no GitHub or auth/me routes.
This listener is not serving the current ORION API contract. Its script's actual
working directory and project are still unknown. It has not been stopped or
replaced. PID values can be reused; recheck the listener and command line first.
Next: stop the identified conflicting development server, start the verified
repository interpreter with -m uvicorn orion_api.main:app on 127.0.0.1:8000, and
check /api/v1/github/health before proceeding to credential setup. Do not modify
the launcher again to guess ownership from executable paths.

This tool environment rejects Get-CimInstance with an access error and cannot
inspect the user's running process. Earlier direct Uvicorn attempts stalled in
Windows asyncio socketpair initialization. These are verification limitations,
not proof that the user's Python installation is broken.

The original launcher reuses an occupied port and launches the frontend. Restoring
it removes the new startup gate; it does not prove that the API on port 8000 is
current. A live frontend/backend restart and endpoint checks remain required.

## GitHub work preserved

- Canonical auth paths and public GitHub health endpoint.
- Owner-only GitHub App manifest setup, callback and encrypted credential store.
- Local manifests omit hook_attributes because GitHub rejects localhost hooks.
- Existing-App recovery at /setup/github under Use existing App. It accepts App ID,
  Client ID, Client secret and a PEM file, validates the App identity with GitHub,
  and stores credentials encrypted. Client secret is verified during OAuth.
- Private owner link: run .\.venv\Scripts\python.exe scripts\github_setup.py --open
  from the repository after both services are running. Do not share the link or
  put secrets into chat. A bare /setup/github link does not grant owner authority.
- The user already created ORIONext. Keep the existing App; do not create duplicates.
- No credentials were saved at the last verified check. Check current state safely
  before assuming this remains true; never print credential contents.

The earlier 13 setup integration tests, frontend typecheck/lint and generated
contract check passed. They are not live OAuth or repository synchronization proof.
Actual OAuth, workspace selection, installation and authorized public/private
repository synchronization are still unverified.

## Scope protection

The working tree contains many unrelated modifications. Preserve them. Only the
agent's launcher changes and its launcher-specific test were rolled back. Do not
reset the repository, overwrite .env, delete the App or erase the credential store.
No commit or push has been made.
