"use client";

import React, { useEffect, useState } from "react";
import { AlertTriangle, FileCode, Loader2, Save, WrapText, Map, Minus, Plus } from "lucide-react";
import type { OpenEditorTab } from "./EditorTabs";
import { detectMonacoLanguage, formatLanguageLabel } from "./editorLanguages";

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
}: CodeEditorProps) {
  const [loaded, setLoaded] = useState<LoadedMonaco | null>(null);
  const [loadFailed, setLoadFailed] = useState(false);
  const [wordWrap, setWordWrap] = useState<"on" | "off">("on");
  const [showMinimap, setShowMinimap] = useState(false);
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
      <div className="flex flex-col items-center justify-center h-full text-center px-6 bg-[var(--orion-bg)] text-[var(--orion-text-muted)]">
        <FileCode className="w-10 h-10 mb-3 opacity-40" />
        <p className="text-[13px] font-medium text-[var(--orion-text)]">No File Open</p>
        <p className="text-[12px] mt-1 max-w-xs">
          Select a file from the Explorer or press <kbd className="px-1.5 py-0.5 rounded bg-[var(--orion-surface)] border border-[var(--orion-border)] font-mono text-[10px]">Ctrl+P</kbd> to quick-open.
        </p>
      </div>
    );
  }

  if (tab.isBinary) {
    return (
      <div className="flex flex-col items-center justify-center h-full text-center px-6 bg-[var(--orion-bg)] text-[var(--orion-text-muted)]">
        <AlertTriangle className="w-8 h-8 mb-2 text-amber-400" />
        <p className="text-[13px] font-medium text-[var(--orion-text)]">Binary File Preview Unavailable</p>
        <p className="text-[12px] mt-1 font-mono">{tab.path}</p>
      </div>
    );
  }

  const language = detectMonacoLanguage(tab.path);
  const isDirty = tab.content !== tab.savedContent;

  return (
    <div className="flex flex-col h-full bg-[#0d0f14]">
      {/* Editor Toolbar */}
      <div className="flex items-center justify-between px-3 py-1.5 border-b border-[var(--orion-border)] bg-[var(--orion-surface)] text-[11px]">
        <div className="flex items-center gap-2 min-w-0">
          <span className="font-mono text-[var(--orion-text-muted)] truncate">{tab.path}</span>
          <span className="px-1.5 py-0.5 rounded bg-[var(--orion-bg)] border border-[var(--orion-border)] text-[10px] text-[var(--orion-text-muted)]">
            {formatLanguageLabel(language)}
          </span>
          {readOnly && (
            <span className="px-1.5 py-0.5 rounded bg-amber-500/10 text-amber-400 text-[10px]">
              Read-Only
            </span>
          )}
        </div>

        <div className="flex items-center gap-1 shrink-0">
          <button
            type="button"
            onClick={() => setWordWrap((w) => (w === "on" ? "off" : "on"))}
            title="Toggle Word Wrap"
            className={`p-1 rounded ${wordWrap === "on" ? "bg-[var(--orion-accent-dim)] text-[var(--orion-accent)]" : "text-[var(--orion-text-muted)] hover:bg-[var(--orion-surface-hover)]"}`}
          >
            <WrapText className="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            onClick={() => setShowMinimap((m) => !m)}
            title="Toggle Minimap"
            className={`p-1 rounded ${showMinimap ? "bg-[var(--orion-accent-dim)] text-[var(--orion-accent)]" : "text-[var(--orion-text-muted)] hover:bg-[var(--orion-surface-hover)]"}`}
          >
            <Map className="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            onClick={() => setFontSize((s) => Math.max(11, s - 1))}
            title="Decrease Font Size"
            className="p-1 rounded text-[var(--orion-text-muted)] hover:bg-[var(--orion-surface-hover)]"
          >
            <Minus className="w-3 h-3" />
          </button>
          <span className="text-[10px] font-mono text-[var(--orion-text-muted)] w-6 text-center">{fontSize}</span>
          <button
            type="button"
            onClick={() => setFontSize((s) => Math.min(20, s + 1))}
            title="Increase Font Size"
            className="p-1 rounded text-[var(--orion-text-muted)] hover:bg-[var(--orion-surface-hover)]"
          >
            <Plus className="w-3 h-3" />
          </button>
          {!readOnly && (
            <button
              type="button"
              disabled={!isDirty || saving}
              onClick={() => void onSaveFile(tab.path, false)}
              className={`ml-1 flex items-center gap-1 px-2.5 py-1 rounded text-[11px] font-medium transition-colors ${
                isDirty
                  ? "bg-[var(--orion-accent)] text-white hover:opacity-90"
                  : "bg-[var(--orion-bg)] border border-[var(--orion-border)] text-[var(--orion-text-muted)] opacity-60"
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
        <div className="flex items-center justify-between gap-3 px-3 py-2 bg-amber-500/15 border-b border-amber-500/30 text-[12px] text-amber-200">
          <div className="flex items-center gap-2 min-w-0">
            <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0" />
            <span className="truncate">{tab.conflict.message}</span>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            <button
              type="button"
              onClick={() => void onReloadFile(tab.path)}
              className="px-2.5 py-1 rounded bg-[var(--orion-surface)] border border-[var(--orion-border)] text-[11px] hover:bg-[var(--orion-surface-hover)]"
            >
              Reload Disk Version
            </button>
            <button
              type="button"
              onClick={() => void onSaveFile(tab.path, true)}
              className="px-2.5 py-1 rounded bg-amber-600 text-white text-[11px] hover:bg-amber-500"
            >
              Overwrite Disk
            </button>
          </div>
        </div>
      )}

      {/* Editor Surface */}
      <div className="flex-1 min-h-0 relative">
        {loadFailed ? (
          <textarea
            value={tab.content}
            readOnly={readOnly}
            onChange={(e) => onChangeContent(tab.path, e.target.value)}
            spellCheck={false}
            className="w-full h-full p-4 bg-[#0d0f14] text-[#e6edf3] font-mono text-[13px] outline-none resize-none"
          />
        ) : !loaded ? (
          <div className="flex items-center justify-center h-full gap-2 text-[12px] text-[var(--orion-text-muted)]">
            <Loader2 className="w-4 h-4 animate-spin" />
            <span>Loading editor...</span>
          </div>
        ) : (
          <loaded.Editor
            height="100%"
            language={language}
            path={tab.path}
            value={tab.content}
            theme="vs-dark"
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
              wordWrap,
              minimap: { enabled: showMinimap },
              automaticLayout: true,
              scrollBeyondLastLine: false,
              renderLineHighlight: "line",
              tabSize: 2,
              fontFamily: "var(--font-mono), Consolas, 'Courier New', monospace",
            }}
          />
        )}
      </div>
    </div>
  );
}
