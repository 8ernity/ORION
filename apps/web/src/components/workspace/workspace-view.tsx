"use client";

import Image from "next/image";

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
  Terminal as TerminalIcon,
  X,
} from "lucide-react";
import { api } from "../../lib/api-client";
import {
  ExecCommandResult,
  MessageRecord,
  SessionSummary,
  WorkspaceFileNode,
} from "../../types/contracts";
import { MarkdownView } from "../common/MarkdownView";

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

  const messagesEndRef = useRef<HTMLDivElement>(null);
  const terminalEndRef = useRef<HTMLDivElement>(null);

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
      className="flex-1 flex flex-col h-full overflow-hidden"
      style={{ backgroundColor: "var(--orion-bg)", color: "var(--orion-text)" }}
    >
      
      {/* 1. Top Navigation & Status Bar */}
      <header
        className="flex h-12 items-center justify-between border-b px-4 shrink-0"
        style={{ backgroundColor: "var(--orion-surface)", borderColor: "var(--orion-border)" }}
      >
        <div className="flex items-center gap-3">
          <div className="flex items-center gap-2">
            <Image unoptimized width={128} height={128} src="/logo.png" alt="ORION Logo" className="h-5 w-5 object-contain" />
            <h1 className="text-xs font-semibold max-w-xs truncate" style={{ color: "var(--orion-text)" }}>
              {session?.title || "Engineering Workspace"}
            </h1>
          </div>
          <div className="hidden sm:flex items-center gap-1.5 px-2 py-0.5 rounded bg-[#262626] border border-[#303030] text-[11px] text-[#C7C7C7]">
            <GitBranch className="h-3 w-3 text-[#949494]" />
            <span className="font-mono" title={session?.pinned_commit_sha || undefined}>
              {repositoryName}{session?.pinned_commit_sha ? ` @ ${session.pinned_commit_sha.slice(0, 12)}` : ""}
            </span>
          </div>
          <div className="hidden md:flex items-center gap-1.5 px-2 py-0.5 rounded bg-[#262626] border border-[#303030] text-[11px] text-[#C7C7C7]">
            <Cpu className="h-3 w-3 text-[#949494]" />
            <span className="font-mono">{session?.model || "gemini:gemini-2.0-flash"}</span>
          </div>
        </div>

        {/* Centered Chat / Work segmented control */}
        <div className="flex items-center rounded-full bg-[#292929] p-1 border border-[#303030]">
          <button
            onClick={() => onTabChange ? onTabChange("chat") : router.push(sessionId ? `/?session=${sessionId}` : "/")}
            className={`rounded-full px-5 py-1 text-xs font-medium transition duration-150 ${
              viewMode === "chat"
                ? "bg-[#404040] text-[#F5F5F5] shadow-xs"
                : "text-[#949494] hover:text-[#F5F5F5]"
            }`}
          >
            Chat
          </button>
          <button
            onClick={() => onTabChange ? onTabChange("work") : undefined}
            className={`rounded-full px-5 py-1 text-xs font-medium transition duration-150 ${
              viewMode === "work"
                ? "bg-[#404040] text-[#F5F5F5] shadow-xs"
                : "text-[#949494] hover:text-[#F5F5F5]"
            }`}
          >
            Work
          </button>
        </div>

        <div className="flex items-center gap-2">
          <button
            onClick={() => sessionId && loadWorkspaceData(sessionId)}
            className="flex items-center gap-1 px-2.5 py-1 rounded bg-[#262626] hover:bg-[#2D2D2D] text-xs text-[#C7C7C7] transition"
            title="Sync Workspace & Diff"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            <span className="hidden sm:inline">Sync</span>
          </button>
          <button
            onClick={() => router.push("/mission-control")}
            className="px-2.5 py-1 rounded bg-[#383838] border border-[#404040] text-xs text-[#F5F5F5] hover:bg-[#404040] transition"
          >
            Mission Control
          </button>
        </div>
      </header>
      {sourceError && <div role="alert" className="border-b border-amber-700 bg-amber-950 px-4 py-2 text-sm text-amber-100">{sourceError}</div>}

      {/* 2. Main Workspace Split (Left: Agent Chat, Right: Editor + Console) */}
      <div className="flex-1 flex min-h-0 overflow-hidden">
        
        {/* LEFT PANEL: Agent Conversation */}
        <div className="w-[38%] border-r border-[#303030] flex flex-col bg-[#202020] shrink-0">
          <div className="px-3 py-2 border-b border-[#303030] flex items-center justify-between bg-[#1D1D1D]">
            <div className="flex items-center gap-2">
              <span className="text-xs font-semibold text-[#F5F5F5]">Agent Conversation</span>
            </div>
            <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-[#262626] text-[#949494]">
              {session?.mode || "autonomous"}
            </span>
          </div>

          {/* Messages Timeline */}
          <div className="flex-1 overflow-y-auto p-3 space-y-3">
            {messages.length === 0 ? (
              <div className="text-center py-12 text-xs text-[#666666]">
                No messages yet. Send an instruction below to start autonomous engineering.
              </div>
            ) : (
              messages.map((m) => {
                const isUser = m.role === "user";
                return (
                  <div
                    key={m.id}
                    className={`flex flex-col rounded-xl p-3 text-xs ${
                      isUser
                        ? "bg-[#262626] border border-[#303030] text-[#F5F5F5] ml-4"
                        : "bg-[#1D1D1D] border border-[#2A2A2A] text-[#C7C7C7] mr-2"
                    }`}
                  >
                    <div className="flex items-center justify-between mb-1.5">
                      <span className="font-semibold text-[11px] text-[#F5F5F5] flex items-center gap-1.5">
                        {!isUser && <Image unoptimized width={128} height={128} src="/logo.png" alt="ORION" className="h-3.5 w-3.5 object-contain" />}
                        {isUser ? "You" : "ORION Agent"}
                      </span>
                      <span className="text-[10px] text-[#666666] font-mono">
                        {new Date(m.created_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
                      </span>
                    </div>

                    {/* Reasoning Section (if available) */}
                    {m.reasoning_content && (
                      <div className="mb-2 p-2 rounded bg-[#171717] border border-[#303030] font-mono text-[11px] text-[#C7C7C7]">
                        <div className="text-[10px] text-[#F5F5F5] font-sans font-medium mb-1 flex items-center gap-1">
                          <Cpu className="h-3 w-3 text-[#949494]" />
                          <span>Agent Reasoning & Plan</span>
                        </div>
                        <div className="whitespace-pre-wrap">{m.reasoning_content}</div>
                      </div>
                    )}

                    {/* Tool Invocation Record */}
                    {m.tool_call_json && (
                      <div className="mb-2 p-2 rounded bg-[#171717] border border-[#2A2A2A] text-[11px] font-mono text-[#C7C7C7]">
                        <div className="flex items-center justify-between mb-1">
                          <span className="text-[#D4A557] flex items-center gap-1">
                            <TerminalIcon className="h-3 w-3" />
                            Tool: {m.tool_call_json.tool}
                          </span>
                          {m.tool_call_json.exit_code !== undefined && (
                            <span className={`px-1.5 py-0.2 rounded text-[10px] ${
                              m.tool_call_json.exit_code === 0 ? "bg-[#4CAF74]/20 text-[#4CAF74]" : "bg-[#D96B6B]/20 text-[#D96B6B]"
                            }`}>
                              exit {m.tool_call_json.exit_code}
                            </span>
                          )}
                        </div>
                        <div className="text-[#666666] text-[10px]">
                          {JSON.stringify(m.tool_call_json.arguments)}
                        </div>
                      </div>
                    )}

                    {/* Main Content Markdown */}
                    {isUser ? (
                      <div className="whitespace-pre-wrap leading-relaxed text-[#ECECEC]">
                        {m.content}
                      </div>
                    ) : (
                      <MarkdownView content={m.content} />
                    )}
                  </div>
                );
              })
            )}
            <div ref={messagesEndRef} />
          </div>

          {/* Chat Composer */}
          <form
            onSubmit={handleSendMessage}
            className="p-3 border-t border-[#303030] bg-[#1D1D1D] flex gap-2"
          >
            <input
              type="text"
              value={chatInput}
              onChange={(e) => setChatInput(e.target.value)}
              placeholder="Instruct agent (e.g., 'run pytest', 'fix auth.py')..."
              disabled={sendingMessage}
              className="flex-1 rounded-lg border border-[#303030] bg-[#262626] px-3 py-2 text-xs text-[#F5F5F5] placeholder-[#666666] focus:border-[#404040] focus:outline-none"
            />
            <button
              type="submit"
              disabled={sendingMessage || !chatInput.trim()}
              className="rounded-lg bg-[#F5F5F5] text-[#171717] px-3 py-2 text-xs font-medium hover:bg-[#E5E5E5] disabled:opacity-30 transition active:scale-95"
            >
              {sendingMessage ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Send className="h-3.5 w-3.5" />}
            </button>
          </form>
        </div>

        {/* RIGHT PANEL: Editor (Top 60%) + Integrated Console (Bottom 40%) */}
        <div className="flex-1 flex flex-col min-w-0 bg-[#171717]">
          
          {/* Top Half: File Tree + Code Editor */}
          <div className="flex-1 flex min-h-0 border-b border-[#303030]">
            
            {/* File Explorer (Left sidebar in right panel) */}
            <div className="w-52 border-r border-[#303030] bg-[#202020] flex flex-col shrink-0">
              <div className="px-3 py-2 border-b border-[#303030] flex items-center justify-between text-xs font-semibold text-[#949494]">
                <span>FILES</span>
                <button
                  onClick={() => sessionId && api.getWorkspaceFiles(sessionId).then(setFileTree)}
                  className="hover:text-[#F5F5F5] transition"
                  title="Refresh File Tree"
                >
                  <RefreshCw className="h-3 w-3" />
                </button>
              </div>
              <div className="flex-1 overflow-y-auto p-2">
                {fileTree.length === 0 ? (
                  <div className="text-center py-6 text-xs text-[#666666]">Empty workspace.</div>
                ) : (
                  renderFileTree(fileTree)
                )}
              </div>
            </div>

            {/* Monaco / Code Editor & Diff Tab Area */}
            <div className="flex-1 flex flex-col min-w-0 bg-[#171717]">
              {/* Tab Header Bar */}
              <div className="flex items-center justify-between border-b border-[#303030] bg-[#202020] px-2 h-9 overflow-x-auto">
                <div className="flex items-center gap-1 overflow-x-auto">
                  {openTabs.map((tab) => {
                    const isActive = activeTabPath === tab.path;
                    const tabDirty = tab.content !== tab.originalContent;
                    return (
                      <div
                        key={tab.path}
                        onClick={() => setActiveTabPath(tab.path)}
                        className={`group flex items-center gap-1.5 px-3 py-1.5 text-xs font-mono rounded-t border-b-2 cursor-pointer transition select-none ${
                          isActive
                            ? "bg-[#262626] border-[#F5F5F5] text-[#F5F5F5]"
                            : "border-transparent text-[#949494] hover:bg-[#2D2D2D] hover:text-[#F5F5F5]"
                        }`}
                      >
                        <span>{tab.name}</span>
                        {tabDirty && <span className="h-1.5 w-1.5 rounded-full bg-[#D4A557]" />}
                        <button
                          onClick={(e) => handleCloseTab(e, tab.path)}
                          className="rounded p-0.5 opacity-0 group-hover:opacity-100 hover:bg-[#383838] hover:text-[#F5F5F5]"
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
                    className={`flex items-center gap-1 px-2.5 py-1 rounded text-xs transition ${
                      isDirty
                        ? "bg-[#F5F5F5] text-[#171717] hover:bg-[#E5E5E5] shadow"
                        : "text-[#666666] hover:text-[#949494]"
                    }`}
                    title="Save to Sandbox (Ctrl+S)"
                  >
                    <Save className="h-3.5 w-3.5" />
                    <span>{savingFile ? "Saving..." : "Save"}</span>
                  </button>
                )}
              </div>

              {/* Editor Workspace Content */}
              <div className="flex-1 relative overflow-hidden bg-[#171717]">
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
                    className="w-full h-full p-4 bg-[#171717] text-[#F5F5F5] font-mono text-xs leading-relaxed resize-none focus:outline-none border-none select-text"
                    spellCheck={false}
                  />
                ) : (
                  <div className="h-full flex items-center justify-center text-xs text-[#666666]">
                    Select a file from the explorer on the left to edit.
                  </div>
                )}
              </div>
            </div>
          </div>

          {/* Bottom Half: Multi-Tab Console (Terminal, Tests, Diff, Logs) */}
          <div className="h-56 flex flex-col bg-[#141414] shrink-0">
            {/* Console Tabs */}
            <div className="flex items-center justify-between border-b border-[#303030] px-3 bg-[#1D1D1D] h-8">
              <div className="flex items-center gap-4 text-xs">
                {[
                  { id: "terminal", label: "Terminal (Sandbox)" },
                  { id: "git", label: `Git Diff ${gitDiff.trim() ? "(Modified)" : ""}` },
                  { id: "tests", label: "Verification Checks" },
                ].map((t) => (
                  <button
                    key={t.id}
                    onClick={() => setActiveConsoleTab(t.id as "terminal" | "git" | "tests")}
                    className={`h-full border-b-2 px-1 text-xs font-medium transition ${
                      activeConsoleTab === t.id
                        ? "border-[#F5F5F5] text-[#F5F5F5]"
                        : "border-transparent text-[#949494] hover:text-[#F5F5F5]"
                    }`}
                  >
                    {t.label}
                  </button>
                ))}
              </div>
              <span className="text-[10px] font-mono text-[#666666]">
                Sandbox: {session?.sandbox_id || "Active"}
              </span>
            </div>

            {/* TAB: TERMINAL */}
            {activeConsoleTab === "terminal" && (
              <div className="flex-1 flex flex-col p-2 overflow-hidden font-mono text-xs bg-[#141414]">
                <div className="flex-1 overflow-y-auto space-y-2 pr-1">
                  {terminalHistory.map((entry, idx) => (
                    <div key={idx} className="space-y-0.5">
                      <div className="flex items-center gap-2 text-[#949494]">
                        <span className="text-[#C7C7C7]">$</span>
                        <span className="text-[#F5F5F5]">{entry.command}</span>
                        <span
                          className={`ml-auto text-[10px] px-1 py-0.2 rounded ${
                            entry.result.exit_code === 0
                              ? "bg-[#4CAF74]/20 text-[#4CAF74]"
                              : "bg-[#D96B6B]/20 text-[#D96B6B]"
                          }`}
                        >
                          exit {entry.result.exit_code} ({entry.result.duration_ms}ms)
                        </span>
                      </div>
                      {entry.result.stdout && (
                        <pre className="text-[#C7C7C7] whitespace-pre-wrap pl-3 border-l border-[#303030] text-[11px]">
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
                <form onSubmit={handleExecTerminal} className="mt-2 flex items-center gap-2 border-t border-[#262626] pt-2">
                  <span className="text-[#949494]">$</span>
                  <input
                    type="text"
                    value={terminalInput}
                    onChange={(e) => setTerminalInput(e.target.value)}
                    placeholder="Enter sandbox shell command (e.g. pytest, git status, ls)..."
                    disabled={runningCommand}
                    className="flex-1 bg-transparent text-xs text-[#F5F5F5] placeholder-[#666666] focus:outline-none"
                  />
                  {runningCommand && <Loader2 className="h-3.5 w-3.5 animate-spin text-[#949494]" />}
                </form>
              </div>
            )}

            {/* TAB: GIT DIFF */}
            {activeConsoleTab === "git" && (
              <div className="flex-1 p-3 overflow-y-auto font-mono text-xs bg-[#141414]">
                {gitDiff.trim() ? (
                  <pre className="whitespace-pre-wrap text-[#C7C7C7]">{gitDiff}</pre>
                ) : (
                  <div className="text-[#666666] py-6 text-center">
                    Working tree is clean. No uncommitted modifications in sandbox.
                  </div>
                )}
              </div>
            )}

            {/* TAB: VERIFICATION CHECKS */}
            {activeConsoleTab === "tests" && (
              <div className="flex-1 p-3 overflow-y-auto font-mono text-xs bg-[#141414] space-y-2">
                {checkRuns.length === 0 ? (
                  <div className="text-[#666666] py-6 text-center">
                    No verification commands have been executed in this session. Run
                    <span className="mx-1 text-[#C7C7C7]">pytest</span>
                    or another check from the terminal to record a real result.
                  </div>
                ) : (
                  checkRuns.map((entry, idx) => (
                    <div
                      key={`${entry.command}-${idx}`}
                      className="flex items-center justify-between gap-3 p-2 rounded bg-[#202020] border border-[#303030]"
                    >
                      <div className="min-w-0">
                        <div className="text-[#F5F5F5] truncate">{entry.command}</div>
                        <div className="text-[10px] text-[#737373] truncate">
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
                        {entry.result.exit_code === 0 ? "PASSED" : "FAILED"} (exit{" "}
                        {entry.result.exit_code})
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
      <footer className="h-6 border-t border-[#303030] px-3 bg-[#1D1D1D] flex items-center justify-between text-[11px] text-[#949494] font-mono shrink-0">
        <div className="flex items-center gap-4">
          <span className="flex items-center gap-1.5">
            <span className="h-1.5 w-1.5 rounded-full bg-[#4CAF74]" />
            Sandbox Connected
          </span>
          <span>Target: {session?.repo_id ? "Enrolled Repository" : "Ephemeral Workspace"}</span>
        </div>
        <div className="flex items-center gap-3 text-[#666666]">
          <span>Mode: {session?.mode || "autonomous"}</span>
          <span>Draft PRs Only</span>
        </div>
      </footer>

    </div>
  );
}
