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
import { useSettingsTheme } from "../components/theme/ThemeProvider";

function OrionHomeContent() {
  const searchParams = useSearchParams();
  const sessionQueryId = searchParams.get("session");
  const { preferences } = useSettingsTheme();
  const [chosenTab, setActiveTab] = useState<"chat" | "work" | null>(null);
  const activeTab = chosenTab ?? preferences?.general.default_mode ?? "chat";
  const [prompt, setPrompt] = useState("");
  const [chosenModel, setModel] = useState<string | null>(null);
  const [chosenRepo, setSelectedRepo] = useState<string | null>(null);
  const [repos, setRepos] = useState<RepositorySummary[]>([]);
  const [providers, setProviders] = useState<ProviderInfo[]>([]);
  const selectedRepo = chosenRepo ?? preferences?.general.default_repo_id ?? repos[0]?.id ?? "";
  const configured = providers.find((provider) => provider.has_api_key && provider.models.length);
  const model = chosenModel || preferences?.personalization.default_model ||
    (configured ? `${configured.name}:${configured.models[0]}` : "gemini:gemini-3.1-flash-lite");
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
    let active = true;
    void Promise.all([
      api.listRepos().catch(() => []),
      api.listProviders().catch(() => []),
    ]).then(([reposList, provsList]) => {
      if (!active) return;
      setRepos(reposList);
      setProviders(provsList);
    });
    return () => { active = false; };
  }, []);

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
    const shouldConfirm = preferences?.general.confirm_destructive ?? true;
    if (
      currentSessionId &&
      shouldConfirm &&
      !window.confirm(
        "Switch repository and start a new conversation? The existing conversation will keep its original repository."
      )
    ) {
      return;
    }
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
      } min-h-[52px] rounded-full border transition-all flex items-center px-3.5 py-1.5 gap-2.5 shadow-md`}
      style={{
        backgroundColor: "var(--orion-input)",
        borderColor: "var(--orion-border)",
      }}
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
        className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full transition cursor-pointer"
        style={{ color: "var(--orion-text-secondary)" }}
        title="Attach file"
      >
        <Plus className="h-5 w-5" strokeWidth={1.8} />
      </button>

      {/* Connected Repository Tag */}
      {repos.length > 0 && (
        <div
          className="flex items-center gap-1 shrink-0 rounded-full px-2.5 py-1 text-[11px] border"
          style={{
            backgroundColor: "var(--orion-surface)",
            borderColor: "var(--orion-border)",
            color: "var(--orion-text-secondary)",
          }}
        >
          <FolderGit2 className="h-3 w-3" />
          <select
            aria-label="Active repository"
            title={currentSessionId ? "Repository bound to this conversation. Switching starts a new conversation." : "Repository for the new conversation"}
            value={activeRepoId}
            disabled={submitting || sendingMessage || loadingSession}
            onChange={(e) => selectRepository(e.target.value)}
            className="bg-transparent text-[11px] focus:outline-none cursor-pointer max-w-[110px] truncate"
            style={{ color: "var(--orion-text)" }}
          >
            <option value="" style={{ backgroundColor: "var(--orion-surface)", color: "var(--orion-text)" }}>
              No repository
            </option>
            {activeRepoId && !activeRepository && (
              <option value={activeRepoId} style={{ backgroundColor: "var(--orion-surface)", color: "var(--orion-text)" }}>
                Unavailable repository ({activeRepoId})
              </option>
            )}
            {repos.map((r) => (
              <option
                key={r.id}
                value={r.id}
                style={{ backgroundColor: "var(--orion-surface)", color: "var(--orion-text)" }}
              >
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
        className="flex-1 resize-none bg-transparent text-[14px] focus:outline-none leading-relaxed py-1.5 px-1 max-h-[160px] overflow-y-auto"
        style={{ color: "var(--orion-text)" }}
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
            <div
              className="absolute right-0 bottom-full mb-3 w-64 rounded-xl border shadow-2xl py-1.5 z-50 max-h-72 overflow-y-auto"
              style={{
                backgroundColor: "var(--orion-surface)",
                borderColor: "var(--orion-border)",
              }}
            >
              {providers.length === 0 ? (
                <div className="px-3 py-2 text-xs" style={{ color: "var(--orion-text-secondary)" }}>
                  No models discovered
                </div>
              ) : (
                providers.map((p) => (
                  <div key={p.name} className="py-1">
                    <div
                      className="px-3 py-1 text-[10px] font-semibold tracking-wider uppercase flex items-center justify-between"
                      style={{ color: "var(--orion-text-secondary)" }}
                    >
                      <span>{p.name}</span>
                      <span
                        className="text-[9px]"
                        style={{
                          color: p.has_api_key ? "var(--success)" : "var(--orion-text-secondary)",
                        }}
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
                          className="w-full flex items-center justify-between px-3 py-1.5 text-xs text-left transition cursor-pointer"
                          style={{
                            backgroundColor: isSelected ? "var(--orion-surface-selected)" : "transparent",
                            color: isSelected ? "var(--orion-text)" : "var(--orion-text-secondary)",
                            fontWeight: isSelected ? 500 : 400,
                          }}
                        >
                          <span className="truncate">{m}</span>
                          {isSelected && (
                            <Check className="h-3.5 w-3.5 shrink-0 ml-2" style={{ color: "var(--success)" }} />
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
            className="flex h-8 w-8 items-center justify-center rounded-full transition duration-150 shadow-sm active:scale-95 cursor-pointer"
            style={{
              backgroundColor: "var(--orion-accent)",
              color: "var(--orion-accent-foreground)",
            }}
            title="Send prompt (Enter)"
          >
            <ArrowUp className="h-4 w-4" strokeWidth={2.5} />
          </button>
        ) : (
          <button
            type="button"
            className="flex h-8 w-8 items-center justify-center rounded-full transition duration-150 shadow-sm cursor-pointer"
            style={{
              backgroundColor: "var(--orion-accent)",
              color: "var(--orion-accent-foreground)",
            }}
            title="Voice mode"
          >
            {/* 4-bar sound wave icon */}
            <div className="flex items-center gap-[2.5px] justify-center h-3.5">
              <span className="w-[2px] h-2.5 rounded-full" style={{ backgroundColor: "var(--orion-accent-foreground)" }}></span>
              <span className="w-[2px] h-4 rounded-full" style={{ backgroundColor: "var(--orion-accent-foreground)" }}></span>
              <span className="w-[2px] h-2 rounded-full" style={{ backgroundColor: "var(--orion-accent-foreground)" }}></span>
              <span className="w-[2px] h-3 rounded-full" style={{ backgroundColor: "var(--orion-accent-foreground)" }}></span>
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
    <div
      className="flex-1 flex flex-col h-full overflow-hidden select-none"
      style={{
        backgroundColor: "var(--orion-bg)",
        color: "var(--orion-text)",
      }}
    >
      {/* Top Bar: Centered Chat / Work segmented control */}
      <header
        className="flex h-12 items-center justify-between px-4 border-b shrink-0 z-20"
        style={{
          backgroundColor: "var(--orion-bg)",
          borderColor: "var(--orion-border)",
        }}
      >
        {/* Left: Active session title & new task action */}
        <div className="flex items-center gap-2 min-w-0">
          {currentSessionId ? (
            <div className="flex items-center gap-2">
              <button
                onClick={handleResetToNew}
                className="flex items-center gap-1.5 px-2 py-1 rounded-md border text-xs transition cursor-pointer"
                style={{
                  backgroundColor: "var(--orion-surface)",
                  borderColor: "var(--orion-border)",
                  color: "var(--orion-text-secondary)",
                }}
                title="New Chat"
              >
                <SquarePen className="h-3.5 w-3.5" />
                <span className="hidden sm:inline">New chat</span>
              </button>
              <span
                className="text-xs font-medium truncate max-w-[200px]"
                style={{ color: "var(--orion-text)" }}
              >
                {currentSession?.title || "Conversation"}
              </span>
              <span
                className="text-xs truncate max-w-[280px]"
                style={{ color: "var(--orion-text-secondary)" }}
                title={currentSession?.pinned_commit_sha || undefined}
              >
                {loadingSession ? "Loading session…" : activeRepository?.full_name || currentSession?.repo_id || "No repository"}
                {currentSession?.pinned_commit_sha ? ` @ ${currentSession.pinned_commit_sha.slice(0, 12)}` : ""}
              </span>
            </div>
          ) : (
            <div className="w-16" />
          )}
        </div>

        {/* Center: Segmented Chat / Work Control */}
        <div
          className="flex items-center rounded-full p-1 border"
          style={{
            backgroundColor: "var(--orion-surface)",
            borderColor: "var(--orion-border)",
          }}
        >
          <button
            onClick={() => setActiveTab("chat")}
            className="rounded-full px-5 py-1 text-xs font-medium transition duration-150 cursor-pointer"
            style={
              activeTab === "chat"
                ? {
                    backgroundColor: "var(--orion-surface-selected)",
                    color: "var(--orion-text)",
                  }
                : { color: "var(--orion-text-secondary)" }
            }
          >
            Chat
          </button>
          <button
            onClick={() => setActiveTab("work")}
            className="rounded-full px-5 py-1 text-xs font-medium transition duration-150 cursor-pointer"
            style={
              activeTab === "work"
                ? {
                    backgroundColor: "var(--orion-surface-selected)",
                    color: "var(--orion-text)",
                  }
                : { color: "var(--orion-text-secondary)" }
            }
          >
            Work
          </button>
        </div>

        {/* Right: Refresh / status */}
        <div className="flex items-center gap-2 min-w-0">
          {currentSessionId && (
            <button
              onClick={() => loadSession(currentSessionId)}
              className="p-1.5 rounded transition cursor-pointer"
              style={{ color: "var(--orion-text-secondary)" }}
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
                      <div
                        className="max-w-[75%] rounded-2xl px-4 py-2.5 text-[14px] leading-relaxed shadow-sm"
                        style={{
                          backgroundColor: "var(--orion-input)",
                          color: "var(--orion-text)",
                        }}
                      >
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
                            <span className="text-xs font-semibold" style={{ color: "var(--orion-text)" }}>
                              ORION Agent
                            </span>
                            <span
                              className="text-[10px] font-mono"
                              style={{ color: "var(--orion-text-secondary)" }}
                            >
                              {new Date(m.created_at).toLocaleTimeString([], {
                                hour: "2-digit",
                                minute: "2-digit",
                                hour12: preferences?.general.timestamp_format === "absolute_12h",
                              })}
                            </span>
                          </div>

                          {/* Collapsible Reasoning & Plan */}
                          {m.reasoning_content && (
                            <div
                              className="mb-3 rounded-xl border p-3 text-xs"
                              style={{
                                backgroundColor: "var(--orion-surface)",
                                borderColor: "var(--orion-border)",
                                color: "var(--orion-text-secondary)",
                              }}
                            >
                              <div
                                className="flex items-center gap-1.5 font-medium mb-1"
                                style={{ color: "var(--orion-text)" }}
                              >
                                <Cpu className="h-3.5 w-3.5" style={{ color: "var(--orion-text-secondary)" }} />
                                <span>Agent Reasoning & Plan</span>
                              </div>
                              <div className="font-mono text-[11px] whitespace-pre-wrap leading-relaxed">
                                {m.reasoning_content}
                              </div>
                            </div>
                          )}

                          {/* Tool Invocation Record */}
                          {m.tool_call_json && (
                            <div
                              className="mb-3 rounded-lg border px-3 py-2 text-xs font-mono flex items-center justify-between"
                              style={{
                                backgroundColor: "var(--orion-surface)",
                                borderColor: "var(--orion-border)",
                                color: "var(--orion-text-secondary)",
                              }}
                            >
                              <div className="flex items-center gap-2 truncate">
                                <TerminalIcon className="h-3.5 w-3.5 text-[#D4A557]" />
                                <span>
                                  Tool:{" "}
                                  <span style={{ color: "var(--orion-text)" }}>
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
                  <div className="flex items-center gap-2 text-xs py-1" style={{ color: "var(--orion-text-secondary)" }}>
                    <span
                      className="inline-block h-2 w-2 rounded-full animate-ping"
                      style={{ backgroundColor: "var(--orion-accent)" }}
                    />
                    <span>ORION is reasoning...</span>
                  </div>
                </div>
              )}

              <div ref={messagesEndRef} />
            </div>
          </div>

          {/* Bottom Pinned Pill Composer */}
          <div
            className="w-full flex flex-col items-center px-4 pb-4 pt-1 shrink-0 border-t"
            style={{
              backgroundColor: "var(--orion-bg)",
              borderColor: "var(--orion-border)",
            }}
          >
            {error && (
              <div className="mb-2 text-xs text-[#D96B6B] bg-[#D96B6B]/10 border border-[#D96B6B]/30 px-3 py-1.5 rounded-lg max-w-[760px] w-full text-center">
                {error}
              </div>
            )}
            {renderPillComposer(true)}
            <div className="text-[11px] text-center pt-2" style={{ color: "var(--orion-text-secondary)" }}>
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
            <h1 className="text-[32px] font-normal tracking-tight mb-6 text-center" style={{ color: "var(--orion-text)" }}>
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
                    className="flex items-center gap-3.5 text-left text-[14px] transition duration-150 group cursor-pointer w-fit hover:opacity-90"
                    style={{ color: "var(--orion-text-secondary)" }}
                  >
                    <Icon
                      className="h-4.5 w-4.5 transition shrink-0"
                      strokeWidth={1.75}
                    />
                    <span>{s.text}</span>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Bottom Subtle Disclaimer */}
          <div className="text-[11px] text-center pb-1" style={{ color: "var(--orion-text-secondary)" }}>
            ORION may produce bugs or unintended patches. Verify code changes before merging.
          </div>
        </div>
      )}
    </div>
  );
}

export default function OrionHomePage() {
  return (
    <Suspense fallback={<div className="flex-1" style={{ backgroundColor: "var(--orion-bg)" }} />}>
      <OrionHomeContent />
    </Suspense>
  );
}
