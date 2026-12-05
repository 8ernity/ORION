"use client";

import React, { useState } from "react";
import Image from "next/image";
import {
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  ExternalLink,
  GitPullRequest,
  Loader2,
  Terminal as TerminalIcon,
  XCircle,
} from "lucide-react";
import { api } from "../../lib/api-client";
import { ChatDraftPrProposal, MessageRecord } from "../../types/contracts";
import { MarkdownView } from "../common/MarkdownView";

interface ConversationMessageProps {
  message: MessageRecord;
  timestampFormat?: "relative" | "absolute_24h" | "absolute_12h";
  onMessageUpdated?: (updated: MessageRecord) => void;
}

function formatWorkedDuration(durationMs?: number): string | null {
  if (typeof durationMs !== "number" || Number.isNaN(durationMs) || durationMs < 0) {
    return null;
  }
  if (durationMs < 1000) return "<1s";
  const totalSeconds = Math.round(durationMs / 1000);
  if (totalSeconds < 60) return `${totalSeconds}s`;
  const mins = Math.floor(totalSeconds / 60);
  const secs = totalSeconds % 60;
  return secs > 0 ? `${mins}m ${secs}s` : `${mins}m`;
}

function summarizeActivity(message: MessageRecord): {
  headerLabel: string;
  subtitle: string | null;
  accessedFiles: string[];
  findingsCount: number | null;
  scannedCount: number | null;
  testsStatus: string | null;
} {
  const ver = message.verification_json;
  const tool = message.tool_call_json;
  const worked = formatWorkedDuration(ver?.duration_ms);
  const accessedFiles = (ver?.source?.files_accessed || [])
    .map((f) => f.path)
    .filter((p): p is string => Boolean(p));
  const scannedCount = ver?.security_scan?.coverage?.files_scanned?.length ?? null;
  const findingsCount = ver?.security_scan?.findings?.length ?? null;
  const testsStatus = ver?.tests_status ?? null;

  const parts: string[] = [];
  if (scannedCount !== null) {
    parts.push(`Scanned ${scannedCount} files`);
  }
  if (accessedFiles.length > 0) {
    parts.push(
      accessedFiles.length === 1
        ? `Read ${accessedFiles[0]}`
        : `Read ${accessedFiles.length} files`,
    );
  }
  if (ver?.draft_pr_proposal) {
    parts.push("Prepared Draft PR");
  } else if (tool?.tool && scannedCount === null && accessedFiles.length === 0) {
    parts.push(`Ran ${tool.tool}`);
  }

  return {
    headerLabel: worked ? `Worked for ${worked}` : "Activity details",
    subtitle: parts.length > 0 ? parts.join(" · ") : null,
    accessedFiles,
    findingsCount,
    scannedCount,
    testsStatus,
  };
}

function AgentActivityPanel({ message }: { message: MessageRecord }) {
  const [expanded, setExpanded] = useState(false);
  const hasReasoning = Boolean(message.reasoning_content);
  const hasTool = Boolean(message.tool_call_json);
  const summary = summarizeActivity(message);
  if (!hasReasoning && !hasTool && !summary.subtitle && !message.verification_json?.duration_ms) {
    return null;
  }

  const tool = message.tool_call_json;
  const exitOk = tool?.exit_code === 0;

  return (
    <div className="mb-2.5 text-[12.5px]">
      <button
        type="button"
        onClick={() => setExpanded((prev) => !prev)}
        aria-expanded={expanded}
        className="group flex flex-col items-start gap-1 text-left cursor-pointer focus:outline-none focus-visible:ring-2 rounded-md py-0.5"
        style={{ color: "var(--orion-text-secondary)" }}
      >
        <span className="inline-flex items-center gap-1.5 text-[12.5px] font-medium transition group-hover:text-[var(--orion-text)]">
          <span>{summary.headerLabel}</span>
          {expanded ? (
            <ChevronDown className="h-3.5 w-3.5 opacity-75" />
          ) : (
            <ChevronRight className="h-3.5 w-3.5 opacity-75" />
          )}
          {tool?.exit_code !== undefined && (
            <span
              className={`ml-1 rounded px-1.5 py-0.5 font-mono text-[10.5px] ${
                exitOk ? "bg-[#4CAF74]/15 text-[#4CAF74]" : "bg-[#D96B6B]/15 text-[#D96B6B]"
              }`}
            >
              exit {tool.exit_code}
            </span>
          )}
        </span>
        {summary.subtitle && (
          <span className="inline-flex items-center gap-1.5 text-[12px] opacity-80">
            <TerminalIcon className="h-3.5 w-3.5 shrink-0 opacity-75" />
            <span>{summary.subtitle}</span>
          </span>
        )}
      </button>

      {expanded && (
        <div
          className="mt-2 rounded-xl border px-3.5 py-3 space-y-2.5 select-text"
          style={{
            backgroundColor: "var(--orion-surface)",
            borderColor: "var(--orion-border)",
          }}
        >
          {(summary.accessedFiles.length > 0 || summary.scannedCount !== null || summary.testsStatus) && (
            <div className="space-y-1 text-[11.5px]" style={{ color: "var(--orion-text-secondary)" }}>
              {summary.scannedCount !== null && (
                <div>
                  Security scan: <span style={{ color: "var(--orion-text)" }}>{summary.scannedCount}</span> text files inspected
                  {summary.findingsCount !== null ? ` (${summary.findingsCount} potential leads)` : ""}
                </div>
              )}
              {summary.testsStatus && (
                <div>
                  Tests: <span className="font-mono" style={{ color: "var(--orion-text)" }}>{summary.testsStatus}</span>
                </div>
              )}
              {summary.accessedFiles.length > 0 && (
                <div className="flex flex-wrap gap-1 pt-0.5">
                  {summary.accessedFiles.map((filePath) => (
                    <span
                      key={filePath}
                      className="rounded border px-1.5 py-0.5 font-mono text-[11px]"
                      style={{
                        backgroundColor: "var(--orion-bg)",
                        borderColor: "var(--orion-border)",
                        color: "var(--orion-text)",
                      }}
                    >
                      {filePath}
                    </span>
                  ))}
                </div>
              )}
            </div>
          )}
          {hasReasoning && (
            <div>
              <div className="mb-1 text-[11px] font-medium" style={{ color: "var(--orion-text-secondary)" }}>
                Reasoning & Steps
              </div>
              <div
                className="font-mono text-[11.5px] whitespace-pre-wrap leading-relaxed"
                style={{ color: "var(--orion-text-secondary)" }}
              >
                {message.reasoning_content}
              </div>
            </div>
          )}
          {tool && (
            <div>
              <div className="mb-1 text-[11px] font-medium" style={{ color: "var(--orion-text-secondary)" }}>
                {tool.count && tool.count > 1 ? `Executed Tools (${tool.count})` : `Tool: ${tool.tool || "execution"}`}
              </div>
              <pre
                className="overflow-x-auto rounded-lg border p-2 font-mono text-[11.5px] leading-relaxed"
                style={{
                  backgroundColor: "var(--orion-bg)",
                  borderColor: "var(--orion-border)",
                  color: "var(--orion-text)",
                }}
              >
                {JSON.stringify(tool.arguments || {}, null, 2)}
              </pre>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function ChatDraftPrCard({
  message,
  proposal,
  onMessageUpdated,
}: {
  message: MessageRecord;
  proposal: ChatDraftPrProposal;
  onMessageUpdated?: (updated: MessageRecord) => void;
}) {
  const [showDiff, setShowDiff] = useState(false);
  const [busyDecision, setBusyDecision] = useState<"approve" | "reject" | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const decide = async (decision: "approve" | "reject") => {
    setActionError(null);
    setBusyDecision(decision);
    try {
      const updated = await api.decideChatDraftPr(message.session_id, message.id, decision);
      onMessageUpdated?.(updated);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to process Draft PR decision.");
    } finally {
      setBusyDecision(null);
    }
  };

  const isPending = proposal.status === "pending_approval";
  const isOpened = proposal.status === "opened";

  return (
    <div
      className="mt-3.5 rounded-xl border p-3.5 text-[13px] space-y-2.5"
      style={{
        backgroundColor: "var(--orion-surface)",
        borderColor: isOpened ? "rgba(76, 175, 116, 0.45)" : "var(--orion-border)",
      }}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 min-w-0">
          <GitPullRequest
            className="h-4 w-4 shrink-0"
            style={{ color: isOpened ? "#4CAF74" : "var(--orion-accent)" }}
          />
          <span className="font-semibold truncate" style={{ color: "var(--orion-text)" }}>
            {proposal.title}
          </span>
        </div>
        <span
          className="rounded-full px-2 py-0.5 text-[11px] font-medium shrink-0"
          style={{
            backgroundColor: isOpened
              ? "rgba(76, 175, 116, 0.14)"
              : isPending
                ? "rgba(212, 165, 87, 0.14)"
                : "rgba(150, 150, 150, 0.14)",
            color: isOpened ? "#4CAF74" : isPending ? "#D4A557" : "var(--orion-text-secondary)",
          }}
        >
          {isOpened
            ? `Draft PR #${proposal.pr_number ?? ""}`
            : isPending
              ? "Awaiting Approval"
              : "Rejected"}
        </span>
      </div>

      <div className="text-[12px] flex flex-wrap items-center gap-2" style={{ color: "var(--orion-text-secondary)" }}>
        <span className="font-mono">{proposal.repo_full_name}</span>
        <span>•</span>
        <span className="font-mono">
          {proposal.head_branch} → {proposal.base_branch}
        </span>
      </div>

      {proposal.files?.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {proposal.files.map((f) => (
            <span
              key={f.path}
              className="inline-flex items-center gap-1 rounded-md border px-2 py-0.5 font-mono text-[11px]"
              style={{
                backgroundColor: "var(--orion-bg)",
                borderColor: "var(--orion-border)",
                color: "var(--orion-text)",
              }}
            >
              <span className="opacity-70">{f.status}</span>
              <span>{f.path}</span>
            </span>
          ))}
        </div>
      )}

      {proposal.diff_preview && (
        <div>
          <button
            type="button"
            onClick={() => setShowDiff((prev) => !prev)}
            className="inline-flex items-center gap-1 text-[12px] hover:underline cursor-pointer"
            style={{ color: "var(--orion-text-secondary)" }}
          >
            {showDiff ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
            <span>{showDiff ? "Hide diff preview" : "Show diff preview"}</span>
          </button>
          {showDiff && (
            <pre
              className="mt-2 max-h-64 overflow-auto rounded-lg border p-2.5 font-mono text-[11px] leading-relaxed select-text"
              style={{
                backgroundColor: "var(--orion-bg)",
                borderColor: "var(--orion-border)",
                color: "var(--orion-text)",
              }}
            >
              {proposal.diff_preview}
              {proposal.diff_truncated ? "\n...[diff preview truncated]" : ""}
            </pre>
          )}
        </div>
      )}

      {actionError && (
        <div className="rounded-lg border border-[#D96B6B]/40 bg-[#D96B6B]/10 px-3 py-2 text-[12px] text-[#D96B6B]">
          {actionError}
        </div>
      )}

      {isPending && (
        <div className="flex flex-wrap items-center gap-2 pt-1">
          <button
            type="button"
            disabled={busyDecision !== null}
            onClick={() => void decide("approve")}
            className="inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-[12.5px] font-medium cursor-pointer disabled:opacity-50 transition"
            style={{
              backgroundColor: "var(--orion-accent)",
              color: "var(--orion-accent-foreground)",
            }}
          >
            {busyDecision === "approve" ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <CheckCircle2 className="h-3.5 w-3.5" />
            )}
            <span>{busyDecision === "approve" ? "Opening Draft PR..." : "Approve & Open Draft PR"}</span>
          </button>
          <button
            type="button"
            disabled={busyDecision !== null}
            onClick={() => void decide("reject")}
            className="inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-[12.5px] font-medium cursor-pointer disabled:opacity-50 hover:bg-[var(--orion-surface-hover)] transition"
            style={{
              backgroundColor: "var(--orion-bg)",
              borderColor: "var(--orion-border)",
              color: "var(--orion-text-secondary)",
            }}
          >
            {busyDecision === "reject" ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <XCircle className="h-3.5 w-3.5" />
            )}
            <span>Reject</span>
          </button>
        </div>
      )}

      {isOpened && proposal.pr_url && (
        <div className="pt-0.5">
          <a
            href={proposal.pr_url}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1.5 text-[12.5px] font-medium hover:underline"
            style={{ color: "#4CAF74" }}
          >
            <span>Open Draft PR #{proposal.pr_number} on GitHub</span>
            <ExternalLink className="h-3.5 w-3.5" />
          </a>
        </div>
      )}
    </div>
  );
}

export function ConversationMessage({
  message,
  timestampFormat = "relative",
  onMessageUpdated,
}: ConversationMessageProps) {
  const isUser = message.role === "user";

  if (isUser) {
    return (
      <div className="flex w-full justify-end">
        <div
          className="max-w-[78%] rounded-2xl px-4 py-2.5 text-[14.5px] leading-[1.6] select-text"
          style={{
            backgroundColor: "var(--orion-input)",
            color: "var(--orion-text)",
          }}
        >
          <div className="whitespace-pre-wrap break-words">{message.content}</div>
        </div>
      </div>
    );
  }

  return (
    <div className="flex w-full items-start gap-3.5 text-[14.5px] leading-[1.6]">
      <div
        className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full border"
        style={{
          backgroundColor: "var(--orion-surface)",
          borderColor: "var(--orion-border)",
        }}
      >
        <Image
          unoptimized
          width={18}
          height={18}
          src="/logo.png"
          alt="ORION"
          className="h-4.5 w-4.5 object-contain"
        />
      </div>
      <div className="min-w-0 flex-1">
        <div className="mb-1.5 flex items-center gap-2">
          <span className="text-[12.5px] font-semibold" style={{ color: "var(--orion-text)" }}>
            ORION
          </span>
          <span className="text-[11px]" style={{ color: "var(--orion-text-secondary)" }}>
            {new Date(message.created_at).toLocaleTimeString([], {
              hour: "2-digit",
              minute: "2-digit",
              hour12: timestampFormat === "absolute_12h",
            })}
          </span>
        </div>

        <AgentActivityPanel message={message} />
        <MarkdownView content={message.content} />
        {message.verification_json?.draft_pr_proposal && (
          <ChatDraftPrCard
            message={message}
            proposal={message.verification_json.draft_pr_proposal}
            onMessageUpdated={onMessageUpdated}
          />
        )}
      </div>
    </div>
  );
}
