"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import {
  AlertTriangle,
  Command,
  GitBranch,
  Loader2,
  PanelBottom,
  PanelLeft,
  PanelRight,
  Play,
  Search,
} from "lucide-react";
import { api } from "../../lib/api-client";
import { getStoredActiveRepoId, setStoredActiveRepoId } from "../../lib/active-repo";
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
  type BottomPanelTabId,
  type DebugTraceItem,
  type DiagnosticProblem,
  IntegratedTerminal,
  type VerificationItem,
} from "./IntegratedTerminal";
import { type ExplorerSidebarTab, RepositoryExplorer } from "./RepositoryExplorer";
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

function flattenFilePaths(nodes: WorkspaceFileNode[], out: string[] = []): string[] {
  for (const n of nodes) {
    if (n.type === "file") {
      out.push(n.path);
    } else if (n.children) {
      flattenFilePaths(n.children, out);
    }
  }
  return out;
}

function computeDefaultExplorerWidth(vw: number): number {
  return Math.round(Math.min(310, Math.max(210, vw * 0.175)));
}

function computeDefaultAgentWidth(vw: number): number {
  return Math.round(Math.min(440, Math.max(270, vw * 0.255)));
}

function computeDefaultTerminalHeight(vh: number): number {
  return Math.round(Math.min(400, Math.max(180, (vh - 74) * 0.42)));
}

export function IDEWorkspaceShell({
  initialSessionId,
  viewMode = "work",
  onTabChange,
}: IDEWorkspaceShellProps) {
  const router = useRouter();

  // Session, Repository & Providers State
  const [sessionId, setSessionId] = useState<string | null>(initialSessionId || null);
  const [session, setSession] = useState<SessionSummary | null>(null);
  const [repositories, setRepositories] = useState<RepositorySummary[]>([]);
  const [activeRepo, setActiveRepo] = useState<RepositorySummary | null>(null);
  const [providers, setProviders] = useState<ProviderInfo[]>([]);
  const [activeModel, setActiveModel] = useState<string>("openrouter:anthropic/claude-3.5-sonnet");
  const [runtimeStatus, setRuntimeStatus] = useState<WorkspaceRuntimeStatus | null>(null);
  const [sourceReadOnlyFallback, setSourceReadOnlyFallback] = useState(false);

  // Explorer, Editor & Diff State
  const [tree, setTree] = useState<WorkspaceFileNode[]>([]);
  const [loadingTree, setLoadingTree] = useState(false);
  const [tabs, setTabs] = useState<OpenEditorTab[]>([]);
  const [activePath, setActivePath] = useState<string | null>(null);
  const [editorMode, setEditorMode] = useState<"code" | "diff">("code");
  const [gitDiff, setGitDiff] = useState("");
  const [savingFile, setSavingFile] = useState(false);
  const [cursorPos, setCursorPos] = useState<{ line: number; col: number }>({ line: 1, col: 1 });
  const [selection, setSelection] = useState<{
    path: string;
    startLine: number;
    endLine: number;
    text: string;
  } | null>(null);

  // Agent & Diagnostics State
  const [messages, setMessages] = useState<MessageRecord[]>([]);
  const [sendingAgent, setSendingAgent] = useState(false);
  const [agentError, setAgentError] = useState<string | null>(null);
  const [problems, setProblems] = useState<DiagnosticProblem[]>([]);
  const [verifications, setVerifications] = useState<VerificationItem[]>([]);
  const [outputLogs, setOutputLogs] = useState<string[]>([]);
  const [terminalMeta, setTerminalMeta] = useState<{
    status: string;
    activeCount: number;
    recentOutput: string;
  }>({
    status: "No Terminal",
    activeCount: 0,
    recentOutput: "",
  });

  // Panel visibility + persisted sizes
  const [activeSidebarView, setActiveSidebarView] = useState<ExplorerSidebarTab>("explorer");
  const [showExplorer, setShowExplorer] = useState(true);
  const [showTerminal, setShowTerminal] = useState(true);
  const [terminalMaximized, setTerminalMaximized] = useState(false);
  const [showAgent, setShowAgent] = useState(true);
  const [bottomPanelTab, setBottomPanelTab] = useState<BottomPanelTabId>("terminal");

  const [viewportWidth, setViewportWidth] = useState(() =>
    typeof window === "undefined" ? 1600 : window.innerWidth
  );
  const [viewportHeight, setViewportHeight] = useState(() =>
    typeof window === "undefined" ? 900 : window.innerHeight
  );

  const [explorerWidth, setExplorerWidth] = useState(() => {
    if (typeof window === "undefined") return 280;
    const saved = Number(localStorage.getItem("orion_ide_explorer_w"));
    return saved >= 190 && saved <= 440 ? saved : computeDefaultExplorerWidth(window.innerWidth);
  });
  const [agentWidth, setAgentWidth] = useState(() => {
    if (typeof window === "undefined") return 400;
    const saved = Number(localStorage.getItem("orion_ide_agent_w"));
    return saved >= 270 && saved <= 580 ? saved : computeDefaultAgentWidth(window.innerWidth);
  });
  const [terminalHeight, setTerminalHeight] = useState(() => {
    if (typeof window === "undefined") return 300;
    const saved = Number(localStorage.getItem("orion_ide_terminal_h"));
    return saved >= 160 && saved <= 540 ? saved : computeDefaultTerminalHeight(window.innerHeight);
  });

  // Modals: Quick Open, Command Palette, Unsaved Changes Repo Switch Guard
  const [quickOpenVisible, setQuickOpenVisible] = useState(false);
  const [quickOpenQuery, setQuickOpenQuery] = useState("");
  const [commandPaletteVisible, setCommandPaletteVisible] = useState(false);
  const [commandQuery, setCommandQuery] = useState("");
  const [pendingRepoSwitch, setPendingRepoSwitch] = useState<RepositorySummary | null>(null);
  const [statusNotice, setStatusNotice] = useState<string | null>(null);

  const repoCacheRef = useRef<Map<string, RepoCacheState>>(new Map());

  const appendLog = useCallback((line: string) => {
    const stamp = new Date().toLocaleTimeString([], { hour12: false });
    setOutputLogs((prev) => [...prev.slice(-199), `[${stamp}] ${line}`]);
  }, []);

  const focusBottomTab = useCallback((tab: BottomPanelTabId) => {
    setShowTerminal(true);
    setBottomPanelTab(tab);
  }, []);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const onResize = () => {
      setViewportWidth(window.innerWidth);
      setViewportHeight(window.innerHeight);
    };
    onResize();
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);

  const clampedExplorerWidth = useMemo(() => {
    const usable = Math.max(300, viewportWidth - 54);
    const cap = showAgent
      ? Math.max(190, Math.floor(usable * 0.23))
      : Math.max(200, Math.floor(usable * 0.34));
    return Math.min(explorerWidth, cap);
  }, [explorerWidth, viewportWidth, showAgent]);

  const clampedAgentWidth = useMemo(() => {
    const usable = Math.max(300, viewportWidth - 54);
    const cap = showExplorer
      ? Math.max(260, Math.floor(usable * 0.32))
      : Math.max(280, Math.floor(usable * 0.44));
    return Math.min(agentWidth, cap);
  }, [agentWidth, viewportWidth, showExplorer]);

  const clampedTerminalHeight = useMemo(() => {
    if (terminalMaximized) {
      return Math.max(260, viewportHeight - 170);
    }
    return Math.min(terminalHeight, Math.max(180, Math.floor((viewportHeight - 100) * 0.58)));
  }, [terminalHeight, terminalMaximized, viewportHeight]);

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

  const debugTraces = useMemo<DebugTraceItem[]>(() => {
    const out: DebugTraceItem[] = [];
    for (const m of messages) {
      const calls = Array.isArray(m.tool_call_json?.calls) ? m.tool_call_json.calls : [];
      calls.forEach((raw, idx) => {
        const call = raw as {
          tool?: string;
          status?: string;
          arguments?: { path?: string; command?: string };
        };
        out.push({
          id: `${m.id}-${idx}`,
          tool: call.tool || "tool",
          target: call.arguments?.path || call.arguments?.command || "session",
          status: call.status || "executed",
        });
      });
    }
    return out;
  }, [messages]);

  // Notify Sidebar to collapse the Chat conversation list while keeping ORION's 54px Navigation Rail
  useEffect(() => {
    window.dispatchEvent(new CustomEvent("orion:work-mode", { detail: { active: true } }));
    return () => {
      window.dispatchEvent(new CustomEvent("orion:work-mode", { detail: { active: false } }));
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
          const storedRepoId = getStoredActiveRepoId();
          const preferredRepo = storedRepoId ? repoList.find((r) => r.id === storedRepoId) : undefined;
          const preferredSession = preferredRepo
            ? sessions.find((s) => s.repo_id === preferredRepo.id)
            : sessions[0];
          if (preferredSession) {
            setSessionId(preferredSession.id);
          } else if (preferredRepo || repoList.length > 0) {
            const targetRepo = preferredRepo || repoList[0];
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
        appendLog(`Loaded session ${sid.slice(0, 8)} (${rtStatus?.repo_full_name || "workspace"})`);

        const matchedRepo = repositories.find((r) => r.id === sessData.repo_id) ?? null;
        if (matchedRepo) setActiveRepo(matchedRepo);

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
          appendLog(`Explorer tree ready (${fileTree.length} root entries)`);
        } catch (err) {
          setSourceReadOnlyFallback(true);
          const reason = err instanceof Error ? err.message : "Sandbox snapshot not initialized yet.";
          try {
            const sourceTree = await api.getSessionSourceTree(sid);
            setTree(sourceTree.files);
            setStatusNotice(`Read-only GitHub source (${sourceTree.files.length ? "prepare sandbox to edit" : "empty"}).`);
            appendLog(`Fallback GitHub source tree loaded (${sourceTree.files.length} root entries)`);
          } catch {
            setTree([]);
            setStatusNotice(reason);
            appendLog(`Explorer unavailable: ${reason}`);
          }
        }
      } catch (err) {
        const msg = err instanceof Error ? err.message : "Failed to load session workspace";
        setStatusNotice(msg);
        appendLog(msg);
      } finally {
        setLoadingTree(false);
      }
    },
    [repositories, appendLog]
  );

  useEffect(() => {
    if (sessionId) {
      const timer = window.setTimeout(() => {
        void loadWorkspaceData(sessionId);
      }, 0);
      return () => window.clearTimeout(timer);
    }
  }, [sessionId, loadWorkspaceData]);

  const resolvedActiveRepo = useMemo(() => {
    if (activeRepo) return activeRepo;
    if (session?.repo_id && repositories.length > 0) {
      return repositories.find((r) => r.id === session.repo_id) ?? null;
    }
    return null;
  }, [activeRepo, session, repositories]);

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
      setStatusNotice(null);
      appendLog("Refreshed workspace files and git diff");
    } catch {
      try {
        const src = await api.getSessionSourceTree(sessionId);
        setTree(src.files);
        setSourceReadOnlyFallback(true);
      } catch {
        // Keep current state
      }
    } finally {
      setLoadingTree(false);
    }
  }, [sessionId, appendLog]);

  const openFile = useCallback(
    async (path: string) => {
      if (!sessionId) return;
      const existing = tabs.find((t) => t.path === path);
      if (existing) {
        setActivePath(path);
        return;
      }
      try {
        const res = sourceReadOnlyFallback
          ? await api.getSessionSourceContent(sessionId, path)
          : await api.readWorkspaceFile(sessionId, path).catch(async (sandboxErr) => {
              if (session?.repo_id) {
                return api.getSessionSourceContent(sessionId, path);
              }
              throw sandboxErr;
            });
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
        const msg = err instanceof Error ? err.message : `Failed to open ${path}`;
        appendLog(`Error opening ${path}: ${msg}`);
        setProblems((prev) => [
          ...prev,
          { source: "Explorer", path, severity: "error", message: msg },
        ]);
      }
    },
    [sessionId, tabs, sourceReadOnlyFallback, session?.repo_id, appendLog]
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
      appendLog(`Reloaded ${path} from sandbox disk`);
    },
    [sessionId, appendLog]
  );

  const saveTab = useCallback(
    async (path: string, forceOverwrite = false) => {
      if (!sessionId || effectiveReadOnly) return;
      const target = tabs.find((t) => t.path === path);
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
        appendLog(`Saved ${target.path}`);
        await refreshTreeAndDiff();
      } catch (err) {
        const msg = err instanceof Error ? err.message : "Failed to save file";
        appendLog(`Save failed (${path}): ${msg}`);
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
    [sessionId, effectiveReadOnly, tabs, refreshTreeAndDiff, appendLog]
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

  const performRepoSwitch = useCallback(
    async (repo: RepositorySummary) => {
      if (resolvedActiveRepo) {
        repoCacheRef.current.set(resolvedActiveRepo.id, { tabs, activePath });
      }
      setPendingRepoSwitch(null);

      const cached = repoCacheRef.current.get(repo.id);
      if (cached) {
        setTabs(cached.tabs);
        setActivePath(cached.activePath);
      } else {
        setTabs([]);
        setActivePath(null);
      }

      setActiveRepo(repo);
      setStoredActiveRepoId(repo.id);
      const sessions = await api.listSessions(repo.workspace_id).catch(() => []);
      const existing = sessions.find((s) => s.repo_id === repo.id);
      const targetSession =
        existing ||
        (await api.createSession({
          workspace_id: repo.workspace_id,
          repo_id: repo.id,
          mode: "autonomous",
          model: activeModel,
          title: `${repo.full_name.split("/").pop() || repo.full_name} Workspace`,
        }));
      setSessionId(targetSession.id);
      appendLog(`Switched workspace repository to ${repo.full_name}`);
      if (!onTabChange) {
        router.push(`/workspace/${targetSession.id}`);
      }
    },
    [resolvedActiveRepo, tabs, activePath, activeModel, router, appendLog, onTabChange]
  );

  const handleSelectRepo = (repo: RepositorySummary) => {
    if (resolvedActiveRepo?.id === repo.id) return;
    if (dirtyTabs.length > 0) {
      setPendingRepoSwitch(repo);
      return;
    }
    void performRepoSwitch(repo);
  };

  const handleNewAgentSession = async () => {
    if (!resolvedActiveRepo && !session) return;
    try {
      const wsId = resolvedActiveRepo?.workspace_id || session?.workspace_id;
      if (!wsId) return;
      const created = await api.createSession({
        workspace_id: wsId,
        repo_id: resolvedActiveRepo?.id || session?.repo_id || undefined,
        mode: "autonomous",
        model: activeModel,
        title: `${resolvedActiveRepo ? resolvedActiveRepo.full_name.split("/").pop() : "ORION"} Agent`,
      });
      setSessionId(created.id);
      appendLog(`Started new agent session ${created.id.slice(0, 8)}`);
      if (!onTabChange) {
        router.push(`/workspace/${created.id}`);
      }
    } catch (err) {
      setAgentError(err instanceof Error ? err.message : "Failed to create new agent session");
    }
  };

  const handleAgentTurn = async (promptText: string) => {
    if (!sessionId) return;
    setSendingAgent(true);
    setAgentError(null);
    appendLog("Submitted engineering prompt to ORION Agent");
    try {
      const reply = await api.postMessage(sessionId, promptText, "user");
      const updatedMsgs = await api.listMessages(sessionId);
      setMessages(updatedMsgs);

      await refreshTreeAndDiff();
      const calls = Array.isArray(reply.tool_call_json?.calls) ? reply.tool_call_json.calls : [];
      for (const item of calls) {
        const call = item as { tool?: string; arguments?: { path?: string }; status?: string };
        const editedPath = call.arguments?.path;
        if (call.tool === "write_file" && editedPath && call.status === "ok") {
          const openTab = tabs.find((t) => t.path === editedPath);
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
      appendLog(`Agent error: ${msg}`);
      setProblems((prev) => [...prev, { source: "Agent", severity: "error", message: msg }]);
    } finally {
      setSendingAgent(false);
    }
  };

  const handleInitSandbox = async () => {
    if (!sessionId) return;
    setLoadingTree(true);
    appendLog("Preparing isolated repository sandbox snapshot...");
    try {
      await api.initWorkspaceRuntime(sessionId);
      await loadWorkspaceData(sessionId);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Failed to initialize sandbox";
      setStatusNotice(msg);
      appendLog(`Sandbox init failed: ${msg}`);
    } finally {
      setLoadingTree(false);
    }
  };

  const startResize = (axis: "explorer" | "agent" | "terminal", e: React.MouseEvent) => {
    e.preventDefault();
    const startX = e.clientX;
    const startY = e.clientY;
    const initialW = axis === "explorer" ? clampedExplorerWidth : clampedAgentWidth;
    const initialH = clampedTerminalHeight;

    const onMove = (ev: MouseEvent) => {
      if (axis === "explorer") {
        const next = Math.max(190, Math.min(440, initialW + (ev.clientX - startX)));
        setExplorerWidth(next);
        localStorage.setItem("orion_ide_explorer_w", String(next));
      } else if (axis === "agent") {
        const next = Math.max(270, Math.min(580, initialW - (ev.clientX - startX)));
        setAgentWidth(next);
        localStorage.setItem("orion_ide_agent_w", String(next));
      } else {
        setTerminalMaximized(false);
        const next = Math.max(160, Math.min(540, initialH - (ev.clientY - startY)));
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
      { id: "toggle-agent", label: "View: Toggle ORION Agent", run: () => setShowAgent((s) => !s) },
      { id: "quick-open", label: "File: Quick Open (Ctrl+P)", run: () => setQuickOpenVisible(true) },
      { id: "save-file", label: "File: Save Active File (Ctrl+S)", run: () => activePath && void saveTab(activePath) },
      { id: "refresh-tree", label: "Explorer: Refresh Files", run: () => void refreshTreeAndDiff() },
      { id: "prepare-sandbox", label: "Sandbox: Prepare Repository Snapshot", run: () => void handleInitSandbox() },
      { id: "open-settings", label: "Preferences: Open AI Provider Settings", run: () => router.push("/settings?section=models") },
    ],
    // eslint-disable-next-line react-hooks/exhaustive-deps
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

  const activeLang = activeTab ? formatLanguageLabel(detectMonacoLanguage(activeTab.path)) : "Plain Text";
  const branchLabel = runtimeStatus?.branch || resolvedActiveRepo?.default_branch || "main";
  const errorProblemsCount = problems.filter((p) => p.severity === "error").length;
  const warningProblemsCount = problems.filter((p) => p.severity !== "error").length;

  return (
    <div
      data-testid="ide-workspace-shell"
      className="flex flex-col h-full w-full max-w-full min-w-0 overflow-hidden bg-[var(--orion-bg)] text-[var(--orion-text)]"
    >
      {/* ORION Workspace Page Header (50px height matching Home, Repositories & Settings) */}
      <header className="flex h-[50px] w-full max-w-full min-w-0 shrink-0 items-center justify-between gap-3 px-3 border-b border-[var(--orion-border)] bg-[var(--orion-bg)]">
        <div className="flex items-center gap-2 min-w-0">
          <RepositorySelector
            repositories={repositories}
            activeRepo={resolvedActiveRepo}
            branch={branchLabel}
            activeFilePath={activePath}
            onSelectRepo={handleSelectRepo}
          />
          <button
            type="button"
            onClick={() => setQuickOpenVisible(true)}
            className="hidden md:flex items-center gap-2 h-[32px] px-2.5 rounded-lg bg-[var(--orion-surface)] border border-[var(--orion-border)] text-[11.5px] text-[var(--orion-text-secondary)] hover:text-[var(--orion-text)] hover:bg-[var(--orion-surface-hover)]"
          >
            <Search className="w-3.5 h-3.5" />
            <span>Quick Open</span>
            <kbd className="px-1 rounded bg-[var(--orion-bg)] border border-[var(--orion-border)] text-[10px] font-mono">Ctrl+P</kbd>
          </button>
        </div>

        <div className="shrink-0">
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
        </div>

        <div className="flex items-center gap-1 shrink-0">
          <button
            type="button"
            onClick={() => setCommandPaletteVisible(true)}
            title="Command Palette (Ctrl+Shift+P)"
            className="p-1.5 rounded-lg text-[var(--orion-text-secondary)] hover:bg-[var(--orion-surface-hover)] hover:text-[var(--orion-text)]"
          >
            <Command className="w-4 h-4" />
          </button>
          <button
            type="button"
            onClick={() => setShowExplorer((s) => !s)}
            title="Toggle Explorer (Ctrl+B)"
            className={`p-1.5 rounded-lg ${
              showExplorer
                ? "bg-[var(--orion-surface-selected)] text-[var(--orion-text)]"
                : "text-[var(--orion-text-secondary)] hover:bg-[var(--orion-surface-hover)]"
            }`}
          >
            <PanelLeft className="w-4 h-4" />
          </button>
          <button
            type="button"
            onClick={() => setShowTerminal((s) => !s)}
            title="Toggle Terminal (Ctrl+`)"
            className={`p-1.5 rounded-lg ${
              showTerminal
                ? "bg-[var(--orion-surface-selected)] text-[var(--orion-text)]"
                : "text-[var(--orion-text-secondary)] hover:bg-[var(--orion-surface-hover)]"
            }`}
          >
            <PanelBottom className="w-4 h-4" />
          </button>
          <button
            type="button"
            onClick={() => setShowAgent((s) => !s)}
            title="Toggle ORION Agent"
            className={`p-1.5 rounded-lg ${
              showAgent
                ? "bg-[var(--orion-accent-dim)] text-[var(--orion-accent)]"
                : "text-[var(--orion-text-secondary)] hover:bg-[var(--orion-surface-hover)]"
            }`}
          >
            <PanelRight className="w-4 h-4" />
          </button>
        </div>
      </header>

      {/* Optional Compact Sandbox Notice Strip */}
      {(sourceReadOnlyFallback || statusNotice) && (
        <div className="flex w-full max-w-full min-w-0 items-center justify-between gap-3 px-3 py-1 bg-[#D4A557]/10 border-b border-[#D4A557]/25 text-[11.5px] text-[#D4A557] shrink-0 overflow-hidden">
          <div className="flex items-center gap-2 min-w-0 flex-1">
            <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
            <span className="truncate">
              {statusNotice || "Repository sandbox snapshot not initialized yet."}
            </span>
          </div>
          {sourceReadOnlyFallback && sessionId && (
            <button
              type="button"
              onClick={() => void handleInitSandbox()}
              className="flex items-center gap-1 px-2.5 py-0.5 rounded-md bg-[var(--orion-accent)] text-white text-[11px] font-medium shrink-0 hover:opacity-90"
            >
              <Play className="w-3 h-3" />
              <span>Prepare Sandbox</span>
            </button>
          )}
        </div>
      )}

      {/* Main 3-Pane IDE Workbench (positioned seamlessly beside ORION's 54px Navigation Rail) */}
      <div className="flex-1 flex w-full max-w-full min-w-0 min-h-0 overflow-hidden bg-[var(--orion-bg)]">
        {/* Left Explorer Pane */}
        {showExplorer && (
          <>
            <aside
              style={{ width: `${clampedExplorerWidth}px` }}
              className="shrink-0 h-full min-w-0 overflow-hidden"
            >
              <RepositoryExplorer
                activeView={activeSidebarView}
                onChangeView={setActiveSidebarView}
                repoName={resolvedActiveRepo?.full_name || runtimeStatus?.repo_full_name}
                branch={branchLabel}
                tree={tree}
                activePath={activePath}
                activeTabContent={activeTab?.content}
                readOnly={effectiveReadOnly}
                sourceReadOnly={sourceReadOnlyFallback}
                loading={loadingTree}
                runtimeStatus={runtimeStatus}
                problems={problems}
                verifications={verifications}
                providers={providers}
                outputLogs={outputLogs}
                onInitSandbox={sessionId ? () => void handleInitSandbox() : undefined}
                onOpenGitDiff={() => focusBottomTab("diff")}
                onOpenSettings={(sec) => router.push(sec ? `/settings?section=${sec}` : "/settings")}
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
              className="w-[3px] cursor-col-resize bg-transparent hover:bg-[var(--orion-accent)]/60 transition-colors shrink-0"
            />
          </>
        )}

        {/* Center Editor + Integrated Bottom Panel */}
        <div className="flex-1 flex flex-col min-w-0 min-h-0 overflow-hidden bg-[var(--orion-bg)]">
          {!terminalMaximized && (
            <div className="flex-1 flex flex-col min-h-0 overflow-hidden">
              <EditorTabs
                tabs={tabs}
                activePath={activePath}
                viewMode={editorMode}
                readOnly={effectiveReadOnly}
                saving={savingFile}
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
                onSaveFile={(p) => void saveTab(p, false)}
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
                    onQuickOpen={() => setQuickOpenVisible(true)}
                    onOpenCommandPalette={() => setCommandPaletteVisible(true)}
                  />
                )}
              </div>
            </div>
          )}

          {showTerminal && !terminalMaximized && (
            <div
              role="separator"
              aria-orientation="horizontal"
              onMouseDown={(e) => startResize("terminal", e)}
              className="h-[3px] cursor-row-resize bg-transparent hover:bg-[var(--orion-accent)]/60 transition-colors shrink-0"
            />
          )}

          <section
            style={
              showTerminal
                ? terminalMaximized
                  ? { flex: "1 1 0%" }
                  : { height: `${clampedTerminalHeight}px` }
                : undefined
            }
            className={
              showTerminal
                ? "w-full min-w-0 shrink-0 min-h-0 overflow-hidden"
                : "hidden"
            }
          >
            <IntegratedTerminal
              workspaceId={sessionId}
              runtimeStatus={runtimeStatus}
              gitDiffText={gitDiff}
              problems={problems}
              verifications={verifications}
              outputLogs={outputLogs}
              debugTraces={debugTraces}
              activeTab={bottomPanelTab}
              onChangeTab={setBottomPanelTab}
              maximized={terminalMaximized}
              onToggleMaximize={() => setTerminalMaximized((m) => !m)}
              onRefreshDiff={() => void refreshTreeAndDiff()}
              onTerminalStateChange={setTerminalMeta}
              onCloseBottomPanel={() => {
                setTerminalMaximized(false);
                setShowTerminal(false);
              }}
            />
          </section>
        </div>

        {/* Right ORION Agent Panel */}
        {showAgent && (
          <>
            <div
              role="separator"
              aria-orientation="vertical"
              onMouseDown={(e) => startResize("agent", e)}
              className="w-[3px] cursor-col-resize bg-transparent hover:bg-[var(--orion-accent)]/60 transition-colors shrink-0"
            />
            <aside
              style={{ width: `${clampedAgentWidth}px` }}
              className="shrink-0 h-full min-w-0 overflow-hidden"
            >
              <AgentPanel
                messages={messages}
                sending={sendingAgent}
                error={agentError}
                activeModel={activeModel}
                providers={providers}
                activeRepo={resolvedActiveRepo}
                branch={branchLabel}
                activeFilePath={activePath}
                activeFileContent={activeTab?.content}
                selection={selection}
                terminalTail={terminalMeta.recentOutput}
                gitDiff={gitDiff}
                latestErrorText={problems[problems.length - 1]?.message}
                onChangeModel={(m) => setActiveModel(m)}
                onSendMessage={(fullPrompt) => handleAgentTurn(fullPrompt)}
                onSelectFile={(p) => void openFile(p)}
                onOpenSettings={() => router.push("/settings?section=models")}
                onNewChat={() => void handleNewAgentSession()}
                onClose={() => setShowAgent(false)}
              />
            </aside>
          </>
        )}
      </div>

      {/* Bottom Status Bar */}
      <footer className="flex h-[24px] w-full max-w-full min-w-0 shrink-0 items-center justify-between px-3 border-t border-[var(--orion-border)] bg-[var(--orion-sidebar)] text-[11px] text-[var(--orion-text-secondary)] select-none overflow-hidden">
        <div className="flex items-center gap-3 min-w-0">
          <button
            type="button"
            onClick={() => {
              setActiveSidebarView("source-control");
              setShowExplorer(true);
            }}
            className="inline-flex items-center gap-1 hover:text-[var(--orion-text)] min-w-0"
          >
            <GitBranch className="w-3 h-3 text-[var(--orion-accent)] shrink-0" />
            <span className="truncate font-mono">
              {resolvedActiveRepo ? `${resolvedActiveRepo.full_name} (${branchLabel})` : branchLabel}
            </span>
          </button>

          <button
            type="button"
            onClick={() => focusBottomTab("problems")}
            className="inline-flex items-center gap-1 hover:text-[var(--orion-text)] shrink-0"
            title="View Problems"
          >
            <AlertTriangle
              className={`w-3 h-3 ${
                errorProblemsCount > 0 ? "text-[#D96B6B]" : warningProblemsCount > 0 ? "text-[#D4A557]" : ""
              }`}
            />
            <span>{problems.length}</span>
          </button>

          <span
            className={`inline-flex items-center gap-1 shrink-0 ${
              runtimeStatus?.sandbox_status === "ready" ? "text-[#4CAF74]" : "text-[#D4A557]"
            }`}
          >
            <span
              className={`w-1.5 h-1.5 rounded-full ${
                runtimeStatus?.sandbox_status === "ready" ? "bg-[#4CAF74]" : "bg-[#D4A557]"
              }`}
            />
            <span>
              {runtimeStatus?.sandbox_status === "ready"
                ? `Sandbox Ready (${runtimeStatus.runtime_type})`
                : sourceReadOnlyFallback
                  ? "Read-Only Source"
                  : runtimeStatus?.sandbox_status || "Checking Sandbox"}
            </span>
          </span>

          <span className="hidden lg:inline">{terminalMeta.status}</span>
          {modifiedCount > 0 && (
            <span className="text-[#D4A557] font-mono">{modifiedCount} modified</span>
          )}
        </div>

        <div className="flex items-center gap-3 shrink-0">
          <span className="hidden md:inline font-mono">
            Ln {cursorPos.line}, Col {cursorPos.col}
          </span>
          <span className="hidden lg:inline">Spaces: 2</span>
          <span className="hidden lg:inline">UTF-8</span>
          <span className="hidden md:inline text-[var(--orion-text)]">{activeLang}</span>
          <span className="font-mono truncate max-w-[170px] text-[var(--orion-text)]">
            {providers.some((p) => p.has_api_key) ? activeModel.split(":").pop() : "No Provider"}
          </span>
        </div>
      </footer>

      {/* Quick Open Modal (Ctrl+P) */}
      {quickOpenVisible && (
        <div
          onClick={() => setQuickOpenVisible(false)}
          className="fixed inset-0 bg-black/50 flex items-start justify-center pt-12 z-50"
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="w-full max-w-lg rounded-xl bg-[var(--orion-surface)] border border-[var(--orion-border-strong)] shadow-2xl overflow-hidden"
          >
            <div className="p-2.5 border-b border-[var(--orion-border)] flex items-center gap-2">
              <Search className="w-3.5 h-3.5 text-[var(--orion-text-secondary)]" />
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
                placeholder="Search files by name..."
                className="flex-1 bg-transparent text-[13px] text-[var(--orion-text)] outline-none placeholder:text-[var(--orion-text-subtle)]"
              />
            </div>
            <div className="max-h-72 overflow-y-auto py-1">
              {filteredQuickOpen.length === 0 ? (
                <div className="px-3 py-4 text-[12px] text-[var(--orion-text-secondary)] text-center">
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
                    className="w-full px-3 py-1.5 text-left text-[12px] font-mono text-[var(--orion-text)] hover:bg-[var(--orion-surface-hover)] truncate"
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
          className="fixed inset-0 bg-black/50 flex items-start justify-center pt-12 z-50"
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="w-full max-w-lg rounded-xl bg-[var(--orion-surface)] border border-[var(--orion-border-strong)] shadow-2xl overflow-hidden"
          >
            <div className="p-2.5 border-b border-[var(--orion-border)] flex items-center gap-2">
              <Command className="w-3.5 h-3.5 text-[var(--orion-text-secondary)]" />
              <input
                autoFocus
                value={commandQuery}
                onChange={(e) => setCommandQuery(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Escape") setCommandPaletteVisible(false);
                }}
                placeholder="Type a command..."
                className="flex-1 bg-transparent text-[13px] text-[var(--orion-text)] outline-none placeholder:text-[var(--orion-text-subtle)]"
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
                    className="w-full px-3 py-1.5 text-left text-[12px] text-[var(--orion-text)] hover:bg-[var(--orion-surface-hover)]"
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
            <h3 className="text-[14px] font-semibold text-[var(--orion-text)]">
              Unsaved Changes in Current Repository
            </h3>
            <p className="text-[12.5px] text-[var(--orion-text-secondary)]">
              You have {dirtyTabs.length} unsaved file(s) before switching to{" "}
              <span className="font-mono text-[var(--orion-text)]">{pendingRepoSwitch.full_name}</span>.
            </p>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setPendingRepoSwitch(null)}
                className="px-3 py-1.5 rounded-lg text-[12px] bg-[var(--orion-bg)] border border-[var(--orion-border)] text-[var(--orion-text)]"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={() => void performRepoSwitch(pendingRepoSwitch)}
                className="px-3 py-1.5 rounded-lg text-[12px] bg-[#D96B6B] text-white"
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
        <div className="fixed bottom-8 left-1/2 -translate-x-1/2 flex items-center gap-2 px-3 py-1.5 rounded-lg bg-[var(--orion-surface)] border border-[var(--orion-border-strong)] text-[12px] text-[var(--orion-text)] shadow-lg z-40">
          <Loader2 className="w-3.5 h-3.5 animate-spin text-[var(--orion-accent)]" />
          <span>Synchronizing workspace snapshot...</span>
        </div>
      )}
    </div>
  );
}
