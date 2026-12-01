"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  Check,
  ChevronDown,
  FolderGit2,
  GitBranch,
  Lock,
  Search,
  ShieldCheck,
} from "lucide-react";
import type { RepositorySummary } from "../../types/contracts";

interface RepositorySelectorProps {
  repositories: RepositorySummary[];
  activeRepo: RepositorySummary | null;
  branch?: string | null;
  activeFilePath?: string | null;
  loading?: boolean;
  onSelectRepo: (repo: RepositorySummary) => void;
}

export function RepositorySelector({
  repositories,
  activeRepo,
  branch,
  activeFilePath,
  loading = false,
  onSelectRepo,
}: RepositorySelectorProps) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const onOutside = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    window.addEventListener("mousedown", onOutside);
    return () => window.removeEventListener("mousedown", onOutside);
  }, []);

  const repoDisplayName = useMemo(() => {
    if (!activeRepo?.full_name) return "Select Repository";
    return activeRepo.full_name;
  }, [activeRepo]);

  const activeFileName = activeFilePath ? activeFilePath.split("/").pop() || activeFilePath : null;

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return repositories;
    return repositories.filter((r) => r.full_name.toLowerCase().includes(q));
  }, [repositories, query]);

  return (
    <div ref={containerRef} className="relative min-w-0">
      <button
        type="button"
        onClick={() => setOpen((prev) => !prev)}
        disabled={loading}
        aria-haspopup="listbox"
        aria-expanded={open}
        data-testid="ide-repo-selector"
        className="flex items-center gap-2 h-[32px] px-2.5 rounded-lg text-[12.5px] font-medium bg-[var(--orion-surface)] border border-[var(--orion-border)] hover:bg-[var(--orion-surface-hover)] text-[var(--orion-text)] transition-colors max-w-[380px] min-w-0"
      >
        <FolderGit2 className="w-3.5 h-3.5 text-[var(--orion-accent)] shrink-0" />
        <span className="truncate">{repoDisplayName}</span>
        {branch && (
          <span className="hidden sm:inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-[var(--orion-bg)] border border-[var(--orion-border)] text-[10.5px] font-mono text-[var(--orion-text-secondary)] shrink-0">
            <GitBranch className="w-2.5 h-2.5 text-[var(--orion-accent)]" />
            {branch}
          </span>
        )}
        {activeFileName && (
          <span className="hidden lg:inline text-[var(--orion-text-subtle)] truncate font-normal">
            · {activeFileName}
          </span>
        )}
        <ChevronDown className="w-3.5 h-3.5 text-[var(--orion-text-secondary)] shrink-0" />
      </button>

      {open && (
        <div
          role="listbox"
          className="absolute left-0 top-full mt-1.5 w-[340px] rounded-xl bg-[var(--orion-surface)] border border-[var(--orion-border-strong)] shadow-2xl z-50 overflow-hidden text-[var(--orion-text)]"
        >
          <div className="p-2 border-b border-[var(--orion-border)]">
            <div className="flex items-center gap-2 px-2.5 py-1.5 rounded-lg bg-[var(--orion-bg)] border border-[var(--orion-border)] focus-within:border-[var(--orion-accent)]">
              <Search className="w-3.5 h-3.5 text-[var(--orion-text-secondary)]" />
              <input
                autoFocus
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search repositories..."
                className="w-full bg-transparent text-[12px] text-[var(--orion-text)] outline-none placeholder:text-[var(--orion-text-subtle)]"
              />
            </div>
          </div>

          <div className="max-h-[280px] overflow-y-auto py-1">
            {filtered.length === 0 ? (
              <div className="px-3 py-4 text-[12px] text-center text-[var(--orion-text-secondary)]">
                {repositories.length === 0
                  ? "No GitHub repositories connected yet."
                  : "No repositories match your search."}
              </div>
            ) : (
              filtered.map((repo) => {
                const isSelected = activeRepo?.id === repo.id;
                const [owner, ...rest] = repo.full_name.split("/");
                const shortName = rest.join("/") || repo.full_name;
                return (
                  <button
                    key={repo.id}
                    type="button"
                    onClick={() => {
                      setOpen(false);
                      setQuery("");
                      onSelectRepo(repo);
                    }}
                    className={`w-full flex items-center justify-between gap-2 px-3 py-1.5 text-left text-[12px] transition-colors ${
                      isSelected
                        ? "bg-[var(--orion-surface-selected)] text-[var(--orion-text)]"
                        : "hover:bg-[var(--orion-surface-hover)] text-[var(--orion-text)]"
                    }`}
                  >
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-1.5">
                        <span className="font-medium truncate">{shortName}</span>
                        {repo.enabled ? (
                          <span className="inline-flex items-center gap-0.5 px-1.5 py-0.2 rounded bg-[#4CAF74]/15 text-[#4CAF74] text-[10px]">
                            <ShieldCheck className="w-2.5 h-2.5" />
                            Connected
                          </span>
                        ) : (
                          <span className="inline-flex items-center gap-0.5 px-1.5 py-0.2 rounded bg-[#D4A557]/15 text-[#D4A557] text-[10px]">
                            <AlertTriangle className="w-2.5 h-2.5" />
                            Disabled
                          </span>
                        )}
                      </div>
                      <div className="flex items-center gap-2 text-[10.5px] text-[var(--orion-text-secondary)] mt-0.5">
                        <span className="truncate">{owner}</span>
                        <span>·</span>
                        <span className="inline-flex items-center gap-0.5 font-mono">
                          <GitBranch className="w-2.5 h-2.5" />
                          {repo.default_branch || "main"}
                        </span>
                        <Lock className="w-2.5 h-2.5 opacity-60" />
                      </div>
                    </div>
                    {isSelected && <Check className="w-3.5 h-3.5 text-[var(--orion-accent)] shrink-0" />}
                  </button>
                );
              })
            )}
          </div>
        </div>
      )}
    </div>
  );
}
