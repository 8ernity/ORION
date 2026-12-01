# ORION IDE Workspace Implementation

## Overview

ORION Work mode renders a dedicated VS Code-inspired engineering workbench grounded in repository-bound workspaces, real sandbox file operations, offline-bundled Monaco editing, interactive PTY shells, and an integrated right-side AI Agent pane.

## Dedicated IDE Application Shell & Sidebar Suppression

- **Global Chat Sidebar Suppression:** [AuthGate.tsx](file:///D:/Projects/ORION/apps/web/src/components/auth/AuthGate.tsx) completely omits `<Sidebar />` whenever the user visits `/workspace`, `/workspace/[sessionId]`, or activates **Work** mode via `page.tsx` (`orion:work-mode` window event), without overwriting `localStorage.orion_sidebar_collapsed`.
- **Keyboard Routing in Work Mode:** `Ctrl+B` / `Cmd+B` and the Desktop header's toggle button dispatch `orion:toggle-sidebar`, which [IDEWorkspaceShell.tsx](file:///D:/Projects/ORION/apps/web/src/components/ide/IDEWorkspaceShell.tsx) handles to toggle the IDE Repository Explorer rather than reopening the global Chat navigation sidebar.
- **Desktop Deep-Link Support:** [router.ts](file:///D:/Projects/ORION/apps/desktop/src/router.ts) extracts `sessionId` from both `/workspace/<sessionId>` path segments and `?session=` query parameters, and [App.tsx](file:///D:/Projects/ORION/apps/desktop/src/App.tsx) passes `route.sessionId` directly into `<WorkspaceView />`.

## Component Architecture (`apps/web/src/components/ide/`)

| Module | Responsibility |
| --- | --- |
| `IDEWorkspaceShell.tsx` | Responsive 3-pane + bottom terminal workbench, persisted pane dividers, Quick Open (`Ctrl+P`), Command Palette (`Ctrl+Shift+P`), `Ctrl+S` save shortcut, Unsaved Changes guard, and honest Status Bar. |
| `RepositorySelector.tsx` | Top-left `<RepoName>'s Workspace` selector backed by `/api/v1/repos`, searchable repo picker, owner/branch/connection metadata, and strict session switching (creates/resumes a repo-bound session rather than mutating existing session bindings). |
| `RepositoryExplorer.tsx` | Interactive file tree with Git status badges (`M`, `A`, `D`, `U`), path filtering, backend full-text search (`/files/search`), and CRUD context actions (`New File`, `New Folder`, `Rename`, `Duplicate`, `Delete`, `Copy Relative Path`). |
| `EditorTabs.tsx` | Multi-tab strip with dirty indicators, conflict warnings, close controls, and `Code` / `Diff` mode switch. |
| `CodeEditor.tsx` & `DiffEditor.tsx` | Dynamic client-only offline loading of `monaco-editor` and `@monaco-editor/react` (`loader.config({ monaco })`) with zero external CDN requests, cursor/selection tracking (`@selection`), word wrap/minimap/font controls, large-file & binary guards, and HTTP `409 FILE_CONFLICT` resolution UI. |
| `IntegratedTerminal.tsx` | Multi-tab `@xterm/xterm` (`@xterm/addon-fit`, `@xterm/addon-search`) host connected over authenticated PTY WebSocket tickets plus `Git Diff`, `Problems`, and `Checks` tabs. |
| `AgentPanel.tsx` | Right-side AI engineering panel with live model selector, explicit `@file` / `@selection` / `@repository` / `@terminal` / `@diff` / `@error` context chips, tool-call trace view, and conflict-safe buffer refresh after agent `write_file` turns. |

## Backend File & Runtime Guarantees

- **Sandbox Path & Safety:** [sandbox_service.py](file:///D:/Projects/ORION/services/api/src/orion_api/services/sandbox_service.py) enforces sandbox root confinement, rejects `.git` edits and symlinks, normalizes UTF-8 byte writes in [sandbox.py](file:///D:/Projects/ORION/services/worker/src/orion_worker/sandbox.py) so SHA-256 checksums match disk state across Windows and Linux, and checks `expected_sha256` on `PUT /api/v1/workspaces/{id}/files/content` (returning HTTP `409 FILE_CONFLICT` on concurrent edits).
- **Persistent Runtime Tracking:** Alembic migration `0012_ide_terminal_and_provider_metadata` adds the `sandbox_runtimes` and `terminal_sessions` tables so runtime readiness and terminal metadata persist beyond in-memory state.
