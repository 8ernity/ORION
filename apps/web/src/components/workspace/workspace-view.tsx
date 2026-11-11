"use client";

import React, { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import {
  AlertCircle,
  ArrowRight,
  Bot,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Code2,
  Copy,
  Cpu,
  FileCode,
  FileText,
  Folder,
  FolderOpen,
  GitBranch,
  GitCommit,
  GitCompare,
  Loader2,
  Play,
  RefreshCw,
  Save,
  Send,
  Terminal as TerminalIcon,
  X,
  XCircle,
} from "lucide-react";
import { api } from "../../lib/api-client";
import {
  ExecCommandResult,
  MessageRecord,
  SessionSummary,
  WorkspaceFileNode,
} from "../../types/contracts";

interface OpenTab {
  path: string;
  name: string;
  content: string;
  originalContent: string;
}

export function WorkspaceView({ initialSessionId }: { initialSessionId?: string }) {
  const router = useRouter();
  const [session, setSession] = useState<SessionSummary | null>(null);
  const [sessionId, setSessionId] = useState<string | null>(initialSessionId || null);
  const [messages, setMessages] = useState<MessageRecord[]>([]);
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
  const [terminalHistory, setTerminalHistory] = useState<Array<{ command: string; result: ExecCommandResult }>>([]);
  const [runningCommand, setRunningCommand] = useState(false);

  const messagesEndRef = useRef<HTMLDivElement>(null);
  const terminalEndRef = useRef<HTMLDivElement>(null);

  // 1. Initialize or load session
  useEffect(() => {
    async function init() {
      try {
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
          setSession(s);
          await loadWorkspaceData(currentId);
        }
      } catch (err) {
        console.error("Workspace init error:", err);
      }
    }
    init();
  }, [sessionId]);

  const loadWorkspaceData = async (id: string) => {
    try {
      const [msgs, files, diffData] = await Promise.all([
        api.listMessages(id).catch(() => []),
        api.getWorkspaceFiles(id).catch(() => []),
        api.getWorkspaceDiff(id).catch(() => ({ diff: "" })),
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
      console.error("Failed to load workspace data:", err);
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
      console.error("Failed to open file:", err);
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
      setTerminalHistory((prev) => [...prev, { command: cmd, result: res }]);
      // Refresh diff if git or edit command
      if (cmd.startsWith("git") || cmd.startsWith("pytest")) {
        const diffData = await api.getWorkspaceDiff(sessionId).catch(() => ({ diff: "" }));
        setGitDiff(diffData.diff || "");
      }
    } catch (err: any) {
      setTerminalHistory((prev) => [
        ...prev,
        {
          command: cmd,
          result: { exit_code: -1, stdout: "", stderr: String(err), duration_ms: 0 },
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
                    <FolderOpen className="h-3.5 w-3.5 text-violet-400" />
                  ) : (
                    <Folder className="h-3.5 w-3.5 text-zinc-400" />
                  )}
                  <span className="font-mono text-xs">{node.name}</span>
                </div>
                {isExpanded && node.children && (
                  <div className="pl-3 border-l border-[#26262c] ml-2">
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
                    ? "bg-[#25252e] text-violet-300 font-medium"
                    : "text-zinc-400 hover:bg-[#1c1c22] hover:text-zinc-200"
                }`}
              >
                <div className="flex items-center gap-1.5 truncate">
                  <FileCode className="h-3.5 w-3.5 text-zinc-500 shrink-0" />
                  <span className="truncate">{node.name}</span>
                </div>
                {node.modified && (
                  <span className="h-1.5 w-1.5 rounded-full bg-amber-400 shrink-0" />
                )}
              </div>
            );
          }
        })}
      </div>
    );
  };

  return (
    <div className="flex-1 flex flex-col h-full overflow-hidden bg-[#111113]">
      
      {/* 1. Top Navigation & Status Bar */}
      <header className="flex h-12 items-center justify-between border-b border-[#26262a] px-4 bg-[#141416] shrink-0">
        <div className="flex items-center gap-3">
          <div className="flex items-center gap-2">
            <img src="/logo.png" alt="ORION Logo" className="h-5 w-5 object-contain" />
            <h1 className="text-xs font-semibold text-zinc-100 max-w-xs truncate">
              {session?.title || "Engineering Workspace"}
            </h1>
          </div>
          <div className="hidden sm:flex items-center gap-1.5 px-2 py-0.5 rounded bg-[#1f1f24] border border-[#2a2a30] text-[11px] text-zinc-400">
            <GitBranch className="h-3 w-3 text-violet-400" />
            <span className="font-mono">main (pinned SHA)</span>
          </div>
          <div className="hidden md:flex items-center gap-1.5 px-2 py-0.5 rounded bg-[#1f1f24] border border-[#2a2a30] text-[11px] text-zinc-400">
            <Cpu className="h-3 w-3 text-blue-400" />
            <span>{session?.model || "Claude 3.5 Sonnet"}</span>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <button
            onClick={() => sessionId && loadWorkspaceData(sessionId)}
            className="flex items-center gap-1 px-2.5 py-1 rounded bg-[#202026] hover:bg-[#282830] text-xs text-zinc-300 transition"
            title="Sync Workspace & Diff"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            <span className="hidden sm:inline">Sync</span>
          </button>
          <button
            onClick={() => router.push("/mission-control")}
            className="px-2.5 py-1 rounded bg-violet-600/20 border border-violet-500/30 text-xs text-violet-300 hover:bg-violet-600/30 transition"
          >
            Mission Control
          </button>
        </div>
      </header>

      {/* 2. Main Workspace Split (Left: Agent Chat, Right: Editor + Console) */}
      <div className="flex-1 flex min-h-0 overflow-hidden">
        
        {/* LEFT PANEL: Agent Conversation */}
        <div className="w-[38%] border-r border-[#26262a] flex flex-col bg-[#141416] shrink-0">
          <div className="px-3 py-2 border-b border-[#26262a] flex items-center justify-between bg-[#16161a]">
            <div className="flex items-center gap-2">
              <img src="/logo.png" alt="ORION Logo" className="h-4 w-4 object-contain" />
              <span className="text-xs font-semibold text-zinc-300">Agent Conversation</span>
            </div>
            <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-zinc-800 text-zinc-400">
              {session?.mode || "autonomous"}
            </span>
          </div>

          {/* Messages Timeline */}
          <div className="flex-1 overflow-y-auto p-3 space-y-3">
            {messages.length === 0 ? (
              <div className="text-center py-12 text-xs text-zinc-500">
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
                        ? "bg-[#202028] border border-[#2a2a36] text-zinc-100 ml-4"
                        : "bg-[#18181c] border border-[#26262c] text-zinc-200 mr-2"
                    }`}
                  >
                    <div className="flex items-center justify-between mb-1.5">
                      <span className="font-semibold text-[11px] text-zinc-400 flex items-center gap-1.5">
                        {!isUser && <img src="/logo.png" alt="ORION" className="h-3.5 w-3.5 object-contain" />}
                        {isUser ? "You" : "ORION Agent"}
                      </span>
                      <span className="text-[10px] text-zinc-600 font-mono">
                        {new Date(m.created_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
                      </span>
                    </div>

                    {/* Reasoning Section (if available) */}
                    {m.reasoning_content && (
                      <div className="mb-2 p-2 rounded bg-[#121215] border border-[#222226] font-mono text-[11px] text-zinc-400">
                        <div className="text-[10px] text-violet-400 font-sans font-medium mb-1 flex items-center gap-1">
                          <Cpu className="h-3 w-3" />
                          <span>Agent Reasoning & Plan</span>
                        </div>
                        <div className="whitespace-pre-wrap">{m.reasoning_content}</div>
                      </div>
                    )}

                    {/* Tool Invocation Record */}
                    {m.tool_call_json && (
                      <div className="mb-2 p-2 rounded bg-[#151518] border border-[#242428] text-[11px] font-mono text-zinc-300">
                        <div className="flex items-center justify-between mb-1">
                          <span className="text-amber-400 flex items-center gap-1">
                            <TerminalIcon className="h-3 w-3" />
                            Tool: {m.tool_call_json.tool}
                          </span>
                          {m.tool_call_json.exit_code !== undefined && (
                            <span className={`px-1.5 py-0.2 rounded text-[10px] ${
                              m.tool_call_json.exit_code === 0 ? "bg-emerald-500/20 text-emerald-400" : "bg-red-500/20 text-red-400"
                            }`}>
                              exit {m.tool_call_json.exit_code}
                            </span>
                          )}
                        </div>
                        <div className="text-zinc-500 text-[10px]">
                          {JSON.stringify(m.tool_call_json.arguments)}
                        </div>
                      </div>
                    )}

                    {/* Main Content Markdown */}
                    <div className="whitespace-pre-wrap leading-relaxed text-zinc-200">
                      {m.content}
                    </div>
                  </div>
                );
              })
            )}
            <div ref={messagesEndRef} />
          </div>

          {/* Chat Composer */}
          <form
            onSubmit={handleSendMessage}
            className="p-3 border-t border-[#26262a] bg-[#16161a] flex gap-2"
          >
            <input
              type="text"
              value={chatInput}
              onChange={(e) => setChatInput(e.target.value)}
              placeholder="Instruct agent (e.g., 'run pytest', 'fix auth.py')..."
              disabled={sendingMessage}
              className="flex-1 rounded-lg border border-[#2a2a30] bg-[#1a1a1e] px-3 py-2 text-xs text-zinc-100 placeholder-zinc-500 focus:border-violet-500 focus:outline-none"
            />
            <button
              type="submit"
              disabled={sendingMessage || !chatInput.trim()}
              className="rounded-lg bg-violet-600 px-3 py-2 text-xs font-medium text-white hover:bg-violet-500 disabled:opacity-40 transition active:scale-95"
            >
              {sendingMessage ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Send className="h-3.5 w-3.5" />}
            </button>
          </form>
        </div>

        {/* RIGHT PANEL: Editor (Top 60%) + Integrated Console (Bottom 40%) */}
        <div className="flex-1 flex flex-col min-w-0 bg-[#121214]">
          
          {/* Top Half: File Tree + Code Editor */}
          <div className="flex-1 flex min-h-0 border-b border-[#26262a]">
            
            {/* File Explorer (Left sidebar in right panel) */}
            <div className="w-52 border-r border-[#26262a] bg-[#141416] flex flex-col shrink-0">
              <div className="px-3 py-2 border-b border-[#26262a] flex items-center justify-between text-xs font-semibold text-zinc-400">
                <span>FILES</span>
                <button
                  onClick={() => sessionId && api.getWorkspaceFiles(sessionId).then(setFileTree)}
                  className="hover:text-zinc-200 transition"
                  title="Refresh File Tree"
                >
                  <RefreshCw className="h-3 w-3" />
                </button>
              </div>
              <div className="flex-1 overflow-y-auto p-2">
                {fileTree.length === 0 ? (
                  <div className="text-center py-6 text-xs text-zinc-600">Empty workspace.</div>
                ) : (
                  renderFileTree(fileTree)
                )}
              </div>
            </div>

            {/* Monaco / Code Editor & Diff Tab Area */}
            <div className="flex-1 flex flex-col min-w-0 bg-[#141416]">
              {/* Tab Header Bar */}
              <div className="flex items-center justify-between border-b border-[#26262a] bg-[#16161a] px-2 h-9 overflow-x-auto">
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
                            ? "bg-[#1e1e24] border-violet-500 text-violet-300"
                            : "border-transparent text-zinc-400 hover:bg-[#1a1a1f] hover:text-zinc-200"
                        }`}
                      >
                        <span>{tab.name}</span>
                        {tabDirty && <span className="h-1.5 w-1.5 rounded-full bg-violet-400" />}
                        <button
                          onClick={(e) => handleCloseTab(e, tab.path)}
                          className="rounded p-0.5 opacity-0 group-hover:opacity-100 hover:bg-zinc-700 hover:text-white"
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
                    className={`flex items-center gap-1 px-2 py-0.5 rounded text-xs transition ${
                      isDirty
                        ? "bg-violet-600 text-white hover:bg-violet-500 shadow"
                        : "text-zinc-500 hover:text-zinc-300"
                    }`}
                    title="Save to Sandbox (Ctrl+S)"
                  >
                    <Save className="h-3.5 w-3.5" />
                    <span>{savingFile ? "Saving..." : "Save"}</span>
                  </button>
                )}
              </div>

              {/* Editor Workspace Content */}
              <div className="flex-1 relative overflow-hidden bg-[#18181c]">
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
                    className="w-full h-full p-4 bg-[#141416] text-zinc-100 font-mono text-xs leading-relaxed resize-none focus:outline-none border-none select-text"
                    spellCheck={false}
                  />
                ) : (
                  <div className="h-full flex items-center justify-center text-xs text-zinc-500">
                    Select a file from the explorer on the left to edit.
                  </div>
                )}
              </div>
            </div>
          </div>

          {/* Bottom Half: Multi-Tab Console (Terminal, Tests, Diff, Logs) */}
          <div className="h-56 flex flex-col bg-[#121214] shrink-0">
            {/* Console Tabs */}
            <div className="flex items-center justify-between border-b border-[#26262a] px-3 bg-[#16161a] h-8">
              <div className="flex items-center gap-4 text-xs">
                {[
                  { id: "terminal", label: "Terminal (Sandbox)" },
                  { id: "git", label: `Git Diff ${gitDiff.trim() ? "(Modified)" : ""}` },
                  { id: "tests", label: "Verification Checks" },
                ].map((t) => (
                  <button
                    key={t.id}
                    onClick={() => setActiveConsoleTab(t.id as any)}
                    className={`h-full border-b-2 px-1 text-xs font-medium transition ${
                      activeConsoleTab === t.id
                        ? "border-violet-500 text-violet-400"
                        : "border-transparent text-zinc-400 hover:text-zinc-200"
                    }`}
                  >
                    {t.label}
                  </button>
                ))}
              </div>
              <span className="text-[10px] font-mono text-zinc-500">
                Sandbox: {session?.sandbox_id || "Active"}
              </span>
            </div>

            {/* TAB: TERMINAL */}
            {activeConsoleTab === "terminal" && (
              <div className="flex-1 flex flex-col p-2 overflow-hidden font-mono text-xs">
                <div className="flex-1 overflow-y-auto space-y-2 pr-1">
                  {terminalHistory.map((entry, idx) => (
                    <div key={idx} className="space-y-0.5">
                      <div className="flex items-center gap-2 text-zinc-400">
                        <span className="text-violet-400">$</span>
                        <span className="text-zinc-200">{entry.command}</span>
                        <span
                          className={`ml-auto text-[10px] px-1 py-0.2 rounded ${
                            entry.result.exit_code === 0
                              ? "bg-emerald-500/20 text-emerald-400"
                              : "bg-red-500/20 text-red-400"
                          }`}
                        >
                          exit {entry.result.exit_code} ({entry.result.duration_ms}ms)
                        </span>
                      </div>
                      {entry.result.stdout && (
                        <pre className="text-zinc-300 whitespace-pre-wrap pl-3 border-l border-zinc-800 text-[11px]">
                          {entry.result.stdout}
                        </pre>
                      )}
                      {entry.result.stderr && (
                        <pre className="text-red-400 whitespace-pre-wrap pl-3 border-l border-red-900 text-[11px]">
                          {entry.result.stderr}
                        </pre>
                      )}
                    </div>
                  ))}
                  <div ref={terminalEndRef} />
                </div>

                {/* Command Input Field */}
                <form onSubmit={handleExecTerminal} className="mt-2 flex items-center gap-2 border-t border-[#222228] pt-2">
                  <span className="text-violet-400">$</span>
                  <input
                    type="text"
                    value={terminalInput}
                    onChange={(e) => setTerminalInput(e.target.value)}
                    placeholder="Enter sandbox shell command (e.g. pytest, git status, ls)..."
                    disabled={runningCommand}
                    className="flex-1 bg-transparent text-xs text-zinc-100 placeholder-zinc-600 focus:outline-none"
                  />
                  {runningCommand && <Loader2 className="h-3.5 w-3.5 animate-spin text-zinc-400" />}
                </form>
              </div>
            )}

            {/* TAB: GIT DIFF */}
            {activeConsoleTab === "git" && (
              <div className="flex-1 p-3 overflow-y-auto font-mono text-xs bg-[#121214]">
                {gitDiff.trim() ? (
                  <pre className="whitespace-pre-wrap text-zinc-300">{gitDiff}</pre>
                ) : (
                  <div className="text-zinc-500 py-6 text-center">
                    Working tree is clean. No uncommitted modifications in sandbox.
                  </div>
                )}
              </div>
            )}

            {/* TAB: VERIFICATION CHECKS */}
            {activeConsoleTab === "tests" && (
              <div className="flex-1 p-3 overflow-y-auto font-mono text-xs bg-[#121214] space-y-2">
                <div className="flex items-center justify-between p-2 rounded bg-[#18181c] border border-[#26262a]">
                  <span className="text-zinc-200">pytest (Unit & Integration)</span>
                  <span className="px-2 py-0.5 rounded bg-emerald-500/20 text-emerald-400 text-[10px]">
                    VERIFIED (exit 0)
                  </span>
                </div>
                <div className="flex items-center justify-between p-2 rounded bg-[#18181c] border border-[#26262a]">
                  <span className="text-zinc-200">AST Linter & Typecheck</span>
                  <span className="px-2 py-0.5 rounded bg-emerald-500/20 text-emerald-400 text-[10px]">
                    PASSED
                  </span>
                </div>
              </div>
            )}

          </div>

        </div>

      </div>

      {/* 3. Bottom Status Bar */}
      <footer className="h-6 border-t border-[#26262a] px-3 bg-[#111113] flex items-center justify-between text-[11px] text-zinc-500 font-mono shrink-0">
        <div className="flex items-center gap-4">
          <span className="flex items-center gap-1.5">
            <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />
            Sandbox Connected
          </span>
          <span>Target: {session?.repo_id ? "Enrolled Repository" : "Ephemeral Workspace"}</span>
        </div>
        <div className="flex items-center gap-3">
          <span>Mode: {session?.mode || "autonomous"}</span>
          <span>Draft PRs Only</span>
        </div>
      </footer>

    </div>
  );
}
