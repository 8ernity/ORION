"use client";

import React, { useMemo, useRef, useState } from "react";
import {
  ArrowUp,
  Bot,
  ChevronDown,
  ChevronRight,
  Cpu,
  FileCode,
  FolderGit2,
  Loader2,
  Plus,
  Settings,
  Sparkles,
  Terminal as TerminalIcon,
  Wrench,
  X,
  XCircle,
} from "lucide-react";
import type { MessageRecord, ProviderInfo, RepositorySummary } from "../../types/contracts";
import { MarkdownView } from "../common/MarkdownView";

export type ContextChipKind = "file" | "selection" | "repository" | "terminal" | "diff" | "error";

interface AgentPanelProps {
  messages: MessageRecord[];
  sending: boolean;
  error: string | null;
  activeModel: string;
  providers: ProviderInfo[];
  activeRepo: RepositorySummary | null;
  branch?: string | null;
  activeFilePath: string | null;
  activeFileContent?: string;
  selection: { path: string; startLine: number; endLine: number; text: string } | null;
  terminalTail: string;
  gitDiff: string;
  latestErrorText?: string;
  onChangeModel?: (modelSpec: string) => void;
  onSendMessage: (promptText: string, displayContent: string) => Promise<void>;
  onSelectFile?: (path: string) => void;
  onOpenSettings?: () => void;
  onNewChat?: () => void;
  onClose?: () => void;
}

const CONTEXT_CHIPS: { kind: ContextChipKind; label: string; icon: React.ComponentType<{ className?: string }> }[] = [
  { kind: "file", label: "@file", icon: FileCode },
  { kind: "selection", label: "@selection", icon: Sparkles },
  { kind: "repository", label: "@repository", icon: FolderGit2 },
  { kind: "terminal", label: "@terminal", icon: TerminalIcon },
  { kind: "diff", label: "@diff", icon: Wrench },
  { kind: "error", label: "@error", icon: XCircle },
];

export function AgentPanel({
  messages,
  sending,
  error,
  activeModel,
  providers,
  activeRepo,
  branch,
  activeFilePath,
  activeFileContent,
  selection,
  terminalTail,
  gitDiff,
  latestErrorText,
  onChangeModel,
  onSendMessage,
  onSelectFile,
  onOpenSettings,
  onNewChat,
  onClose,
}: AgentPanelProps) {
  const [input, setInput] = useState("");
  const [selectedChips, setSelectedChips] = useState<ContextChipKind[]>([]);
  const [expandedTools, setExpandedTools] = useState<Record<string, boolean>>({});
  const scrollRef = useRef<HTMLDivElement>(null);

  const configuredModels = useMemo(() => {
    const items: { value: string; label: string }[] = [];
    for (const p of providers) {
      if (!p.has_api_key) continue;
      for (const m of p.models) {
        items.push({ value: `${p.name}:${m}`, label: `${p.display_name || p.name} · ${m}` });
      }
    }
    return items;
  }, [providers]);

  const toggleChip = (kind: ContextChipKind) => {
    setSelectedChips((prev) =>
      prev.includes(kind) ? prev.filter((k) => k !== kind) : [...prev, kind]
    );
  };

  const buildContextBlock = (kinds: ContextChipKind[]): string => {
    const sections: string[] = [];
    if (kinds.includes("repository") && activeRepo) {
      sections.push(`Repository: ${activeRepo.full_name} (branch: ${branch || activeRepo.default_branch || "main"})`);
    }
    if (kinds.includes("file") && activeFilePath) {
      const preview = (activeFileContent || "").slice(0, 4000);
      sections.push(`Active file (${activeFilePath}):\n\`\`\`\n${preview}\n\`\`\``);
    }
    if (kinds.includes("selection") && selection?.text) {
      sections.push(
        `Selection in ${selection.path} (L${selection.startLine}-L${selection.endLine}):\n\`\`\`\n${selection.text.slice(0, 2500)}\n\`\`\``
      );
    }
    if (kinds.includes("terminal") && terminalTail.trim()) {
      sections.push(`Recent terminal output:\n\`\`\`\n${terminalTail.slice(-2000)}\n\`\`\``);
    }
    if (kinds.includes("diff") && gitDiff.trim()) {
      sections.push(`Current workspace git diff:\n\`\`\`diff\n${gitDiff.slice(0, 3500)}\n\`\`\``);
    }
    if (kinds.includes("error") && latestErrorText) {
      sections.push(`Latest error diagnostic:\n${latestErrorText.slice(0, 1500)}`);
    }
    return sections.length ? `${sections.join("\n\n")}\n\nUser request:\n` : "";
  };

  const handleSubmit = async (e?: React.FormEvent) => {
    e?.preventDefault();
    const trimmed = input.trim();
    if (!trimmed || sending) return;
    const prefix = buildContextBlock(selectedChips);
    const fullPrompt = `${prefix}${trimmed}`;
    setInput("");
    setSelectedChips([]);
    await onSendMessage(fullPrompt, trimmed);
    setTimeout(() => {
      if (scrollRef.current) {
        scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
      }
    }, 50);
  };

  return (
    <div
      data-testid="ide-agent-panel"
      className="flex flex-col h-full w-full min-w-0 overflow-hidden bg-[var(--orion-bg)] border-l border-[var(--orion-border)] text-[var(--orion-text)]"
    >
      {/* Header */}
      <div className="flex h-[36px] shrink-0 items-center justify-between gap-2 px-3 border-b border-[var(--orion-border)] bg-[var(--orion-sidebar)] min-w-0">
        <div className="flex items-center gap-2 min-w-0">
          <Bot className="w-4 h-4 text-[var(--orion-accent)] shrink-0" />
          <span className="text-[12.5px] font-semibold text-[var(--orion-text)] truncate">
            ORION Agent
          </span>
        </div>

        <div className="flex items-center gap-0.5 shrink-0">
          {onNewChat && (
            <button
              type="button"
              onClick={onNewChat}
              title="New Agent Conversation"
              className="p-1 rounded text-[var(--orion-text-secondary)] hover:text-[var(--orion-text)] hover:bg-[var(--orion-surface-hover)]"
            >
              <Plus className="w-3.5 h-3.5" />
            </button>
          )}
          {onOpenSettings && (
            <button
              type="button"
              onClick={onOpenSettings}
              title="Agent & Model Settings"
              className="p-1 rounded text-[var(--orion-text-secondary)] hover:text-[var(--orion-text)] hover:bg-[var(--orion-surface-hover)]"
            >
              <Settings className="w-3.5 h-3.5" />
            </button>
          )}
          {onClose && (
            <button
              type="button"
              onClick={onClose}
              title="Close Agent Panel"
              className="p-1 rounded text-[var(--orion-text-secondary)] hover:text-[var(--orion-text)] hover:bg-[var(--orion-surface-hover)]"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          )}
        </div>
      </div>

      {/* Scrollable Conversation History */}
      <div ref={scrollRef} className="flex-1 overflow-y-auto overflow-x-hidden px-3 py-3 space-y-3 min-w-0">
        {messages.length === 0 ? (
          <div className="border border-[var(--orion-border)] bg-[var(--orion-surface)] rounded-xl p-3.5 text-[13px] text-[var(--orion-text-secondary)] space-y-1.5">
            <div className="flex items-center gap-1.5 font-medium text-[var(--orion-text)]">
              <Sparkles className="w-3.5 h-3.5 text-[var(--orion-accent)]" />
              <span>Repository Agent Ready</span>
            </div>
            <p className="leading-relaxed">
              Ask ORION to inspect code, propose patches, or run sandbox checks. Attach IDE context with{" "}
              <span className="font-mono text-[var(--orion-text)]">@file</span>,{" "}
              <span className="font-mono text-[var(--orion-text)]">@selection</span>, or{" "}
              <span className="font-mono text-[var(--orion-text)]">@terminal</span>.
            </p>
          </div>
        ) : (
          messages.map((msg) => {
            const isUser = msg.role === "user";
            const calls = Array.isArray(msg.tool_call_json?.calls) ? msg.tool_call_json.calls : [];
            const isExpanded = Boolean(expandedTools[msg.id]);

            return (
              <div
                key={msg.id}
                className={`min-w-0 overflow-hidden break-words ${
                  isUser
                    ? "bg-[var(--orion-surface)] border border-[var(--orion-border)] border-l-2 border-l-[var(--orion-accent)] rounded-lg px-3 py-2 text-[13.5px]"
                    : "px-0.5 py-1 text-[13.5px]"
                }`}
              >
                <div className="flex items-center justify-between mb-1 text-[10.5px] uppercase tracking-wider text-[var(--orion-text-secondary)]">
                  <span>{isUser ? "You" : "ORION"}</span>
                  {!isUser && calls.length > 0 && (
                    <button
                      type="button"
                      onClick={() =>
                        setExpandedTools((prev) => ({ ...prev, [msg.id]: !prev[msg.id] }))
                      }
                      className="inline-flex items-center gap-1 text-[var(--orion-accent)] hover:underline"
                    >
                      {isExpanded ? (
                        <ChevronDown className="w-3 h-3" />
                      ) : (
                        <ChevronRight className="w-3 h-3" />
                      )}
                      <span>Used {calls.length} tool{calls.length === 1 ? "" : "s"}</span>
                    </button>
                  )}
                </div>

                {!isUser && isExpanded && calls.length > 0 && (
                  <div className="mb-2 space-y-1 p-2 rounded-lg bg-[var(--orion-surface)] border border-[var(--orion-border)] font-mono text-[11px] text-[var(--orion-text-secondary)]">
                    {calls.map((c: unknown, idx: number) => {
                      const callObj = c as {
                        tool?: string;
                        status?: string;
                        arguments?: { path?: string; command?: string };
                      };
                      const targetPath = callObj.arguments?.path;
                      return (
                        <div key={idx} className="flex items-center justify-between gap-2 truncate">
                          <span className="truncate">
                            {callObj.tool || "tool"} — {targetPath || callObj.arguments?.command || callObj.status || "executed"}
                          </span>
                          {targetPath && onSelectFile && (
                            <button
                              type="button"
                              onClick={() => onSelectFile(targetPath)}
                              className="text-[var(--orion-accent)] hover:underline shrink-0"
                            >
                              Open
                            </button>
                          )}
                        </div>
                      );
                    })}
                  </div>
                )}

                <div className="prose prose-invert prose-sm max-w-none min-w-0 overflow-x-auto break-words text-[13.5px] leading-relaxed text-[var(--orion-text)] [&_pre]:bg-[var(--orion-sidebar)] [&_pre]:border [&_pre]:border-[var(--orion-border)] [&_pre]:rounded-lg [&_pre]:overflow-x-auto [&_pre]:max-w-full [&_code]:break-all">
                  <MarkdownView content={msg.content} />
                </div>
              </div>
            );
          })
        )}

        {sending && (
          <div className="flex items-center gap-2 px-3 py-2 rounded-lg bg-[var(--orion-surface)] border border-[var(--orion-border)] text-[12px] text-[var(--orion-text-secondary)]">
            <Loader2 className="w-3.5 h-3.5 animate-spin text-[var(--orion-accent)]" />
            <span>Thinking and checking repository...</span>
          </div>
        )}

        {error && (
          <div className="p-2.5 rounded-lg bg-[#D96B6B]/10 border border-[#D96B6B]/30 text-[12px] text-[#D96B6B]">
            {error}
          </div>
        )}
      </div>

      {/* Bottom Composer */}
      <div className="p-2.5 border-t border-[var(--orion-border)] bg-[var(--orion-sidebar)] min-w-0 space-y-2">
        {/* Context Chips */}
        <div className="flex flex-wrap gap-1">
          {CONTEXT_CHIPS.map((chip) => {
            const Icon = chip.icon;
            const active = selectedChips.includes(chip.kind);
            const disabled =
              (chip.kind === "file" && !activeFilePath) ||
              (chip.kind === "selection" && !selection?.text) ||
              (chip.kind === "repository" && !activeRepo) ||
              (chip.kind === "terminal" && !terminalTail.trim()) ||
              (chip.kind === "diff" && !gitDiff.trim()) ||
              (chip.kind === "error" && !latestErrorText);
            return (
              <button
                key={chip.kind}
                type="button"
                disabled={disabled}
                onClick={() => toggleChip(chip.kind)}
                className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded-md text-[10.5px] font-mono border transition-colors ${
                  active
                    ? "bg-[var(--orion-accent-dim)] border-[var(--orion-accent)] text-[var(--orion-accent)]"
                    : "bg-[var(--orion-surface)] border-[var(--orion-border)] text-[var(--orion-text-secondary)] hover:text-[var(--orion-text)] disabled:opacity-35"
                }`}
              >
                <Icon className="w-2.5 h-2.5" />
                <span>{chip.label}</span>
              </button>
            );
          })}
        </div>

        <form
          onSubmit={(e) => void handleSubmit(e)}
          className="rounded-xl bg-[var(--orion-input)] border border-[var(--orion-border)] focus-within:border-[var(--orion-accent)] p-2.5 space-y-2"
        >
          <textarea
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                void handleSubmit();
              }
            }}
            rows={2}
            placeholder="Ask ORION to inspect, edit, or test code..."
            className="w-full bg-transparent text-[13px] text-[var(--orion-text)] outline-none resize-none placeholder:text-[var(--orion-text-subtle)]"
          />

          <div className="flex items-center justify-between gap-2 pt-1.5 border-t border-[var(--orion-border)]/70">
            <div className="flex items-center gap-1.5 min-w-0">
              <Cpu className="w-3.5 h-3.5 text-[var(--orion-text-secondary)] shrink-0" />
              {configuredModels.length > 0 && onChangeModel ? (
                <select
                  aria-label="Active AI model"
                  value={activeModel}
                  onChange={(e) => onChangeModel(e.target.value)}
                  className="max-w-[200px] bg-transparent text-[11px] text-[var(--orion-text)] outline-none cursor-pointer truncate"
                >
                  {!configuredModels.some((m) => m.value === activeModel) && activeModel && (
                    <option value={activeModel} className="bg-[var(--orion-surface)]">
                      {activeModel}
                    </option>
                  )}
                  {configuredModels.map((m) => (
                    <option key={m.value} value={m.value} className="bg-[var(--orion-surface)]">
                      {m.label}
                    </option>
                  ))}
                </select>
              ) : (
                <span className="text-[11px] font-mono text-[var(--orion-text-secondary)] truncate max-w-[190px]">
                  {configuredModels.length === 0 ? "No Provider Key" : activeModel}
                </span>
              )}
            </div>

            <button
              type="submit"
              disabled={!input.trim() || sending}
              className="flex items-center justify-center w-7 h-7 rounded-full bg-[var(--orion-accent)] text-white hover:opacity-90 disabled:opacity-35 shrink-0"
              title="Send to ORION Agent"
            >
              <ArrowUp className="w-3.5 h-3.5" />
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
