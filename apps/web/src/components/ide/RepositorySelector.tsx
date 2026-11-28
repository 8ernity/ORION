"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  Check,
  ChevronDown,
  FolderGit2,
  GitBranch,
  Lock,
  Search,
  ShieldCheck,
  AlertTriangle,
} from "lucide-react";
import type { RepositorySummary } from "../../types/contracts";

interface RepositorySelectorProps {
  repositories: RepositorySummary[];
  activeRepo: RepositorySummary | null;
  branch?: string | null;
  loading?: boolean;
  onSelectRepo: (repo: RepositorySummary) => void;
}

export function RepositorySelector({
  repositories,
  activeRepo,
  branch,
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
    const parts = activeRepo.full_name.split("/");
    return `${parts[parts.length - 1] || activeRepo.full_name}'s Workspace`;
  }, [activeRepo]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return repositories;
    return repositories.filter((r) => r.full_name.toLowerCase().includes(q));
  }, [repositories, query]);

  return (
    <div ref={containerRef} className="relative">
      <button
        type="button"
        onClick={() => setOpen((prev) => !prev)}
        disabled={loading}
        aria-haspopup="listbox"
        aria-expanded={open}
        data-testid="ide-repo-selector"
        className="flex items-center gap-2 px-2.5 py-1.5 rounded-lg text-[13px] font-medium bg-[var(--orion-surface)] border border-[var(--orion-border)] hover:border-[var(--orion-border-strong)] hover:bg-[var(--orion-surface-hover)] text-[var(--orion-text)] transition-colors max-w-[280px]"
      >
        <FolderGit2 className="w-4 h-4 text-[var(--orion-accent)] shrink-0" />
        <span className="truncate">{repoDisplayName}</span>
        {branch && (
          <span className="hidden sm:inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-[var(--orion-bg)] border border-[var(--orion-border)] text-[10px] font-mono text-[var(--orion-text-muted)] shrink-0">
            <GitBranch className="w-2.5 h-2.5" />
            {branch}
          </span>
        )}
        <ChevronDown className="w-3.5 h-3.5 text-[var(--orion-text-muted)] shrink-0" />
      </button>

      {open && (
        <div
          role="listbox"
          className="absolute left-0 top-full mt-1.5 w-[330px] rounded-xl bg-[var(--orion-surface)] border border-[var(--orion-border-strong)] shadow-2xl z-50 overflow-hidden"
        >
          <div className="p-2 border-b border-[var(--orion-border)]">
            <div className="flex items-center gap-2 px-2.5 py-1.5 rounded-lg bg-[var(--orion-bg)] border border-[var(--orion-border)]">
              <Search className="w-3.5 h-3.5 text-[var(--orion-text-muted)]" />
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
              <div className="px-3 py-4 text-[12px] text-center text-[var(--orion-text-muted)]">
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
                    className={`w-full flex items-center justify-between gap-2 px-3 py-2 text-left text-[12px] transition-colors ${
                      isSelected
                        ? "bg-[var(--orion-accent-dim)] text-[var(--orion-text)]"
                        : "hover:bg-[var(--orion-surface-hover)] text-[var(--orion-text)]"
                    }`}
                  >
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-1.5">
                        <span className="font-medium truncate">{shortName}</span>
                        {repo.enabled ? (
                          <span className="inline-flex items-center gap-0.5 px-1.5 py-0.2 rounded bg-emerald-500/10 text-emerald-400 text-[10px]">
                            <ShieldCheck className="w-2.5 h-2.5" />
                            Connected
                          </span>
                        ) : (
                          <span className="inline-flex items-center gap-0.5 px-1.5 py-0.2 rounded bg-amber-500/10 text-amber-400 text-[10px]">
                            <AlertTriangle className="w-2.5 h-2.5" />
                            Disabled
                          </span>
                        )}
                      </div>
                      <div className="flex items-center gap-2 text-[10px] text-[var(--orion-text-muted)] mt-0.5">
                        <span className="truncate">{owner}</span>
                        <span>·</span>
                        <span className="inline-flex items-center gap-0.5 font-mono">
                          <GitBranch className="w-2.5 h-2.5" />
                          {repo.default_branch || "main"}
                        </span>
                        <Lock className="w-2.5 h-2.5 opacity-60" />
                      </div>
                    </div>
                    {isSelected && <Check className="w-4 h-4 text-[var(--orion-accent)] shrink-0" />}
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
