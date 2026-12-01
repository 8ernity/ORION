"use client";

import React, { useEffect, useState } from "react";
import { Columns, Loader2, Rows } from "lucide-react";
import { detectMonacoLanguage } from "./editorLanguages";

interface DiffEditorProps {
  path: string;
  original: string;
  modified: string;
  readOnly?: boolean;
  onRevertToSaved?: () => void;
}

type LoadedDiff = {
  DiffEditor: React.ComponentType<Record<string, unknown>>;
};

export function DiffEditor({
  path,
  original,
  modified,
  readOnly = true,
  onRevertToSaved,
}: DiffEditorProps) {
  const [loaded, setLoaded] = useState<LoadedDiff | null>(null);
  const [sideBySide, setSideBySide] = useState(true);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const monaco = await import("monaco-editor");
        const reactMonaco = await import("@monaco-editor/react");
        reactMonaco.loader.config({ monaco });
        if (active) {
          setLoaded({
            DiffEditor: reactMonaco.DiffEditor as unknown as React.ComponentType<Record<string, unknown>>,
          });
        }
      } catch {
        // Fallback handled if unavailable
      }
    })();
    return () => {
      active = false;
    };
  }, []);

  return (
    <div className="flex flex-col h-full bg-[var(--orion-bg)]">
      <div className="flex items-center justify-between px-3 py-1 border-b border-[var(--orion-border)] bg-[var(--orion-sidebar)] text-[11px]">
        <span className="font-mono text-[var(--orion-text-secondary)] truncate">
          Diff: {path}
        </span>
        <div className="flex items-center gap-2 shrink-0">
          <button
            type="button"
            onClick={() => setSideBySide((s) => !s)}
            className="flex items-center gap-1 px-2 py-0.5 rounded-md bg-[var(--orion-surface)] border border-[var(--orion-border)] text-[var(--orion-text-secondary)] hover:text-[var(--orion-text)]"
          >
            {sideBySide ? <Columns className="w-3 h-3" /> : <Rows className="w-3 h-3" />}
            <span>{sideBySide ? "Side-by-Side" : "Inline"}</span>
          </button>
          {!readOnly && onRevertToSaved && original !== modified && (
            <button
              type="button"
              onClick={onRevertToSaved}
              className="px-2 py-0.5 rounded-md bg-[#D96B6B]/15 border border-[#D96B6B]/30 text-[#D96B6B] hover:bg-[#D96B6B]/25"
            >
              Revert Unsaved
            </button>
          )}
        </div>
      </div>

      <div className="flex-1 min-h-0">
        {!loaded ? (
          <div className="flex items-center justify-center h-full gap-2 text-[12px] text-[var(--orion-text-secondary)]">
            <Loader2 className="w-4 h-4 animate-spin" />
            <span>Loading diff viewer...</span>
          </div>
        ) : (
          <loaded.DiffEditor
            height="100%"
            language={detectMonacoLanguage(path)}
            original={original}
            modified={modified}
            theme="orion-dark"
            options={{
              readOnly: true,
              renderSideBySide: sideBySide,
              automaticLayout: true,
              scrollBeyondLastLine: false,
            }}
          />
        )}
      </div>
    </div>
  );
}
