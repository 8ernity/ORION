"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import {
  AlertTriangle,
  Bot,
  Command,
  FolderTree,
  Loader2,
  Play,
  Search,
  Settings,
  Terminal as TerminalIcon,
} from "lucide-react";
import { api } from "../../lib/api-client";
import type {
  MessageRecord,
  ProviderInfo,
  RepositorySummary,
  SessionSummary,
  WorkspaceFileNode,
  WorkspaceRuntimeStatus,
} from "../../types/contracts";
import { ChatWorkSwitcher } from "../chat/ChatWorkSwitcher";
import { AgentPanel } from "./AgentPanel";
import { CodeEditor } from "./CodeEditor";
import { DiffEditor } from "./DiffEditor";
import { EditorTabs, OpenEditorTab } from "./EditorTabs";
import { detectMonacoLanguage, formatLanguageLabel } from "./editorLanguages";
import {
  DiagnosticProblem,
  IntegratedTerminal,
  VerificationItem,
} from "./IntegratedTerminal";
import { RepositoryExplorer } from "./RepositoryExplorer";
import { RepositorySelector } from "./RepositorySelector";

interface IDEWorkspaceShellProps {
  initialSessionId?: string;
  viewMode?: "chat" | "work";
  onTabChange?: (tab: "chat" | "work") => void;
}

interface RepoCacheState {
  tabs: OpenEditorTab[];
  activePath: string | null;
}

function flattenFilePaths(nodes: WorkspaceFileNode[]): string[] {
  const out: string[] = [];
  for (const n of nodes) {
    if (n.type === "file") out.push(n.path);
    else if (n.children) out.push(...flattenFilePaths(n.children));
  }
  return out;
}

export function IDEWorkspaceShell({
  initialSessionId,
  viewMode = "work",
  onTabChange,
}: IDEWorkspaceShellProps) {
  const router = useRouter();

  const [repositories, setRepositories] = useState<RepositorySummary[]>([]);
  const [providers, setProviders] = useState<ProviderInfo[]>([]);
  const [sessionId, setSessionId] = useState<string | null>(initialSessionId ?? null);
  const [session, setSession] = useState<SessionSummary | null>(null);
  const [activeRepo, setActiveRepo] = useState<RepositorySummary | null>(null);
  const [runtimeStatus, setRuntimeStatus] = useState<WorkspaceRuntimeStatus | null>(null);

  const [tree, setTree] = useState<WorkspaceFileNode[]>([]);
  const [loadingTree, setLoadingTree] = useState(false);
  const [sourceReadOnlyFallback, setSourceReadOnlyFallback] = useState(false);

  const [tabs, setTabs] = useState<OpenEditorTab[]>([]);
  const [activePath, setActivePath] = useState<string | null>(null);
  const [editorMode, setEditorMode] = useState<"code" | "diff">("code");
  const [savingFile, setSavingFile] = useState(false);
  const [cursorPos, setCursorPos] = useState({ line: 1, col: 1 });
  const [selection, setSelection] = useState<{
    path: string;
    startLine: number;
    endLine: number;
    text: string;
  } | null>(null);

  const [gitDiff, setGitDiff] = useState("");
  const [messages, setMessages] = useState<MessageRecord[]>([]);
  const [sendingAgent, setSendingAgent] = useState(false);
  const [agentError, setAgentError] = useState<string | null>(null);
  const [activeModel, setActiveModel] = useState("");

  const [problems, setProblems] = useState<DiagnosticProblem[]>([]);
  const [verifications, setVerifications] = useState<VerificationItem[]>([]);
  const [terminalMeta, setTerminalMeta] = useState({
    status: "No Terminal",
    activeCount: 0,
    recentOutput: "",
  });

  // Panel visibility + persisted sizes
  const [showExplorer, setShowExplorer] = useState(true);
  const [showTerminal, setShowTerminal] = useState(true);
  const [showAgent, setShowAgent] = useState(true);
  const [explorerWidth, setExplorerWidth] = useState(() => {
    if (typeof window === "undefined") return 250;
    const saved = Number(localStorage.getItem("orion_ide_explorer_w"));
    return saved >= 180 && saved <= 440 ? saved : 250;
  });
  const [agentWidth, setAgentWidth] = useState(() => {
    if (typeof window === "undefined") return 380;
    const saved = Number(localStorage.getItem("orion_ide_agent_w"));
    return saved >= 280 && saved <= 560 ? saved : 380;
  });
  const [terminalHeight, setTerminalHeight] = useState(() => {
    if (typeof window === "undefined") return 230;
    const saved = Number(localStorage.getItem("orion_ide_terminal_h"));
    return saved >= 140 && saved <= 460 ? saved : 230;
  });

  // Modals: Quick Open, Command Palette, Unsaved Changes Repo Switch Guard
  const [quickOpenVisible, setQuickOpenVisible] = useState(false);
  const [quickOpenQuery, setQuickOpenQuery] = useState("");
  const [commandPaletteVisible, setCommandPaletteVisible] = useState(false);
  const [commandQuery, setCommandQuery] = useState("");
  const [pendingRepoSwitch, setPendingRepoSwitch] = useState<RepositorySummary | null>(null);
  const [statusNotice, setStatusNotice] = useState<string | null>(null);

  const repoCacheRef = useRef<Map<string, RepoCacheState>>(new Map());
  const tabsRef = useRef<OpenEditorTab[]>([]);
  tabsRef.current = tabs;

  const activeTab = useMemo(
    () => tabs.find((t) => t.path === activePath) ?? null,
    [tabs, activePath]
  );

  const dirtyTabs = useMemo(
    () => tabs.filter((t) => t.content !== t.savedContent),
    [tabs]
  );

  const allFilePaths = useMemo(() => flattenFilePaths(tree), [tree]);

  const effectiveReadOnly = Boolean(
    sourceReadOnlyFallback || runtimeStatus?.read_only
  );

  // Sync sidebar & global work-mode event while IDE shell is mounted
  useEffect(() => {
    window.dispatchEvent(new CustomEvent("orion:work-mode", { detail: { active: true } }));
    const onToggleSidebar = () => setShowExplorer((s) => !s);
    window.addEventListener("orion:toggle-sidebar", onToggleSidebar);
    return () => {
      window.dispatchEvent(new CustomEvent("orion:work-mode", { detail: { active: false } }));
      window.removeEventListener("orion:toggle-sidebar", onToggleSidebar);
    };
  }, []);

  // Load initial repositories, providers, and resolve initial session
  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const [repoList, providerList] = await Promise.all([
          api.listRepos().catch(() => [] as RepositorySummary[]),
          api.listProviders().catch(() => [] as ProviderInfo[]),
        ]);
        if (!active) return;
        setRepositories(repoList);
        setProviders(providerList);

        const configuredProv = providerList.find((p) => p.has_api_key && p.models.length > 0);
        if (configuredProv) {
          setActiveModel((prev) => prev || `${configuredProv.name}:${configuredProv.models[0]}`);
        }

        if (initialSessionId) {
          setSessionId(initialSessionId);
        } else {
          const sessions = await api.listSessions().catch(() => []);
          if (!active) return;
          if (sessions.length > 0) {
            setSessionId(sessions[0].id);
          } else if (repoList.length > 0) {
            const targetRepo = repoList[0];
            const created = await api.createSession({
              workspace_id: targetRepo.workspace_id,
              repo_id: targetRepo.id,
              mode: "autonomous",
              title: `${targetRepo.full_name.split("/").pop() || targetRepo.full_name} Workspace`,
            });
            if (active) setSessionId(created.id);
          }
        }
      } catch {
        // Handled cleanly in empty state
      }
    })();
    return () => {
      active = false;
    };
  }, [initialSessionId]);

  const loadWorkspaceData = useCallback(
    async (sid: string) => {
      setLoadingTree(true);
      setStatusNotice(null);
      try {
        const [sessData, rtStatus, msgList] = await Promise.all([
          api.getSession(sid),
          api.getWorkspaceRuntimeStatus(sid).catch(() => null),
          api.listMessages(sid).catch(() => []),
        ]);
        setSession(sessData);
        setRuntimeStatus(rtStatus);
        setMessages(msgList);
        if (sessData.model) setActiveModel(sessData.model);

        const matchedRepo = repositories.find((r) => r.id === sessData.repo_id) ?? null;
        if (matchedRepo) setActiveRepo(matchedRepo);

        // Extract verification checks from message history
        const checks: VerificationItem[] = [];
        for (const m of msgList) {
          const calls = Array.isArray(m.tool_call_json?.calls) ? m.tool_call_json.calls : [];
          for (const c of calls) {
            const item = c as { verification?: { check_name?: string; passed?: boolean; summary?: string } };
            if (item.verification?.check_name) {
              checks.push({
                check_name: item.verification.check_name,
                passed: Boolean(item.verification.passed),
                summary: item.verification.summary,
              });
            }
          }
        }
        setVerifications(checks);

        try {
          const fileTree = await api.getWorkspaceFiles(sid);
          setTree(fileTree);
          setSourceReadOnlyFallback(false);
          const diffRes = await api.getWorkspaceDiff(sid).catch(() => ({ diff: "" }));
          setGitDiff(diffRes.diff);
        } catch {
          // Graceful fallback: inspect GitHub source tree when sandbox snapshot not initialized
          setSourceReadOnlyFallback(true);
          setTree([]);
        }
      } catch (err) {
        setStatusNotice(err instanceof Error ? err.message : "Failed to load session workspace");
      } finally {
        setLoadingTree(false);
      }
    },
    [repositories]
  );

  useEffect(() => {
    if (sessionId) {
      void loadWorkspaceData(sessionId);
    }
  }, [sessionId, loadWorkspaceData]);

  // Update activeRepo when repositories arrive after session loads
  useEffect(() => {
    if (session?.repo_id && repositories.length > 0 && !activeRepo) {
      const match = repositories.find((r) => r.id === session.repo_id);
      if (match) setActiveRepo(match);
    }
  }, [session, repositories, activeRepo]);

  const refreshTreeAndDiff = useCallback(async () => {
    if (!sessionId) return;
    setLoadingTree(true);
    try {
      const [fileTree, diffRes, rt] = await Promise.all([
        api.getWorkspaceFiles(sessionId),
        api.getWorkspaceDiff(sessionId).catch(() => ({ diff: "" })),
        api.getWorkspaceRuntimeStatus(sessionId).catch(() => null),
      ]);
      setTree(fileTree);
      setGitDiff(diffRes.diff);
      if (rt) setRuntimeStatus(rt);
      setSourceReadOnlyFallback(false);
    } catch {
      // Keep current state
    } finally {
      setLoadingTree(false);
    }
  }, [sessionId]);

  const openFile = useCallback(
    async (path: string) => {
      if (!sessionId) return;
      const existing = tabsRef.current.find((t) => t.path === path);
      if (existing) {
        setActivePath(path);
        return;
      }
      try {
        const res = await api.readWorkspaceFile(sessionId, path);
        const isLarge = res.size > 500_000;
        const tab: OpenEditorTab = {
          path: res.path,
          content: isLarge ? res.content.slice(0, 500_000) : res.content,
          savedContent: res.content,
          sha256: res.sha256,
          isBinary: res.is_binary,
          isLarge,
        };
        setTabs((prev) => [...prev.filter((t) => t.path !== path), tab]);
        setActivePath(res.path);
        setEditorMode("code");
      } catch (err) {
        setProblems((prev) => [
          ...prev,
          {
            source: "Explorer",
            path,
            severity: "error",
            message: err instanceof Error ? err.message : `Failed to open ${path}`,
          },
        ]);
      }
    },
    [sessionId]
  );

  const reloadTab = useCallback(
    async (path: string) => {
      if (!sessionId) return;
      const res = await api.readWorkspaceFile(sessionId, path);
      setTabs((prev) =>
        prev.map((t) =>
          t.path === path
            ? {
                ...t,
                content: res.content,
                savedContent: res.content,
                sha256: res.sha256,
                conflict: null,
              }
            : t
        )
      );
    },
    [sessionId]
  );

  const saveTab = useCallback(
    async (path: string, forceOverwrite = false) => {
      if (!sessionId || effectiveReadOnly) return;
      const target = tabsRef.current.find((t) => t.path === path);
      if (!target) return;
      setSavingFile(true);
      try {
        const res = await api.saveWorkspaceFile(
          sessionId,
          target.path,
          target.content,
          forceOverwrite ? undefined : target.sha256
        );
        setTabs((prev) =>
          prev.map((t) =>
            t.path === path
              ? {
                  ...t,
                  savedContent: t.content,
                  sha256: res.sha256 || t.sha256,
                  conflict: null,
                }
              : t
          )
        );
        await refreshTreeAndDiff();
      } catch (err) {
        const msg = err instanceof Error ? err.message : "Failed to save file";
        if (msg.includes("FILE_CONFLICT") || msg.includes("409")) {
          setTabs((prev) =>
            prev.map((t) =>
              t.path === path
                ? {
                    ...t,
                    conflict: {
                      currentSha256: "",
                      message: "File modified externally since it was opened.",
                    },
                  }
                : t
            )
          );
          setProblems((prev) => [
            ...prev,
            { source: "Save Conflict", path, severity: "warning", message: msg },
          ]);
        } else {
          setStatusNotice(msg);
        }
      } finally {
        setSavingFile(false);
      }
    },
    [sessionId, effectiveReadOnly, refreshTreeAndDiff]
  );

  // Global IDE keyboard shortcuts
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      const mod = e.ctrlKey || e.metaKey;
      if (mod && e.shiftKey && e.key.toLowerCase() === "p") {
        e.preventDefault();
        setCommandPaletteVisible((v) => !v);
      } else if (mod && e.key.toLowerCase() === "p") {
        e.preventDefault();
        setQuickOpenVisible((v) => !v);
      } else if (mod && e.key === "`") {
        e.preventDefault();
        setShowTerminal((s) => !s);
      } else if (mod && e.key.toLowerCase() === "b") {
        e.preventDefault();
        setShowExplorer((s) => !s);
      } else if (mod && e.key.toLowerCase() === "s") {
        if (activePath && !effectiveReadOnly) {
          e.preventDefault();
          void saveTab(activePath, false);
        }
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [activePath, effectiveReadOnly, saveTab]);

  // Strictly navigate or bind session to a new repository
  const performRepoSwitch = useCallback(
    async (repo: RepositorySummary) => {
      if (activeRepo) {
        repoCacheRef.current.set(activeRepo.id, { tabs: tabsRef.current, activePath });
      }
      setPendingRepoSwitch(null);

      // Restore cached tabs if switching back to previously viewed repo
      const cached = repoCacheRef.current.get(repo.id);
      if (cached) {
        setTabs(cached.tabs);
        setActivePath(cached.activePath);
      } else {
        setTabs([]);
        setActivePath(null);
      }
      setActiveRepo(repo);

      const repoSessions = await api.listSessions(repo.id).catch(() => []);
      let targetSession = repoSessions.find((s) => s.repo_id === repo.id);
      if (!targetSession) {
        const shortName = repo.full_name.split("/").pop() || repo.full_name;
        targetSession = await api.createSession({
          workspace_id: repo.workspace_id,
          repo_id: repo.id,
          model: activeModel || undefined,
          mode: "autonomous",
          title: `${shortName} Workspace`,
        });
      }
      setSessionId(targetSession.id);
      if (typeof window !== "undefined" && window.location.pathname.startsWith("/workspace")) {
        router.push(`/workspace/${targetSession.id}`);
      }
    },
    [activeRepo, activePath, activeModel, router]
  );

  const handleSelectRepo = (repo: RepositorySummary) => {
    if (activeRepo?.id === repo.id) return;
    if (dirtyTabs.length > 0) {
      setPendingRepoSwitch(repo);
      return;
    }
    void performRepoSwitch(repo);
  };

  const handleAgentTurn = async (promptText: string) => {
    if (!sessionId) return;
    setSendingAgent(true);
    setAgentError(null);
    try {
      const reply = await api.postMessage(sessionId, promptText, "user");
      const updatedMsgs = await api.listMessages(sessionId);
      setMessages(updatedMsgs);

      // Sync files modified by agent without overwriting user's dirty tabs
      await refreshTreeAndDiff();
      const calls = Array.isArray(reply.tool_call_json?.calls) ? reply.tool_call_json.calls : [];
      for (const item of calls) {
        const call = item as { tool?: string; arguments?: { path?: string }; status?: string };
        const editedPath = call.arguments?.path;
        if (call.tool === "write_file" && editedPath && call.status === "ok") {
          const openTab = tabsRef.current.find((t) => t.path === editedPath);
          if (openTab) {
            if (openTab.content !== openTab.savedContent) {
              setTabs((prev) =>
                prev.map((t) =>
                  t.path === editedPath
                    ? {
                        ...t,
                        conflict: {
                          currentSha256: "",
                          message: "Agent modified this file while you have unsaved edits.",
                        },
                      }
                    : t
                )
              );
            } else {
              await reloadTab(editedPath);
            }
          }
        }
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Agent request failed";
      setAgentError(msg);
      setProblems((prev) => [...prev, { source: "Agent", severity: "error", message: msg }]);
    } finally {
      setSendingAgent(false);
    }
  };

  const handleInitSandbox = async () => {
    if (!sessionId) return;
    setLoadingTree(true);
    try {
      await api.initWorkspaceRuntime(sessionId);
      await loadWorkspaceData(sessionId);
    } catch (err) {
      setStatusNotice(err instanceof Error ? err.message : "Failed to initialize sandbox");
    } finally {
      setLoadingTree(false);
    }
  };

  // Drag-resize handlers
  const startResize = (axis: "explorer" | "agent" | "terminal", e: React.MouseEvent) => {
    e.preventDefault();
    const startX = e.clientX;
    const startY = e.clientY;
    const initialW = axis === "explorer" ? explorerWidth : agentWidth;
    const initialH = terminalHeight;

    const onMove = (ev: MouseEvent) => {
      if (axis === "explorer") {
        const next = Math.max(180, Math.min(440, initialW + (ev.clientX - startX)));
        setExplorerWidth(next);
        localStorage.setItem("orion_ide_explorer_w", String(next));
      } else if (axis === "agent") {
        const next = Math.max(280, Math.min(560, initialW - (ev.clientX - startX)));
        setAgentWidth(next);
        localStorage.setItem("orion_ide_agent_w", String(next));
      } else {
        const next = Math.max(140, Math.min(460, initialH - (ev.clientY - startY)));
        setTerminalHeight(next);
        localStorage.setItem("orion_ide_terminal_h", String(next));
      }
    };
    const onUp = () => {
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
    };
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
  };

  const filteredQuickOpen = useMemo(() => {
    const q = quickOpenQuery.trim().toLowerCase();
    return (q ? allFilePaths.filter((p) => p.toLowerCase().includes(q)) : allFilePaths).slice(0, 30);
  }, [allFilePaths, quickOpenQuery]);

  const commands = useMemo(
    () => [
      { id: "toggle-explorer", label: "View: Toggle Explorer (Ctrl+B)", run: () => setShowExplorer((s) => !s) },
      { id: "toggle-terminal", label: "View: Toggle Terminal (Ctrl+`)", run: () => setShowTerminal((s) => !s) },
      { id: "toggle-agent", label: "View: Toggle AI Agent", run: () => setShowAgent((s) => !s) },
      { id: "quick-open", label: "File: Quick Open (Ctrl+P)", run: () => setQuickOpenVisible(true) },
      { id: "save-file", label: "File: Save Active File (Ctrl+S)", run: () => activePath && void saveTab(activePath) },
      { id: "refresh-tree", label: "Explorer: Refresh Files", run: () => void refreshTreeAndDiff() },
      { id: "open-settings", label: "Preferences: Open Settings", run: () => router.push("/settings?section=models") },
    ],
    [activePath, refreshTreeAndDiff, router, saveTab]
  );

  const modifiedCount = useMemo(() => {
    let count = 0;
    const walk = (nodes: WorkspaceFileNode[]) => {
      for (const n of nodes) {
        if (n.type === "file" && (n.git_status || n.modified)) count++;
        if (n.children) walk(n.children);
      }
    };
    walk(tree);
    return count;
  }, [tree]);

  const activeLang = activeTab ? formatLanguageLabel(detectMonacoLanguage(activeTab.path)) : "No File";

  return (
    <div
      data-testid="ide-workspace-shell"
      className="flex flex-col h-full w-full min-w-0 overflow-hidden bg-[var(--orion-bg)] text-[var(--orion-text)]"
    >
      {/* Top IDE Bar */}
      <header className="flex h-[46px] shrink-0 items-center justify-between gap-3 px-3 border-b border-[var(--orion-border)] bg-[var(--orion-surface)]">
        <div className="flex items-center gap-2 min-w-0">
          <RepositorySelector
            repositories={repositories}
            activeRepo={activeRepo}
            branch={runtimeStatus?.branch || activeRepo?.default_branch}
            onSelectRepo={handleSelectRepo}
          />
          <button
            type="button"
            onClick={() => setQuickOpenVisible(true)}
            className="hidden md:flex items-center gap-2 px-2.5 py-1 rounded-lg bg-[var(--orion-bg)] border border-[var(--orion-border)] text-[11px] text-[var(--orion-text-muted)] hover:text-[var(--orion-text)]"
          >
            <Search className="w-3.5 h-3.5" />
            <span>Quick Open</span>
            <kbd className="px-1 rounded bg-[var(--orion-surface)] text-[10px] font-mono">Ctrl+P</kbd>
          </button>
          <button
            type="button"
            onClick={() => setCommandPaletteVisible(true)}
            title="Command Palette (Ctrl+Shift+P)"
            className="p-1.5 rounded-lg hover:bg-[var(--orion-surface-hover)] text-[var(--orion-text-muted)] hover:text-[var(--orion-text)]"
          >
            <Command className="w-4 h-4" />
          </button>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          <ChatWorkSwitcher
            mode={viewMode}
            onChange={(next) => {
              if (onTabChange) {
                onTabChange(next);
              } else if (next === "chat") {
                router.push(sessionId ? `/?session=${sessionId}` : "/");
              }
            }}
          />

          <div className="flex items-center gap-1 pl-2 border-l border-[var(--orion-border)]">
            <button
              type="button"
              onClick={() => setShowExplorer((s) => !s)}
              title="Toggle Explorer (Ctrl+B)"
              className={`p-1.5 rounded-lg ${
                showExplorer
                  ? "bg-[var(--orion-accent-dim)] text-[var(--orion-accent)]"
                  : "text-[var(--orion-text-muted)] hover:bg-[var(--orion-surface-hover)]"
              }`}
            >
              <FolderTree className="w-4 h-4" />
            </button>
            <button
              type="button"
              onClick={() => setShowTerminal((s) => !s)}
              title="Toggle Terminal (Ctrl+`)"
              className={`p-1.5 rounded-lg ${
                showTerminal
                  ? "bg-[var(--orion-accent-dim)] text-[var(--orion-accent)]"
                  : "text-[var(--orion-text-muted)] hover:bg-[var(--orion-surface-hover)]"
              }`}
            >
              <TerminalIcon className="w-4 h-4" />
            </button>
            <button
              type="button"
              onClick={() => setShowAgent((s) => !s)}
              title="Toggle AI Agent"
              className={`p-1.5 rounded-lg ${
                showAgent
                  ? "bg-[var(--orion-accent-dim)] text-[var(--orion-accent)]"
                  : "text-[var(--orion-text-muted)] hover:bg-[var(--orion-surface-hover)]"
              }`}
            >
              <Bot className="w-4 h-4" />
            </button>
            <button
              type="button"
              onClick={() => router.push("/settings")}
              title="Settings"
              className="p-1.5 rounded-lg text-[var(--orion-text-muted)] hover:bg-[var(--orion-surface-hover)] hover:text-[var(--orion-text)]"
            >
              <Settings className="w-4 h-4" />
            </button>
          </div>
        </div>
      </header>

      {/* Optional Runtime Notice Bar */}
      {(sourceReadOnlyFallback || statusNotice) && (
        <div className="flex items-center justify-between gap-3 px-3 py-1.5 bg-amber-500/10 border-b border-amber-500/20 text-[12px] text-amber-200 shrink-0">
          <div className="flex items-center gap-2 truncate">
            <AlertTriangle className="w-3.5 h-3.5 text-amber-400 shrink-0" />
            <span className="truncate">
              {statusNotice || "Repository sandbox snapshot not initialized yet."}
            </span>
          </div>
          {sourceReadOnlyFallback && sessionId && (
            <button
              type="button"
              onClick={() => void handleInitSandbox()}
              className="flex items-center gap-1 px-2.5 py-0.5 rounded bg-[var(--orion-accent)] text-white text-[11px] font-medium shrink-0"
            >
              <Play className="w-3 h-3" />
              <span>Prepare Sandbox</span>
            </button>
          )}
        </div>
      )}

      {/* Main 3-Pane IDE Workbench */}
      <div className="flex-1 flex min-h-0 overflow-hidden">
        {/* Left Explorer Pane */}
        {showExplorer && (
          <>
            <aside style={{ width: `${explorerWidth}px` }} className="shrink-0 h-full min-w-0">
              <RepositoryExplorer
                tree={tree}
                activePath={activePath}
                readOnly={effectiveReadOnly}
                loading={loadingTree}
                onSelectFile={(p) => void openFile(p)}
                onRefresh={() => void refreshTreeAndDiff()}
                onCreateEntry={async (p, type) => {
                  if (!sessionId) return;
                  await api.createWorkspaceEntry(sessionId, p, type);
                  await refreshTreeAndDiff();
                  if (type === "file") await openFile(p);
                }}
                onRenameEntry={async (oldPath, newPath) => {
                  if (!sessionId) return;
                  await api.renameWorkspaceEntry(sessionId, oldPath, newPath);
                  setTabs((prev) => prev.map((t) => (t.path === oldPath ? { ...t, path: newPath } : t)));
                  if (activePath === oldPath) setActivePath(newPath);
                  await refreshTreeAndDiff();
                }}
                onDuplicateEntry={async (src, dst) => {
                  if (!sessionId) return;
                  await api.duplicateWorkspaceEntry(sessionId, src, dst);
                  await refreshTreeAndDiff();
                }}
                onDeleteEntry={async (p) => {
                  if (!sessionId) return;
                  await api.deleteWorkspaceEntry(sessionId, p);
                  setTabs((prev) => prev.filter((t) => t.path !== p));
                  if (activePath === p) setActivePath(null);
                  await refreshTreeAndDiff();
                }}
                onSearchContent={async (q) => {
                  if (!sessionId) return [];
                  return api.searchWorkspaceFiles(sessionId, q);
                }}
              />
            </aside>
            <div
              role="separator"
              aria-orientation="vertical"
              onMouseDown={(e) => startResize("explorer", e)}
              className="w-1 cursor-col-resize bg-transparent hover:bg-[var(--orion-accent)]/50 transition-colors shrink-0"
            />
          </>
        )}

        {/* Center Editor + Bottom Terminal */}
        <div className="flex-1 flex flex-col min-w-0 min-h-0 overflow-hidden">
          <div className="flex-1 flex flex-col min-h-0 overflow-hidden">
            <EditorTabs
              tabs={tabs}
              activePath={activePath}
              viewMode={editorMode}
              onSelectTab={(p) => setActivePath(p)}
              onCloseTab={(p) => {
                setTabs((prev) => {
                  const next = prev.filter((t) => t.path !== p);
                  if (activePath === p) {
                    setActivePath(next[next.length - 1]?.path ?? null);
                  }
                  return next;
                });
              }}
              onToggleViewMode={(m) => setEditorMode(m)}
            />
            <div className="flex-1 min-h-0">
              {editorMode === "diff" && activeTab ? (
                <DiffEditor
                  path={activeTab.path}
                  original={activeTab.savedContent}
                  modified={activeTab.content}
                  readOnly={effectiveReadOnly}
                  onRevertToSaved={() => {
                    setTabs((prev) =>
                      prev.map((t) =>
                        t.path === activeTab.path ? { ...t, content: t.savedContent } : t
                      )
                    );
                  }}
                />
              ) : (
                <CodeEditor
                  tab={activeTab}
                  readOnly={effectiveReadOnly}
                  saving={savingFile}
                  onChangeContent={(path, content) => {
                    setTabs((prev) =>
                      prev.map((t) => (t.path === path ? { ...t, content } : t))
                    );
                  }}
                  onSaveFile={saveTab}
                  onReloadFile={reloadTab}
                  onCursorChange={(line, col) => setCursorPos({ line, col })}
                  onSelectionChange={setSelection}
                />
              )}
            </div>
          </div>

          {showTerminal && (
            <>
              <div
                role="separator"
                aria-orientation="horizontal"
                onMouseDown={(e) => startResize("terminal", e)}
                className="h-1 cursor-row-resize bg-transparent hover:bg-[var(--orion-accent)]/50 transition-colors shrink-0"
              />
              <section style={{ height: `${terminalHeight}px` }} className="shrink-0 min-h-0">
                <IntegratedTerminal
                  workspaceId={sessionId}
                  runtimeStatus={runtimeStatus}
                  gitDiffText={gitDiff}
                  problems={problems}
                  verifications={verifications}
                  onRefreshDiff={() => void refreshTreeAndDiff()}
                  onTerminalStateChange={setTerminalMeta}
                  onCloseBottomPanel={() => setShowTerminal(false)}
                />
              </section>
            </>
          )}
        </div>

        {/* Right AI Agent Pane */}
        {showAgent && (
          <>
            <div
              role="separator"
              aria-orientation="vertical"
              onMouseDown={(e) => startResize("agent", e)}
              className="w-1 cursor-col-resize bg-transparent hover:bg-[var(--orion-accent)]/50 transition-colors shrink-0"
            />
            <aside style={{ width: `${agentWidth}px` }} className="shrink-0 h-full min-w-0">
              <AgentPanel
                messages={messages}
                sending={sendingAgent}
                error={agentError}
                activeModel={activeModel}
                providers={providers}
                activeRepo={activeRepo}
                branch={runtimeStatus?.branch || activeRepo?.default_branch}
                activeFilePath={activePath}
                activeFileContent={activeTab?.content}
                selection={selection}
                terminalTail={terminalMeta.recentOutput}
                gitDiff={gitDiff}
                latestErrorText={problems[problems.length - 1]?.message}
                onChangeModel={(m) => setActiveModel(m)}
                onSendMessage={(fullPrompt) => handleAgentTurn(fullPrompt)}
              />
            </aside>
          </>
        )}
      </div>

      {/* Honest Bottom Status Bar */}
      <footer className="flex h-[24px] shrink-0 items-center justify-between px-3 border-t border-[var(--orion-border)] bg-[var(--orion-surface)] text-[11px] text-[var(--orion-text-muted)]">
        <div className="flex items-center gap-3 min-w-0">
          <span className="font-mono truncate">
            {activeRepo ? `${activeRepo.full_name} @ ${runtimeStatus?.branch || activeRepo.default_branch || "main"}` : "No Repository Selected"}
          </span>
          <span
            className={`px-1.5 rounded text-[10px] ${
              runtimeStatus?.sandbox_status === "ready"
                ? "bg-emerald-500/15 text-emerald-400"
                : "bg-amber-500/15 text-amber-400"
            }`}
          >
            {runtimeStatus?.sandbox_status === "ready"
              ? `Sandbox Ready (${runtimeStatus.runtime_type})`
              : sourceReadOnlyFallback
                ? "Sandbox Uninitialized"
                : runtimeStatus?.sandbox_status || "Checking Sandbox"}
          </span>
          <span className="hidden sm:inline">{terminalMeta.status}</span>
          {modifiedCount > 0 && (
            <span className="text-amber-400 font-mono">{modifiedCount} modified</span>
          )}
        </div>

        <div className="flex items-center gap-3 shrink-0">
          <span className="hidden md:inline font-mono">
            Ln {cursorPos.line}, Col {cursorPos.col}
          </span>
          <span className="hidden md:inline">{activeLang}</span>
          <span className="font-mono truncate max-w-[180px]">
            {providers.some((p) => p.has_api_key) ? activeModel : "No Provider Configured"}
          </span>
        </div>
      </footer>

      {/* Quick Open Modal (Ctrl+P) */}
      {quickOpenVisible && (
        <div
          onClick={() => setQuickOpenVisible(false)}
          className="fixed inset-0 bg-black/50 flex items-start justify-center pt-16 z-50"
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="w-full max-w-md rounded-xl bg-[var(--orion-surface)] border border-[var(--orion-border-strong)] shadow-2xl overflow-hidden"
          >
            <div className="p-2.5 border-b border-[var(--orion-border)] flex items-center gap-2">
              <Search className="w-4 h-4 text-[var(--orion-text-muted)]" />
              <input
                autoFocus
                value={quickOpenQuery}
                onChange={(e) => setQuickOpenQuery(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Escape") setQuickOpenVisible(false);
                  if (e.key === "Enter" && filteredQuickOpen[0]) {
                    void openFile(filteredQuickOpen[0]);
                    setQuickOpenVisible(false);
                    setQuickOpenQuery("");
                  }
                }}
                placeholder="Open file by path..."
                className="flex-1 bg-transparent text-[13px] outline-none"
              />
            </div>
            <div className="max-h-72 overflow-y-auto py-1">
              {filteredQuickOpen.length === 0 ? (
                <div className="px-3 py-4 text-[12px] text-[var(--orion-text-muted)] text-center">
                  No matching files.
                </div>
              ) : (
                filteredQuickOpen.map((path) => (
                  <button
                    key={path}
                    type="button"
                    onClick={() => {
                      void openFile(path);
                      setQuickOpenVisible(false);
                      setQuickOpenQuery("");
                    }}
                    className="w-full px-3 py-2 text-left text-[12px] font-mono hover:bg-[var(--orion-surface-hover)] truncate"
                  >
                    {path}
                  </button>
                ))
              )}
            </div>
          </div>
        </div>
      )}

      {/* Command Palette (Ctrl+Shift+P) */}
      {commandPaletteVisible && (
        <div
          onClick={() => setCommandPaletteVisible(false)}
          className="fixed inset-0 bg-black/50 flex items-start justify-center pt-16 z-50"
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="w-full max-w-md rounded-xl bg-[var(--orion-surface)] border border-[var(--orion-border-strong)] shadow-2xl overflow-hidden"
          >
            <div className="p-2.5 border-b border-[var(--orion-border)] flex items-center gap-2">
              <Command className="w-4 h-4 text-[var(--orion-text-muted)]" />
              <input
                autoFocus
                value={commandQuery}
                onChange={(e) => setCommandQuery(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Escape") setCommandPaletteVisible(false);
                }}
                placeholder="Run IDE command..."
                className="flex-1 bg-transparent text-[13px] outline-none"
              />
            </div>
            <div className="max-h-72 overflow-y-auto py-1">
              {commands
                .filter((c) => c.label.toLowerCase().includes(commandQuery.trim().toLowerCase()))
                .map((cmd) => (
                  <button
                    key={cmd.id}
                    type="button"
                    onClick={() => {
                      cmd.run();
                      setCommandPaletteVisible(false);
                      setCommandQuery("");
                    }}
                    className="w-full px-3 py-2 text-left text-[12px] hover:bg-[var(--orion-surface-hover)]"
                  >
                    {cmd.label}
                  </button>
                ))}
            </div>
          </div>
        </div>
      )}

      {/* Unsaved Changes Repo Switch Guard */}
      {pendingRepoSwitch && (
        <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50 p-4">
          <div className="w-full max-w-md rounded-xl bg-[var(--orion-surface)] border border-[var(--orion-border-strong)] p-5 space-y-4 shadow-2xl">
            <h3 className="text-[14px] font-semibold">Unsaved Changes in Current Repository</h3>
            <p className="text-[12px] text-[var(--orion-text-muted)]">
              You have {dirtyTabs.length} unsaved file(s) before switching to{" "}
              <span className="font-mono text-[var(--orion-text)]">{pendingRepoSwitch.full_name}</span>.
            </p>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setPendingRepoSwitch(null)}
                className="px-3 py-1.5 rounded-lg text-[12px] bg-[var(--orion-bg)] border border-[var(--orion-border)]"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={() => void performRepoSwitch(pendingRepoSwitch)}
                className="px-3 py-1.5 rounded-lg text-[12px] bg-red-600 text-white hover:bg-red-500"
              >
                Discard & Switch
              </button>
              <button
                type="button"
                onClick={async () => {
                  for (const t of dirtyTabs) {
                    await saveTab(t.path, false);
                  }
                  await performRepoSwitch(pendingRepoSwitch);
                }}
                className="px-3 py-1.5 rounded-lg text-[12px] bg-[var(--orion-accent)] text-white"
              >
                Save All & Switch
              </button>
            </div>
          </div>
        </div>
      )}

      {loadingTree && tree.length === 0 && (
        <div className="sr-only" aria-live="polite">
          <Loader2 className="w-4 h-4" />
        </div>
      )}
    </div>
  );
}
