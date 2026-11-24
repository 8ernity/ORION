"use client";

import Image from "next/image";

import React, { Suspense, useEffect, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import {
  ArrowUp,
  Plus,
  ChevronDown,
  Wrench,
  ShieldCheck,
  GitPullRequest,
  FolderGit2,
  Mic,
  Check,
  SquarePen,
  Cpu,
  Terminal as TerminalIcon,
  RefreshCw,
} from "lucide-react";
import { api } from "../lib/api-client";
import {
  MessageRecord,
  ProviderInfo,
  RepositorySummary,
  SessionSummary,
} from "../types/contracts";
import { WorkspaceView } from "../components/workspace/workspace-view";
import { MarkdownView } from "../components/common/MarkdownView";

function OrionHomeContent() {
  const searchParams = useSearchParams();
  const sessionQueryId = searchParams.get("session");

  // Mode: "chat" or "work" (default: "chat")
  const [activeTab, setActiveTab] = useState<"chat" | "work">("chat");
  const [prompt, setPrompt] = useState("");
  const [model, setModel] = useState("gemini:gemini-3.1-flash-lite");
  const [selectedRepo, setSelectedRepo] = useState<string>("");
  const [repos, setRepos] = useState<RepositorySummary[]>([]);
  const [providers, setProviders] = useState<ProviderInfo[]>([]);
  const [submitting, setSubmitting] = useState(false);
  const [sendingMessage, setSendingMessage] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [isModelMenuOpen, setIsModelMenuOpen] = useState(false);

  // Active in-place conversation state
  const [currentSessionId, setCurrentSessionId] = useState<string | null>(null);
  const [currentSession, setCurrentSession] = useState<SessionSummary | null>(null);
  const [loadingSession, setLoadingSession] = useState(false);
  const sessionLoadVersion = useRef(0);
  const [messages, setMessages] = useState<MessageRecord[]>([]);
  const activeRepoId = currentSession ? currentSession.repo_id || "" : selectedRepo;
  const activeRepository = repos.find((repo) => repo.id === activeRepoId);

  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const modelMenuRef = useRef<HTMLDivElement>(null);
  const messagesEndRef = useRef<HTMLDivElement>(null);

  // Click outside to dismiss model dropdown
  useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      if (modelMenuRef.current && !modelMenuRef.current.contains(e.target as Node)) {
        setIsModelMenuOpen(false);
      }
    };
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  // Load repositories and configured providers
  useEffect(() => {
    loadInitialData();
  }, []);

  async function loadInitialData() {
    try {
      const [reposList, provsList] = await Promise.all([
        api.listRepos().catch(() => []),
        api.listProviders().catch(() => []),
      ]);
      setRepos(reposList);
      setProviders(provsList);

      if (reposList.length > 0) {
        setSelectedRepo(reposList[0].id);
      }

      if (provsList.length > 0) {
        const configured = provsList.find((p) => p.has_api_key);
        if (configured && configured.models.length > 0) {
          setModel(`${configured.name}:${configured.models[0]}`);
        }
      }
    } catch (err: unknown) {
      console.error("Initial load error", err);
    }
  };

  // Sync session with URL query parameter ?session=...
  useEffect(() => {
    if (sessionQueryId) {
      void loadSession(sessionQueryId);
    } else {
      // Cleared URL -> return to fresh greeting
      const frame = requestAnimationFrame(() => {
        sessionLoadVersion.current += 1;
        setLoadingSession(false);
        setCurrentSessionId(null);
        setCurrentSession(null);
        setMessages([]);
      });
      return () => cancelAnimationFrame(frame);
    }
  }, [sessionQueryId]);

  // Listen for "orion:new-task" and "orion:session-selected" events from sidebar
  useEffect(() => {
    const handleNewTaskEvent = () => {
      sessionLoadVersion.current += 1;
      setLoadingSession(false);
      setCurrentSessionId(null);
      setCurrentSession(null);
      setMessages([]);
      setPrompt("");
      if (typeof window !== "undefined") {
        window.history.pushState(null, "", "/");
      }
    };

    const handleSessionSelectedEvent = (e: Event) => {
      const custom = e as CustomEvent<{ sessionId: string }>;
      if (custom.detail?.sessionId) {
        void loadSession(custom.detail.sessionId);
      }
    };

    window.addEventListener("orion:new-task", handleNewTaskEvent);
    window.addEventListener("orion:session-selected", handleSessionSelectedEvent);
    return () => {
      window.removeEventListener("orion:new-task", handleNewTaskEvent);
      window.removeEventListener("orion:session-selected", handleSessionSelectedEvent);
    };
  }, []);

  async function loadSession(id: string) {
    const version = ++sessionLoadVersion.current;
    setLoadingSession(true);
    setCurrentSession(null);
    setMessages([]);
    try {
      setCurrentSessionId(id);
      const [sess, msgs] = await Promise.all([
        api.getSession(id),
        api.listMessages(id),
      ]);
      if (version !== sessionLoadVersion.current) return;
      setCurrentSession(sess);
      setSelectedRepo(sess.repo_id || "");
      setMessages(msgs);
      if (sess.model) {
        setModel(sess.model);
      }
    } catch (err) {
      if (version === sessionLoadVersion.current) {
        setError(err instanceof Error ? err.message : "Failed to load session");
      }
    } finally {
      if (version === sessionLoadVersion.current) setLoadingSession(false);
    }
  };

  function selectRepository(repoId: string) {
    if (submitting || sendingMessage || loadingSession || repoId === activeRepoId) return;
    if (currentSessionId && !window.confirm("Switch repository and start a new conversation? The existing conversation will keep its original repository.")) return;
    sessionLoadVersion.current += 1;
    setCurrentSessionId(null);
    setCurrentSession(null);
    setMessages([]);
    setError(null);
    setSelectedRepo(repoId);
    window.history.pushState(null, "", "/");
  }

  // Auto-scroll chat to bottom when messages change
  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, sendingMessage]);

  // Auto-resize prompt textarea
  useEffect(() => {
    if (textareaRef.current) {
      textareaRef.current.style.height = "auto";
      textareaRef.current.style.height = `${Math.min(textareaRef.current.scrollHeight, 180)}px`;
    }
  }, [prompt]);

  // Handle submit: In-place session creation or multi-turn posting
  const handleSendMessage = async (customPrompt?: string) => {
    const textToSubmit = customPrompt || prompt;
    if (!textToSubmit.trim() || submitting || sendingMessage || loadingSession || (currentSessionId && !currentSession)) return;

    try {
      setError(null);

      // Case 1: First turn on home page -> Create session and keep conversation in-place!
      if (!currentSessionId) {
        if (selectedRepo && !activeRepository) throw new Error("The selected repository is no longer available. Select an authorized repository.");
        setSubmitting(true);
        const session = await api.createSession({
          title: textToSubmit.trim().split("\n")[0].slice(0, 48) || "New Task",
          repo_id: selectedRepo || null,
          workspace_id: activeRepository?.workspace_id,
          model,
          mode: activeTab === "chat" ? "interactive" : "autonomous",
          permission_profile: "standard",
          initial_prompt: textToSubmit.trim(),
        });

        setCurrentSessionId(session.id);
        setCurrentSession(session);
        const initialMsgs = await api.listMessages(session.id);
        setMessages(initialMsgs);

        // Update URL quietly without redirecting or refreshing
        if (typeof window !== "undefined") {
          window.history.pushState(null, "", `/?session=${session.id}`);
          window.dispatchEvent(new CustomEvent("orion:session-created", { detail: session }));
          window.dispatchEvent(new CustomEvent("orion:session-selected", { detail: { sessionId: session.id } }));
        }
        setPrompt("");
        setSubmitting(false);
      } else {
        // Case 2: Subsequent turn in active session
        const optimisticUserMsg: MessageRecord = {
          id: `temp-${Date.now()}`,
          session_id: currentSessionId,
          role: "user",
          content: textToSubmit.trim(),
          created_at: new Date().toISOString(),
        };
        setMessages((prev) => [...prev, optimisticUserMsg]);
        setPrompt("");
        setSendingMessage(true);

        await api.postMessage(currentSessionId, textToSubmit.trim());
        const updatedMsgs = await api.listMessages(currentSessionId);
        setMessages(updatedMsgs);
        setSendingMessage(false);
      }
    } catch (err: unknown) {
      setError((err instanceof Error ? err.message : "Failed to process request"));
      setSubmitting(false);
      setSendingMessage(false);
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleSendMessage();
    }
  };

  const handleResetToNew = () => {
    setCurrentSessionId(null);
    setCurrentSession(null);
    setMessages([]);
    setPrompt("");
    if (typeof window !== "undefined") {
      window.history.pushState(null, "", "/");
      window.dispatchEvent(new CustomEvent("orion:new-task"));
    }
  };

  // Contextual suggestions matching exact texts requested
  const suggestions =
    activeTab === "chat"
      ? [
          {
            icon: Wrench,
            text: "Explain how ORION autonomous pipeline works",
            prompt: "Explain how the ORION multi-agent architecture and verification loops work.",
          },
          {
            icon: ShieldCheck,
            text: "Audit workspace security and guardrail policies",
            prompt: "Audit the current workspace security posture and list active R0-R4 policies.",
          },
          {
            icon: GitPullRequest,
            text: "Help me write a specification for a new autonomous task",
            prompt: "Help me draft a specification and execution plan for a new autonomous coding task.",
          },
        ]
      : [
          {
            icon: Wrench,
            text: "Fix issues in a connected repository",
            prompt: "Scan the repository, run verification tests, and fix any failing tests or syntax errors.",
          },
          {
            icon: ShieldCheck,
            text: "Review repository security",
            prompt: "Perform a security and compliance audit on the codebase, identifying untrusted inputs or leaked secrets.",
          },
          {
            icon: GitPullRequest,
            text: "Create a verified pull request",
            prompt: "Implement the requested feature, execute local verification checks, and prepare a verified draft pull request.",
          },
        ];

  const getModelDisplayLabel = () => {
    const parts = model.split(":");
    const modelName = parts[1] || "";
    if (!modelName) return "Auto";
    if (modelName.includes("gemini-2.0-flash") || modelName.includes("gemini-2.5-flash")) return "Auto";
    const short = modelName.split("/").pop() || modelName;
    return short.length > 14 ? `${short.slice(0, 12)}…` : short;
  };

  // Render Pill Composer Component (used both in hero and pinned at bottom of conversation)
  const renderPillComposer = (isPinned: boolean = false) => (
    <div
      className={`w-full ${
        isPinned ? "max-w-[760px]" : "max-w-[720px]"
      } min-h-[52px] rounded-full bg-[#2F2F2F] hover:bg-[#323232] border border-transparent hover:border-[#3D3D3D] focus-within:border-[#4A4A4A] transition-all flex items-center px-3.5 py-1.5 gap-2.5 shadow-md`}
    >
      {/* Left: Attachment (+) Button */}
      <button
        type="button"
        onClick={() => {
          const input = document.createElement("input");
          input.type = "file";
          input.onchange = () => {
            if (input.files?.[0]) {
              setPrompt((prev) => `${prev}\n[Attached file: ${input.files![0].name}]`);
            }
          };
          input.click();
        }}
        className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-[#9E9E9E] hover:text-[#F5F5F5] hover:bg-[#3D3D3D] transition cursor-pointer"
        title="Attach file"
      >
        <Plus className="h-5 w-5" strokeWidth={1.8} />
      </button>

      {/* Connected Repository Tag */}
      {repos.length > 0 && (
        <div className="flex items-center gap-1 shrink-0 rounded-full bg-[#242424] px-2.5 py-1 text-[11px] text-[#A0A0A0] border border-[#3A3A3A]">
          <FolderGit2 className="h-3 w-3 text-[#8E8E8E]" />
          <select
            aria-label="Active repository"
            title={currentSessionId ? "Repository bound to this conversation. Switching starts a new conversation." : "Repository for the new conversation"}
            value={activeRepoId}
            disabled={submitting || sendingMessage || loadingSession}
            onChange={(e) => selectRepository(e.target.value)}
            className="bg-transparent text-[11px] text-[#C7C7C7] focus:outline-none cursor-pointer max-w-[110px] truncate"
          >
            <option value="">No repository</option>
            {activeRepoId && !activeRepository && <option value={activeRepoId}>Unavailable repository ({activeRepoId})</option>}
            {repos.map((r) => (
              <option key={r.id} value={r.id} className="bg-[#262626] text-[#F5F5F5]">
                {r.full_name}
              </option>
            ))}
          </select>
        </div>
      )}

      {/* Centered Prompt Input Area */}
      <textarea
        ref={textareaRef}
        value={prompt}
        onChange={(e) => setPrompt(e.target.value)}
        onKeyDown={handleKeyDown}
        placeholder={
          activeTab === "chat"
            ? "Ask ORION anything..."
            : "Describe what you want ORION to build or fix..."
        }
        rows={1}
        className="flex-1 resize-none bg-transparent text-[14px] text-[#ECECEC] placeholder-[#8E8E8E] focus:outline-none leading-relaxed py-1.5 px-1 max-h-[160px] overflow-y-auto"
      />

      {/* Right Section: Model Selector + Mic + Action/Send Button */}
      <div className="flex items-center gap-1.5 shrink-0">
        {/* Minimal Model Selector with zero gap */}
        <div ref={modelMenuRef} className="relative flex items-center">
          <button
            type="button"
            onClick={() => setIsModelMenuOpen((prev) => !prev)}
            className="flex items-center gap-1 text-[13px] text-[#9E9E9E] hover:text-[#ECECEC] transition font-normal cursor-pointer select-none py-1 px-1 rounded-md hover:bg-[#3D3D3D]/40"
            title="Select AI Model"
          >
            <span className="truncate max-w-[140px]">{getModelDisplayLabel()}</span>
            <ChevronDown
              className={`h-3 w-3 shrink-0 text-[#9E9E9E] transition-transform duration-150 ${
                isModelMenuOpen ? "rotate-180" : ""
              }`}
            />
          </button>

          {isModelMenuOpen && (
            <div className="absolute right-0 bottom-full mb-3 w-64 rounded-xl bg-[#242424] border border-[#383838] shadow-2xl py-1.5 z-50 max-h-72 overflow-y-auto">
              {providers.length === 0 ? (
                <div className="px-3 py-2 text-xs text-[#9E9E9E]">No models discovered</div>
              ) : (
                providers.map((p) => (
                  <div key={p.name} className="py-1">
                    <div className="px-3 py-1 text-[10px] font-semibold tracking-wider text-[#7E7E7E] uppercase flex items-center justify-between">
                      <span>{p.name}</span>
                      <span
                        className={`text-[9px] ${
                          p.has_api_key ? "text-[#4CAF74]" : "text-[#7E7E7E]"
                        }`}
                      >
                        {p.has_api_key ? "Configured" : "No Key"}
                      </span>
                    </div>
                    {p.models.map((m) => {
                      const fullVal = `${p.name}:${m}`;
                      const isSelected = model === fullVal;
                      return (
                        <button
                          key={m}
                          type="button"
                          onClick={() => {
                            setModel(fullVal);
                            setIsModelMenuOpen(false);
                          }}
                          className={`w-full flex items-center justify-between px-3 py-1.5 text-xs text-left transition cursor-pointer ${
                            isSelected
                              ? "bg-[#333333] text-[#F5F5F5] font-medium"
                              : "text-[#C7C7C7] hover:bg-[#2C2C2C] hover:text-[#F5F5F5]"
                          }`}
                        >
                          <span className="truncate">{m}</span>
                          {isSelected && (
                            <Check className="h-3.5 w-3.5 text-[#4CAF74] shrink-0 ml-2" />
                          )}
                        </button>
                      );
                    })}
                  </div>
                ))
              )}
            </div>
          )}
        </div>

        {/* Microphone Icon Button */}
        <button
          type="button"
          onClick={() => {
            if (typeof window !== "undefined" && ("webkitSpeechRecognition" in window || "SpeechRecognition" in window)) {
              const speechWindow = window as Window & {
                SpeechRecognition?: new () => { onresult: ((ev: { results: { transcript: string }[][] }) => void) | null; start: () => void };
                webkitSpeechRecognition?: new () => { onresult: ((ev: { results: { transcript: string }[][] }) => void) | null; start: () => void };
              };
              const SpeechRec = speechWindow.SpeechRecognition || speechWindow.webkitSpeechRecognition;
              if (!SpeechRec) return;
              const recognition = new SpeechRec();
              recognition.onresult = (ev) => {
                const text = ev.results[0][0].transcript;
                setPrompt((prev) => (prev ? `${prev} ${text}` : text));
              };
              recognition.start();
            }
          }}
          className="flex h-8 w-8 items-center justify-center rounded-full text-[#9E9E9E] hover:text-[#ECECEC] transition cursor-pointer"
          title="Voice input"
        >
          <Mic className="h-4.5 w-4.5" strokeWidth={1.8} />
        </button>

        {/* Action Button: Green voice icon when empty, circular send button when typed */}
        {prompt.trim() ? (
          <button
            type="button"
            disabled={submitting || sendingMessage}
            onClick={() => handleSendMessage()}
            className="flex h-8 w-8 items-center justify-center rounded-full bg-[#F5F5F5] text-[#171717] hover:bg-white transition duration-150 shadow-sm active:scale-95 cursor-pointer"
            title="Send prompt (Enter)"
          >
            <ArrowUp className="h-4 w-4" strokeWidth={2.5} />
          </button>
        ) : (
          <button
            type="button"
            className="flex h-8 w-8 items-center justify-center rounded-full bg-[#10A37F] hover:bg-[#12B78F] transition duration-150 shadow-sm cursor-pointer"
            title="Voice mode"
          >
            {/* 4-bar sound wave icon */}
            <div className="flex items-center gap-[2.5px] justify-center h-3.5">
              <span className="w-[2px] h-2.5 bg-white rounded-full"></span>
              <span className="w-[2px] h-4 bg-white rounded-full"></span>
              <span className="w-[2px] h-2 bg-white rounded-full"></span>
              <span className="w-[2px] h-3 bg-white rounded-full"></span>
            </div>
          </button>
        )}
      </div>
    </div>
  );

  // If session is active and user has toggled "work", render the OpenHands workspace seamlessly!
  if (currentSessionId && activeTab === "work") {
    return (
      <WorkspaceView
        initialSessionId={currentSessionId}
        viewMode="work"
        onTabChange={(tab) => setActiveTab(tab)}
      />
    );
  }

  return (
    <div className="flex-1 flex flex-col h-full bg-[#171717] overflow-hidden select-none">
      {/* Top Bar: Centered Chat / Work segmented control */}
      <header className="flex h-12 items-center justify-between px-4 border-b border-[#262626] bg-[#171717] shrink-0 z-20">
        {/* Left: Active session title & new task action */}
        <div className="flex items-center gap-2 min-w-0">
          {currentSessionId ? (
            <div className="flex items-center gap-2">
              <button
                onClick={handleResetToNew}
                className="flex items-center gap-1.5 px-2 py-1 rounded-md bg-[#242424] hover:bg-[#2C2C2C] text-xs text-[#A0A0A0] hover:text-[#F5F5F5] border border-[#333333] transition"
                title="New Chat"
              >
                <SquarePen className="h-3.5 w-3.5" />
                <span className="hidden sm:inline">New chat</span>
              </button>
              <span className="text-xs font-medium text-[#F5F5F5] truncate max-w-[200px]">
                {currentSession?.title || "Conversation"}
              </span>
              <span className="text-xs text-[#A0A0A0] truncate max-w-[280px]" title={currentSession?.pinned_commit_sha || undefined}>
                {loadingSession ? "Loading session…" : activeRepository?.full_name || currentSession?.repo_id || "No repository"}
                {currentSession?.pinned_commit_sha ? ` @ ${currentSession.pinned_commit_sha.slice(0, 12)}` : ""}
              </span>
            </div>
          ) : (
            <div className="w-16" />
          )}
        </div>

        {/* Center: Segmented Chat / Work Control */}
        <div className="flex items-center rounded-full bg-[#292929] p-1 border border-[#303030]">
          <button
            onClick={() => setActiveTab("chat")}
            className={`rounded-full px-5 py-1 text-xs font-medium transition duration-150 cursor-pointer ${
              activeTab === "chat"
                ? "bg-[#404040] text-[#F5F5F5] shadow-xs"
                : "text-[#949494] hover:text-[#F5F5F5]"
            }`}
          >
            Chat
          </button>
          <button
            onClick={() => setActiveTab("work")}
            className={`rounded-full px-5 py-1 text-xs font-medium transition duration-150 cursor-pointer ${
              activeTab === "work"
                ? "bg-[#404040] text-[#F5F5F5] shadow-xs"
                : "text-[#949494] hover:text-[#F5F5F5]"
            }`}
          >
            Work
          </button>
        </div>

        {/* Right: Refresh / status */}
        <div className="flex items-center gap-2 min-w-0">
          {currentSessionId && (
            <button
              onClick={() => loadSession(currentSessionId)}
              className="p-1.5 rounded text-[#949494] hover:text-[#F5F5F5] hover:bg-[#262626] transition"
              title="Refresh conversation"
            >
              <RefreshCw className="h-3.5 w-3.5" />
            </button>
          )}
        </div>
      </header>

      {/* Main Content Area */}
      {currentSessionId && messages.length > 0 ? (
        /* ======================================================== */
        /* IN-PLACE CHAT EXPERIENCE (ChatGPT Desktop Conversation)  */
        /* ======================================================== */
        <div className="flex-1 flex flex-col h-full min-h-0 overflow-hidden">
          {/* Scrollable Message Thread */}
          <div className="flex-1 overflow-y-auto px-4 py-6 w-full flex flex-col items-center">
            <div className="w-full max-w-[760px] space-y-6">
              {messages.map((m) => {
                const isUser = m.role === "user";
                return (
                  <div
                    key={m.id}
                    className={`w-full flex ${isUser ? "justify-end" : "justify-start"}`}
                  >
                    {isUser ? (
                      /* User Message Bubble */
                      <div className="max-w-[75%] rounded-2xl bg-[#2F2F2F] text-[#ECECEC] px-4 py-2.5 text-[14px] leading-relaxed shadow-sm">
                        <div className="whitespace-pre-wrap">{m.content}</div>
                      </div>
                    ) : (
                      /* Assistant Message (ChatGPT Desktop layout) */
                      <div className="w-full flex items-start gap-3 text-[14px]">
                        <Image unoptimized width={128} height={128}
                          src="/logo.png"
                          alt="ORION"
                          className="h-6 w-6 shrink-0 object-contain mt-0.5"
                        />
                        <div className="flex-1 min-w-0">
                          <div className="flex items-center gap-2 mb-1.5">
                            <span className="text-xs font-semibold text-[#F5F5F5]">
                              ORION Agent
                            </span>
                            <span className="text-[10px] text-[#666666] font-mono">
                              {new Date(m.created_at).toLocaleTimeString([], {
                                hour: "2-digit",
                                minute: "2-digit",
                              })}
                            </span>
                          </div>

                          {/* Collapsible Reasoning & Plan */}
                          {m.reasoning_content && (
                            <div className="mb-3 rounded-xl bg-[#202020] border border-[#2E2E2E] p-3 text-xs text-[#B5B5B5]">
                              <div className="flex items-center gap-1.5 font-medium text-[#D4D4D4] mb-1">
                                <Cpu className="h-3.5 w-3.5 text-[#949494]" />
                                <span>Agent Reasoning & Plan</span>
                              </div>
                              <div className="font-mono text-[11px] text-[#A0A0A0] whitespace-pre-wrap leading-relaxed">
                                {m.reasoning_content}
                              </div>
                            </div>
                          )}

                          {/* Tool Invocation Record */}
                          {m.tool_call_json && (
                            <div className="mb-3 rounded-lg bg-[#1E1E1E] border border-[#2B2B2B] px-3 py-2 text-xs font-mono text-[#9E9E9E] flex items-center justify-between">
                              <div className="flex items-center gap-2 truncate">
                                <TerminalIcon className="h-3.5 w-3.5 text-[#D4A557]" />
                                <span>
                                  Tool:{" "}
                                  <span className="text-[#ECECEC]">
                                    {m.tool_call_json.tool}
                                  </span>
                                </span>
                              </div>
                              {m.tool_call_json.exit_code !== undefined && (
                                <span
                                  className={`text-[10px] px-1.5 py-0.5 rounded ${
                                    m.tool_call_json.exit_code === 0
                                      ? "bg-[#4CAF74]/20 text-[#4CAF74]"
                                      : "bg-[#D96B6B]/20 text-[#D96B6B]"
                                  }`}
                                >
                                  exit {m.tool_call_json.exit_code}
                                </span>
                              )}
                            </div>
                          )}

                          {/* Markdown Response Content */}
                          <MarkdownView content={m.content} />
                        </div>
                      </div>
                    )}
                  </div>
                );
              })}

              {/* Streaming / Thinking indicator */}
              {(submitting || sendingMessage) && (
                <div className="w-full flex items-start gap-3 text-[14px]">
                  <Image unoptimized width={128} height={128}
                    src="/logo.png"
                    alt="ORION"
                    className="h-6 w-6 shrink-0 object-contain mt-0.5 animate-pulse"
                  />
                  <div className="flex items-center gap-2 text-xs text-[#9E9E9E] py-1">
                    <span className="inline-block h-2 w-2 rounded-full bg-[#10A37F] animate-ping" />
                    <span>ORION is reasoning...</span>
                  </div>
                </div>
              )}

              <div ref={messagesEndRef} />
            </div>
          </div>

          {/* Bottom Pinned Pill Composer */}
          <div className="w-full flex flex-col items-center px-4 pb-4 pt-1 bg-[#171717] shrink-0 border-t border-[#222222]/50">
            {error && (
              <div className="mb-2 text-xs text-[#D96B6B] bg-[#D96B6B]/10 border border-[#D96B6B]/30 px-3 py-1.5 rounded-lg max-w-[760px] w-full text-center">
                {error}
              </div>
            )}
            {renderPillComposer(true)}
            <div className="text-[11px] text-[#666666] text-center pt-2">
              ORION may produce bugs or unintended patches. Verify code changes before merging.
            </div>
          </div>
        </div>
      ) : (
        /* ======================================================== */
        /* FRESH HOMEPAGE HERO (What shall we build?)                */
        /* ======================================================== */
        <div className="flex-1 flex flex-col items-center justify-between px-4 py-8 overflow-y-auto">
          <div className="w-full max-w-[720px] flex flex-col items-center my-auto">
            {/* Centered Minimal Greeting */}
            <h1 className="text-[32px] font-normal tracking-tight text-[#F5F5F5] mb-6 text-center">
              What shall we build?
            </h1>

            {/* Pill Composer */}
            {renderPillComposer(false)}

            {/* Error Notification */}
            {error && (
              <div className="mt-3 text-xs text-[#D96B6B] bg-[#D96B6B]/10 border border-[#D96B6B]/30 px-3 py-1.5 rounded-lg w-full text-center">
                {error}
              </div>
            )}

            {/* Suggestion Rows (Exact texts preserved) */}
            <div className="w-full mt-7 flex flex-col space-y-3.5 pl-5">
              {suggestions.map((s, idx) => {
                const Icon = s.icon;
                return (
                  <button
                    key={idx}
                    type="button"
                    onClick={() => handleSendMessage(s.prompt)}
                    className="flex items-center gap-3.5 text-left text-[14px] text-[#A0A0A0] hover:text-[#ECECEC] transition duration-150 group cursor-pointer w-fit"
                  >
                    <Icon
                      className="h-4.5 w-4.5 text-[#8E8E8E] group-hover:text-[#ECECEC] transition shrink-0"
                      strokeWidth={1.75}
                    />
                    <span>{s.text}</span>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Bottom Subtle Disclaimer */}
          <div className="text-[11px] text-[#666666] text-center pb-1">
            ORION may produce bugs or unintended patches. Verify code changes before merging.
          </div>
        </div>
      )}
    </div>
  );
}

export default function OrionHomePage() {
  return (
    <Suspense fallback={<div className="flex-1 bg-[#171717]" />}>
      <OrionHomeContent />
    </Suspense>
  );
}
