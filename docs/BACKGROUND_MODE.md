# ORION Background Mode (Windows)

ORION can run quietly in the background and scan your monitored repositories whenever
the computer is on. You do not open the ORION app, and you do not need Docker or Redis
for scanning.

## What runs

One hidden process (`orion_api.background`) shows a tray icon and keeps the ORION API
running. The API contains an embedded worker (`ORION_EMBEDDED_WORKER=true`) that:

- queues scheduled scans (hourly, daily or weekly, per repository setting),
- runs them one at a time,
- catches up on scans missed while the computer was off, within about a minute of startup.

The icon colour shows the state: green running, blue using an API that was already
running, amber starting, red error. Right-click for the status line, "Open dashboard",
"Open log" and "Quit ORION background".

## Commands

```bash
uv run orion background install     # start at login and start now
uv run orion background status      # running? starts at login? API reachable?
uv run orion background uninstall   # stop starting at login
uv run orion background run         # run in this terminal's process (no login entry)
```

`install` writes one per-user entry under
`HKCU\Software\Microsoft\Windows\CurrentVersion\Run` (no administrator rights).
`uninstall` removes it. To stop a running copy, use "Quit ORION background" in the tray.

## Behaviour and limits

- It uses the same `.env`, database (`orion.db`) and GitHub App as `start.bat`.
- It needs the API port (default 8000) to be free, or to be held by an ORION API. If an
  ORION API is already running (for example from `start.bat`), the tray attaches to it and
  does not start a second one. Scans then depend on that API's workers.
- GitHub cannot send webhooks to a personal computer, so only scheduled scans run. Push and
  alert events are not delivered while running locally.
- Scanning never executes repository code.

## Fixes and draft PRs (GitHub Actions verification)

Set `ORION_REPAIR_VERIFICATION=github_actions` (and `ENABLE_GITHUB_WRITE_ACTIONS=true`). Then,
for an eligible finding, ORION:

1. downloads the repository at the scanned commit into a temporary folder (no clone, nothing
   from the repo is executed),
2. asks the model for a one-file fix and checks that the scanner rule no longer matches and
   no new rule appears,
3. waits for your approval, then creates a branch and a **draft** PR through the GitHub API.
   The PR states that ORION did not run the repository tests,
4. watches the PR. When the repository's own GitHub Actions finish, ORION comments once with
   the result: passed, failed (do not merge), or no checks ran (test it yourself).

ORION never merges. A fix is only as verified as the repository's workflows: a repo with no
tests gets the scanner re-check only, and the PR says so. Workflows triggered by the pushed
branch run with the repository's normal Actions permissions and secrets.

Requirements for a repository: repair and draft-PR consent switched on, the GitHub App
installed with write access to Contents and Pull requests, and the finding eligible
(see `repair_ineligibility` in `services/api/src/orion_api/services/finding_repair.py`).
The background app re-reads the App's permissions from GitHub every 15 minutes because
GitHub cannot send webhooks to a personal computer.
- Closing or crashing the background app also ends the API it started.
- Logs: `.orion-monitor/background.log` (supervisor) and `.orion-monitor/background-api.log` (API).
- Tray support needs `pystray` and `Pillow` (installed on Windows by `uv sync`). Without them
  the background app still runs, without an icon.
