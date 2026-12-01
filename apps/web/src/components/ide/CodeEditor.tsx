"use client";

import React, { useEffect, useState } from "react";
import {
  AlertTriangle,
  ChevronRight,
  Loader2,
  Map,
  Minus,
  Plus,
  Save,
  WrapText,
} from "lucide-react";
import type { OpenEditorTab } from "./EditorTabs";
import { detectMonacoLanguage, formatLanguageLabel } from "./editorLanguages";
import { FileTypeIcon } from "./fileIcons";

interface SelectionInfo {
  path: string;
  startLine: number;
  endLine: number;
  text: string;
}

interface CodeEditorProps {
  tab: OpenEditorTab | null;
  readOnly: boolean;
  saving?: boolean;
  onChangeContent: (path: string, content: string) => void;
  onSaveFile: (path: string, forceOverwrite?: boolean) => Promise<void>;
  onReloadFile: (path: string) => Promise<void>;
  onCursorChange?: (line: number, column: number) => void;
  onSelectionChange?: (selection: SelectionInfo | null) => void;
  onQuickOpen?: () => void;
  onOpenCommandPalette?: () => void;
}

type LoadedMonaco = {
  Editor: React.ComponentType<Record<string, unknown>>;
};

export function CodeEditor({
  tab,
  readOnly,
  saving = false,
  onChangeContent,
  onSaveFile,
  onReloadFile,
  onCursorChange,
  onSelectionChange,
  onQuickOpen,
  onOpenCommandPalette,
}: CodeEditorProps) {
  const [loaded, setLoaded] = useState<LoadedMonaco | null>(null);
  const [loadFailed, setLoadFailed] = useState(false);
  const [wordWrap, setWordWrap] = useState<"on" | "off">("on");
  const [showMinimap, setShowMinimap] = useState(true);
  const [fontSize, setFontSize] = useState(13);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const win = window as unknown as {
          MonacoEnvironment?: { getWorker: (moduleId: string, label: string) => Worker };
        };
        if (!win.MonacoEnvironment) {
          win.MonacoEnvironment = {
            getWorker: () => {
              const blob = new Blob(["self.onmessage = () => {};"], {
                type: "application/javascript",
              });
              return new Worker(URL.createObjectURL(blob));
            },
          };
        }

        const monaco = await import("monaco-editor");
        const reactMonaco = await import("@monaco-editor/react");
        reactMonaco.loader.config({ monaco });
        monaco.editor.defineTheme("orion-dark", {
          base: "vs-dark",
          inherit: true,
          rules: [],
          colors: {
            "editor.background": "#0F0F11",
            "editor.foreground": "#EDEDED",
            "editorGutter.background": "#0F0F11",
            "editorLineNumber.foreground": "#66666D",
            "editorLineNumber.activeForeground": "#EDEDED",
            "editor.lineHighlightBackground": "#202022",
            "editor.selectionBackground": "#10A37F38",
            "editorWidget.background": "#171719",
            "editorWidget.border": "#2A2A2D",
          },
        });
        if (active) {
          setLoaded({
            Editor: reactMonaco.default as unknown as React.ComponentType<Record<string, unknown>>,
          });
        }
      } catch {
        if (active) setLoadFailed(true);
      }
    })();
    return () => {
      active = false;
    };
  }, []);

  if (!tab) {
    return (
      <div className="flex flex-col items-center justify-center h-full text-center px-6 bg-[var(--orion-bg)] text-[var(--orion-text-secondary)] select-none">
        <div className="text-[12px] font-medium tracking-wide text-[var(--orion-text-subtle)] uppercase mb-4">
          ORION Editor
        </div>
        <div className="space-y-2 text-[12px]">
          <div className="flex items-center justify-between gap-8">
            <span>Go to File</span>
            <button
              type="button"
              onClick={onQuickOpen}
              className="px-1.5 py-0.5 rounded bg-[var(--orion-surface)] border border-[var(--orion-border)] font-mono text-[11px] text-[var(--orion-text)] hover:border-[var(--orion-accent)]"
            >
              Ctrl+P
            </button>
          </div>
          <div className="flex items-center justify-between gap-8">
            <span>Show All Commands</span>
            <button
              type="button"
              onClick={onOpenCommandPalette}
              className="px-1.5 py-0.5 rounded bg-[var(--orion-surface)] border border-[var(--orion-border)] font-mono text-[11px] text-[var(--orion-text)] hover:border-[var(--orion-accent)]"
            >
              Ctrl+Shift+P
            </button>
          </div>
          <div className="flex items-center justify-between gap-8">
            <span>Toggle Terminal</span>
            <kbd className="px-1.5 py-0.5 rounded bg-[var(--orion-surface)] border border-[var(--orion-border)] font-mono text-[11px] text-[var(--orion-text)]">
              Ctrl+`
            </kbd>
          </div>
        </div>
      </div>
    );
  }

  if (tab.isBinary) {
    return (
      <div className="flex flex-col items-center justify-center h-full text-center px-6 bg-[var(--orion-bg)] text-[var(--orion-text-secondary)]">
        <AlertTriangle className="w-7 h-7 mb-2 text-[#D4A557]" />
        <p className="text-[13px] font-medium text-[var(--orion-text)]">Binary File Preview Unavailable</p>
        <p className="text-[12px] mt-1 font-mono">{tab.path}</p>
      </div>
    );
  }

  const language = detectMonacoLanguage(tab.path);
  const isDirty = tab.content !== tab.savedContent;
  const pathSegments = tab.path.split("/").filter(Boolean);

  return (
    <div className="flex flex-col h-full bg-[var(--orion-bg)]">
      {/* Breadcrumb Bar + Compact Editor Controls */}
      <div className="flex h-[24px] shrink-0 items-center justify-between gap-2 px-3 bg-[var(--orion-bg)] border-b border-[var(--orion-border)]/70 text-[12px]">
        <div className="flex items-center gap-1 min-w-0 overflow-hidden text-[var(--orion-text-secondary)]">
          {pathSegments.map((seg, idx) => {
            const isLast = idx === pathSegments.length - 1;
            return (
              <React.Fragment key={`${seg}-${idx}`}>
                {idx > 0 && <ChevronRight className="w-3 h-3 text-[var(--orion-text-subtle)] shrink-0" />}
                <span
                  className={`inline-flex items-center gap-1 truncate ${
                    isLast ? "text-[var(--orion-text)]" : "hover:text-[var(--orion-text)]"
                  }`}
                >
                  {isLast && <FileTypeIcon path={tab.path} className="w-3.5 h-3.5 shrink-0" />}
                  <span className="truncate">{seg}</span>
                </span>
              </React.Fragment>
            );
          })}
          {readOnly && (
            <span className="ml-2 px-1.5 py-0 rounded bg-[#D4A557]/15 text-[#D4A557] text-[10px] shrink-0">
              Read-Only
            </span>
          )}
        </div>

        <div className="flex items-center gap-1 shrink-0 text-[11px]">
          <span className="hidden sm:inline text-[var(--orion-text-subtle)] mr-1">
            {formatLanguageLabel(language)}
          </span>
          <button
            type="button"
            onClick={() => setWordWrap((w) => (w === "on" ? "off" : "on"))}
            title="Toggle Word Wrap"
            className={`p-0.5 rounded ${
              wordWrap === "on"
                ? "text-[var(--orion-accent)] bg-[var(--orion-accent-dim)]"
                : "text-[var(--orion-text-secondary)] hover:bg-[var(--orion-surface-hover)] hover:text-[var(--orion-text)]"
            }`}
          >
            <WrapText className="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            onClick={() => setShowMinimap((m) => !m)}
            title="Toggle Minimap"
            className={`p-0.5 rounded ${
              showMinimap
                ? "text-[var(--orion-accent)] bg-[var(--orion-accent-dim)]"
                : "text-[var(--orion-text-secondary)] hover:bg-[var(--orion-surface-hover)] hover:text-[var(--orion-text)]"
            }`}
          >
            <Map className="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            onClick={() => setFontSize((s) => Math.max(11, s - 1))}
            title="Decrease Font Size"
            className="p-0.5 rounded text-[var(--orion-text-secondary)] hover:bg-[var(--orion-surface-hover)] hover:text-[var(--orion-text)]"
          >
            <Minus className="w-3 h-3" />
          </button>
          <span className="text-[10px] font-mono text-[var(--orion-text-secondary)] w-5 text-center">{fontSize}</span>
          <button
            type="button"
            onClick={() => setFontSize((s) => Math.min(20, s + 1))}
            title="Increase Font Size"
            className="p-0.5 rounded text-[var(--orion-text-secondary)] hover:bg-[var(--orion-surface-hover)] hover:text-[var(--orion-text)]"
          >
            <Plus className="w-3 h-3" />
          </button>
          {!readOnly && (
            <button
              type="button"
              disabled={!isDirty || saving}
              onClick={() => void onSaveFile(tab.path, false)}
              className={`ml-1 flex items-center gap-1 px-1.5 py-0.5 rounded text-[10.5px] font-medium transition-colors ${
                isDirty
                  ? "bg-[var(--orion-accent)] text-white hover:opacity-90"
                  : "text-[var(--orion-text-subtle)] opacity-60"
              }`}
            >
              <Save className="w-3 h-3" />
              <span>{saving ? "Saving..." : "Save"}</span>
            </button>
          )}
        </div>
      </div>

      {/* Optimistic Concurrency Conflict Banner */}
      {tab.conflict && (
        <div className="flex items-center justify-between gap-3 px-3 py-1.5 bg-[#D4A557]/15 border-b border-[#D4A557]/30 text-[12px] text-[#D4A557]">
          <div className="flex items-center gap-2 min-w-0">
            <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
            <span className="truncate">{tab.conflict.message}</span>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            <button
              type="button"
              onClick={() => void onReloadFile(tab.path)}
              className="px-2 py-0.5 rounded bg-[var(--orion-surface)] border border-[var(--orion-border)] text-[var(--orion-text)] text-[11px] hover:bg-[var(--orion-surface-hover)]"
            >
              Reload Disk
            </button>
            <button
              type="button"
              onClick={() => void onSaveFile(tab.path, true)}
              className="px-2 py-0.5 rounded bg-[#D4A557] text-[#0F0F11] text-[11px] font-medium"
            >
              Overwrite Disk
            </button>
          </div>
        </div>
      )}

      {/* Monaco Editor Surface */}
      <div className="flex-1 min-h-0 relative bg-[var(--orion-bg)]">
        {loadFailed ? (
          <textarea
            value={tab.content}
            readOnly={readOnly}
            onChange={(e) => onChangeContent(tab.path, e.target.value)}
            spellCheck={false}
            className="w-full h-full p-3 bg-[var(--orion-bg)] text-[var(--orion-text)] font-mono text-[13px] outline-none resize-none"
          />
        ) : !loaded ? (
          <div className="flex items-center justify-center h-full gap-2 text-[12px] text-[var(--orion-text-secondary)]">
            <Loader2 className="w-4 h-4 animate-spin" />
            <span>Loading editor...</span>
          </div>
        ) : (
          <loaded.Editor
            height="100%"
            language={language}
            path={tab.path}
            value={tab.content}
            theme="orion-dark"
            onChange={(value: string | undefined) => {
              if (!readOnly && typeof value === "string") {
                onChangeContent(tab.path, value);
              }
            }}
            onMount={(
              editor: {
                onDidChangeCursorPosition: (cb: (e: { position: { lineNumber: number; column: number } }) => void) => void;
                onDidChangeCursorSelection: (cb: (e: { selection: { startLineNumber: number; endLineNumber: number; isEmpty: () => boolean } }) => void) => void;
                getModel: () => { getValueInRange: (sel: unknown) => string } | null;
                addCommand: (key: number, cb: () => void) => void;
              },
              monacoApi: { KeyMod: { CtrlCmd: number }; KeyCode: { KeyS: number } }
            ) => {
              editor.onDidChangeCursorPosition((ev) => {
                onCursorChange?.(ev.position.lineNumber, ev.position.column);
              });
              editor.onDidChangeCursorSelection((ev) => {
                if (!onSelectionChange) return;
                if (ev.selection.isEmpty()) {
                  onSelectionChange(null);
                  return;
                }
                const model = editor.getModel();
                const text = model ? model.getValueInRange(ev.selection) : "";
                onSelectionChange({
                  path: tab.path,
                  startLine: ev.selection.startLineNumber,
                  endLine: ev.selection.endLineNumber,
                  text,
                });
              });
              editor.addCommand(monacoApi.KeyMod.CtrlCmd | monacoApi.KeyCode.KeyS, () => {
                if (!readOnly) void onSaveFile(tab.path, false);
              });
            }}
            options={{
              readOnly,
              fontSize,
              lineHeight: 20,
              wordWrap,
              minimap: { enabled: showMinimap },
              automaticLayout: true,
              scrollBeyondLastLine: false,
              renderLineHighlight: "line",
              padding: { top: 8, bottom: 16 },
              tabSize: 2,
              fontFamily: "var(--font-mono), Consolas, 'Courier New', monospace",
            }}
          />
        )}
      </div>
    </div>
  );
}
