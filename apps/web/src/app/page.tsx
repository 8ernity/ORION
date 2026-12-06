"use client";

import React, { Suspense, useEffect, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import {
  ArrowDown,
  FolderGit2,
  GitPullRequest,
  RefreshCw,
  ShieldCheck,
  SquarePen,
  Wrench,
} from "lucide-react";
import { api } from "../lib/api-client";
import {
  MessageRecord,
  ProviderInfo,
  RepositorySummary,
  SessionSummary,
} from "../types/contracts";
const WorkspaceView = React.lazy(() =>
  import("../components/workspace/workspace-view").then((m) => ({ default: m.WorkspaceView }))
);
import { useSettingsTheme } from "../components/theme/ThemeProvider";
import { ChatComposer, AttachedContextFile } from "../components/chat/ChatComposer";
import { ChatWorkSwitcher } from "../components/chat/ChatWorkSwitcher";
import { ConversationMessage } from "../components/chat/ConversationMessage";

function readStoredActiveRepoId(): string | null {
  if (typeof window === "undefined") return null;
  try {
    return window.localStorage?.getItem("orion_active_repo_id") || null;
  } catch {
    return null;
  }
}

function OrionHomeContent() {
  const searchParams = useSearchParams();
  const sessionQueryId = searchParams.get("session");
  const { preferences } = useSettingsTheme();
  const [chosenTab, setActiveTab] = useState<"chat" | "work" | null>(null);
  const activeTab = chosenTab ?? preferences?.general.default_mode ?? "chat";

  useEffect(() => {
    if (typeof window === "undefined") return;
    window.dispatchEvent(new CustomEvent("orion:work-mode", { detail: { active: activeTab === "work" } }));
    return () => {
      window.dispatchEvent(new CustomEvent("orion:work-mode", { detail: { active: false } }));
    };
  }, [activeTab]);
  const [prompt, setPrompt] = useState("");
  const [chosenModel, setModel] = useState<string | null>(null);
  const [chosenRepo, setSelectedRepo] = useState<string | null>(() => readStoredActiveRepoId());
  const [repos, setRepos] = useState<RepositorySummary[]>([]);
  const [providers, setProviders] = useState<ProviderInfo[]>([]);
  const validChosenRepo =
    chosenRepo && (repos.length === 0 || repos.some((r) => r.id === chosenRepo))
      ? chosenRepo
      : null;
  const validDefaultRepo =
    preferences?.general.default_repo_id &&
    (repos.length === 0 || repos.some((r) => r.id === preferences.general.default_repo_id))
      ? preferences.general.default_repo_id
      : null;
  const selectedRepo = validChosenRepo ?? validDefaultRepo ?? repos[0]?.id ?? "";
  const configured = providers.find((provider) => provider.has_api_key && provider.models.length);
  const model =
    chosenModel ||
    preferences?.personalization.default_model ||
    (configured ? `${configured.name}:${configured.models[0]}` : "gemini:gemini-3.8-flash");

  const [submitting, setSubmitting] = useState(false);
  const [sendingMessage, setSendingMessage] = useState(false);
  const [pendingStartedAt, setPendingStartedAt] = useState<number | null>(null);
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [showContextPopover, setShowContextPopover] = useState(false);

  // Active conversation state
  const [currentSessionId, setCurrentSessionId] = useState<string | null>(null);
  const [currentSession, setCurrentSession] = useState<SessionSummary | null>(null);
  const [loadingSession, setLoadingSession] = useState(false);
  const sessionLoadVersion = useRef(0);
  const [messages, setMessages] = useState<MessageRecord[]>([]);

  // Scroll tracking (auto-scroll only when near bottom)
  const scrollContainerRef = useRef<HTMLDivElement>(null);
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const contextPopoverRef = useRef<HTMLDivElement>(null);
  const isNearBottomRef = useRef(true);
  const [showJumpToLatest, setShowJumpToLatest] = useState(false);

  const activeRepoId = currentSession ? currentSession.repo_id || "" : selectedRepo;
  const activeRepository = repos.find((repo) => repo.id === activeRepoId);

  // Load repositories and providers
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
    return () => {
      active = false;
    };
  }, []);

  // Dismiss context popover on outside click / Escape
  useEffect(() => {
    if (!showContextPopover) return;
    const onDown = (e: MouseEvent) => {
      if (contextPopoverRef.current && !contextPopoverRef.current.contains(e.target as Node)) {
        setShowContextPopover(false);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setShowContextPopover(false);
    };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [showContextPopover]);

  async function loadSession(id: string) {
    const version = ++sessionLoadVersion.current;
    setLoadingSession(true);
    setCurrentSession(null);
    setMessages([]);
    try {
      setCurrentSessionId(id);
      const [sess, msgs] = await Promise.all([api.getSession(id), api.listMessages(id)]);
      if (version !== sessionLoadVersion.current) return;
      setCurrentSession(sess);
      setSelectedRepo(sess.repo_id || "");
      setMessages(msgs);
      if (sess.model) {
        setModel(sess.model);
      }
      isNearBottomRef.current = true;
      setShowJumpToLatest(false);
    } catch (err) {
      if (version === sessionLoadVersion.current) {
        setError(err instanceof Error ? err.message : "Failed to load session");
      }
    } finally {
      if (version === sessionLoadVersion.current) setLoadingSession(false);
    }
  }

  // Sync session with ?session=...
  useEffect(() => {
    if (sessionQueryId) {
      const frame = requestAnimationFrame(() => {
        void loadSession(sessionQueryId);
      });
      return () => cancelAnimationFrame(frame);
    }
    const frame = requestAnimationFrame(() => {
      sessionLoadVersion.current += 1;
      setLoadingSession(false);
      setCurrentSessionId(null);
      setCurrentSession(null);
      setMessages([]);
      const stored = readStoredActiveRepoId();
      if (stored) {
        setSelectedRepo(stored);
      }
    });
    return () => cancelAnimationFrame(frame);
  }, [sessionQueryId]);

  // Global sidebar & desktop menu events
  useEffect(() => {
    const handleNewTaskEvent = () => {
      sessionLoadVersion.current += 1;
      setLoadingSession(false);
      setCurrentSessionId(null);
      setCurrentSession(null);
      setMessages([]);
      setPrompt("");
      setError(null);
      setSelectedRepo(readStoredActiveRepoId());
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

    const handleSetModeEvent = (e: Event) => {
      const custom = e as CustomEvent<{ mode: "chat" | "work" }>;
      if (custom.detail?.mode === "chat" || custom.detail?.mode === "work") {
        setActiveTab(custom.detail.mode);
      }
    };

    const handleToggleModeEvent = () => {
      setActiveTab((prev) => (prev === "work" ? "chat" : "work"));
    };

    const handleActiveRepoChanged = (e: Event) => {
      const custom = e as CustomEvent<{ repoId?: string }>;
      setSelectedRepo(custom.detail?.repoId || null);
    };

    const handleStorageChange = (e: StorageEvent) => {
      if (e.key === "orion_active_repo_id") {
        setSelectedRepo(e.newValue || null);
      }
    };

    window.addEventListener("orion:new-task", handleNewTaskEvent);
    window.addEventListener("orion:session-selected", handleSessionSelectedEvent);
    window.addEventListener("orion:set-mode", handleSetModeEvent);
    window.addEventListener("orion:toggle-mode", handleToggleModeEvent);
    window.addEventListener("orion:active-repo-changed", handleActiveRepoChanged);
    window.addEventListener("storage", handleStorageChange);
    return () => {
      window.removeEventListener("orion:new-task", handleNewTaskEvent);
      window.removeEventListener("orion:session-selected", handleSessionSelectedEvent);
      window.removeEventListener("orion:set-mode", handleSetModeEvent);
      window.removeEventListener("orion:toggle-mode", handleToggleModeEvent);
      window.removeEventListener("orion:active-repo-changed", handleActiveRepoChanged);
      window.removeEventListener("storage", handleStorageChange);
    };
  }, []);

  // Live elapsed counter while waiting for a new or follow-up response
  useEffect(() => {
    if (pendingStartedAt === null) {
      return;
    }
    const interval = window.setInterval(() => {
      setElapsedSeconds(Math.max(0, Math.floor((Date.now() - pendingStartedAt) / 1000)));
    }, 250);
    return () => {
      window.clearInterval(interval);
    };
  }, [pendingStartedAt]);

  // Preserve reading position when scrolled up; auto-scroll only when near bottom
  useEffect(() => {
    if (isNearBottomRef.current) {
      messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
    }
  }, [messages, sendingMessage]);

  const handleThreadScroll = () => {
    const el = scrollContainerRef.current;
    if (!el) return;
    const distanceFromBottom = el.scrollHeight - el.scrollTop - el.clientHeight;
    const nearBottom = distanceFromBottom < 80;
    isNearBottomRef.current = nearBottom;
    setShowJumpToLatest(!nearBottom && messages.length > 0);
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
    if (typeof window !== "undefined") {
      try {
        if (repoId) {
          window.localStorage?.setItem("orion_active_repo_id", repoId);
        } else {
          window.localStorage?.removeItem("orion_active_repo_id");
        }
        window.dispatchEvent?.(
          new CustomEvent("orion:active-repo-changed", { detail: { repoId } }),
        );
      } catch {
        // Ignore storage errors
      }
    }
    window.history.pushState(null, "", "/");
  }

  const handleSendMessage = async (customPrompt?: string, attachments: AttachedContextFile[] = []) => {
    let textToSubmit = (customPrompt ?? prompt).trim();
    if (attachments.length > 0) {
      const snippetBlock = attachments
        .map((a) => `\n\n--- Attached snippet: ${a.name} ---\n\`\`\`\n${a.content}\n\`\`\``)
        .join("");
      textToSubmit = `${textToSubmit}${snippetBlock}`.trim();
    }
    if (!textToSubmit || submitting || sendingMessage || loadingSession || (currentSessionId && !currentSession)) {
      return;
    }

    try {
      setError(null);
      isNearBottomRef.current = true;
      setShowJumpToLatest(false);

      if (!currentSessionId) {
        if (selectedRepo && !activeRepository) {
          throw new Error("The selected repository is no longer available. Select an authorized repository.");
        }
        const startedAt = Date.now();
        const optimisticUserMsg: MessageRecord = {
          id: `temp-user-${startedAt}`,
          session_id: "pending",
          role: "user",
          content: textToSubmit,
          created_at: new Date(startedAt).toISOString(),
        };
        setMessages([optimisticUserMsg]);
        if (!customPrompt) setPrompt("");
        setElapsedSeconds(0);
        setPendingStartedAt(startedAt);
        setSubmitting(true);
        const session = await api.createSession({
          title: textToSubmit.split("\n")[0].slice(0, 48) || "New Task",
          repo_id: selectedRepo || null,
          workspace_id: activeRepository?.workspace_id,
          model,
          mode: activeTab === "chat" ? "interactive" : "autonomous",
          permission_profile: "standard",
          initial_prompt: textToSubmit,
        });

        setCurrentSessionId(session.id);
        setCurrentSession(session);
        const initialMsgs = await api.listMessages(session.id);
        const elapsedMs = Date.now() - startedAt;
        setMessages(
          initialMsgs.map((item, idx) =>
            idx === initialMsgs.length - 1 &&
            item.role === "assistant" &&
            typeof item.verification_json?.duration_ms !== "number"
              ? {
                  ...item,
                  verification_json: {
                    ...(item.verification_json || {}),
                    duration_ms: elapsedMs,
                  },
                }
              : item,
          ),
        );

        if (typeof window !== "undefined") {
          window.history.pushState(null, "", `/?session=${session.id}`);
          window.dispatchEvent(new CustomEvent("orion:session-created", { detail: session }));
          window.dispatchEvent(new CustomEvent("orion:session-selected", { detail: { sessionId: session.id } }));
        }
        setPendingStartedAt(null);
        setSubmitting(false);
      } else {
        const startedAt = Date.now();
        const optimisticUserMsg: MessageRecord = {
          id: `temp-${startedAt}`,
          session_id: currentSessionId,
          role: "user",
          content: textToSubmit,
          created_at: new Date(startedAt).toISOString(),
        };
        setMessages((prev) => [...prev, optimisticUserMsg]);
        if (!customPrompt) setPrompt("");
        setElapsedSeconds(0);
        setPendingStartedAt(startedAt);
        setSendingMessage(true);

        await api.postMessage(currentSessionId, textToSubmit, "user", model);
        const updatedMsgs = await api.listMessages(currentSessionId);
        const elapsedMs = Date.now() - startedAt;
        setMessages(
          updatedMsgs.map((item, idx) =>
            idx === updatedMsgs.length - 1 &&
            item.role === "assistant" &&
            typeof item.verification_json?.duration_ms !== "number"
              ? {
                  ...item,
                  verification_json: {
                    ...(item.verification_json || {}),
                    duration_ms: elapsedMs,
                  },
                }
              : item,
          ),
        );
        setPendingStartedAt(null);
        setSendingMessage(false);
      }
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to process request");
      if (!currentSessionId) {
        setMessages([]);
        if (!customPrompt) setPrompt(textToSubmit);
      }
      setPendingStartedAt(null);
      setSubmitting(false);
      setSendingMessage(false);
    }
  };

  const handleResetToNew = () => {
    setCurrentSessionId(null);
    setCurrentSession(null);
    setMessages([]);
    setPrompt("");
    setError(null);
    if (typeof window !== "undefined") {
      window.history.pushState(null, "", "/");
      window.dispatchEvent(new CustomEvent("orion:new-task"));
    }
  };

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
    const short = modelName.split("/").pop() || modelName;
    return short.length > 20 ? `${short.slice(0, 18)}…` : short;
  };

  if (activeTab === "work") {
    return (
      <Suspense fallback={<div className="flex-1 flex items-center justify-center text-xs text-[var(--orion-text-muted)]">Loading ORION IDE...</div>}>
        <WorkspaceView
          initialSessionId={currentSessionId ?? undefined}
          viewMode="work"
          onTabChange={(tab) => setActiveTab(tab)}
        />
      </Suspense>
    );
  }

  const hasConversation = Boolean(messages.length > 0 && (currentSessionId || submitting));
  const thinkingStageLabel =
    elapsedSeconds < 2
      ? "Connecting to workspace…"
      : elapsedSeconds < 6
        ? activeRepoId
          ? "Inspecting repository & running checks…"
          : "Reviewing workspace context…"
        : "Analyzing results & preparing answer…";

  return (
    <div
      className="flex-1 flex flex-col h-full min-w-0 overflow-hidden"
      style={{
        backgroundColor: "var(--orion-bg)",
        color: "var(--orion-text)",
      }}
    >
      {/* Minimal Content Header (50px; borderless on clean Home hero) */}
      <header
        className={`flex h-[50px] shrink-0 items-center justify-between gap-4 px-5 z-20 ${
          hasConversation ? "border-b" : ""
        }`}
        style={{
          backgroundColor: "var(--orion-bg)",
          borderColor: "var(--orion-border)",
        }}
      >
        {/* Left: Active session title + subtle New Chat trigger when inside a conversation */}
        <div className="flex min-w-0 flex-1 items-center gap-2.5">
          {currentSessionId && (
            <>
              <button
                type="button"
                onClick={handleResetToNew}
                className="flex h-8 w-8 items-center justify-center rounded-lg transition hover:bg-[var(--orion-surface-hover)] cursor-pointer focus:outline-none focus-visible:ring-2"
                style={{ color: "var(--orion-text-secondary)" }}
                title="New conversation"
                aria-label="New conversation"
              >
                <SquarePen className="h-4 w-4" />
              </button>
              <span className="truncate text-[14px] font-medium" style={{ color: "var(--orion-text)" }}>
                {loadingSession ? "Loading conversation…" : currentSession?.title || "Conversation"}
              </span>
            </>
          )}
        </div>

        {/* Center: Quiet Chat / Work Segmented Switcher */}
        <div className="flex shrink-0 items-center justify-center">
          <ChatWorkSwitcher mode={activeTab} onChange={setActiveTab} />
        </div>

        {/* Right: Concise Repository Context Popover & Refresh when in session */}
        <div className="flex min-w-0 flex-1 items-center justify-end gap-1.5">
          {currentSessionId && (
            <>
              <div ref={contextPopoverRef} className="relative">
                <button
                  type="button"
                  onClick={() => setShowContextPopover((v) => !v)}
                  className="inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-[12px] transition hover:bg-[var(--orion-surface-hover)] cursor-pointer"
                  style={{
                    backgroundColor: "var(--orion-surface)",
                    borderColor: "var(--orion-border)",
                    color: "var(--orion-text-secondary)",
                  }}
                  title="Inspect active repository and commit binding"
                >
                  <FolderGit2 className="h-3.5 w-3.5 shrink-0" />
                  <span className="max-w-[140px] truncate" style={{ color: "var(--orion-text)" }}>
                    {activeRepository?.full_name || currentSession?.repo_id || "No repository"}
                  </span>
                </button>

                {showContextPopover && (
                  <div
                    className="absolute right-0 top-full mt-1.5 w-72 rounded-xl border p-3.5 text-[12.5px] shadow-2xl z-50 space-y-2"
                    style={{
                      backgroundColor: "var(--orion-surface)",
                      borderColor: "var(--orion-border)",
                      color: "var(--orion-text)",
                    }}
                  >
                    <div className="font-semibold text-[13px]">Bound Repository Context</div>
                    <div className="space-y-1 text-[12px]" style={{ color: "var(--orion-text-secondary)" }}>
                      <div className="flex justify-between gap-2">
                        <span>Repository</span>
                        <span className="truncate font-medium" style={{ color: "var(--orion-text)" }}>
                          {activeRepository?.full_name || currentSession?.repo_id || "None"}
                        </span>
                      </div>
                      <div className="flex justify-between gap-2">
                        <span>Branch</span>
                        <span className="font-mono" style={{ color: "var(--orion-text)" }}>
                          {activeRepository?.default_branch || "—"}
                        </span>
                      </div>
                      <div className="flex justify-between gap-2">
                        <span>Pinned SHA</span>
                        <span className="font-mono" style={{ color: "var(--orion-text)" }}>
                          {currentSession?.pinned_commit_sha
                            ? currentSession.pinned_commit_sha.slice(0, 12)
                            : "Unpinned"}
                        </span>
                      </div>
                    </div>
                  </div>
                )}
              </div>

              <button
                type="button"
                onClick={() => loadSession(currentSessionId)}
                className="flex h-8 w-8 items-center justify-center rounded-lg transition hover:bg-[var(--orion-surface-hover)] cursor-pointer"
                style={{ color: "var(--orion-text-secondary)" }}
                title="Refresh conversation"
                aria-label="Refresh conversation"
              >
                <RefreshCw className="h-3.5 w-3.5" />
              </button>
            </>
          )}
        </div>
      </header>

      {/* Main Content Body */}
      {hasConversation ? (
        <div className="relative flex-1 flex flex-col min-h-0 overflow-hidden">
          <div
            ref={scrollContainerRef}
            onScroll={handleThreadScroll}
            className="flex-1 overflow-y-auto px-4 sm:px-6 py-7 w-full"
          >
            <div
              className="mx-auto w-full space-y-7"
              style={{ maxWidth: "var(--orion-chat-max-w)" }}
            >
              {messages.map((m) => (
                <ConversationMessage
                  key={m.id}
                  message={m}
                  timestampFormat={preferences?.general.timestamp_format}
                  onMessageUpdated={(updated) =>
                    setMessages((prev) => prev.map((item) => (item.id === updated.id ? updated : item)))
                  }
                />
              ))}

              {(submitting || sendingMessage) && (
                <div className="flex items-start gap-3.5 py-1 text-[13px]" style={{ color: "var(--orion-text-secondary)" }}>
                  <div
                    className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full border"
                    style={{
                      backgroundColor: "var(--orion-surface)",
                      borderColor: "var(--orion-border)",
                    }}
                  >
                    <span
                      className="inline-block h-2 w-2 rounded-full animate-ping"
                      style={{ backgroundColor: "var(--orion-accent)" }}
                    />
                  </div>
                  <div className="space-y-1 pt-0.5">
                    <div className="flex items-center gap-2 font-medium" style={{ color: "var(--orion-text)" }}>
                      <span className="animate-pulse">Thinking…</span>
                      <span className="font-mono text-[11.5px] opacity-75" style={{ color: "var(--orion-text-secondary)" }}>
                        {elapsedSeconds}s
                      </span>
                    </div>
                    <div className="text-[12px] opacity-80">{thinkingStageLabel}</div>
                  </div>
                </div>
              )}

              <div ref={messagesEndRef} />
            </div>
          </div>

          {showJumpToLatest && (
            <div className="pointer-events-none absolute bottom-32 left-0 right-0 flex justify-center z-20">
              <button
                type="button"
                onClick={() => {
                  isNearBottomRef.current = true;
                  setShowJumpToLatest(false);
                  messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
                }}
                className="pointer-events-auto inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-[12px] font-medium shadow-md transition hover:bg-[var(--orion-surface-hover)] cursor-pointer"
                style={{
                  backgroundColor: "var(--orion-surface)",
                  borderColor: "var(--orion-border)",
                  color: "var(--orion-text)",
                }}
              >
                <ArrowDown className="h-3.5 w-3.5" />
                <span>Jump to latest</span>
              </button>
            </div>
          )}

          <div
            className="w-full flex flex-col items-center px-4 sm:px-6 pb-3.5 pt-2 shrink-0"
            style={{ backgroundColor: "var(--orion-bg)" }}
          >
            {error && (
              <div
                className="mb-2.5 text-[12.5px] text-[#D96B6B] bg-[#D96B6B]/10 border border-[#D96B6B]/30 px-3.5 py-2 rounded-xl w-full text-center"
                style={{ maxWidth: "var(--orion-chat-max-w)" }}
              >
                {error}
              </div>
            )}
            <ChatComposer
              prompt={prompt}
              onPromptChange={setPrompt}
              onSend={(atts) => void handleSendMessage(undefined, atts)}
              activeTab={activeTab}
              disabled={submitting || loadingSession}
              sending={sendingMessage}
              isPinned
              repos={repos}
              activeRepoId={activeRepoId}
              activeRepository={activeRepository}
              sessionBound={Boolean(currentSessionId)}
              onSelectRepository={selectRepository}
              providers={providers}
              model={model}
              onSelectModel={setModel}
              modelDisplayLabel={getModelDisplayLabel()}
            />
            <div className="text-[11.5px] text-center pt-2" style={{ color: "var(--orion-text-secondary)" }}>
              ORION may produce bugs or unintended patches. Verify code changes before merging.
            </div>
          </div>
        </div>
      ) : (
        /* Fresh Welcome Screen (balanced slightly above geometric center) */
        <div className="flex-1 flex flex-col px-4 sm:px-6 overflow-y-auto">
          <div className="flex-[0.8]" />

          <div className="mx-auto w-full flex flex-col items-center" style={{ maxWidth: "min(100%, 800px)" }}>
            <h1
              className="text-[30px] sm:text-[32px] font-medium tracking-[-0.02em] mb-6 text-center"
              style={{ color: "var(--orion-text)" }}
            >
              What shall we build?
            </h1>

            <ChatComposer
              prompt={prompt}
              onPromptChange={setPrompt}
              onSend={(atts) => void handleSendMessage(undefined, atts)}
              activeTab={activeTab}
              disabled={submitting || loadingSession}
              sending={sendingMessage}
              repos={repos}
              activeRepoId={activeRepoId}
              activeRepository={activeRepository}
              sessionBound={Boolean(currentSessionId)}
              onSelectRepository={selectRepository}
              providers={providers}
              model={model}
              onSelectModel={setModel}
              modelDisplayLabel={getModelDisplayLabel()}
            />

            {error && (
              <div className="mt-3 text-[12.5px] text-[#D96B6B] bg-[#D96B6B]/10 border border-[#D96B6B]/30 px-3.5 py-2 rounded-xl w-full text-center">
                {error}
              </div>
            )}

            <div className="w-full mt-6 flex flex-col space-y-2.5 pl-3">
              {suggestions.map((s, idx) => {
                const Icon = s.icon;
                return (
                  <button
                    key={idx}
                    type="button"
                    onClick={() => void handleSendMessage(s.prompt)}
                    className="flex items-center gap-3 rounded-lg px-2 py-1.5 text-left text-[13.5px] transition hover:bg-[var(--orion-surface-hover)] hover:text-[var(--orion-text)] cursor-pointer w-fit focus:outline-none focus-visible:ring-2"
                    style={{ color: "var(--orion-text-secondary)" }}
                  >
                    <Icon className="h-4 w-4 shrink-0 opacity-75" strokeWidth={1.75} />
                    <span>{s.text}</span>
                  </button>
                );
              })}
            </div>
          </div>

          <div className="flex-[1.2]" />

          <div
            className="text-[11.5px] text-center pb-3.5 pt-2 shrink-0"
            style={{ color: "var(--orion-text-secondary)" }}
          >
            ORION may produce bugs or unintended patches. Verify code changes before merging.
          </div>
        </div>
      )}
    </div>
  );
}

export default function OrionHomePage() {
  return (
    <Suspense
      fallback={
        <div
          className="flex-1 h-full w-full"
          style={{ backgroundColor: "var(--orion-bg)" }}
        />
      }
    >
      <OrionHomeContent />
    </Suspense>
  );
}
