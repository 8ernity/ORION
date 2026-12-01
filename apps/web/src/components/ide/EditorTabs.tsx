"use client";

import React from "react";
import { AlertTriangle, GitCompare, Save, X } from "lucide-react";
import { FileTypeIcon } from "./fileIcons";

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
  readOnly?: boolean;
  saving?: boolean;
  onSelectTab: (path: string) => void;
  onCloseTab: (path: string) => void;
  onToggleViewMode: (mode: "code" | "diff") => void;
  onSaveFile?: (path: string) => void;
}

export function EditorTabs({
  tabs,
  activePath,
  viewMode,
  readOnly = false,
  saving = false,
  onSelectTab,
  onCloseTab,
  onToggleViewMode,
  onSaveFile,
}: EditorTabsProps) {
  const activeTab = tabs.find((t) => t.path === activePath) ?? null;
  const activeDirty = Boolean(activeTab && activeTab.content !== activeTab.savedContent);

  return (
    <div
      data-testid="ide-editor-tabs"
      className="flex h-[36px] items-stretch justify-between border-b border-[var(--orion-border)] bg-[var(--orion-sidebar)] select-none min-w-0"
    >
      <div className="flex items-stretch overflow-x-auto no-scrollbar min-w-0 flex-1">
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
              className={`group flex items-center gap-1.5 px-3 text-[12px] border-r border-[var(--orion-border)] cursor-pointer shrink-0 transition-colors ${
                isActive
                  ? "bg-[var(--orion-bg)] text-[var(--orion-text)] border-t-2 border-t-[var(--orion-accent)]"
                  : "bg-[var(--orion-sidebar)] text-[var(--orion-text-secondary)] hover:bg-[var(--orion-surface-hover)] hover:text-[var(--orion-text)] border-t-2 border-t-transparent"
              }`}
            >
              <FileTypeIcon path={tab.path} className="w-3.5 h-3.5 shrink-0" />
              <span className="truncate max-w-[160px]">{fileName}</span>
              {tab.conflict ? (
                <AlertTriangle className="w-3 h-3 text-[#D4A557] shrink-0" />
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
                className={`p-0.5 rounded hover:bg-[var(--orion-surface-hover)] text-[var(--orion-text-secondary)] hover:text-[var(--orion-text)] ${
                  isActive ? "opacity-90" : "opacity-0 group-hover:opacity-100"
                }`}
              >
                <X className="w-3 h-3" />
              </button>
            </div>
          );
        })}
      </div>

      {activeTab && (
        <div className="flex items-center gap-1.5 px-2 shrink-0 border-l border-[var(--orion-border)] bg-[var(--orion-sidebar)]">
          {!readOnly && activeDirty && onSaveFile && (
            <button
              type="button"
              disabled={saving}
              onClick={() => onSaveFile(activeTab.path)}
              title="Save File (Ctrl+S)"
              className="flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-medium bg-[var(--orion-accent)] text-white hover:opacity-90"
            >
              <Save className="w-3 h-3" />
              <span>{saving ? "Saving..." : "Save"}</span>
            </button>
          )}
          <button
            type="button"
            onClick={() => onToggleViewMode(viewMode === "diff" ? "code" : "diff")}
            className={`flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-medium transition-colors ${
              viewMode === "diff"
                ? "bg-[var(--orion-surface-selected)] text-[var(--orion-text)]"
                : "text-[var(--orion-text-secondary)] hover:text-[var(--orion-text)] hover:bg-[var(--orion-surface-hover)]"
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
