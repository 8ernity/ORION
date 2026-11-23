"use client";

import React, { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import {
  ChevronDown,
  ChevronRight,
  Cpu,
  FileCode,
  Folder,
  FolderOpen,
  GitBranch,
  Loader2,
  RefreshCw,
  Save,
  Send,
  X,
} from "lucide-react";
import { api } from "../../lib/api-client";
import {
  ExecCommandResult,
  MessageRecord,
  SessionSummary,
  WorkspaceFileNode,
} from "../../types/contracts";
import { PageHeader } from "../layout/PageHeader";
import { ChatWorkSwitcher } from "../chat/ChatWorkSwitcher";
import { ConversationMessage } from "../chat/ConversationMessage";

interface OpenTab {
  path: string;
  name: string;
  content: string;
  originalContent: string;
}

export function WorkspaceView({
  initialSessionId,
  viewMode = "work",
  onTabChange,
}: {
  initialSessionId?: string;
  viewMode?: "chat" | "work";
  onTabChange?: (tab: "chat" | "work") => void;
}) {
  const router = useRouter();
  const [session, setSession] = useState<SessionSummary | null>(null);
  const [sourceError, setSourceError] = useState<string | null>(null);
  const [repositoryName, setRepositoryName] = useState("");
  const [sessionId, setSessionId] = useState<string | null>(initialSessionId || null);
  const [messages, setMessages] = useState<MessageRecord[]>([]);

  // Synchronize internal sessionId when initialSessionId prop changes
  useEffect(() => {
    if (initialSessionId && initialSessionId !== sessionId) {
      setSessionId(initialSessionId);
    }
  }, [initialSessionId, sessionId]);

  // Listen for global session selection events from the sidebar
  useEffect(() => {
    const handleSessionSelected = (e: Event) => {
      const custom = e as CustomEvent<{ sessionId: string }>;
      if (custom.detail?.sessionId && custom.detail.sessionId !== sessionId) {
        setSessionId(custom.detail.sessionId);
      }
    };
    if (typeof window !== "undefined") {
      window.addEventListener("orion:session-selected", handleSessionSelected);
    }
    return () => {
      if (typeof window !== "undefined") {
        window.removeEventListener("orion:session-selected", handleSessionSelected);
      }
    };
  }, [sessionId]);
  const [chatInput, setChatInput] = useState("");
  const [sendingMessage, setSendingMessage] = useState(false);

  // Files & Editor state
  const [fileTree, setFileTree] = useState<WorkspaceFileNode[]>([]);
  const [expandedFolders, setExpandedFolders] = useState<Record<string, boolean>>({ "": true });
  const [openTabs, setOpenTabs] = useState<OpenTab[]>([]);
  const [activeTabPath, setActiveTabPath] = useState<string | null>(null);
  const [savingFile, setSavingFile] = useState(false);
  const [gitDiff, setGitDiff] = useState<string>("");

  // Bottom Panel state
  const [activeConsoleTab, setActiveConsoleTab] = useState<"terminal" | "tests" | "git" | "logs">("terminal");
  const [terminalInput, setTerminalInput] = useState("");
  const [terminalHistory, setTerminalHistory] = useState<
    Array<{ command: string; result: ExecCommandResult; executedAt: string }>
  >([]);
  const [runningCommand, setRunningCommand] = useState(false);

  // Resizable panel geometry
  const [chatWidthPct, setChatWidthPct] = useState(36);
  const [consoleHeight, setConsoleHeight] = useState(220);
  const [draggingSplit, setDraggingSplit] = useState<"chat" | "console" | null>(null);

  const splitContainerRef = useRef<HTMLDivElement>(null);
  const rightPaneRef = useRef<HTMLDivElement>(null);
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const terminalEndRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      try {
        const savedChat = Number(localStorage.getItem("orion_work_chat_width_pct"));
        if (Number.isFinite(savedChat) && savedChat >= 26 && savedChat <= 54) {
          setChatWidthPct(savedChat);
        }
        const savedConsole = Number(localStorage.getItem("orion_work_console_height"));
        if (Number.isFinite(savedConsole) && savedConsole >= 140 && savedConsole <= 420) {
          setConsoleHeight(savedConsole);
        }
      } catch {
        // Ignore storage restrictions
      }
    }, 0);
    return () => window.clearTimeout(timer);
  }, []);

  useEffect(() => {
    if (!draggingSplit) return;
    const handleMove = (e: MouseEvent) => {
      if (draggingSplit === "chat" && splitContainerRef.current) {
        const rect = splitContainerRef.current.getBoundingClientRect();
        if (rect.width > 0) {
          const pct = Math.min(54, Math.max(26, ((e.clientX - rect.left) / rect.width) * 100));
          const rounded = Math.round(pct * 10) / 10;
          setChatWidthPct(rounded);
          try {
            localStorage.setItem("orion_work_chat_width_pct", String(rounded));
          } catch {
            // Ignore
          }
        }
      } else if (draggingSplit === "console" && rightPaneRef.current) {
        const rect = rightPaneRef.current.getBoundingClientRect();
        const nextH = Math.min(420, Math.max(140, Math.round(rect.bottom - e.clientY)));
        setConsoleHeight(nextH);
        try {
          localStorage.setItem("orion_work_console_height", String(nextH));
        } catch {
          // Ignore
        }
      }
    };
    const handleUp = () => setDraggingSplit(null);
    window.addEventListener("mousemove", handleMove);
    window.addEventListener("mouseup", handleUp);
    return () => {
      window.removeEventListener("mousemove", handleMove);
      window.removeEventListener("mouseup", handleUp);
    };
  }, [draggingSplit]);

  // Only real terminal executions that look like verification commands are shown
  // as checks; nothing is synthesized or pre-marked as passing.
  const checkRuns = terminalHistory.filter((entry) =>
    /\b(pytest|ruff|mypy|tsc|unittest|go test|cargo test|npm (run )?(test|build|typecheck))\b/i.test(
      entry.command
    )
  );

  // 1. Initialize or load session
  useEffect(() => {
    let cancelled = false;
    async function init() {
      try {
        setSourceError(null);
        setSession(null);
        setMessages([]);
        setFileTree([]);
        setOpenTabs([]);
        setActiveTabPath(null);
        setTerminalHistory([]);
        let currentId = sessionId;
        if (!currentId) {
          const sessions = await api.listSessions();
          if (sessions.length > 0) {
            currentId = sessions[0].id;
          } else {
            const newS = await api.createSession({
              title: "Interactive Coding Workspace",
              mode: "autonomous",
            });
            currentId = newS.id;
          }
          setSessionId(currentId);
        }

        if (currentId) {
          const s = await api.getSession(currentId);
          if (cancelled) return;
          setSession(s);
          const repositories = await api.listRepos();
          if (cancelled) return;
          setRepositoryName(repositories.find((repo) => repo.id === s.repo_id)?.full_name || s.repo_id || "No repository");
          const [msgs, files, diffData] = await Promise.all([
            api.listMessages(currentId), api.getWorkspaceFiles(currentId), api.getWorkspaceDiff(currentId),
          ]);
          if (cancelled) return;
          setMessages(msgs);
          setFileTree(files);
          setGitDiff(diffData.diff || "");
        }
      } catch (err) {
        if (!cancelled) setSourceError(err instanceof Error ? err.message : "Unable to load repository source");
      }
    }
    init();
    return () => { cancelled = true; };
  }, [sessionId]);

  const loadWorkspaceData = async (id: string) => {
    try {
      const [msgs, files, diffData] = await Promise.all([
        api.listMessages(id),
        api.getWorkspaceFiles(id),
        api.getWorkspaceDiff(id),
      ]);
      setMessages(msgs);
      setFileTree(files);
      setGitDiff(diffData.diff || "");

      // If README.md exists, open it as default tab
      if (files.length > 0 && openTabs.length === 0) {
        const readme = files.find((f) => f.name.toLowerCase().includes("readme"));
        if (readme && readme.type === "file") {
          handleOpenFile(readme.path);
        }
      }
    } catch (err) {
      setSourceError(err instanceof Error ? err.message : "Unable to load repository source");
    }
  };

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  useEffect(() => {
    terminalEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [terminalHistory]);

  // Open file in editor
  const handleOpenFile = async (path: string) => {
    const existing = openTabs.find((t) => t.path === path);
    if (existing) {
      setActiveTabPath(path);
      return;
    }
    try {
      if (!sessionId) return;
      const fileData = await api.readWorkspaceFile(sessionId, path);
      const newTab: OpenTab = {
        path,
        name: path.split("/").pop() || path,
        content: fileData.content,
        originalContent: fileData.content,
      };
      setOpenTabs((prev) => [...prev, newTab]);
      setActiveTabPath(path);
    } catch (err) {
      setSourceError(err instanceof Error ? err.message : "Unable to read source file");
    }
  };

  const handleCloseTab = (e: React.MouseEvent, path: string) => {
    e.stopPropagation();
    const nextTabs = openTabs.filter((t) => t.path !== path);
    setOpenTabs(nextTabs);
    if (activeTabPath === path) {
      setActiveTabPath(nextTabs.length > 0 ? nextTabs[nextTabs.length - 1].path : null);
    }
  };

  const handleEditorChange = (newContent: string) => {
    setOpenTabs((prev) =>
      prev.map((t) => (t.path === activeTabPath ? { ...t, content: newContent } : t))
    );
  };

  const handleSaveFile = async () => {
    const currentTab = openTabs.find((t) => t.path === activeTabPath);
    if (!currentTab || !sessionId || savingFile) return;

    try {
      setSavingFile(true);
      await api.saveWorkspaceFile(sessionId, currentTab.path, currentTab.content);
      setOpenTabs((prev) =>
        prev.map((t) =>
          t.path === activeTabPath ? { ...t, originalContent: currentTab.content } : t
        )
      );
      // Refresh diff and files
      const [diffData, files] = await Promise.all([
        api.getWorkspaceDiff(sessionId),
        api.getWorkspaceFiles(sessionId),
      ]);
      setGitDiff(diffData.diff || "");
      setFileTree(files);
    } catch (err) {
      console.error("Save failed:", err);
    } finally {
      setSavingFile(false);
    }
  };

  // Execute terminal command in sandbox
  const handleExecTerminal = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    if (!terminalInput.trim() || !sessionId || runningCommand) return;

    const cmd = terminalInput.trim();
    setTerminalInput("");
    setRunningCommand(true);

    try {
      const res = await api.execWorkspaceTerminal(sessionId, cmd);
      setTerminalHistory((prev) => [
        ...prev,
        { command: cmd, result: res, executedAt: new Date().toISOString() },
      ]);
      // Refresh diff if git or edit command
      if (cmd.startsWith("git") || cmd.startsWith("pytest")) {
        const diffData = await api.getWorkspaceDiff(sessionId).catch(() => ({ diff: "" }));
        setGitDiff(diffData.diff || "");
      }
    } catch (err: unknown) {
      setTerminalHistory((prev) => [
        ...prev,
        {
          command: cmd,
          result: { exit_code: -1, stdout: "", stderr: String(err), duration_ms: 0 },
          executedAt: new Date().toISOString(),
        },
      ]);
    } finally {
      setRunningCommand(false);
    }
  };

  // Post chat message to agent
  const handleSendMessage = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    if (!chatInput.trim() || !sessionId || sendingMessage) return;

    const content = chatInput.trim();
    setChatInput("");
    setSendingMessage(true);

    // Optimistically add user message
    const tempUserMsg: MessageRecord = {
      id: "temp-" + Date.now(),
      session_id: sessionId,
      role: "user",
      content,
      created_at: new Date().toISOString(),
    };
    setMessages((prev) => [...prev, tempUserMsg]);

    try {
      const assistantMsg = await api.postMessage(sessionId, content);
      setMessages((prev) => [...prev.filter((m) => m.id !== tempUserMsg.id), tempUserMsg, assistantMsg]);
      // Update file tree & diff if tool modified workspace
      const [files, diffData] = await Promise.all([
        api.getWorkspaceFiles(sessionId).catch(() => []),
        api.getWorkspaceDiff(sessionId).catch(() => ({ diff: "" })),
      ]);
      setFileTree(files);
      setGitDiff(diffData.diff || "");
    } catch (err) {
      console.error("Send message error:", err);
    } finally {
      setSendingMessage(false);
    }
  };

  const activeTab = openTabs.find((t) => t.path === activeTabPath);
  const isDirty = activeTab ? activeTab.content !== activeTab.originalContent : false;

  const toggleFolder = (path: string) => {
    setExpandedFolders((prev) => ({ ...prev, [path]: !prev[path] }));
  };

  const renderFileTree = (nodes: WorkspaceFileNode[]) => {
    return (
      <div className="space-y-0.5 text-xs">
        {nodes.map((node) => {
          if (node.type === "directory") {
            const isExpanded = !!expandedFolders[node.path];
            return (
              <div key={node.path}>
                <div
                  onClick={() => toggleFolder(node.path)}
                  className="flex items-center gap-1.5 px-2 py-1 rounded hover:bg-[#202026] text-zinc-300 cursor-pointer select-none"
                >
                  {isExpanded ? (
                    <ChevronDown className="h-3 w-3 text-zinc-500" />
                  ) : (
                    <ChevronRight className="h-3 w-3 text-zinc-500" />
                  )}
                  {isExpanded ? (
                    <FolderOpen className="h-3.5 w-3.5 text-[#F5F5F5]" />
                  ) : (
                    <Folder className="h-3.5 w-3.5 text-[#949494]" />
                  )}
                  <span className="font-mono text-xs">{node.name}</span>
                </div>
                {isExpanded && node.children && (
                  <div className="pl-3 border-l border-[#303030] ml-2">
                    {renderFileTree(node.children)}
                  </div>
                )}
              </div>
            );
          } else {
            const isActive = activeTabPath === node.path;
            return (
              <div
                key={node.path}
                onClick={() => handleOpenFile(node.path)}
                className={`flex items-center justify-between px-2 py-1 rounded text-xs font-mono cursor-pointer transition select-none ${
                  isActive
                    ? "bg-[#383838] text-[#F5F5F5] font-medium"
                    : "text-[#949494] hover:bg-[#2D2D2D] hover:text-[#F5F5F5]"
                }`}
              >
                <div className="flex items-center gap-1.5 truncate">
                  <FileCode className="h-3.5 w-3.5 text-[#949494] shrink-0" />
                  <span className="truncate">{node.name}</span>
                </div>
                {node.modified && (
                  <span className="h-1.5 w-1.5 rounded-full bg-[#D4A557] shrink-0" />
                )}
              </div>
            );
          }
        })}
      </div>
    );
  };

  return (
    <div
      className={`flex-1 flex flex-col h-full overflow-hidden ${draggingSplit ? "select-none" : ""}`}
      style={{ backgroundColor: "var(--orion-bg)", color: "var(--orion-text)" }}
    >
      {/* 1. Top Navigation & Status Bar */}
      <PageHeader
        title={session?.title || "Engineering Workspace"}
        leftExtra={
          <div className="flex items-center gap-2">
            {repositoryName && (
              <div
                className="hidden sm:flex items-center gap-1.5 px-2 py-0.5 rounded-md border text-[11px] whitespace-nowrap"
                style={{
                  backgroundColor: "var(--orion-input)",
                  borderColor: "var(--orion-border)",
                  color: "var(--orion-text-secondary)",
                }}
              >
                <GitBranch className="h-3 w-3 shrink-0" />
                <span className="font-mono truncate max-w-[160px]" title={session?.pinned_commit_sha || undefined}>
                  {repositoryName}{session?.pinned_commit_sha ? ` @ ${session.pinned_commit_sha.slice(0, 12)}` : ""}
                </span>
              </div>
            )}
            <div
              className="hidden md:flex items-center gap-1.5 px-2 py-0.5 rounded-md border text-[11px] whitespace-nowrap"
              style={{
                backgroundColor: "var(--orion-input)",
                borderColor: "var(--orion-border)",
                color: "var(--orion-text-secondary)",
              }}
            >
              <Cpu className="h-3 w-3 shrink-0" />
              <span className="font-mono truncate max-w-[140px]" title={session?.model || undefined}>
                {session?.model || "gemini:gemini-2.0-flash"}
              </span>
            </div>
          </div>
        }
        center={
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
        }
        actions={
          <>
            <button
              onClick={() => sessionId && loadWorkspaceData(sessionId)}
              className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border text-xs font-medium transition hover:opacity-90"
              style={{
                backgroundColor: "var(--orion-input)",
                borderColor: "var(--orion-border)",
                color: "var(--orion-text)",
              }}
              title="Sync Workspace & Diff"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">Sync</span>
            </button>
            <button
              onClick={() => router.push("/mission-control")}
              className="px-2.5 py-1.5 rounded-lg border text-xs font-medium transition hover:opacity-90"
              style={{
                backgroundColor: "var(--orion-surface-hover)",
                borderColor: "var(--orion-border-strong)",
                color: "var(--orion-text)",
              }}
            >
              Mission Control
            </button>
          </>
        }
      />
      {sourceError && (
        <div role="alert" className="border-b border-amber-700 bg-amber-950 px-4 py-2 text-sm text-amber-100">
          {sourceError}
        </div>
      )}

      {/* 2. Main Workspace Split (Left: Agent Chat, Right: Editor + Console) */}
      <div ref={splitContainerRef} className="flex-1 flex min-h-0 overflow-hidden">
        {/* LEFT PANEL: Agent Conversation */}
        <div
          className="border-r flex flex-col shrink-0 min-w-[260px]"
          style={{
            width: `${chatWidthPct}%`,
            backgroundColor: "var(--orion-surface)",
            borderColor: "var(--orion-border)",
          }}
        >
          <div
            className="px-3.5 py-2 border-b flex items-center justify-between"
            style={{
              backgroundColor: "var(--orion-surface)",
              borderColor: "var(--orion-border)",
            }}
          >
            <span className="text-xs font-semibold" style={{ color: "var(--orion-text)" }}>
              Agent Conversation
            </span>
            <span
              className="text-[11px] font-mono px-2 py-0.5 rounded border"
              style={{
                backgroundColor: "var(--orion-input)",
                borderColor: "var(--orion-border)",
                color: "var(--orion-text-secondary)",
              }}
            >
              {session?.mode || "autonomous"}
            </span>
          </div>

          {/* Messages Timeline */}
          <div className="flex-1 overflow-y-auto px-4 py-4 space-y-5">
            {messages.length === 0 ? (
              <div className="text-center py-12 text-xs" style={{ color: "var(--orion-text-muted)" }}>
                No messages yet. Send an instruction below to start autonomous engineering.
              </div>
            ) : (
              messages.map((m) => <ConversationMessage key={m.id} message={m} />)
            )}
            <div ref={messagesEndRef} />
          </div>

          {/* Chat Composer */}
          <form
            onSubmit={handleSendMessage}
            className="p-3 border-t flex items-center gap-2"
            style={{
              backgroundColor: "var(--orion-surface)",
              borderColor: "var(--orion-border)",
            }}
          >
            <input
              type="text"
              value={chatInput}
              onChange={(e) => setChatInput(e.target.value)}
              placeholder="Instruct agent (e.g., 'run pytest', 'fix auth.py')..."
              disabled={sendingMessage}
              className="flex-1 rounded-xl border px-3 py-2 text-[13px] focus:outline-none transition"
              style={{
                backgroundColor: "var(--orion-input)",
                borderColor: "var(--orion-border)",
                color: "var(--orion-text)",
              }}
            />
            <button
              type="submit"
              disabled={sendingMessage || !chatInput.trim()}
              className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full disabled:opacity-30 transition active:scale-95"
              style={{
                backgroundColor: "var(--orion-accent)",
                color: "var(--orion-accent-fg)",
              }}
              aria-label="Send agent instruction"
            >
              {sendingMessage ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Send className="h-3.5 w-3.5" />}
            </button>
          </form>
        </div>

        {/* Vertical Split Resize Handle */}
        <div
          role="separator"
          aria-orientation="vertical"
          aria-label="Resize conversation and editor panels"
          onMouseDown={() => setDraggingSplit("chat")}
          className="w-1 shrink-0 cursor-col-resize transition-colors hover:bg-[var(--orion-border-strong)]"
          style={{
            backgroundColor: draggingSplit === "chat" ? "var(--orion-border-strong)" : "transparent",
          }}
          title="Drag to resize conversation pane"
        />

        {/* RIGHT PANEL: Editor + Integrated Console */}
        <div
          ref={rightPaneRef}
          className="flex-1 flex flex-col min-w-0"
          style={{ backgroundColor: "var(--orion-bg)" }}
        >
          {/* Top Half: File Tree + Code Editor */}
          <div className="flex-1 flex min-h-0 border-b" style={{ borderColor: "var(--orion-border)" }}>
            {/* File Explorer (Left sidebar in right panel) */}
            <div
              className="w-52 border-r flex flex-col shrink-0"
              style={{
                backgroundColor: "var(--orion-surface)",
                borderColor: "var(--orion-border)",
              }}
            >
              <div
                className="px-3 py-2 border-b flex items-center justify-between text-[11px] font-semibold tracking-wide"
                style={{
                  borderColor: "var(--orion-border)",
                  color: "var(--orion-text-secondary)",
                }}
              >
                <span>FILES</span>
                <button
                  onClick={() => sessionId && api.getWorkspaceFiles(sessionId).then(setFileTree)}
                  className="hover:text-[var(--orion-text)] transition"
                  title="Refresh File Tree"
                >
                  <RefreshCw className="h-3 w-3" />
                </button>
              </div>
              <div className="flex-1 overflow-y-auto p-2">
                {fileTree.length === 0 ? (
                  <div className="text-center py-6 text-xs" style={{ color: "var(--orion-text-muted)" }}>
                    Empty workspace.
                  </div>
                ) : (
                  renderFileTree(fileTree)
                )}
              </div>
            </div>

            {/* Code Editor & Diff Tab Area */}
            <div className="flex-1 flex flex-col min-w-0" style={{ backgroundColor: "var(--orion-bg)" }}>
              {/* Tab Header Bar */}
              <div
                className="flex items-center justify-between border-b px-2 h-9 overflow-x-auto"
                style={{
                  backgroundColor: "var(--orion-surface)",
                  borderColor: "var(--orion-border)",
                }}
              >
                <div className="flex items-center gap-1 overflow-x-auto">
                  {openTabs.map((tab) => {
                    const isActive = activeTabPath === tab.path;
                    const tabDirty = tab.content !== tab.originalContent;
                    return (
                      <div
                        key={tab.path}
                        onClick={() => setActiveTabPath(tab.path)}
                        className="group flex items-center gap-1.5 px-3 py-1.5 text-xs font-mono rounded-t border-b-2 cursor-pointer transition select-none"
                        style={{
                          backgroundColor: isActive ? "var(--orion-input)" : "transparent",
                          borderColor: isActive ? "var(--orion-text)" : "transparent",
                          color: isActive ? "var(--orion-text)" : "var(--orion-text-secondary)",
                        }}
                      >
                        <span>{tab.name}</span>
                        {tabDirty && <span className="h-1.5 w-1.5 rounded-full bg-[#D4A557]" />}
                        <button
                          onClick={(e) => handleCloseTab(e, tab.path)}
                          className="rounded p-0.5 opacity-0 group-hover:opacity-100 hover:bg-[var(--orion-surface-hover)]"
                        >
                          <X className="h-3 w-3" />
                        </button>
                      </div>
                    );
                  })}
                </div>

                {/* Save Button */}
                {activeTab && (
                  <button
                    onClick={handleSaveFile}
                    disabled={savingFile || !isDirty}
                    className="flex items-center gap-1 px-2.5 py-1 rounded text-xs transition"
                    style={
                      isDirty
                        ? {
                            backgroundColor: "var(--orion-accent)",
                            color: "var(--orion-accent-fg)",
                          }
                        : { color: "var(--orion-text-muted)" }
                    }
                    title="Save to Sandbox (Ctrl+S)"
                  >
                    <Save className="h-3.5 w-3.5" />
                    <span>{savingFile ? "Saving..." : "Save"}</span>
                  </button>
                )}
              </div>

              {/* Editor Workspace Content */}
              <div className="flex-1 relative overflow-hidden" style={{ backgroundColor: "var(--orion-bg)" }}>
                {activeTab ? (
                  <textarea
                    value={activeTab.content}
                    onChange={(e) => handleEditorChange(e.target.value)}
                    onKeyDown={(e) => {
                      if ((e.ctrlKey || e.metaKey) && e.key === "s") {
                        e.preventDefault();
                        handleSaveFile();
                      }
                    }}
                    className="w-full h-full p-4 font-mono text-[13px] leading-relaxed resize-none focus:outline-none border-none select-text"
                    style={{
                      backgroundColor: "var(--orion-bg)",
                      color: "var(--orion-text)",
                    }}
                    spellCheck={false}
                  />
                ) : (
                  <div className="h-full flex items-center justify-center text-xs" style={{ color: "var(--orion-text-muted)" }}>
                    Select a file from the explorer on the left to edit.
                  </div>
                )}
              </div>
            </div>
          </div>

          {/* Horizontal Console Resize Handle */}
          <div
            role="separator"
            aria-orientation="horizontal"
            aria-label="Resize integrated console height"
            onMouseDown={() => setDraggingSplit("console")}
            className="h-1 shrink-0 cursor-row-resize transition-colors hover:bg-[var(--orion-border-strong)]"
            style={{
              backgroundColor: draggingSplit === "console" ? "var(--orion-border-strong)" : "transparent",
            }}
            title="Drag to resize bottom console"
          />

          {/* Bottom Half: Multi-Tab Console (Terminal, Tests, Diff) */}
          <div
            className="flex flex-col shrink-0"
            style={{
              height: `${consoleHeight}px`,
              backgroundColor: "var(--orion-bg)",
            }}
          >
            {/* Console Tabs */}
            <div
              className="flex items-center justify-between border-b px-3 h-8"
              style={{
                backgroundColor: "var(--orion-surface)",
                borderColor: "var(--orion-border)",
              }}
            >
              <div className="flex items-center gap-4 text-xs h-full">
                {[
                  { id: "terminal", label: "Terminal (Sandbox)" },
                  { id: "git", label: `Git Diff ${gitDiff.trim() ? "(Modified)" : ""}` },
                  { id: "tests", label: "Verification Checks" },
                ].map((t) => {
                  const active = activeConsoleTab === t.id;
                  return (
                    <button
                      key={t.id}
                      onClick={() => setActiveConsoleTab(t.id as "terminal" | "git" | "tests")}
                      className="h-full border-b-2 px-1 text-xs font-medium transition"
                      style={{
                        borderColor: active ? "var(--orion-text)" : "transparent",
                        color: active ? "var(--orion-text)" : "var(--orion-text-secondary)",
                      }}
                    >
                      {t.label}
                    </button>
                  );
                })}
              </div>
              <span className="text-[11px] font-mono" style={{ color: "var(--orion-text-muted)" }}>
                Sandbox: {session?.sandbox_id || "Active"}
              </span>
            </div>

            {/* TAB: TERMINAL */}
            {activeConsoleTab === "terminal" && (
              <div
                className="flex-1 flex flex-col p-2.5 overflow-hidden font-mono text-xs select-text"
                style={{ backgroundColor: "var(--orion-bg)" }}
              >
                <div className="flex-1 overflow-y-auto space-y-2 pr-1">
                  {terminalHistory.map((entry, idx) => (
                    <div key={idx} className="space-y-0.5">
                      <div className="flex items-center gap-2" style={{ color: "var(--orion-text-secondary)" }}>
                        <span>$</span>
                        <span style={{ color: "var(--orion-text)" }}>{entry.command}</span>
                        <span
                          className={`ml-auto text-[10px] px-1.5 py-0.5 rounded ${
                            entry.result.exit_code === 0
                              ? "bg-[#4CAF74]/20 text-[#4CAF74]"
                              : "bg-[#D96B6B]/20 text-[#D96B6B]"
                          }`}
                        >
                          exit {entry.result.exit_code} ({entry.result.duration_ms}ms)
                        </span>
                      </div>
                      {entry.result.stdout && (
                        <pre
                          className="whitespace-pre-wrap pl-3 border-l text-[11px]"
                          style={{
                            color: "var(--orion-text)",
                            borderColor: "var(--orion-border)",
                          }}
                        >
                          {entry.result.stdout}
                        </pre>
                      )}
                      {entry.result.stderr && (
                        <pre className="text-[#D96B6B] whitespace-pre-wrap pl-3 border-l border-[#D96B6B]/40 text-[11px]">
                          {entry.result.stderr}
                        </pre>
                      )}
                    </div>
                  ))}
                  <div ref={terminalEndRef} />
                </div>

                {/* Command Input Field */}
                <form
                  onSubmit={handleExecTerminal}
                  className="mt-2 flex items-center gap-2 border-t pt-2"
                  style={{ borderColor: "var(--orion-border)" }}
                >
                  <span style={{ color: "var(--orion-text-secondary)" }}>$</span>
                  <input
                    type="text"
                    value={terminalInput}
                    onChange={(e) => setTerminalInput(e.target.value)}
                    placeholder="Enter sandbox shell command (e.g. pytest, git status, ls)..."
                    disabled={runningCommand}
                    className="flex-1 bg-transparent text-xs focus:outline-none"
                    style={{ color: "var(--orion-text)" }}
                  />
                  {runningCommand && <Loader2 className="h-3.5 w-3.5 animate-spin" style={{ color: "var(--orion-text-secondary)" }} />}
                </form>
              </div>
            )}

            {/* TAB: GIT DIFF */}
            {activeConsoleTab === "git" && (
              <div
                className="flex-1 p-3 overflow-y-auto font-mono text-xs select-text"
                style={{ backgroundColor: "var(--orion-bg)" }}
              >
                {gitDiff.trim() ? (
                  <pre className="whitespace-pre-wrap" style={{ color: "var(--orion-text)" }}>
                    {gitDiff}
                  </pre>
                ) : (
                  <div className="py-6 text-center" style={{ color: "var(--orion-text-muted)" }}>
                    Working tree is clean. No uncommitted modifications in sandbox.
                  </div>
                )}
              </div>
            )}

            {/* TAB: VERIFICATION CHECKS */}
            {activeConsoleTab === "tests" && (
              <div
                className="flex-1 p-3 overflow-y-auto font-mono text-xs space-y-2 select-text"
                style={{ backgroundColor: "var(--orion-bg)" }}
              >
                {checkRuns.length === 0 ? (
                  <div className="py-6 text-center" style={{ color: "var(--orion-text-muted)" }}>
                    No verification commands have been executed in this session. Run
                    <span className="mx-1" style={{ color: "var(--orion-text)" }}>pytest</span>
                    or another check from the terminal to record a real result.
                  </div>
                ) : (
                  checkRuns.map((entry, idx) => (
                    <div
                      key={`${entry.command}-${idx}`}
                      className="flex items-center justify-between gap-3 p-2 rounded border"
                      style={{
                        backgroundColor: "var(--orion-surface)",
                        borderColor: "var(--orion-border)",
                      }}
                    >
                      <div className="min-w-0">
                        <div className="truncate" style={{ color: "var(--orion-text)" }}>
                          {entry.command}
                        </div>
                        <div className="text-[10px] truncate" style={{ color: "var(--orion-text-muted)" }}>
                          {new Date(entry.executedAt).toLocaleString()}
                        </div>
                      </div>
                      <span
                        className={`px-2 py-0.5 rounded text-[10px] shrink-0 ${
                          entry.result.exit_code === 0
                            ? "bg-[#4CAF74]/20 text-[#4CAF74]"
                            : "bg-red-500/20 text-red-400"
                        }`}
                      >
                        {entry.result.exit_code === 0 ? "PASSED" : "FAILED"} (exit {entry.result.exit_code})
                      </span>
                    </div>
                  ))
                )}
              </div>
            )}
          </div>
        </div>
      </div>

      {/* 3. Bottom Status Bar */}
      <footer
        className="h-6 border-t px-3 flex items-center justify-between text-[11px] font-mono shrink-0"
        style={{
          backgroundColor: "var(--orion-surface)",
          borderColor: "var(--orion-border)",
          color: "var(--orion-text-secondary)",
        }}
      >
        <div className="flex items-center gap-4">
          <span className="flex items-center gap-1.5">
            <span className="h-1.5 w-1.5 rounded-full bg-[#4CAF74]" />
            Sandbox Connected
          </span>
          <span>Target: {session?.repo_id ? "Enrolled Repository" : "Ephemeral Workspace"}</span>
        </div>
        <div className="flex items-center gap-3" style={{ color: "var(--orion-text-muted)" }}>
          <span>Mode: {session?.mode || "autonomous"}</span>
          <span>Draft PRs Only</span>
        </div>
      </footer>
    </div>
  );
}
