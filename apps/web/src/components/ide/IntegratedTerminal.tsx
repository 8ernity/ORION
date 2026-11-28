"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import "@xterm/xterm/css/xterm.css";
import {
  AlertTriangle,
  CheckCircle2,
  GitCompare,
  Plus,
  RotateCcw,
  Search,
  Square,
  Terminal as TerminalIcon,
  Trash2,
  X,
  XCircle,
} from "lucide-react";
import { api } from "../../lib/api-client";
import type { TerminalSessionInfo, WorkspaceRuntimeStatus } from "../../types/contracts";

export interface TerminalTabInstance {
  id: string;
  label: string;
  shell: string;
  status: "connecting" | "connected" | "exited" | "unavailable" | "disconnected";
  exitCode?: number | null;
  error?: string;
}

export interface DiagnosticProblem {
  source: string;
  message: string;
  severity: "error" | "warning" | "info";
  path?: string;
  line?: number;
}

export interface VerificationItem {
  check_name: string;
  passed: boolean;
  summary?: string;
}

interface IntegratedTerminalProps {
  workspaceId: string | null;
  runtimeStatus: WorkspaceRuntimeStatus | null;
  gitDiffText: string;
  problems: DiagnosticProblem[];
  verifications: VerificationItem[];
  onRefreshDiff?: () => void;
  onTerminalStateChange?: (state: { status: string; activeCount: number; recentOutput: string }) => void;
  onCloseBottomPanel?: () => void;
}

interface XtermBinding {
  term: import("@xterm/xterm").Terminal;
  fit: import("@xterm/addon-fit").FitAddon;
  search: import("@xterm/addon-search").SearchAddon;
  ws: WebSocket | null;
}

export function IntegratedTerminal({
  workspaceId,
  runtimeStatus,
  gitDiffText,
  problems,
  verifications,
  onRefreshDiff,
  onTerminalStateChange,
  onCloseBottomPanel,
}: IntegratedTerminalProps) {
  const [bottomTab, setBottomTab] = useState<"terminal" | "diff" | "problems" | "checks">("terminal");
  const [terminals, setTerminals] = useState<TerminalTabInstance[]>([]);
  const [activeTerminalId, setActiveTerminalId] = useState<string | null>(null);
  const [searchOpen, setSearchOpen] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");
  const [creating, setCreating] = useState(false);

  const hostRef = useRef<HTMLDivElement>(null);
  const bindingsRef = useRef<Map<string, XtermBinding>>(new Map());
  const containersRef = useRef<Map<string, HTMLDivElement>>(new Map());
  const outputTailRef = useRef<string>("");

  const notifyParent = useCallback(
    (list: TerminalTabInstance[]) => {
      const connected = list.some((t) => t.status === "connected");
      const anyExited = list.some((t) => t.status === "exited");
      const status =
        runtimeStatus && !runtimeStatus.terminal_available
          ? "Execution Unavailable"
          : connected
            ? "Terminal Connected"
            : anyExited
              ? "Terminal Exited"
              : list.length > 0
                ? "Connecting..."
                : "No Terminal";
      onTerminalStateChange?.({
        status,
        activeCount: list.filter((t) => t.status === "connected" || t.status === "connecting").length,
        recentOutput: outputTailRef.current,
      });
    },
    [onTerminalStateChange, runtimeStatus]
  );

  useEffect(() => {
    notifyParent(terminals);
  }, [terminals, notifyParent]);

  const destroyBinding = useCallback((terminalId: string) => {
    const binding = bindingsRef.current.get(terminalId);
    if (binding) {
      try {
        binding.ws?.close();
      } catch {
        // Ignore close errors
      }
      try {
        binding.term.dispose();
      } catch {
        // Ignore dispose errors
      }
      bindingsRef.current.delete(terminalId);
    }
    const el = containersRef.current.get(terminalId);
    if (el && el.parentElement) {
      el.parentElement.removeChild(el);
    }
    containersRef.current.delete(terminalId);
  }, []);

  const attachXtermAndSocket = useCallback(
    async (info: TerminalSessionInfo, wsUrl: string) => {
      if (!hostRef.current) return;
      const [{ Terminal }, { FitAddon }, { SearchAddon }] = await Promise.all([
        import("@xterm/xterm"),
        import("@xterm/addon-fit"),
        import("@xterm/addon-search"),
      ]);

      const container = document.createElement("div");
      container.className = "w-full h-full";
      container.style.display = "block";
      hostRef.current.appendChild(container);
      containersRef.current.set(info.terminal_id, container);

      const term = new Terminal({
        cursorBlink: true,
        fontSize: 12,
        fontFamily: "var(--font-mono), Consolas, 'Courier New', monospace",
        scrollback: 5000,
        theme: {
          background: "#0b0d12",
          foreground: "#e6edf3",
          cursor: "#58a6ff",
          selectionBackground: "#264f78",
        },
      });
      const fit = new FitAddon();
      const search = new SearchAddon();
      term.loadAddon(fit);
      term.loadAddon(search);
      term.open(container);
      fit.fit();

      const ws = new WebSocket(wsUrl);
      bindingsRef.current.set(info.terminal_id, { term, fit, search, ws });

      ws.onopen = () => {
        setTerminals((prev) =>
          prev.map((t) => (t.id === info.terminal_id ? { ...t, status: "connected" } : t))
        );
        fit.fit();
        ws.send(JSON.stringify({ type: "resize", cols: term.cols, rows: term.rows }));
      };

      ws.onmessage = (ev) => {
        try {
          const frame = JSON.parse(String(ev.data)) as {
            type: string;
            data?: string;
            exit_code?: number;
            status?: string;
          };
          if (frame.type === "output" && frame.data) {
            term.write(frame.data);
            outputTailRef.current = (outputTailRef.current + frame.data).slice(-4000);
          } else if (frame.type === "exit") {
            term.write(`\r\n\x1b[33m[Process exited with code ${frame.exit_code ?? 0}]\x1b[0m\r\n`);
            setTerminals((prev) =>
              prev.map((t) =>
                t.id === info.terminal_id
                  ? { ...t, status: "exited", exitCode: frame.exit_code ?? 0 }
                  : t
              )
            );
          } else if (frame.type === "status" && frame.status === "connected") {
            setTerminals((prev) =>
              prev.map((t) => (t.id === info.terminal_id ? { ...t, status: "connected" } : t))
            );
          }
        } catch {
          term.write(String(ev.data));
        }
      };

      ws.onclose = (ev) => {
        setTerminals((prev) =>
          prev.map((t) =>
            t.id === info.terminal_id && t.status !== "exited"
              ? {
                  ...t,
                  status: ev.code === 4003 ? "unavailable" : "disconnected",
                  error: ev.reason || undefined,
                }
              : t
          )
        );
      };

      term.onData((data) => {
        if (ws.readyState === WebSocket.OPEN) {
          ws.send(JSON.stringify({ type: "input", data }));
        }
      });

      term.onResize(({ cols, rows }) => {
        if (ws.readyState === WebSocket.OPEN) {
          ws.send(JSON.stringify({ type: "resize", cols, rows }));
        }
      });
    },
    []
  );

  const openNewTerminal = useCallback(async () => {
    if (!workspaceId || creating) return;
    if (runtimeStatus && !runtimeStatus.terminal_available) return;
    setCreating(true);
    try {
      const session = await api.createTerminalSession(workspaceId, 120, 32);
      const { ticket } = await api.issueTerminalTicket(workspaceId, session.terminal_id);
      const wsUrl = api.resolveTerminalWsUrl(workspaceId, ticket);
      const tab: TerminalTabInstance = {
        id: session.terminal_id,
        label: session.shell || "shell",
        shell: session.shell || "shell",
        status: "connecting",
      };
      setTerminals((prev) => [...prev, tab]);
      setActiveTerminalId(session.terminal_id);
      setBottomTab("terminal");
      await attachXtermAndSocket(session, wsUrl);
    } catch (err) {
      const message = err instanceof Error ? err.message : "Failed to start interactive terminal";
      const errId = `unavail-${Date.now()}`;
      setTerminals((prev) => [
        ...prev,
        { id: errId, label: "unavailable", shell: "shell", status: "unavailable", error: message },
      ]);
      setActiveTerminalId(errId);
    } finally {
      setCreating(false);
    }
  }, [workspaceId, creating, runtimeStatus, attachXtermAndSocket]);

  // Dispose bindings when workspace changes
  useEffect(() => {
    const map = bindingsRef.current;
    return () => {
      for (const tid of Array.from(map.keys())) {
        destroyBinding(tid);
      }
      setTerminals([]);
      setActiveTerminalId(null);
    };
  }, [workspaceId, destroyBinding]);

  // Toggle visible terminal DOM element and refit on tab switch or resize
  useEffect(() => {
    for (const [tid, el] of containersRef.current.entries()) {
      el.style.display = tid === activeTerminalId && bottomTab === "terminal" ? "block" : "none";
    }
    if (activeTerminalId && bottomTab === "terminal") {
      const binding = bindingsRef.current.get(activeTerminalId);
      if (binding) {
        try {
          binding.fit.fit();
          binding.term.focus();
        } catch {
          // Ignore fit before mount
        }
      }
    }
  }, [activeTerminalId, bottomTab]);

  useEffect(() => {
    if (!hostRef.current) return;
    const observer = new ResizeObserver(() => {
      if (!activeTerminalId || bottomTab !== "terminal") return;
      const binding = bindingsRef.current.get(activeTerminalId);
      if (binding) {
        try {
          binding.fit.fit();
        } catch {
          // Ignore resize error
        }
      }
    });
    observer.observe(hostRef.current);
    return () => observer.disconnect();
  }, [activeTerminalId, bottomTab]);

  const handleCloseTab = async (terminalId: string) => {
    destroyBinding(terminalId);
    setTerminals((prev) => {
      const remaining = prev.filter((t) => t.id !== terminalId);
      if (activeTerminalId === terminalId) {
        setActiveTerminalId(remaining[remaining.length - 1]?.id ?? null);
      }
      return remaining;
    });
    if (workspaceId && !terminalId.startsWith("unavail-")) {
      await api.closeTerminalSession(workspaceId, terminalId).catch(() => {});
    }
  };

  const handleInterrupt = async () => {
    if (!workspaceId || !activeTerminalId) return;
    const binding = bindingsRef.current.get(activeTerminalId);
    if (binding?.ws?.readyState === WebSocket.OPEN) {
      binding.ws.send(JSON.stringify({ type: "interrupt" }));
    } else {
      await api.interruptTerminalSession(workspaceId, activeTerminalId).catch(() => {});
    }
  };

  const activeTerminal = terminals.find((t) => t.id === activeTerminalId) ?? null;

  return (
    <div className="flex flex-col h-full bg-[#0b0d12] border-t border-[var(--orion-border)]">
      {/* Bottom Panel Header */}
      <div className="flex items-center justify-between px-2.5 py-1 border-b border-[var(--orion-border)] bg-[var(--orion-surface)] text-[11px] shrink-0">
        <div className="flex items-center gap-1 overflow-x-auto no-scrollbar">
          <button
            type="button"
            onClick={() => setBottomTab("terminal")}
            className={`px-2 py-1 rounded font-medium flex items-center gap-1.5 ${
              bottomTab === "terminal"
                ? "bg-[var(--orion-accent-dim)] text-[var(--orion-accent)]"
                : "text-[var(--orion-text-muted)] hover:text-[var(--orion-text)]"
            }`}
          >
            <TerminalIcon className="w-3.5 h-3.5" />
            <span>Terminal</span>
          </button>
          <button
            type="button"
            onClick={() => {
              setBottomTab("diff");
              onRefreshDiff?.();
            }}
            className={`px-2 py-1 rounded font-medium flex items-center gap-1.5 ${
              bottomTab === "diff"
                ? "bg-[var(--orion-accent-dim)] text-[var(--orion-accent)]"
                : "text-[var(--orion-text-muted)] hover:text-[var(--orion-text)]"
            }`}
          >
            <GitCompare className="w-3.5 h-3.5" />
            <span>Git Diff</span>
          </button>
          <button
            type="button"
            onClick={() => setBottomTab("problems")}
            className={`px-2 py-1 rounded font-medium flex items-center gap-1.5 ${
              bottomTab === "problems"
                ? "bg-[var(--orion-accent-dim)] text-[var(--orion-accent)]"
                : "text-[var(--orion-text-muted)] hover:text-[var(--orion-text)]"
            }`}
          >
            <AlertTriangle className="w-3.5 h-3.5" />
            <span>Problems ({problems.length})</span>
          </button>
          <button
            type="button"
            onClick={() => setBottomTab("checks")}
            className={`px-2 py-1 rounded font-medium flex items-center gap-1.5 ${
              bottomTab === "checks"
                ? "bg-[var(--orion-accent-dim)] text-[var(--orion-accent)]"
                : "text-[var(--orion-text-muted)] hover:text-[var(--orion-text)]"
            }`}
          >
            <CheckCircle2 className="w-3.5 h-3.5" />
            <span>Checks ({verifications.length})</span>
          </button>

          {bottomTab === "terminal" && terminals.length > 0 && (
            <div className="flex items-center gap-1 ml-2 pl-2 border-l border-[var(--orion-border)]">
              {terminals.map((t, idx) => (
                <div
                  key={t.id}
                  onClick={() => setActiveTerminalId(t.id)}
                  className={`flex items-center gap-1.5 px-2 py-0.5 rounded cursor-pointer ${
                    t.id === activeTerminalId
                      ? "bg-[var(--orion-bg)] text-[var(--orion-text)] border border-[var(--orion-border)]"
                      : "text-[var(--orion-text-muted)] hover:text-[var(--orion-text)]"
                  }`}
                >
                  <span
                    className={`w-1.5 h-1.5 rounded-full ${
                      t.status === "connected"
                        ? "bg-emerald-400"
                        : t.status === "exited"
                          ? "bg-amber-400"
                          : t.status === "unavailable"
                            ? "bg-red-400"
                            : "bg-sky-400 animate-pulse"
                    }`}
                  />
                  <span className="font-mono text-[10px]">
                    {t.shell} #{idx + 1}
                  </span>
                  <button
                    type="button"
                    aria-label="Close terminal tab"
                    onClick={(e) => {
                      e.stopPropagation();
                      void handleCloseTab(t.id);
                    }}
                    className="hover:text-red-400"
                  >
                    <X className="w-3 h-3" />
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="flex items-center gap-1 shrink-0">
          {bottomTab === "terminal" && (
            <>
              <button
                type="button"
                disabled={!workspaceId || creating || Boolean(runtimeStatus && !runtimeStatus.terminal_available)}
                onClick={() => void openNewTerminal()}
                title="New Interactive Terminal"
                className="flex items-center gap-1 px-2 py-0.5 rounded bg-[var(--orion-bg)] border border-[var(--orion-border)] hover:bg-[var(--orion-surface-hover)] text-[var(--orion-text)] disabled:opacity-40"
              >
                <Plus className="w-3 h-3" />
                <span>New</span>
              </button>
              {activeTerminal && (
                <>
                  <button
                    type="button"
                    onClick={() => setSearchOpen((s) => !s)}
                    title="Find in terminal"
                    className="p-1 rounded hover:bg-[var(--orion-surface-hover)] text-[var(--orion-text-muted)]"
                  >
                    <Search className="w-3.5 h-3.5" />
                  </button>
                  <button
                    type="button"
                    onClick={() => bindingsRef.current.get(activeTerminal.id)?.term.clear()}
                    title="Clear terminal"
                    className="p-1 rounded hover:bg-[var(--orion-surface-hover)] text-[var(--orion-text-muted)]"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleInterrupt()}
                    title="Send Ctrl+C Interrupt"
                    className="p-1 rounded hover:bg-amber-500/15 text-amber-400"
                  >
                    <Square className="w-3 h-3" />
                  </button>
                  {activeTerminal.status === "exited" && (
                    <button
                      type="button"
                      onClick={() => {
                        void handleCloseTab(activeTerminal.id);
                        void openNewTerminal();
                      }}
                      title="Restart terminal"
                      className="p-1 rounded hover:bg-[var(--orion-surface-hover)] text-emerald-400"
                    >
                      <RotateCcw className="w-3.5 h-3.5" />
                    </button>
                  )}
                </>
              )}
            </>
          )}
          {onCloseBottomPanel && (
            <button
              type="button"
              onClick={onCloseBottomPanel}
              title="Hide Bottom Panel"
              className="p-1 rounded hover:bg-[var(--orion-surface-hover)] text-[var(--orion-text-muted)]"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          )}
        </div>
      </div>

      {/* Optional Terminal Search Bar */}
      {bottomTab === "terminal" && searchOpen && (
        <div className="flex items-center gap-2 px-3 py-1 bg-[var(--orion-surface)] border-b border-[var(--orion-border)] text-[11px]">
          <Search className="w-3 h-3 text-[var(--orion-text-muted)]" />
          <input
            autoFocus
            value={searchQuery}
            onChange={(e) => {
              setSearchQuery(e.target.value);
              if (activeTerminalId && e.target.value) {
                bindingsRef.current.get(activeTerminalId)?.search.findNext(e.target.value);
              }
            }}
            onKeyDown={(e) => {
              if (e.key === "Enter" && activeTerminalId && searchQuery) {
                bindingsRef.current.get(activeTerminalId)?.search.findNext(searchQuery);
              }
            }}
            placeholder="Find in terminal output..."
            className="flex-1 bg-transparent outline-none text-[var(--orion-text)]"
          />
          <button
            type="button"
            onClick={() => setSearchOpen(false)}
            className="text-[var(--orion-text-muted)] hover:text-[var(--orion-text)]"
          >
            <X className="w-3 h-3" />
          </button>
        </div>
      )}

      {/* Body */}
      <div className="flex-1 min-h-0 relative overflow-hidden">
        {bottomTab === "terminal" && (
          <>
            <div ref={hostRef} className="w-full h-full p-1" />
            {runtimeStatus && !runtimeStatus.terminal_available && (
              <div className="absolute inset-0 flex flex-col items-center justify-center p-6 text-center bg-[#0b0d12]/95">
                <XCircle className="w-7 h-7 text-amber-400 mb-2" />
                <p className="text-[13px] font-medium text-[var(--orion-text)]">Execution Unavailable</p>
                <p className="text-[12px] text-[var(--orion-text-muted)] mt-1 max-w-md">
                  {runtimeStatus.terminal_unavailable_reason ||
                    "Interactive shell execution requires an active Docker sandbox runner or local development sandbox."}
                </p>
              </div>
            )}
            {(!runtimeStatus || runtimeStatus.terminal_available) && terminals.length === 0 && (
              <div className="absolute inset-0 flex flex-col items-center justify-center p-6 text-center bg-[#0b0d12]">
                <TerminalIcon className="w-7 h-7 text-[var(--orion-text-muted)] mb-2 opacity-50" />
                <p className="text-[12px] text-[var(--orion-text-muted)]">
                  Start an interactive sandbox shell inside this repository.
                </p>
                <button
                  type="button"
                  disabled={!workspaceId || creating}
                  onClick={() => void openNewTerminal()}
                  className="mt-3 px-3 py-1.5 rounded-lg bg-[var(--orion-accent)] text-white text-[12px] font-medium disabled:opacity-40"
                >
                  {creating ? "Starting shell..." : "Launch Terminal"}
                </button>
              </div>
            )}
            {activeTerminal?.status === "unavailable" && activeTerminal.error && (
              <div className="absolute inset-x-4 bottom-4 p-3 rounded-lg bg-red-500/15 border border-red-500/30 text-[12px] text-red-300">
                {activeTerminal.error}
              </div>
            )}
          </>
        )}

        {bottomTab === "diff" && (
          <pre className="w-full h-full overflow-auto p-3 text-[12px] font-mono text-[var(--orion-text)] whitespace-pre-wrap">
            {gitDiffText || "No uncommitted modifications in this sandbox."}
          </pre>
        )}

        {bottomTab === "problems" && (
          <div className="h-full overflow-auto p-3 space-y-1.5 text-[12px]">
            {problems.length === 0 ? (
              <p className="text-[var(--orion-text-muted)]">No reported problems or conflicts.</p>
            ) : (
              problems.map((p, i) => (
                <div
                  key={`${p.source}:${i}`}
                  className="flex items-start gap-2 px-2.5 py-1.5 rounded bg-[var(--orion-surface)] border border-[var(--orion-border)]"
                >
                  <AlertTriangle
                    className={`w-3.5 h-3.5 mt-0.5 shrink-0 ${
                      p.severity === "error" ? "text-red-400" : "text-amber-400"
                    }`}
                  />
                  <div className="min-w-0">
                    <div className="font-mono text-[11px] text-[var(--orion-text)]">
                      {p.path ? `${p.path}${p.line ? `:${p.line}` : ""}` : p.source}
                    </div>
                    <div className="text-[var(--orion-text-muted)]">{p.message}</div>
                  </div>
                </div>
              ))
            )}
          </div>
        )}

        {bottomTab === "checks" && (
          <div className="h-full overflow-auto p-3 space-y-1.5 text-[12px]">
            {verifications.length === 0 ? (
              <p className="text-[var(--orion-text-muted)]">No automated verification checks run yet in this session.</p>
            ) : (
              verifications.map((v, i) => (
                <div
                  key={`${v.check_name}:${i}`}
                  className="flex items-center justify-between px-3 py-2 rounded bg-[var(--orion-surface)] border border-[var(--orion-border)]"
                >
                  <div className="min-w-0">
                    <div className="font-mono text-[12px] text-[var(--orion-text)]">{v.check_name}</div>
                    {v.summary && <div className="text-[11px] text-[var(--orion-text-muted)]">{v.summary}</div>}
                  </div>
                  <span
                    className={`px-2 py-0.5 rounded text-[11px] font-medium ${
                      v.passed ? "bg-emerald-500/15 text-emerald-400" : "bg-red-500/15 text-red-400"
                    }`}
                  >
                    {v.passed ? "Passed" : "Failed"}
                  </span>
                </div>
              ))
            )}
          </div>
        )}
      </div>
    </div>
  );
}
