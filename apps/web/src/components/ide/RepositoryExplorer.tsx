"use client";

import React, { useMemo, useState } from "react";
import {
  ChevronDown,
  ChevronRight,
  Copy,
  File,
  FilePlus,
  Folder,
  FolderOpen,
  FolderPlus,
  Loader2,
  Pencil,
  RefreshCw,
  Search,
  Trash2,
  X,
} from "lucide-react";
import type { WorkspaceFileNode } from "../../types/contracts";
import { fileBadgeColor } from "./editorLanguages";

interface RepositoryExplorerProps {
  tree: WorkspaceFileNode[];
  activePath: string | null;
  readOnly: boolean;
  loading?: boolean;
  onSelectFile: (path: string) => void;
  onRefresh: () => void;
  onCreateEntry: (path: string, type: "file" | "directory") => Promise<void>;
  onRenameEntry: (oldPath: string, newPath: string) => Promise<void>;
  onDuplicateEntry: (sourcePath: string, targetPath: string) => Promise<void>;
  onDeleteEntry: (path: string) => Promise<void>;
  onSearchContent?: (query: string) => Promise<{ path: string; line: number; text: string }[]>;
}

const GIT_BADGE_STYLE: Record<string, string> = {
  M: "text-amber-400",
  A: "text-emerald-400",
  D: "text-red-400",
  U: "text-sky-400",
};

function filterTreeNodes(nodes: WorkspaceFileNode[], query: string): WorkspaceFileNode[] {
  const needle = query.trim().toLowerCase();
  if (!needle) return nodes;
  const out: WorkspaceFileNode[] = [];
  for (const node of nodes) {
    if (node.type === "directory") {
      const matchingChildren = filterTreeNodes(node.children || [], needle);
      if (matchingChildren.length > 0 || node.name.toLowerCase().includes(needle)) {
        out.push({ ...node, children: matchingChildren });
      }
    } else if (node.name.toLowerCase().includes(needle) || node.path.toLowerCase().includes(needle)) {
      out.push(node);
    }
  }
  return out;
}

export function RepositoryExplorer({
  tree,
  activePath,
  readOnly,
  loading = false,
  onSelectFile,
  onRefresh,
  onCreateEntry,
  onRenameEntry,
  onDuplicateEntry,
  onDeleteEntry,
  onSearchContent,
}: RepositoryExplorerProps) {
  const [filterText, setFilterText] = useState("");
  const [searchMode, setSearchMode] = useState<"tree" | "content">("tree");
  const [contentResults, setContentResults] = useState<{ path: string; line: number; text: string }[]>([]);
  const [searchingContent, setSearchingContent] = useState(false);

  const [expanded, setExpanded] = useState<Record<string, boolean>>({ src: true, apps: true, services: true });
  const [contextMenu, setContextMenu] = useState<{ x: number; y: number; node: WorkspaceFileNode } | null>(null);
  const [promptModal, setPromptModal] = useState<{
    mode: "new_file" | "new_folder" | "rename" | "duplicate" | "delete";
    targetPath: string;
    value: string;
  } | null>(null);
  const [busyAction, setBusyAction] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  const visibleTree = useMemo(() => filterTreeNodes(tree, filterText), [tree, filterText]);

  const toggleFolder = (path: string) => {
    setExpanded((prev) => ({ ...prev, [path]: !prev[path] }));
  };

  const runContentSearch = async (q: string) => {
    if (!onSearchContent || !q.trim()) {
      setContentResults([]);
      return;
    }
    setSearchingContent(true);
    try {
      const hits = await onSearchContent(q.trim());
      setContentResults(hits);
    } finally {
      setSearchingContent(false);
    }
  };

  const handleConfirmModal = async () => {
    if (!promptModal) return;
    setBusyAction(true);
    setActionError(null);
    try {
      const val = promptModal.value.trim().replace(/^\/+/, "");
      if (promptModal.mode === "new_file") {
        if (!val) throw new Error("Enter a valid file path.");
        await onCreateEntry(val, "file");
      } else if (promptModal.mode === "new_folder") {
        if (!val) throw new Error("Enter a valid folder path.");
        await onCreateEntry(val, "directory");
      } else if (promptModal.mode === "rename") {
        if (!val || val === promptModal.targetPath) throw new Error("Enter a new path.");
        await onRenameEntry(promptModal.targetPath, val);
      } else if (promptModal.mode === "duplicate") {
        if (!val || val === promptModal.targetPath) throw new Error("Enter a target path.");
        await onDuplicateEntry(promptModal.targetPath, val);
      } else if (promptModal.mode === "delete") {
        await onDeleteEntry(promptModal.targetPath);
      }
      setPromptModal(null);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Operation failed");
    } finally {
      setBusyAction(false);
    }
  };

  const openNewInDir = (dirPath: string, mode: "new_file" | "new_folder") => {
    setActionError(null);
    const prefix = dirPath ? `${dirPath}/` : "";
    setPromptModal({ mode, targetPath: dirPath, value: prefix });
    setContextMenu(null);
  };

  const renderNode = (node: WorkspaceFileNode, depth = 0) => {
    const isDir = node.type === "directory";
    const isOpen = Boolean(expanded[node.path] || filterText.trim().length > 0);
    const isActive = activePath === node.path;
    const badge = node.git_status || (node.modified ? "M" : null);

    return (
      <div key={node.path || node.name}>
        <div
          role="treeitem"
          aria-selected={isActive}
          tabIndex={0}
          onClick={() => {
            setContextMenu(null);
            if (isDir) toggleFolder(node.path);
            else onSelectFile(node.path);
          }}
          onContextMenu={(e) => {
            e.preventDefault();
            setContextMenu({ x: e.clientX, y: e.clientY, node });
          }}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              if (isDir) toggleFolder(node.path);
              else onSelectFile(node.path);
            } else if (e.key === "F2" && !readOnly) {
              setActionError(null);
              setPromptModal({ mode: "rename", targetPath: node.path, value: node.path });
            } else if (e.key === "Delete" && !readOnly) {
              setActionError(null);
              setPromptModal({ mode: "delete", targetPath: node.path, value: node.path });
            }
          }}
          style={{ paddingLeft: `${8 + depth * 12}px` }}
          className={`group flex items-center justify-between gap-1.5 pr-2 py-1 text-[12px] rounded-md cursor-pointer select-none transition-colors ${
            isActive
              ? "bg-[var(--orion-accent-dim)] text-[var(--orion-text)] font-medium"
              : "text-[var(--orion-text-muted)] hover:bg-[var(--orion-surface-hover)] hover:text-[var(--orion-text)]"
          }`}
        >
          <div className="flex items-center gap-1.5 min-w-0 flex-1">
            {isDir ? (
              <>
                {isOpen ? (
                  <ChevronDown className="w-3.5 h-3.5 shrink-0 opacity-70" />
                ) : (
                  <ChevronRight className="w-3.5 h-3.5 shrink-0 opacity-70" />
                )}
                {isOpen ? (
                  <FolderOpen className="w-3.5 h-3.5 text-amber-400/90 shrink-0" />
                ) : (
                  <Folder className="w-3.5 h-3.5 text-amber-400/80 shrink-0" />
                )}
              </>
            ) : (
              <>
                <span className="w-3.5 shrink-0" />
                <File className={`w-3.5 h-3.5 shrink-0 ${fileBadgeColor(node.path)}`} />
              </>
            )}
            <span className="truncate">{node.name}</span>
          </div>

          <div className="flex items-center gap-1 shrink-0">
            {badge && (
              <span className={`text-[10px] font-mono font-semibold ${GIT_BADGE_STYLE[badge] || "text-amber-400"}`}>
                {badge}
              </span>
            )}
            {!readOnly && isDir && (
              <button
                type="button"
                title="New file in folder"
                onClick={(e) => {
                  e.stopPropagation();
                  openNewInDir(node.path, "new_file");
                }}
                className="opacity-0 group-hover:opacity-100 p-0.5 rounded hover:bg-[var(--orion-bg)]"
              >
                <FilePlus className="w-3 h-3" />
              </button>
            )}
          </div>
        </div>

        {isDir && isOpen && node.children?.map((child) => renderNode(child, depth + 1))}
      </div>
    );
  };

  return (
    <div className="flex flex-col h-full bg-[var(--orion-bg)] border-r border-[var(--orion-border)] select-none relative">
      {/* Header */}
      <div className="flex items-center justify-between px-3 py-2 border-b border-[var(--orion-border)]">
        <span className="text-[11px] font-semibold uppercase tracking-wider text-[var(--orion-text-muted)]">
          Explorer
        </span>
        <div className="flex items-center gap-1">
          {!readOnly && (
            <>
              <button
                type="button"
                title="New File"
                onClick={() => openNewInDir("", "new_file")}
                className="p-1 rounded hover:bg-[var(--orion-surface-hover)] text-[var(--orion-text-muted)] hover:text-[var(--orion-text)]"
              >
                <FilePlus className="w-3.5 h-3.5" />
              </button>
              <button
                type="button"
                title="New Folder"
                onClick={() => openNewInDir("", "new_folder")}
                className="p-1 rounded hover:bg-[var(--orion-surface-hover)] text-[var(--orion-text-muted)] hover:text-[var(--orion-text)]"
              >
                <FolderPlus className="w-3.5 h-3.5" />
              </button>
            </>
          )}
          <button
            type="button"
            title="Refresh Explorer"
            onClick={onRefresh}
            className="p-1 rounded hover:bg-[var(--orion-surface-hover)] text-[var(--orion-text-muted)] hover:text-[var(--orion-text)]"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
          </button>
        </div>
      </div>

      {/* Filter / Search */}
      <div className="p-2 border-b border-[var(--orion-border)] space-y-1.5">
        <div className="flex items-center gap-1.5 px-2 py-1 rounded-md bg-[var(--orion-surface)] border border-[var(--orion-border)]">
          <Search className="w-3.5 h-3.5 text-[var(--orion-text-muted)] shrink-0" />
          <input
            value={filterText}
            onChange={(e) => setFilterText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && searchMode === "content") {
                void runContentSearch(filterText);
              }
            }}
            placeholder={searchMode === "tree" ? "Filter files..." : "Search text (Enter)..."}
            className="w-full bg-transparent text-[12px] text-[var(--orion-text)] outline-none placeholder:text-[var(--orion-text-subtle)]"
          />
          {filterText && (
            <button
              type="button"
              onClick={() => {
                setFilterText("");
                setContentResults([]);
              }}
              className="text-[var(--orion-text-muted)] hover:text-[var(--orion-text)]"
            >
              <X className="w-3 h-3" />
            </button>
          )}
        </div>
        {onSearchContent && (
          <div className="flex items-center gap-1 text-[10px]">
            <button
              type="button"
              onClick={() => setSearchMode("tree")}
              className={`px-2 py-0.5 rounded ${
                searchMode === "tree"
                  ? "bg-[var(--orion-accent-dim)] text-[var(--orion-accent)]"
                  : "text-[var(--orion-text-muted)] hover:text-[var(--orion-text)]"
              }`}
            >
              Files
            </button>
            <button
              type="button"
              onClick={() => {
                setSearchMode("content");
                if (filterText.trim()) void runContentSearch(filterText);
              }}
              className={`px-2 py-0.5 rounded ${
                searchMode === "content"
                  ? "bg-[var(--orion-accent-dim)] text-[var(--orion-accent)]"
                  : "text-[var(--orion-text-muted)] hover:text-[var(--orion-text)]"
              }`}
            >
              In Files
            </button>
          </div>
        )}
      </div>

      {/* Tree or Search Hits */}
      <div className="flex-1 overflow-y-auto p-1.5" role="tree">
        {searchMode === "content" ? (
          searchingContent ? (
            <div className="flex items-center justify-center py-6 text-[12px] text-[var(--orion-text-muted)] gap-2">
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
              Searching...
            </div>
          ) : contentResults.length === 0 ? (
            <div className="px-2 py-4 text-[11px] text-[var(--orion-text-muted)] text-center">
              Type a query and press Enter to search workspace files.
            </div>
          ) : (
            contentResults.map((hit, i) => (
              <button
                key={`${hit.path}:${hit.line}:${i}`}
                type="button"
                onClick={() => onSelectFile(hit.path)}
                className="w-full text-left px-2 py-1.5 rounded hover:bg-[var(--orion-surface-hover)] text-[11px] block"
              >
                <div className="font-mono text-[var(--orion-accent)] truncate">
                  {hit.path}:{hit.line}
                </div>
                <div className="text-[var(--orion-text-muted)] truncate">{hit.text.trim()}</div>
              </button>
            ))
          )
        ) : visibleTree.length === 0 ? (
          <div className="px-2 py-4 text-[12px] text-[var(--orion-text-muted)] text-center">
            {loading ? "Loading repository files..." : "No files available."}
          </div>
        ) : (
          visibleTree.map((node) => renderNode(node, 0))
        )}
      </div>

      {/* Context Menu */}
      {contextMenu && (
        <div
          style={{ top: Math.min(contextMenu.y, 420), left: Math.min(contextMenu.x, 220) }}
          onMouseLeave={() => setContextMenu(null)}
          className="fixed w-48 rounded-lg bg-[var(--orion-surface)] border border-[var(--orion-border-strong)] shadow-xl py-1 z-50 text-[12px]"
        >
          {!readOnly && contextMenu.node.type === "directory" && (
            <>
              <button
                type="button"
                onClick={() => openNewInDir(contextMenu.node.path, "new_file")}
                className="w-full flex items-center gap-2 px-3 py-1.5 hover:bg-[var(--orion-surface-hover)] text-left"
              >
                <FilePlus className="w-3.5 h-3.5" /> New File
              </button>
              <button
                type="button"
                onClick={() => openNewInDir(contextMenu.node.path, "new_folder")}
                className="w-full flex items-center gap-2 px-3 py-1.5 hover:bg-[var(--orion-surface-hover)] text-left"
              >
                <FolderPlus className="w-3.5 h-3.5" /> New Folder
              </button>
            </>
          )}
          <button
            type="button"
            onClick={() => {
              void navigator.clipboard?.writeText(contextMenu.node.path);
              setContextMenu(null);
            }}
            className="w-full flex items-center gap-2 px-3 py-1.5 hover:bg-[var(--orion-surface-hover)] text-left"
          >
            <Copy className="w-3.5 h-3.5" /> Copy Relative Path
          </button>
          {!readOnly && (
            <>
              <button
                type="button"
                onClick={() => {
                  setActionError(null);
                  setPromptModal({
                    mode: "rename",
                    targetPath: contextMenu.node.path,
                    value: contextMenu.node.path,
                  });
                  setContextMenu(null);
                }}
                className="w-full flex items-center gap-2 px-3 py-1.5 hover:bg-[var(--orion-surface-hover)] text-left"
              >
                <Pencil className="w-3.5 h-3.5" /> Rename
              </button>
              <button
                type="button"
                onClick={() => {
                  setActionError(null);
                  setPromptModal({
                    mode: "duplicate",
                    targetPath: contextMenu.node.path,
                    value: `${contextMenu.node.path}.copy`,
                  });
                  setContextMenu(null);
                }}
                className="w-full flex items-center gap-2 px-3 py-1.5 hover:bg-[var(--orion-surface-hover)] text-left"
              >
                <Copy className="w-3.5 h-3.5" /> Duplicate
              </button>
              <button
                type="button"
                onClick={() => {
                  setActionError(null);
                  setPromptModal({
                    mode: "delete",
                    targetPath: contextMenu.node.path,
                    value: contextMenu.node.path,
                  });
                  setContextMenu(null);
                }}
                className="w-full flex items-center gap-2 px-3 py-1.5 hover:bg-red-500/10 text-red-400 text-left"
              >
                <Trash2 className="w-3.5 h-3.5" /> Delete
              </button>
            </>
          )}
        </div>
      )}

      {/* In-app Action Modal */}
      {promptModal && (
        <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-4">
          <div className="w-full max-w-sm rounded-xl bg-[var(--orion-surface)] border border-[var(--orion-border-strong)] p-4 space-y-3 shadow-2xl">
            <h3 className="text-[13px] font-semibold text-[var(--orion-text)]">
              {promptModal.mode === "new_file" && "Create New File"}
              {promptModal.mode === "new_folder" && "Create New Folder"}
              {promptModal.mode === "rename" && "Rename Entry"}
              {promptModal.mode === "duplicate" && "Duplicate Entry"}
              {promptModal.mode === "delete" && "Delete Entry"}
            </h3>
            {promptModal.mode === "delete" ? (
              <p className="text-[12px] text-[var(--orion-text-muted)]">
                Delete <code className="font-mono text-[var(--orion-text)]">{promptModal.targetPath}</code> inside this sandbox?
              </p>
            ) : (
              <input
                autoFocus
                value={promptModal.value}
                onChange={(e) => setPromptModal({ ...promptModal, value: e.target.value })}
                onKeyDown={(e) => {
                  if (e.key === "Enter") void handleConfirmModal();
                  if (e.key === "Escape") setPromptModal(null);
                }}
                className="w-full px-3 py-1.5 rounded-lg bg-[var(--orion-bg)] border border-[var(--orion-border)] text-[12px] font-mono text-[var(--orion-text)] outline-none focus:border-[var(--orion-accent)]"
              />
            )}
            {actionError && <p className="text-[11px] text-red-400">{actionError}</p>}
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setPromptModal(null)}
                className="px-3 py-1.5 rounded-lg text-[12px] bg-[var(--orion-bg)] border border-[var(--orion-border)] text-[var(--orion-text-muted)]"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={busyAction}
                onClick={() => void handleConfirmModal()}
                className={`px-3 py-1.5 rounded-lg text-[12px] font-medium ${
                  promptModal.mode === "delete"
                    ? "bg-red-600 text-white hover:bg-red-500"
                    : "bg-[var(--orion-accent)] text-white"
                }`}
              >
                {busyAction ? "Working..." : promptModal.mode === "delete" ? "Delete" : "Confirm"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
