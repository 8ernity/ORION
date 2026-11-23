"use client";

import React, { useEffect, useRef, useState } from "react";
import {
  ArrowUp,
  Check,
  ChevronDown,
  FileText,
  FolderGit2,
  Mic,
  MoreHorizontal,
  Plus,
  X,
} from "lucide-react";
import { ProviderInfo, RepositorySummary } from "../../types/contracts";

export interface AttachedContextFile {
  name: string;
  content: string;
  size: number;
}

interface ChatComposerProps {
  prompt: string;
  onPromptChange: (val: string) => void;
  onSend: (attachments: AttachedContextFile[]) => void;
  activeTab: "chat" | "work";
  disabled?: boolean;
  sending?: boolean;
  isPinned?: boolean;
  repos: RepositorySummary[];
  activeRepoId: string;
  activeRepository?: RepositorySummary;
  sessionBound: boolean;
  onSelectRepository: (repoId: string) => void;
  providers: ProviderInfo[];
  model: string;
  onSelectModel: (fullVal: string) => void;
  modelDisplayLabel: string;
}

const MAX_ATTACHMENT_BYTES = 32 * 1024;
const ALLOWED_TEXT_EXT = /\.(txt|md|py|ts|tsx|js|jsx|json|yml|yaml|toml|rs|go|java|css|html|sql|sh|env\.example)$/i;

export function ChatComposer({
  prompt,
  onPromptChange,
  onSend,
  activeTab,
  disabled = false,
  sending = false,
  isPinned = false,
  repos,
  activeRepoId,
  activeRepository,
  sessionBound,
  onSelectRepository,
  providers,
  model,
  onSelectModel,
  modelDisplayLabel,
}: ChatComposerProps) {
  const [attachments, setAttachments] = useState<AttachedContextFile[]>([]);
  const [attachNotice, setAttachNotice] = useState<string | null>(null);
  const [isModelMenuOpen, setIsModelMenuOpen] = useState(false);
  const [isCompactMenuOpen, setIsCompactMenuOpen] = useState(false);

  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const modelMenuRef = useRef<HTMLDivElement>(null);
  const compactMenuRef = useRef<HTMLDivElement>(null);

  const speechSupported =
    typeof window !== "undefined" &&
    ("SpeechRecognition" in window || "webkitSpeechRecognition" in window);

  // Smoothly auto-resize composer from compact 1-line up to ~210px multiline
  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(Math.max(el.scrollHeight, 26), 210)}px`;
  }, [prompt]);

  // Dismiss menus on click outside or Escape
  useEffect(() => {
    const onDown = (e: MouseEvent) => {
      if (modelMenuRef.current && !modelMenuRef.current.contains(e.target as Node)) {
        setIsModelMenuOpen(false);
      }
      if (compactMenuRef.current && !compactMenuRef.current.contains(e.target as Node)) {
        setIsCompactMenuOpen(false);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setIsModelMenuOpen(false);
        setIsCompactMenuOpen(false);
      }
    };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, []);

  const triggerAttachmentPicker = () => {
    setAttachNotice(null);
    const input = document.createElement("input");
    input.type = "file";
    input.onchange = async () => {
      const file = input.files?.[0];
      if (!file) return;
      if (file.size > MAX_ATTACHMENT_BYTES) {
        setAttachNotice(`"${file.name}" exceeds the 32 KB inline text snippet limit. Connect it via repository inspection instead.`);
        return;
      }
      const isTextMime = file.type.startsWith("text/") || file.type === "application/json";
      if (!isTextMime && !ALLOWED_TEXT_EXT.test(file.name)) {
        setAttachNotice(`Binary file uploads are not supported yet ("${file.name}"). Only UTF-8 source or text snippets can be attached.`);
        return;
      }
      try {
        const text = await file.text();
        setAttachments((prev) => [
          ...prev.filter((a) => a.name !== file.name),
          { name: file.name, content: text, size: file.size },
        ]);
      } catch {
        setAttachNotice(`Could not read "${file.name}".`);
      }
    };
    input.click();
  };

  const triggerVoiceInput = () => {
    if (!speechSupported) {
      setAttachNotice("Voice dictation is not supported in this runtime.");
      return;
    }
    const speechWindow = window as Window & {
      SpeechRecognition?: new () => { onresult: ((ev: { results: { transcript: string }[][] }) => void) | null; start: () => void };
      webkitSpeechRecognition?: new () => { onresult: ((ev: { results: { transcript: string }[][] }) => void) | null; start: () => void };
    };
    const SpeechRec = speechWindow.SpeechRecognition || speechWindow.webkitSpeechRecognition;
    if (!SpeechRec) return;
    const recognition = new SpeechRec();
    recognition.onresult = (ev) => {
      const transcript = ev.results?.[0]?.[0]?.transcript;
      if (transcript) {
        onPromptChange(prompt ? `${prompt} ${transcript}` : transcript);
      }
    };
    recognition.start();
  };

  const handleSubmit = () => {
    if ((!prompt.trim() && attachments.length === 0) || disabled || sending) return;
    const currentAttachments = attachments;
    setAttachments([]);
    setAttachNotice(null);
    onSend(currentAttachments);
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.nativeEvent.isComposing) return;
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleSubmit();
    }
  };

  return (
    <div
      className="w-full"
      style={{ maxWidth: isPinned ? "var(--orion-chat-max-w)" : "min(100%, 800px)" }}
    >
      {attachNotice && (
        <div
          role="status"
          className="mb-2 flex items-center justify-between rounded-xl border px-3 py-1.5 text-[12px]"
          style={{
            backgroundColor: "var(--orion-surface)",
            borderColor: "var(--orion-border)",
            color: "var(--orion-text-secondary)",
          }}
        >
          <span>{attachNotice}</span>
          <button
            type="button"
            onClick={() => setAttachNotice(null)}
            className="ml-2 p-0.5 hover:opacity-80 cursor-pointer"
            aria-label="Dismiss notice"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      <div
        className="flex flex-col rounded-[26px] border transition-colors focus-within:border-[var(--orion-text-secondary)]"
        style={{
          backgroundColor: "var(--orion-input)",
          borderColor: "var(--orion-border)",
          minHeight: "64px",
        }}
      >
        {/* Attached text context chips */}
        {attachments.length > 0 && (
          <div className="flex flex-wrap gap-1.5 px-4 pt-3 pb-1">
            {attachments.map((file) => (
              <span
                key={file.name}
                className="inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-[11.5px]"
                style={{
                  backgroundColor: "var(--orion-surface)",
                  borderColor: "var(--orion-border)",
                  color: "var(--orion-text)",
                }}
              >
                <FileText className="h-3.5 w-3.5 opacity-75" />
                <span className="max-w-[160px] truncate">{file.name}</span>
                <button
                  type="button"
                  onClick={() => setAttachments((prev) => prev.filter((a) => a.name !== file.name))}
                  aria-label={`Remove ${file.name}`}
                  className="ml-0.5 rounded p-0.5 hover:bg-[var(--orion-surface-hover)] cursor-pointer"
                >
                  <X className="h-3 w-3" />
                </button>
              </span>
            ))}
          </div>
        )}

        {/* Main Multiline Input */}
        <div className="px-4 pt-3 pb-1">
          <textarea
            ref={textareaRef}
            value={prompt}
            onChange={(e) => onPromptChange(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder={
              activeTab === "chat"
                ? "Ask ORION anything about your workspace or repositories..."
                : "Describe what you want ORION to build, test, or repair..."
            }
            rows={1}
            aria-label="Prompt message"
            className="w-full resize-none bg-transparent text-[14.5px] leading-[1.55] focus:outline-none max-h-[210px] overflow-y-auto"
            style={{ color: "var(--orion-text)" }}
          />
        </div>

        {/* Bottom Composer Control Strip */}
        <div className="flex items-center justify-between gap-2 px-3 pb-2.5 pt-0.5">
          {/* Left Controls */}
          <div className="flex min-w-0 items-center gap-1.5">
            <button
              type="button"
              onClick={triggerAttachmentPicker}
              className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full transition hover:bg-[var(--orion-surface-hover)] cursor-pointer focus:outline-none focus-visible:ring-2"
              style={{ color: "var(--orion-text-secondary)" }}
              title="Attach source or text snippet (up to 32 KB)"
              aria-label="Attach context snippet"
            >
              <Plus className="h-4 w-4" strokeWidth={1.8} />
            </button>

            {repos.length > 0 && (
              <div
                className="hidden sm:flex items-center gap-1.5 shrink-0 rounded-full border px-2.5 py-1 text-[12px]"
                style={{
                  backgroundColor: "var(--orion-surface)",
                  borderColor: "var(--orion-border)",
                  color: "var(--orion-text-secondary)",
                }}
              >
                <FolderGit2 className="h-3.5 w-3.5 shrink-0" />
                <select
                  aria-label="Active repository"
                  title={
                    sessionBound
                      ? "Repository bound to this conversation. Switching starts a new conversation."
                      : "Repository for the new conversation"
                  }
                  value={activeRepoId}
                  disabled={disabled || sending}
                  onChange={(e) => onSelectRepository(e.target.value)}
                  className="bg-transparent text-[12px] focus:outline-none cursor-pointer max-w-[140px] truncate"
                  style={{ color: "var(--orion-text)" }}
                >
                  <option value="" style={{ backgroundColor: "var(--orion-surface)", color: "var(--orion-text)" }}>
                    No repository
                  </option>
                  {activeRepoId && !activeRepository && (
                    <option
                      value={activeRepoId}
                      style={{ backgroundColor: "var(--orion-surface)", color: "var(--orion-text)" }}
                    >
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

            {/* Narrow-viewport repository overflow trigger */}
            {repos.length > 0 && (
              <div ref={compactMenuRef} className="relative sm:hidden">
                <button
                  type="button"
                  onClick={() => setIsCompactMenuOpen((v) => !v)}
                  className="flex h-8 w-8 items-center justify-center rounded-full border cursor-pointer"
                  style={{
                    backgroundColor: "var(--orion-surface)",
                    borderColor: "var(--orion-border)",
                    color: "var(--orion-text-secondary)",
                  }}
                  aria-label="Select repository"
                  title="Select repository"
                >
                  <MoreHorizontal className="h-4 w-4" />
                </button>
                {isCompactMenuOpen && (
                  <div
                    className="absolute left-0 bottom-full mb-2 w-60 rounded-xl border p-2 shadow-xl z-50"
                    style={{
                      backgroundColor: "var(--orion-surface)",
                      borderColor: "var(--orion-border)",
                    }}
                  >
                    <div className="px-2 py-1 text-[11px] font-medium" style={{ color: "var(--orion-text-secondary)" }}>
                      Active Repository
                    </div>
                    <select
                      aria-label="Active repository compact"
                      value={activeRepoId}
                      disabled={disabled || sending}
                      onChange={(e) => {
                        onSelectRepository(e.target.value);
                        setIsCompactMenuOpen(false);
                      }}
                      className="mt-1 w-full rounded-lg border px-2 py-1.5 text-[12px]"
                      style={{
                        backgroundColor: "var(--orion-input)",
                        borderColor: "var(--orion-border)",
                        color: "var(--orion-text)",
                      }}
                    >
                      <option value="">No repository</option>
                      {repos.map((r) => (
                        <option key={r.id} value={r.id}>
                          {r.full_name}
                        </option>
                      ))}
                    </select>
                  </div>
                )}
              </div>
            )}
          </div>

          {/* Right Controls: Model Picker, Voice, Send */}
          <div className="flex shrink-0 items-center gap-1.5">
            <div ref={modelMenuRef} className="relative flex items-center">
              <button
                type="button"
                onClick={() => setIsModelMenuOpen((prev) => !prev)}
                className="flex items-center gap-1 rounded-full px-2.5 py-1 text-[12.5px] transition hover:bg-[var(--orion-surface-hover)] cursor-pointer select-none focus:outline-none focus-visible:ring-2"
                style={{ color: "var(--orion-text-secondary)" }}
                title={`Model: ${model}`}
                aria-label="Select AI Model"
              >
                <span className="truncate max-w-[130px]">{modelDisplayLabel}</span>
                <ChevronDown
                  className={`h-3.5 w-3.5 shrink-0 transition-transform duration-150 ${
                    isModelMenuOpen ? "rotate-180" : ""
                  }`}
                />
              </button>

              {isModelMenuOpen && (
                <div
                  className="absolute right-0 bottom-full mb-2.5 w-64 rounded-xl border shadow-2xl py-1.5 z-50 max-h-72 overflow-y-auto"
                  style={{
                    backgroundColor: "var(--orion-surface)",
                    borderColor: "var(--orion-border)",
                  }}
                >
                  {providers.length === 0 ? (
                    <div className="px-3 py-2 text-[12px]" style={{ color: "var(--orion-text-secondary)" }}>
                      No models discovered
                    </div>
                  ) : (
                    providers.map((p) => (
                      <div key={p.name} className="py-1">
                        <div
                          className="px-3 py-1 text-[10.5px] font-semibold tracking-wider uppercase flex items-center justify-between"
                          style={{ color: "var(--orion-text-secondary)" }}
                        >
                          <span>{p.name}</span>
                          <span
                            className="text-[10px]"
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
                                onSelectModel(fullVal);
                                setIsModelMenuOpen(false);
                              }}
                              className="w-full flex items-center justify-between px-3 py-1.5 text-[12.5px] text-left transition cursor-pointer hover:bg-[var(--orion-surface-hover)]"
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

            {speechSupported && (
              <button
                type="button"
                onClick={triggerVoiceInput}
                className="flex h-8 w-8 items-center justify-center rounded-full transition hover:bg-[var(--orion-surface-hover)] cursor-pointer focus:outline-none focus-visible:ring-2"
                style={{ color: "var(--orion-text-secondary)" }}
                title="Voice input"
                aria-label="Voice input"
              >
                <Mic className="h-4 w-4" strokeWidth={1.8} />
              </button>
            )}

            <button
              type="button"
              disabled={(!prompt.trim() && attachments.length === 0) || disabled || sending}
              onClick={handleSubmit}
              className="flex h-8 w-8 items-center justify-center rounded-full transition duration-150 disabled:opacity-35 cursor-pointer focus:outline-none focus-visible:ring-2"
              style={{
                backgroundColor: "var(--orion-accent)",
                color: "var(--orion-accent-foreground)",
              }}
              title="Send prompt (Enter)"
              aria-label="Send prompt"
            >
              <ArrowUp className="h-4 w-4" strokeWidth={2.4} />
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
