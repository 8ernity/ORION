"use client";

import React, { useMemo, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  ChevronsDownUp,
  Copy,
  FilePlus,
  Filter,
  FolderPlus,
  GitBranch,
  Loader2,
  MoreHorizontal,
  Pencil,
  Play,
  RefreshCw,
  Search,
  Settings,
  Trash2,
  X,
} from "lucide-react";
import type {
  ProviderInfo,
  WorkspaceFileNode,
  WorkspaceRuntimeStatus,
} from "../../types/contracts";
import { FileTypeIcon, FolderTreeGlyph } from "./fileIcons";
import type { DiagnosticProblem, VerificationItem } from "./IntegratedTerminal";

export type ExplorerSidebarTab = "explorer" | "search" | "source-control" | "checks" | "extensions";

interface RepositoryExplorerProps {
  activeView?: ExplorerSidebarTab;
  onChangeView?: (view: ExplorerSidebarTab) => void;
  repoName?: string | null;
  branch?: string | null;
  tree: WorkspaceFileNode[];
  activePath: string | null;
  activeTabContent?: string;
  readOnly: boolean;
  sourceReadOnly?: boolean;
  loading?: boolean;
  runtimeStatus?: WorkspaceRuntimeStatus | null;
  problems?: DiagnosticProblem[];
  verifications?: VerificationItem[];
  providers?: ProviderInfo[];
  outputLogs?: string[];
  onSelectFile: (path: string) => void;
  onRefresh: () => void;
  onInitSandbox?: () => void;
  onOpenGitDiff?: () => void;
  onOpenSettings?: (section?: string) => void;
  onCreateEntry: (path: string, type: "file" | "directory") => Promise<void>;
  onRenameEntry: (oldPath: string, newPath: string) => Promise<void>;
  onDuplicateEntry: (sourcePath: string, targetPath: string) => Promise<void>;
  onDeleteEntry: (path: string) => Promise<void>;
  onSearchContent?: (query: string) => Promise<{ path: string; line: number; text: string }[]>;
}

const GIT_BADGE_STYLE: Record<string, string> = {
  M: "text-[#D4A557]",
  A: "text-[#4CAF74]",
  D: "text-[#D96B6B]",
  U: "text-[#4CAF74]",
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

function collectModifiedFiles(nodes: WorkspaceFileNode[], out: WorkspaceFileNode[] = []): WorkspaceFileNode[] {
  for (const n of nodes) {
    if (n.type === "file" && (n.git_status || n.modified)) {
      out.push(n);
    }
    if (n.children) collectModifiedFiles(n.children, out);
  }
  return out;
}

function extractOutlineSymbols(content?: string): { name: string; line: number }[] {
  if (!content) return [];
  const symbols: { name: string; line: number }[] = [];
  const lines = content.split("\n");
  for (let i = 0; i < lines.length && symbols.length < 40; i++) {
    const line = lines[i].trim();
    const match =
      line.match(/^(?:export\s+)?(?:async\s+)?(?:function|class|interface|type)\s+([A-Za-z0-9_]+)/) ||
      line.match(/^(?:async\s+)?def\s+([A-Za-z0-9_]+)/) ||
      line.match(/^class\s+([A-Za-z0-9_]+)/) ||
      line.match(/^#{1,3}\s+(.+)$/);
    if (match?.[1]) {
      symbols.push({ name: match[1].slice(0, 48), line: i + 1 });
    }
  }
  return symbols;
}

export function RepositoryExplorer({
  activeView = "explorer",
  onChangeView,
  repoName,
  branch,
  tree,
  activePath,
  activeTabContent,
  readOnly,
  sourceReadOnly = false,
  loading = false,
  runtimeStatus,
  problems = [],
  verifications = [],
  providers = [],
  outputLogs = [],
  onSelectFile,
  onRefresh,
  onInitSandbox,
  onOpenGitDiff,
  onOpenSettings,
  onCreateEntry,
  onRenameEntry,
  onDuplicateEntry,
  onDeleteEntry,
  onSearchContent,
}: RepositoryExplorerProps) {
  const [filterVisible, setFilterVisible] = useState(false);
  const [filterText, setFilterText] = useState("");
  const [contentQuery, setContentQuery] = useState("");
  const [contentResults, setContentResults] = useState<{ path: string; line: number; text: string }[]>([]);
  const [searchingContent, setSearchingContent] = useState(false);
  const [repoExpanded, setRepoExpanded] = useState(true);
  const [outlineOpen, setOutlineOpen] = useState(false);
  const [timelineOpen, setTimelineOpen] = useState(false);
  const [headerMenuOpen, setHeaderMenuOpen] = useState(false);

  const [expanded, setExpanded] = useState<Record<string, boolean>>({});
  const [contextMenu, setContextMenu] = useState<{ x: number; y: number; node: WorkspaceFileNode } | null>(null);
  const [promptModal, setPromptModal] = useState<{
    mode: "new_file" | "new_folder" | "rename" | "duplicate" | "delete";
    targetPath: string;
    value: string;
  } | null>(null);
  const [busyAction, setBusyAction] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  const visibleTree = useMemo(
    () => filterTreeNodes(tree, filterVisible ? filterText : ""),
    [tree, filterText, filterVisible]
  );
  const modifiedFiles = useMemo(() => collectModifiedFiles(tree), [tree]);
  const outlineSymbols = useMemo(() => extractOutlineSymbols(activeTabContent), [activeTabContent]);

  const repoDisplayName = useMemo(() => {
    if (!repoName) return "Workspace";
    return repoName.split("/").pop() || repoName;
  }, [repoName]);

  const toggleFolder = (path: string) => {
    setExpanded((prev) => ({ ...prev, [path]: !prev[path] }));
  };

  const collapseAllFolders = () => {
    setExpanded({});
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
    const isOpen = Boolean(expanded[node.path] || (filterVisible && filterText.trim().length > 0));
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
          className={`group relative flex h-[23px] items-center justify-between gap-1.5 pr-2 text-[13px] leading-[23px] cursor-pointer select-none transition-colors ${
            isActive
              ? "bg-[var(--orion-surface-selected)] text-[var(--orion-text)]"
              : "text-[var(--orion-text)]/90 hover:bg-[var(--orion-surface-hover)]"
          }`}
        >
          <div className="flex items-center gap-1.5 min-w-0 flex-1">
            {isDir ? (
              <FolderTreeGlyph open={isOpen} name={node.name} />
            ) : (
              <>
                <span className="w-3.5 shrink-0" />
                <FileTypeIcon path={node.path} className="w-4 h-4 shrink-0" />
              </>
            )}
            <span
              className={`truncate ${
                badge === "M"
                  ? "text-[#D4A557]"
                  : badge === "A" || badge === "U"
                    ? "text-[#4CAF74]"
                    : badge === "D"
                      ? "text-[#D96B6B]"
                      : ""
              }`}
            >
              {node.name}
            </span>
          </div>

          <div className="flex items-center gap-1 shrink-0">
            {badge && (
              <span className={`text-[10.5px] font-mono font-semibold ${GIT_BADGE_STYLE[badge] || "text-[#D4A557]"}`}>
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
                className="opacity-0 group-hover:opacity-100 p-0.5 rounded hover:bg-[var(--orion-surface-selected)] text-[var(--orion-text-secondary)] hover:text-[var(--orion-text)]"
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

  const sidebarTabs: { id: ExplorerSidebarTab; label: string; count?: number }[] = [
    { id: "explorer", label: "Files" },
    { id: "search", label: "Search" },
    { id: "source-control", label: "Changes", count: modifiedFiles.length },
    { id: "checks", label: "Checks", count: verifications.length + problems.length },
  ];

  return (
    <div
      data-testid="ide-explorer"
      className="flex flex-col h-full w-full min-w-0 overflow-hidden bg-[var(--orion-sidebar)] border-r border-[var(--orion-border)] select-none relative text-[var(--orion-text)]"
    >
      {/* Side Bar Header */}
      <div className="flex h-[35px] shrink-0 items-center justify-between gap-2 px-3 border-b border-[var(--orion-border)]/70 min-w-0 relative">
        <span className="text-[11px] font-semibold uppercase tracking-wider text-[var(--orion-text-secondary)] truncate">
          Explorer
        </span>

        {activeView === "explorer" && (
          <div className="relative">
            <button
              type="button"
              title="More Actions..."
              onClick={() => setHeaderMenuOpen((s) => !s)}
              className="p-1 rounded text-[var(--orion-text-secondary)] hover:bg-[var(--orion-surface-hover)] hover:text-[var(--orion-text)]"
            >
              <MoreHorizontal className="w-4 h-4" />
            </button>
            {headerMenuOpen && (
              <div
                onMouseLeave={() => setHeaderMenuOpen(false)}
                className="absolute right-0 top-full mt-1 w-44 rounded-lg bg-[var(--orion-surface)] border border-[var(--orion-border-strong)] shadow-xl py-1 z-50 text-[12px] text-[var(--orion-text)]"
              >
                <button
                  type="button"
                  onClick={() => {
                    setFilterVisible((f) => !f);
                    setHeaderMenuOpen(false);
                  }}
                  className="w-full flex items-center gap-2 px-3 py-1.5 hover:bg-[var(--orion-surface-hover)] text-left"
                >
                  <Filter className="w-3.5 h-3.5" />
                  <span>{filterVisible ? "Hide File Filter" : "Filter Files..."}</span>
                </button>
                <button
                  type="button"
                  onClick={() => {
                    onRefresh();
                    setHeaderMenuOpen(false);
                  }}
                  className="w-full flex items-center gap-2 px-3 py-1.5 hover:bg-[var(--orion-surface-hover)] text-left"
                >
                  <RefreshCw className="w-3.5 h-3.5" />
                  <span>Refresh Tree</span>
                </button>
                <button
                  type="button"
                  onClick={() => {
                    collapseAllFolders();
                    setHeaderMenuOpen(false);
                  }}
                  className="w-full flex items-center gap-2 px-3 py-1.5 hover:bg-[var(--orion-surface-hover)] text-left"
                >
                  <ChevronsDownUp className="w-3.5 h-3.5" />
                  <span>Collapse Folders</span>
                </button>
              </div>
            )}
          </div>
        )}
      </div>

      {/* Compact ORION Sidebar Mode Tabs (keeps all views inside one sidebar right next to ORION's 54px Rail) */}
      {onChangeView && (
        <div className="flex items-center gap-0.5 px-2 py-1 border-b border-[var(--orion-border)]/70 bg-[var(--orion-sidebar)] text-[11px] shrink-0">
          {sidebarTabs.map((t) => {
            const active = activeView === t.id;
            return (
              <button
                key={t.id}
                type="button"
                onClick={() => onChangeView(t.id)}
                className={`flex items-center gap-1 px-2 py-0.5 rounded-md transition-colors ${
                  active
                    ? "bg-[var(--orion-surface-selected)] text-[var(--orion-text)] font-medium"
                    : "text-[var(--orion-text-secondary)] hover:text-[var(--orion-text)] hover:bg-[var(--orion-surface-hover)]"
                }`}
              >
                <span>{t.label}</span>
                {t.count !== undefined && t.count > 0 && (
                  <span className="px-1 rounded-full bg-[var(--orion-accent-dim)] text-[var(--orion-accent)] text-[9.5px] font-mono">
                    {t.count}
                  </span>
                )}
              </button>
            );
          })}
        </div>
      )}

      {/* Search View */}
      {activeView === "search" && (
        <div className="flex-1 flex flex-col min-h-0">
          <div className="p-2 border-b border-[var(--orion-border)]">
            <div className="flex items-center gap-1.5 h-[28px] px-2 rounded-lg bg-[var(--orion-input)] border border-[var(--orion-border)] focus-within:border-[var(--orion-accent)]">
              <Search className="w-3.5 h-3.5 text-[var(--orion-text-secondary)] shrink-0" />
              <input
                autoFocus
                value={contentQuery}
                onChange={(e) => setContentQuery(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") void runContentSearch(contentQuery);
                }}
                placeholder="Search in files (Enter)..."
                className="w-full bg-transparent text-[12px] text-[var(--orion-text)] outline-none placeholder:text-[var(--orion-text-subtle)]"
              />
              {contentQuery && (
                <button
                  type="button"
                  onClick={() => {
                    setContentQuery("");
                    setContentResults([]);
                  }}
                  className="text-[var(--orion-text-secondary)] hover:text-[var(--orion-text)]"
                >
                  <X className="w-3 h-3" />
                </button>
              )}
            </div>
          </div>

          <div className="flex-1 overflow-y-auto py-1">
            {searchingContent ? (
              <div className="flex items-center justify-center py-6 text-[12px] text-[var(--orion-text-secondary)] gap-2">
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
                Searching...
              </div>
            ) : contentResults.length === 0 ? (
              <div className="px-3 py-4 text-[12px] text-[var(--orion-text-secondary)] text-center">
                Type a search term and press Enter.
              </div>
            ) : (
              contentResults.map((hit, i) => (
                <button
                  key={`${hit.path}:${hit.line}:${i}`}
                  type="button"
                  onClick={() => onSelectFile(hit.path)}
                  className="w-full text-left px-3 py-1 hover:bg-[var(--orion-surface-hover)] text-[12px] block"
                >
                  <div className="flex items-center gap-1.5 font-mono text-[11.5px] text-[var(--orion-accent)] truncate">
                    <FileTypeIcon path={hit.path} className="w-3.5 h-3.5 shrink-0" />
                    <span className="truncate">
                      {hit.path}:{hit.line}
                    </span>
                  </div>
                  <div className="text-[var(--orion-text-secondary)] truncate pl-5 text-[11.5px]">{hit.text.trim()}</div>
                </button>
              ))
            )}
          </div>
        </div>
      )}

      {/* Source Control View */}
      {activeView === "source-control" && (
        <div className="flex-1 overflow-y-auto p-2.5 space-y-2 text-[12px]">
          <div className="flex items-center justify-between px-2 py-1.5 rounded-lg bg-[var(--orion-surface)] border border-[var(--orion-border)]">
            <div className="flex items-center gap-1.5 min-w-0">
              <GitBranch className="w-3.5 h-3.5 text-[var(--orion-accent)] shrink-0" />
              <span className="font-mono truncate text-[var(--orion-text)]">{branch || "main"}</span>
            </div>
            {onOpenGitDiff && (
              <button
                type="button"
                onClick={onOpenGitDiff}
                className="px-2 py-0.5 rounded-md bg-[var(--orion-accent)] text-white text-[11px] font-medium shrink-0 hover:opacity-90"
              >
                Open Diff
              </button>
            )}
          </div>

          <div className="px-1 pt-1 text-[11px] uppercase tracking-wider text-[var(--orion-text-secondary)]">
            Changes ({modifiedFiles.length})
          </div>
          {modifiedFiles.length === 0 ? (
            <div className="px-2 py-3 text-[var(--orion-text-secondary)]">
              Working tree clean inside sandbox.
            </div>
          ) : (
            modifiedFiles.map((file) => (
              <button
                key={file.path}
                type="button"
                onClick={() => onSelectFile(file.path)}
                className="w-full flex items-center justify-between gap-2 px-2 h-[24px] rounded hover:bg-[var(--orion-surface-hover)] text-left"
              >
                <div className="flex items-center gap-1.5 min-w-0">
                  <FileTypeIcon path={file.path} className="w-3.5 h-3.5 shrink-0" />
                  <span className="truncate text-[12.5px] text-[#D4A557]">{file.path}</span>
                </div>
                <span className="font-mono text-[10.5px] text-[#D4A557] shrink-0">
                  {file.git_status || "M"}
                </span>
              </button>
            ))
          )}
        </div>
      )}

      {/* Checks & Runtime View */}
      {activeView === "checks" && (
        <div className="flex-1 overflow-y-auto p-2.5 space-y-3 text-[12px]">
          <div className="p-2.5 rounded-lg bg-[var(--orion-surface)] border border-[var(--orion-border)] space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-[11px] uppercase tracking-wider text-[var(--orion-text-secondary)]">Sandbox Runtime</span>
              <span
                className={`text-[11px] font-mono ${
                  runtimeStatus?.sandbox_status === "ready" ? "text-[#4CAF74]" : "text-[#D4A557]"
                }`}
              >
                {runtimeStatus?.sandbox_status || "uninitialized"}
              </span>
            </div>
            {onInitSandbox && (
              <button
                type="button"
                onClick={onInitSandbox}
                className="w-full flex items-center justify-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-[var(--orion-accent)] text-white text-[12px] font-medium hover:opacity-90"
              >
                <Play className="w-3.5 h-3.5" />
                <span>{runtimeStatus?.sandbox_status === "ready" ? "Refresh Sandbox Snapshot" : "Prepare Sandbox"}</span>
              </button>
            )}
          </div>

          <div>
            <div className="text-[11px] uppercase tracking-wider text-[var(--orion-text-secondary)] mb-1.5">
              Verification Checks ({verifications.length})
            </div>
            {verifications.length === 0 ? (
              <p className="text-[var(--orion-text-secondary)]">No checks recorded in this session yet.</p>
            ) : (
              <div className="space-y-1">
                {verifications.map((v, i) => (
                  <div
                    key={`${v.check_name}-${i}`}
                    className="flex items-center justify-between px-2 py-1.5 rounded-lg bg-[var(--orion-surface)] border border-[var(--orion-border)]"
                  >
                    <span className="truncate font-mono text-[11.5px]">{v.check_name}</span>
                    <CheckCircle2
                      className={`w-3.5 h-3.5 shrink-0 ${v.passed ? "text-[#4CAF74]" : "text-[#D96B6B]"}`}
                    />
                  </div>
                ))}
              </div>
            )}
          </div>

          <div>
            <div className="text-[11px] uppercase tracking-wider text-[var(--orion-text-secondary)] mb-1.5">
              Problems ({problems.length})
            </div>
            {problems.length === 0 ? (
              <p className="text-[var(--orion-text-secondary)]">No reported problems.</p>
            ) : (
              <div className="space-y-1">
                {problems.map((p, i) => (
                  <div
                    key={`${p.source}-${i}`}
                    className="flex items-start gap-1.5 px-2 py-1.5 rounded-lg bg-[var(--orion-surface)] border border-[var(--orion-border)]"
                  >
                    <AlertTriangle className="w-3.5 h-3.5 text-[#D4A557] shrink-0 mt-0.5" />
                    <span className="text-[11.5px] text-[var(--orion-text)] break-words">{p.message}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {/* Providers / Extensions View */}
      {activeView === "extensions" && (
        <div className="flex-1 overflow-y-auto p-2.5 space-y-2.5 text-[12px]">
          <div className="flex items-center justify-between">
            <span className="text-[11px] uppercase tracking-wider text-[var(--orion-text-secondary)]">
              AI Inference Providers
            </span>
            {onOpenSettings && (
              <button
                type="button"
                onClick={() => onOpenSettings("models")}
                className="p-1 rounded hover:bg-[var(--orion-surface-hover)] text-[var(--orion-text-secondary)] hover:text-[var(--orion-text)]"
                title="Configure Providers"
              >
                <Settings className="w-3.5 h-3.5" />
              </button>
            )}
          </div>
          {providers.map((p) => (
            <div
              key={p.name}
              className="flex items-center justify-between px-2.5 py-2 rounded-lg bg-[var(--orion-surface)] border border-[var(--orion-border)]"
            >
              <div className="min-w-0">
                <div className="font-medium text-[var(--orion-text)] truncate">{p.display_name || p.name}</div>
                <div className="text-[11px] text-[var(--orion-text-secondary)]">{p.models.length} models</div>
              </div>
              <span
                className={`text-[10px] px-1.5 py-0.5 rounded font-medium shrink-0 ${
                  p.has_api_key
                    ? "bg-[#4CAF74]/15 text-[#4CAF74]"
                    : "bg-[var(--orion-surface-selected)] text-[var(--orion-text-secondary)]"
                }`}
              >
                {p.has_api_key ? "Active" : "No Key"}
              </span>
            </div>
          ))}
        </div>
      )}

      {/* Explorer View */}
      {activeView === "explorer" && (
        <div className="flex-1 flex flex-col min-h-0">
          {/* Repo Root Row */}
          <div className="flex h-[24px] shrink-0 items-center justify-between gap-1 px-1.5 text-[12px] font-semibold text-[var(--orion-text)] hover:bg-[var(--orion-surface-hover)] border-b border-[var(--orion-border)]/60">
            <button
              type="button"
              onClick={() => setRepoExpanded((s) => !s)}
              className="flex items-center gap-1 min-w-0 flex-1 text-left cursor-pointer"
            >
              {repoExpanded ? (
                <ChevronDown className="w-3.5 h-3.5 text-[var(--orion-text-secondary)] shrink-0" />
              ) : (
                <ChevronRight className="w-3.5 h-3.5 text-[var(--orion-text-secondary)] shrink-0" />
              )}
              <span className="truncate">{repoDisplayName}</span>
            </button>

            <div className="flex items-center gap-0.5 shrink-0">
              {!readOnly && (
                <>
                  <button
                    type="button"
                    title="New File..."
                    onClick={() => openNewInDir("", "new_file")}
                    className="p-0.5 rounded hover:bg-[var(--orion-surface-selected)] text-[var(--orion-text-secondary)] hover:text-[var(--orion-text)]"
                  >
                    <FilePlus className="w-3.5 h-3.5" />
                  </button>
                  <button
                    type="button"
                    title="New Folder..."
                    onClick={() => openNewInDir("", "new_folder")}
                    className="p-0.5 rounded hover:bg-[var(--orion-surface-selected)] text-[var(--orion-text-secondary)] hover:text-[var(--orion-text)]"
                  >
                    <FolderPlus className="w-3.5 h-3.5" />
                  </button>
                </>
              )}
              <button
                type="button"
                title="Refresh Explorer"
                onClick={onRefresh}
                className="p-0.5 rounded hover:bg-[var(--orion-surface-selected)] text-[var(--orion-text-secondary)] hover:text-[var(--orion-text)]"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
              </button>
              <button
                type="button"
                title="Collapse Folders in Explorer"
                onClick={collapseAllFolders}
                className="p-0.5 rounded hover:bg-[var(--orion-surface-selected)] text-[var(--orion-text-secondary)] hover:text-[var(--orion-text)]"
              >
                <ChevronsDownUp className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>

          {filterVisible && (
            <div className="px-2 py-1 border-b border-[var(--orion-border)] bg-[var(--orion-sidebar)]">
              <div className="flex items-center gap-1.5 h-[24px] px-2 rounded-md bg-[var(--orion-input)] border border-[var(--orion-border)] focus-within:border-[var(--orion-accent)]">
                <Search className="w-3 h-3 text-[var(--orion-text-secondary)] shrink-0" />
                <input
                  autoFocus
                  value={filterText}
                  onChange={(e) => setFilterText(e.target.value)}
                  placeholder="Filter files..."
                  className="w-full bg-transparent text-[12px] text-[var(--orion-text)] outline-none placeholder:text-[var(--orion-text-subtle)]"
                />
                {filterText && (
                  <button
                    type="button"
                    onClick={() => setFilterText("")}
                    className="text-[var(--orion-text-secondary)] hover:text-[var(--orion-text)]"
                  >
                    <X className="w-3 h-3" />
                  </button>
                )}
              </div>
            </div>
          )}

          {/* File Tree */}
          <div className="flex-1 overflow-y-auto overflow-x-hidden py-0.5" role="tree">
            {!repoExpanded ? null : visibleTree.length === 0 ? (
              <div className="px-3 py-4 text-[12px] text-[var(--orion-text-secondary)] text-center space-y-2">
                <div>{loading ? "Loading repository files..." : "No files available."}</div>
                {!loading && onInitSandbox && (
                  <button
                    type="button"
                    onClick={onInitSandbox}
                    className="px-2.5 py-1 rounded-md bg-[var(--orion-accent)] text-white text-[11.5px] font-medium hover:opacity-90"
                  >
                    Prepare Sandbox
                  </button>
                )}
              </div>
            ) : (
              <>
                {sourceReadOnly && onInitSandbox && (
                  <div className="mb-1 mx-2 px-2 py-1 rounded-md bg-[#D4A557]/10 border border-[#D4A557]/25 text-[11px] text-[#D4A557] flex items-center justify-between gap-1.5">
                    <span className="truncate">Read-only source</span>
                    <button
                      type="button"
                      onClick={onInitSandbox}
                      className="px-1.5 py-0.5 rounded bg-[var(--orion-accent)] text-white text-[10px] font-medium shrink-0"
                    >
                      Prepare
                    </button>
                  </div>
                )}
                {visibleTree.map((node) => renderNode(node, 0))}
              </>
            )}
          </div>

          {/* Bottom Accordion Sections: Outline & Timeline */}
          <div className="shrink-0 border-t border-[var(--orion-border)] bg-[var(--orion-sidebar)]">
            <button
              type="button"
              onClick={() => setOutlineOpen((o) => !o)}
              className="flex h-[24px] w-full items-center gap-1 px-1.5 text-[11px] font-semibold tracking-wide text-[var(--orion-text)] hover:bg-[var(--orion-surface-hover)] text-left"
            >
              {outlineOpen ? (
                <ChevronDown className="w-3.5 h-3.5 text-[var(--orion-text-secondary)] shrink-0" />
              ) : (
                <ChevronRight className="w-3.5 h-3.5 text-[var(--orion-text-secondary)] shrink-0" />
              )}
              <span>Outline</span>
            </button>
            {outlineOpen && (
              <div className="max-h-32 overflow-y-auto px-3 py-1 text-[11.5px] text-[var(--orion-text-secondary)] border-t border-[var(--orion-border)]/50">
                {outlineSymbols.length === 0 ? (
                  <div className="py-1">No symbols in active file.</div>
                ) : (
                  outlineSymbols.map((sym, i) => (
                    <div key={`${sym.name}-${i}`} className="flex justify-between py-0.5 text-[var(--orion-text)]">
                      <span className="truncate font-mono">{sym.name}</span>
                      <span className="text-[var(--orion-text-subtle)] shrink-0 ml-2">:{sym.line}</span>
                    </div>
                  ))
                )}
              </div>
            )}

            <button
              type="button"
              onClick={() => setTimelineOpen((t) => !t)}
              className="flex h-[24px] w-full items-center gap-1 px-1.5 text-[11px] font-semibold tracking-wide text-[var(--orion-text)] hover:bg-[var(--orion-surface-hover)] border-t border-[var(--orion-border)] text-left"
            >
              {timelineOpen ? (
                <ChevronDown className="w-3.5 h-3.5 text-[var(--orion-text-secondary)] shrink-0" />
              ) : (
                <ChevronRight className="w-3.5 h-3.5 text-[var(--orion-text-secondary)] shrink-0" />
              )}
              <span>Timeline</span>
            </button>
            {timelineOpen && (
              <div className="max-h-32 overflow-y-auto px-3 py-1 text-[11px] text-[var(--orion-text-secondary)] border-t border-[var(--orion-border)]/50 space-y-0.5">
                {outputLogs.length === 0 ? (
                  <div className="py-1">No session events recorded yet.</div>
                ) : (
                  outputLogs.slice(-8).reverse().map((line, i) => (
                    <div key={i} className="truncate font-mono">
                      {line}
                    </div>
                  ))
                )}
              </div>
            )}
          </div>
        </div>
      )}

      {/* Context Menu */}
      {contextMenu && (
        <div
          style={{ top: Math.min(contextMenu.y, 420), left: Math.min(contextMenu.x, 220) }}
          onMouseLeave={() => setContextMenu(null)}
          className="fixed w-48 rounded-lg bg-[var(--orion-surface)] border border-[var(--orion-border-strong)] shadow-xl py-1 z-50 text-[12px] text-[var(--orion-text)]"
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
                className="w-full flex items-center gap-2 px-3 py-1.5 hover:bg-[#D96B6B]/15 text-[#D96B6B] text-left"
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
              <p className="text-[12px] text-[var(--orion-text-secondary)]">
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
                className="w-full px-2.5 py-1.5 rounded-lg bg-[var(--orion-input)] border border-[var(--orion-border)] text-[12px] font-mono text-[var(--orion-text)] outline-none focus:border-[var(--orion-accent)]"
              />
            )}
            {actionError && <p className="text-[11px] text-[#D96B6B]">{actionError}</p>}
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setPromptModal(null)}
                className="px-3 py-1 rounded-lg text-[12px] bg-[var(--orion-bg)] border border-[var(--orion-border)] text-[var(--orion-text-secondary)] hover:text-[var(--orion-text)]"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={busyAction}
                onClick={() => void handleConfirmModal()}
                className={`px-3 py-1 rounded-lg text-[12px] font-medium ${
                  promptModal.mode === "delete"
                    ? "bg-[#D96B6B] text-white"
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
