"use client";

import React, { useState } from "react";
import Image from "next/image";
import { ChevronDown, ChevronRight, Cpu, Terminal as TerminalIcon } from "lucide-react";
import { MessageRecord } from "../../types/contracts";
import { MarkdownView } from "../common/MarkdownView";

interface ConversationMessageProps {
  message: MessageRecord;
  timestampFormat?: "relative" | "absolute_24h" | "absolute_12h";
}

function AgentActivityPanel({ message }: { message: MessageRecord }) {
  const [expanded, setExpanded] = useState(false);
  const hasReasoning = Boolean(message.reasoning_content);
  const hasTool = Boolean(message.tool_call_json);
  if (!hasReasoning && !hasTool) return null;

  const tool = message.tool_call_json;
  const exitOk = tool?.exit_code === 0;

  return (
    <div
      className="mb-3 rounded-xl border text-[12.5px]"
      style={{
        backgroundColor: "var(--orion-surface)",
        borderColor: "var(--orion-border)",
      }}
    >
      <button
        type="button"
        onClick={() => setExpanded((prev) => !prev)}
        aria-expanded={expanded}
        className="flex w-full items-center justify-between px-3 py-2 text-left transition hover:bg-[var(--orion-surface-hover)] rounded-xl cursor-pointer focus:outline-none focus-visible:ring-2"
        style={{ color: "var(--orion-text-secondary)" }}
      >
        <span className="flex items-center gap-2 truncate">
          {expanded ? <ChevronDown className="h-3.5 w-3.5 shrink-0" /> : <ChevronRight className="h-3.5 w-3.5 shrink-0" />}
          {hasTool ? (
            <TerminalIcon className="h-3.5 w-3.5 shrink-0 text-[#D4A557]" />
          ) : (
            <Cpu className="h-3.5 w-3.5 shrink-0" />
          )}
          <span className="font-medium" style={{ color: "var(--orion-text)" }}>
            {hasTool ? `Tool execution: ${tool?.tool}` : "Agent reasoning & plan"}
          </span>
        </span>
        {tool?.exit_code !== undefined && (
          <span
            className={`ml-2 shrink-0 rounded px-1.5 py-0.5 font-mono text-[11px] ${
              exitOk ? "bg-[#4CAF74]/15 text-[#4CAF74]" : "bg-[#D96B6B]/15 text-[#D96B6B]"
            }`}
          >
            exit {tool.exit_code}
          </span>
        )}
      </button>

      {expanded && (
        <div
          className="border-t px-3.5 py-3 space-y-2.5 select-text"
          style={{ borderColor: "var(--orion-border)" }}
        >
          {hasReasoning && (
            <div>
              <div className="mb-1 text-[11px] font-medium" style={{ color: "var(--orion-text-secondary)" }}>
                Reasoning & Plan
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
                Tool Arguments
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

export function ConversationMessage({
  message,
  timestampFormat = "relative",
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
      </div>
    </div>
  );
}
