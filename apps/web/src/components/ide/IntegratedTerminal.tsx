"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import "@xterm/xterm/css/xterm.css";
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Network,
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

export interface DebugTraceItem {
  id: string;
  tool: string;
  target: string;
  status: string;
}

export type BottomPanelTabId = "problems" | "output" | "debug" | "terminal" | "ports" | "checks" | "diff";

interface IntegratedTerminalProps {
  workspaceId: string | null;
  runtimeStatus: WorkspaceRuntimeStatus | null;
  gitDiffText: string;
  problems: DiagnosticProblem[];
  verifications: VerificationItem[];
  outputLogs?: string[];
  debugTraces?: DebugTraceItem[];
  activeTab?: BottomPanelTabId;
  onChangeTab?: (tab: BottomPanelTabId) => void;
  maximized?: boolean;
  onToggleMaximize?: () => void;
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
  outputLogs = [],
  debugTraces = [],
  activeTab,
  onChangeTab,
  maximized = false,
  onToggleMaximize,
  onRefreshDiff,
  onTerminalStateChange,
  onCloseBottomPanel,
}: IntegratedTerminalProps) {
  const [internalTab, setInternalTab] = useState<BottomPanelTabId>("terminal");
  const bottomTab = activeTab ?? internalTab;
  const setBottomTab = useCallback(
    (tab: BottomPanelTabId) => {
      if (onChangeTab) onChangeTab(tab);
      else setInternalTab(tab);
    },
    [onChangeTab]
  );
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
        fontSize: 13,
        lineHeight: 1.35,
        fontFamily: "var(--font-mono), Consolas, 'Courier New', monospace",
        scrollback: 5000,
        theme: {
          background: "#0F0F11",
          foreground: "#EDEDED",
          cursor: "#10A37F",
          selectionBackground: "#10A37F40",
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
  }, [workspaceId, creating, runtimeStatus, attachXtermAndSocket, setBottomTab]);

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

  const tabsSpec: { id: BottomPanelTabId; label: string; count?: number }[] = [
    { id: "problems", label: "Problems", count: problems.length },
    { id: "output", label: "Output" },
    { id: "debug", label: "Debug Console", count: debugTraces.length },
    { id: "terminal", label: "Terminal" },
    { id: "ports", label: "Ports" },
    { id: "checks", label: "Checks", count: verifications.length },
    { id: "diff", label: "Git Diff" },
  ];

  return (
    <div
      data-testid="ide-bottom-panel"
      className="flex flex-col h-full w-full min-w-0 overflow-hidden bg-[var(--orion-bg)] border-t border-[var(--orion-border)] text-[var(--orion-text)]"
    >
      {/* Bottom Panel Header */}
      <div className="flex h-[34px] items-center justify-between gap-2 px-2.5 border-b border-[var(--orion-border)] bg-[var(--orion-sidebar)] text-[11px] shrink-0 min-w-0">
        <div className="flex items-stretch gap-3 overflow-x-auto no-scrollbar min-w-0 flex-1 h-full">
          {tabsSpec.map((t) => {
            const active = bottomTab === t.id;
            return (
              <button
                key={t.id}
                type="button"
                onClick={() => {
                  setBottomTab(t.id);
                  if (t.id === "diff") onRefreshDiff?.();
                }}
                className={`relative flex items-center gap-1.5 h-full px-0.5 text-[11px] uppercase tracking-wide shrink-0 transition-colors ${
                  active
                    ? "text-[var(--orion-text)] border-b-2 border-[var(--orion-accent)]"
                    : "text-[var(--orion-text-secondary)] hover:text-[var(--orion-text)] border-b-2 border-transparent"
                }`}
              >
                <span>{t.label}</span>
                {t.count !== undefined && t.count > 0 && (
                  <span className="px-1.5 rounded-full bg-[var(--orion-surface)] text-[10px] font-mono text-[var(--orion-text)]">
                    {t.count}
                  </span>
                )}
              </button>
            );
          })}
        </div>

        <div className="flex items-center gap-1 shrink-0">
          {bottomTab === "terminal" && (
            <>
              <button
                type="button"
                disabled={!workspaceId || creating || Boolean(runtimeStatus && !runtimeStatus.terminal_available)}
                onClick={() => void openNewTerminal()}
                title="New Interactive Terminal"
                className="flex items-center gap-1 px-1.5 py-0.5 rounded hover:bg-[var(--orion-surface-hover)] text-[var(--orion-text)] disabled:opacity-40"
              >
                <Plus className="w-3.5 h-3.5" />
                <span className="hidden sm:inline">New</span>
              </button>
              {activeTerminal && (
                <>
                  <button
                    type="button"
                    onClick={() => setSearchOpen((s) => !s)}
                    title="Find in terminal"
                    className="p-1 rounded hover:bg-[var(--orion-surface-hover)] text-[var(--orion-text-secondary)] hover:text-[var(--orion-text)]"
                  >
                    <Search className="w-3.5 h-3.5" />
                  </button>
                  <button
                    type="button"
                    onClick={() => bindingsRef.current.get(activeTerminal.id)?.term.clear()}
                    title="Clear terminal"
                    className="p-1 rounded hover:bg-[var(--orion-surface-hover)] text-[var(--orion-text-secondary)] hover:text-[var(--orion-text)]"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleInterrupt()}
                    title="Send Ctrl+C Interrupt"
                    className="p-1 rounded hover:bg-[#D4A557]/15 text-[#D4A557]"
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
                      className="p-1 rounded hover:bg-[var(--orion-surface-hover)] text-[#4CAF74]"
                    >
                      <RotateCcw className="w-3.5 h-3.5" />
                    </button>
                  )}
                </>
              )}
            </>
          )}
          {onToggleMaximize && (
            <button
              type="button"
              onClick={onToggleMaximize}
              title={maximized ? "Restore Panel Size" : "Maximize Panel Size"}
              className="p-1 rounded hover:bg-[var(--orion-surface-hover)] text-[var(--orion-text-secondary)] hover:text-[var(--orion-text)]"
            >
              {maximized ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronUp className="w-3.5 h-3.5" />}
            </button>
          )}
          {onCloseBottomPanel && (
            <button
              type="button"
              onClick={onCloseBottomPanel}
              title="Hide Bottom Panel (Ctrl+`)"
              className="p-1 rounded hover:bg-[var(--orion-surface-hover)] text-[var(--orion-text-secondary)] hover:text-[var(--orion-text)]"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          )}
        </div>
      </div>

      {/* Optional Terminal Search Bar */}
      {bottomTab === "terminal" && searchOpen && (
        <div className="flex items-center gap-2 px-3 py-1 bg-[var(--orion-surface)] border-b border-[var(--orion-border)] text-[11px]">
          <Search className="w-3 h-3 text-[var(--orion-text-secondary)]" />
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
            className="text-[var(--orion-text-secondary)] hover:text-[var(--orion-text)]"
          >
            <X className="w-3 h-3" />
          </button>
        </div>
      )}

      {/* Body */}
      <div className="flex-1 min-h-0 flex relative overflow-hidden">
        {/* Main Tab Content */}
        <div className="flex-1 min-w-0 min-h-0 relative overflow-hidden">
          <div
            ref={hostRef}
            className={`w-full h-full p-1 ${bottomTab === "terminal" ? "block" : "hidden"}`}
          />

          {bottomTab === "terminal" && runtimeStatus && !runtimeStatus.terminal_available && (
            <div className="absolute inset-0 flex flex-col items-center justify-center p-6 text-center bg-[var(--orion-bg)]/95">
              <XCircle className="w-6 h-6 text-[#D4A557] mb-2" />
              <p className="text-[13px] font-medium text-[var(--orion-text)]">Execution Unavailable</p>
              <p className="text-[12px] text-[var(--orion-text-secondary)] mt-1 max-w-md">
                {runtimeStatus.terminal_unavailable_reason ||
                  "Interactive shell execution requires an active Docker sandbox runner or local development sandbox."}
              </p>
            </div>
          )}

          {bottomTab === "terminal" && (!runtimeStatus || runtimeStatus.terminal_available) && terminals.length === 0 && (
            <div className="absolute inset-0 flex flex-col items-center justify-center p-6 text-center bg-[var(--orion-bg)]">
              <TerminalIcon className="w-6 h-6 text-[var(--orion-text-secondary)] mb-2 opacity-60" />
              <p className="text-[12.5px] text-[var(--orion-text-secondary)]">
                Start an interactive sandbox shell inside this repository.
              </p>
              <button
                type="button"
                disabled={!workspaceId || creating}
                onClick={() => void openNewTerminal()}
                className="mt-3 px-3.5 py-1.5 rounded-lg bg-[var(--orion-accent)] text-white text-[12px] font-medium disabled:opacity-40 hover:opacity-90"
              >
                {creating ? "Starting shell..." : "Launch Terminal"}
              </button>
            </div>
          )}

          {bottomTab === "terminal" && activeTerminal?.status === "unavailable" && activeTerminal.error && (
            <div className="absolute inset-x-4 bottom-4 p-2.5 rounded-lg bg-[#D96B6B]/15 border border-[#D96B6B]/30 text-[12px] text-[#D96B6B]">
              {activeTerminal.error}
            </div>
          )}

          {bottomTab === "diff" && (
            <pre className="w-full h-full overflow-auto p-3 text-[12px] font-mono text-[var(--orion-text)] whitespace-pre-wrap">
              {gitDiffText || "No uncommitted modifications in this sandbox."}
            </pre>
          )}

          {bottomTab === "output" && (
            <div className="h-full overflow-auto p-3 font-mono text-[12px] text-[var(--orion-text)] space-y-1">
              {outputLogs.length === 0 ? (
                <p className="text-[var(--orion-text-secondary)] font-sans">No workspace runtime output recorded yet.</p>
              ) : (
                outputLogs.map((line, i) => (
                  <div key={i} className="text-[var(--orion-text)]/90 break-words">
                    {line}
                  </div>
                ))
              )}
            </div>
          )}

          {bottomTab === "debug" && (
            <div className="h-full overflow-auto p-3 font-mono text-[12px] space-y-1.5">
              {debugTraces.length === 0 ? (
                <p className="text-[var(--orion-text-secondary)] font-sans">No agent tool execution traces in this session yet.</p>
              ) : (
                debugTraces.map((tr) => (
                  <div
                    key={tr.id}
                    className="flex items-center justify-between gap-2 px-2.5 py-1 rounded bg-[var(--orion-surface)] border border-[var(--orion-border)]"
                  >
                    <span className="truncate text-[var(--orion-text)]">
                      [{tr.tool}] {tr.target}
                    </span>
                    <span
                      className={`text-[10.5px] shrink-0 ${
                        tr.status === "ok" ? "text-[#4CAF74]" : "text-[#D4A557]"
                      }`}
                    >
                      {tr.status}
                    </span>
                  </div>
                ))
              )}
            </div>
          )}

          {bottomTab === "ports" && (
            <div className="h-full overflow-auto p-3 text-[12px] space-y-2">
              <div className="flex items-center justify-between px-3 py-2 rounded-lg bg-[var(--orion-surface)] border border-[var(--orion-border)]">
                <div className="flex items-center gap-2 min-w-0">
                  <Network className="w-4 h-4 text-[var(--orion-accent)] shrink-0" />
                  <span className="font-mono truncate">{api.baseUrl}</span>
                </div>
                <span className="text-[11px] font-mono text-[#4CAF74] shrink-0">ORION API</span>
              </div>
              <div className="flex items-center justify-between px-3 py-2 rounded-lg bg-[var(--orion-surface)] border border-[var(--orion-border)]">
                <div className="min-w-0">
                  <div className="font-mono truncate text-[var(--orion-text)]">
                    {runtimeStatus?.sandbox_id || "No sandbox allocated"}
                  </div>
                  <div className="text-[11px] text-[var(--orion-text-secondary)]">
                    Runtime: {runtimeStatus?.runtime_type || "uninitialized"} · PTY:{" "}
                    {runtimeStatus?.terminal_available ? "Enabled" : "Restricted"}
                  </div>
                </div>
                <span
                  className={`text-[11px] font-mono shrink-0 ${
                    runtimeStatus?.sandbox_status === "ready" ? "text-[#4CAF74]" : "text-[#D4A557]"
                  }`}
                >
                  {runtimeStatus?.sandbox_status || "uninitialized"}
                </span>
              </div>
            </div>
          )}

          {bottomTab === "problems" && (
            <div className="h-full overflow-auto p-3 space-y-1.5 text-[12px]">
              {problems.length === 0 ? (
                <p className="text-[var(--orion-text-secondary)]">No problems have been detected in the workspace.</p>
              ) : (
                problems.map((p, i) => (
                  <div
                    key={`${p.source}:${i}`}
                    className="flex items-start gap-2 px-2.5 py-1.5 rounded-lg bg-[var(--orion-surface)] border border-[var(--orion-border)]"
                  >
                    <AlertTriangle
                      className={`w-3.5 h-3.5 mt-0.5 shrink-0 ${
                        p.severity === "error" ? "text-[#D96B6B]" : "text-[#D4A557]"
                      }`}
                    />
                    <div className="min-w-0">
                      <div className="font-mono text-[11px] text-[var(--orion-text)]">
                        {p.path ? `${p.path}${p.line ? `:${p.line}` : ""}` : p.source}
                      </div>
                      <div className="text-[var(--orion-text-secondary)]">{p.message}</div>
                    </div>
                  </div>
                ))
              )}
            </div>
          )}

          {bottomTab === "checks" && (
            <div className="h-full overflow-auto p-3 space-y-1.5 text-[12px]">
              {verifications.length === 0 ? (
                <p className="text-[var(--orion-text-secondary)]">No automated verification checks run yet in this session.</p>
              ) : (
                verifications.map((v, i) => (
                  <div
                    key={`${v.check_name}:${i}`}
                    className="flex items-center justify-between px-3 py-2 rounded-lg bg-[var(--orion-surface)] border border-[var(--orion-border)]"
                  >
                    <div className="min-w-0">
                      <div className="font-mono text-[12px] text-[var(--orion-text)]">{v.check_name}</div>
                      {v.summary && <div className="text-[11px] text-[var(--orion-text-secondary)]">{v.summary}</div>}
                    </div>
                    <span
                      className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-medium ${
                        v.passed ? "bg-[#4CAF74]/15 text-[#4CAF74]" : "bg-[#D96B6B]/15 text-[#D96B6B]"
                      }`}
                    >
                      <CheckCircle2 className="w-3 h-3" />
                      {v.passed ? "Passed" : "Failed"}
                    </span>
                  </div>
                ))
              )}
            </div>
          )}
        </div>

        {/* Right Terminal Instance Switcher Strip */}
        {bottomTab === "terminal" && terminals.length > 0 && (
          <div className="hidden sm:flex flex-col w-[140px] shrink-0 border-l border-[var(--orion-border)] bg-[var(--orion-bg)] py-1 overflow-y-auto">
            {terminals.map((t, idx) => {
              const active = t.id === activeTerminalId;
              return (
                <div
                  key={t.id}
                  onClick={() => setActiveTerminalId(t.id)}
                  className={`group flex items-center justify-between gap-1.5 px-2.5 h-[24px] cursor-pointer text-[11.5px] ${
                    active
                      ? "bg-[var(--orion-surface-selected)] text-[var(--orion-text)]"
                      : "text-[var(--orion-text-secondary)] hover:bg-[var(--orion-surface-hover)] hover:text-[var(--orion-text)]"
                  }`}
                >
                  <div className="flex items-center gap-1.5 min-w-0">
                    <span
                      className={`w-1.5 h-1.5 rounded-full shrink-0 ${
                        t.status === "connected"
                          ? "bg-[#4CAF74]"
                          : t.status === "exited"
                            ? "bg-[#D4A557]"
                            : t.status === "unavailable"
                              ? "bg-[#D96B6B]"
                              : "bg-[var(--orion-accent)] animate-pulse"
                      }`}
                    />
                    <span className="truncate font-mono">
                      {t.shell} #{idx + 1}
                    </span>
                  </div>
                  <button
                    type="button"
                    aria-label="Close terminal tab"
                    onClick={(e) => {
                      e.stopPropagation();
                      void handleCloseTab(t.id);
                    }}
                    className="opacity-0 group-hover:opacity-100 hover:text-[#D96B6B] shrink-0"
                  >
                    <Trash2 className="w-3 h-3" />
                  </button>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
