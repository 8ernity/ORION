"use client";

import React from "react";
import { AlertTriangle, FileCode, GitCompare, X } from "lucide-react";
import { fileBadgeColor } from "./editorLanguages";

export interface OpenEditorTab {
  path: string;
  content: string;
  savedContent: string;
  sha256?: string;
  isBinary?: boolean;
  isLarge?: boolean;
  conflict?: { currentSha256: string; message: string } | null;
}

interface EditorTabsProps {
  tabs: OpenEditorTab[];
  activePath: string | null;
  viewMode: "code" | "diff";
  onSelectTab: (path: string) => void;
  onCloseTab: (path: string) => void;
  onToggleViewMode: (mode: "code" | "diff") => void;
}

export function EditorTabs({
  tabs,
  activePath,
  viewMode,
  onSelectTab,
  onCloseTab,
  onToggleViewMode,
}: EditorTabsProps) {
  const activeTab = tabs.find((t) => t.path === activePath) ?? null;

  return (
    <div
      className="flex items-center justify-between border-b border-[var(--orion-border)] bg-[var(--orion-bg)] select-none"
      style={{ minHeight: "36px" }}
    >
      <div className="flex items-center overflow-x-auto no-scrollbar min-w-0 flex-1">
        {tabs.map((tab) => {
          const isActive = tab.path === activePath;
          const isDirty = tab.content !== tab.savedContent;
          const fileName = tab.path.split("/").pop() || tab.path;
          return (
            <div
              key={tab.path}
              role="tab"
              aria-selected={isActive}
              onClick={() => onSelectTab(tab.path)}
              title={tab.path}
              className={`group flex items-center gap-2 px-3 py-2 text-[12px] border-r border-[var(--orion-border)] cursor-pointer shrink-0 transition-colors ${
                isActive
                  ? "bg-[var(--orion-surface)] text-[var(--orion-text)] border-t-2 border-t-[var(--orion-accent)]"
                  : "text-[var(--orion-text-muted)] hover:bg-[var(--orion-surface-hover)]/60 hover:text-[var(--orion-text)]"
              }`}
            >
              <FileCode className={`w-3.5 h-3.5 shrink-0 ${fileBadgeColor(tab.path)}`} />
              <span className="truncate max-w-[160px]">{fileName}</span>
              {tab.conflict ? (
                <AlertTriangle className="w-3 h-3 text-amber-400 shrink-0" />
              ) : isDirty ? (
                <span
                  aria-label="Unsaved changes"
                  className="w-2 h-2 rounded-full bg-[var(--orion-accent)] shrink-0"
                />
              ) : null}
              <button
                type="button"
                aria-label={`Close ${fileName}`}
                onClick={(e) => {
                  e.stopPropagation();
                  onCloseTab(tab.path);
                }}
                className="p-0.5 rounded opacity-60 hover:opacity-100 hover:bg-[var(--orion-surface-hover)] text-[var(--orion-text-muted)]"
              >
                <X className="w-3 h-3" />
              </button>
            </div>
          );
        })}
      </div>

      {activeTab && (
        <div className="flex items-center gap-1 px-2 shrink-0 border-l border-[var(--orion-border)]">
          <button
            type="button"
            onClick={() => onToggleViewMode(viewMode === "diff" ? "code" : "diff")}
            className={`flex items-center gap-1.5 px-2 py-1 rounded text-[11px] font-medium transition-colors ${
              viewMode === "diff"
                ? "bg-[var(--orion-accent-dim)] text-[var(--orion-accent)]"
                : "text-[var(--orion-text-muted)] hover:text-[var(--orion-text)] hover:bg-[var(--orion-surface-hover)]"
            }`}
            title="Toggle Diff View"
          >
            <GitCompare className="w-3.5 h-3.5" />
            <span>{viewMode === "diff" ? "Code" : "Diff"}</span>
          </button>
        </div>
      )}
    </div>
  );
}
