"use client";

import React, { useMemo, useRef, useState } from "react";
import {
  Bot,
  ChevronDown,
  ChevronRight,
  Cpu,
  FileCode,
  FolderGit2,
  Loader2,
  Send,
  Sparkles,
  Terminal as TerminalIcon,
  Wrench,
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
      className="flex flex-col h-full bg-[var(--orion-bg)] border-l border-[var(--orion-border)]"
    >
      {/* Agent Header */}
      <div className="flex items-center justify-between gap-2 px-3 py-2 border-b border-[var(--orion-border)] bg-[var(--orion-surface)]">
        <div className="flex items-center gap-2 min-w-0">
          <Bot className="w-4 h-4 text-[var(--orion-accent)] shrink-0" />
          <span className="text-[12px] font-semibold text-[var(--orion-text)] truncate">
            ORION Agent
          </span>
        </div>

        <div className="flex items-center gap-1.5 min-w-0">
          <Cpu className="w-3.5 h-3.5 text-[var(--orion-text-muted)] shrink-0" />
          {configuredModels.length > 0 && onChangeModel ? (
            <select
              aria-label="Active AI model"
              value={activeModel}
              onChange={(e) => onChangeModel(e.target.value)}
              className="max-w-[170px] bg-[var(--orion-bg)] border border-[var(--orion-border)] rounded px-1.5 py-0.5 text-[11px] text-[var(--orion-text)] outline-none"
            >
              {!configuredModels.some((m) => m.value === activeModel) && activeModel && (
                <option value={activeModel}>{activeModel}</option>
              )}
              {configuredModels.map((m) => (
                <option key={m.value} value={m.value}>
                  {m.label}
                </option>
              ))}
            </select>
          ) : (
            <span className="text-[11px] font-mono text-[var(--orion-text-muted)] truncate max-w-[160px]">
              {configuredModels.length === 0 ? "No Provider Key" : activeModel}
            </span>
          )}
        </div>
      </div>

      {/* Messages Timeline */}
      <div ref={scrollRef} className="flex-1 overflow-y-auto p-3 space-y-3">
        {messages.length === 0 ? (
          <div className="rounded-xl border border-[var(--orion-border)] bg-[var(--orion-surface)] p-4 text-[12px] text-[var(--orion-text-muted)] space-y-2">
            <div className="flex items-center gap-2 font-medium text-[var(--orion-text)]">
              <Sparkles className="w-4 h-4 text-[var(--orion-accent)]" />
              <span>Repository Engineering Agent Ready</span>
            </div>
            <p>
              Inspect code, apply edits directly in the sandbox, run tests in the terminal, and attach live IDE context using <span className="font-mono text-[var(--orion-text)]">@file</span>, <span className="font-mono text-[var(--orion-text)]">@selection</span>, or <span className="font-mono text-[var(--orion-text)]">@terminal</span>.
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
                className={`rounded-xl p-3 text-[12px] ${
                  isUser
                    ? "bg-[var(--orion-surface)] border border-[var(--orion-border)] ml-4"
                    : "bg-[var(--orion-surface)]/40 border border-[var(--orion-border)]/70"
                }`}
              >
                <div className="flex items-center justify-between mb-1.5 text-[10px] uppercase tracking-wider text-[var(--orion-text-subtle)]">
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
                      <span>{calls.length} tool call(s)</span>
                    </button>
                  )}
                </div>

                {!isUser && isExpanded && calls.length > 0 && (
                  <div className="mb-2 space-y-1 p-2 rounded bg-[var(--orion-bg)] border border-[var(--orion-border)] font-mono text-[10px] text-[var(--orion-text-muted)]">
                    {calls.map((c: unknown, idx: number) => {
                      const callObj = c as { tool?: string; status?: string; arguments?: { path?: string; command?: string } };
                      return (
                        <div key={idx} className="truncate">
                          {callObj.tool || "tool"} — {callObj.arguments?.path || callObj.arguments?.command || callObj.status || "executed"}
                        </div>
                      );
                    })}
                  </div>
                )}

                <div className="prose prose-invert prose-xs max-w-none">
                  <MarkdownView content={msg.content} />
                </div>
              </div>
            );
          })
        )}

        {sending && (
          <div className="flex items-center gap-2 px-3 py-2 rounded-lg bg-[var(--orion-surface)] border border-[var(--orion-border)] text-[12px] text-[var(--orion-text-muted)]">
            <Loader2 className="w-3.5 h-3.5 animate-spin text-[var(--orion-accent)]" />
            <span>Running engineering turn...</span>
          </div>
        )}

        {error && (
          <div className="p-2.5 rounded-lg bg-red-500/10 border border-red-500/30 text-[11px] text-red-400">
            {error}
          </div>
        )}
      </div>

      {/* Context Chips + Composer */}
      <div className="p-2.5 border-t border-[var(--orion-border)] bg-[var(--orion-surface)] space-y-2">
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
                className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[10px] font-mono border transition-colors ${
                  active
                    ? "bg-[var(--orion-accent-dim)] border-[var(--orion-accent)] text-[var(--orion-accent)]"
                    : "bg-[var(--orion-bg)] border-[var(--orion-border)] text-[var(--orion-text-muted)] hover:text-[var(--orion-text)] disabled:opacity-35"
                }`}
              >
                <Icon className="w-2.5 h-2.5" />
                <span>{chip.label}</span>
              </button>
            );
          })}
        </div>

        <form onSubmit={(e) => void handleSubmit(e)} className="flex items-end gap-2">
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
            className="flex-1 px-2.5 py-1.5 rounded-lg bg-[var(--orion-bg)] border border-[var(--orion-border)] text-[12px] text-[var(--orion-text)] outline-none focus:border-[var(--orion-accent)] resize-none placeholder:text-[var(--orion-text-subtle)]"
          />
          <button
            type="submit"
            disabled={!input.trim() || sending}
            className="p-2 rounded-lg bg-[var(--orion-accent)] text-white hover:opacity-90 disabled:opacity-40 shrink-0"
            title="Send to Agent"
          >
            <Send className="w-3.5 h-3.5" />
          </button>
        </form>
      </div>
    </div>
  );
}
