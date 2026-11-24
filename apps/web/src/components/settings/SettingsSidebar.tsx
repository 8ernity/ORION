"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  ArrowLeft,
  Bell,
  Bot,
  Cpu,
  CreditCard,
  Database,
  FileClock,
  FolderGit2,
  HardDrive,
  Keyboard,
  Palette,
  Search,
  Shield,
  Sliders,
  Sparkles,
  User as UserIcon,
  X,
} from "lucide-react";
import { useAuth } from "../auth/AuthProvider";
import {
  SETTINGS_CATEGORIES,
  SETTINGS_SEARCH_INDEX,
  SettingsSearchEntry,
  SettingsSectionId,
} from "./SettingsRegistry";
import { isTauriDesktop } from "../../lib/desktop-adapter";

const SECTION_ICONS: Record<SettingsSectionId, React.ComponentType<{ className?: string }>> = {
  profile: UserIcon,
  account: Shield,
  general: Sliders,
  appearance: Palette,
  notifications: Bell,
  personalization: Sparkles,
  shortcuts: Keyboard,
  github: FolderGit2,
  agents: Bot,
  monitoring: Activity,
  sandbox: Cpu,
  models: Cpu,
  data: Database,
  storage: HardDrive,
  audit: FileClock,
  usage: CreditCard,
};

const GROUPS: Array<
  "Account & Security" | "Workspace & Experience" | "Engineering & Automation" | "Data, Audit & Usage"
> = [
  "Account & Security",
  "Workspace & Experience",
  "Engineering & Automation",
  "Data, Audit & Usage",
];

interface SettingsSidebarProps {
  activeSection: SettingsSectionId;
  onSelectSection: (section: SettingsSectionId, highlightId?: string) => void;
  onBackToWorkspace: () => void;
}

export function SettingsSidebar({
  activeSection,
  onSelectSection,
  onBackToWorkspace,
}: SettingsSidebarProps) {
  const { user } = useAuth();
  const [query, setQuery] = useState("");
  const scrollRef = useRef<HTMLDivElement>(null);
  const isDesktop = isTauriDesktop();

  // Retain sidebar scroll position across section switches
  useEffect(() => {
    const el = scrollRef.current;
    if (!el) return;
    const saved = sessionStorage.getItem("orion_settings_sidebar_scroll");
    if (saved) {
      el.scrollTop = Number(saved) || 0;
    }
    const handleScroll = () => {
      sessionStorage.setItem("orion_settings_sidebar_scroll", String(el.scrollTop));
    };
    el.addEventListener("scroll", handleScroll, { passive: true });
    return () => el.removeEventListener("scroll", handleScroll);
  }, []);

  const isWorkspaceAdmin = useMemo(() => {
    if (!user?.workspaces?.length) return false;
    return user.workspaces.some((w) => ["admin", "owner"].includes(w.role.toLowerCase()));
  }, [user]);

  const searchResults = useMemo<SettingsSearchEntry[]>(() => {
    const q = query.trim().toLowerCase();
    if (!q) return [];
    return SETTINGS_SEARCH_INDEX.filter((entry) => {
      if (entry.platform === "desktop" && !isDesktop) return false;
      if (entry.requiresAdmin && !isWorkspaceAdmin) return false;
      return (
        entry.title.toLowerCase().includes(q) ||
        entry.description.toLowerCase().includes(q) ||
        entry.category.toLowerCase().includes(q) ||
        entry.keywords.some((kw) => kw.toLowerCase().includes(q))
      );
    });
  }, [query, isDesktop, isWorkspaceAdmin]);

  return (
    <aside
      aria-label="Settings navigation"
      className="w-full md:w-[260px] lg:w-[300px] h-full flex flex-col shrink-0 border-r select-none"
      style={{
        backgroundColor: "var(--orion-sidebar)",
        borderColor: "var(--orion-border)",
        color: "var(--orion-text)",
      }}
    >
      {/* Top Heading + Back */}
      <div className="px-4 pt-4 pb-3 shrink-0 space-y-3">
        <div className="flex items-center justify-between">
          <h1 className="text-[17px] font-semibold tracking-tight">Settings</h1>
          <button
            type="button"
            onClick={onBackToWorkspace}
            className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-[12px] transition cursor-pointer"
            style={{ color: "var(--orion-text-secondary)" }}
            title="Return to workspace"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            <span>Back</span>
          </button>
        </div>

        {/* Search Settings */}
        <div className="relative">
          <Search
            className="pointer-events-none absolute left-2.5 top-2.5 h-3.5 w-3.5"
            style={{ color: "var(--orion-text-secondary)" }}
          />
          <input
            type="text"
            aria-label="Search settings"
            placeholder="Search settings..."
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            className="w-full rounded-lg pl-8 pr-7 py-1.5 text-[13px] focus:outline-none focus-visible:ring-2"
            style={{
              backgroundColor: "var(--orion-input)",
              color: "var(--orion-text)",
              border: "1px solid var(--orion-border)",
            }}
          />
          {query && (
            <button
              type="button"
              aria-label="Clear search"
              onClick={() => setQuery("")}
              className="absolute right-2 top-2 p-0.5 rounded cursor-pointer"
              style={{ color: "var(--orion-text-secondary)" }}
            >
              <X className="h-3.5 w-3.5" />
            </button>
          )}
        </div>
      </div>

      {/* Scrollable Navigation or Search Results */}
      <div ref={scrollRef} className="flex-1 overflow-y-auto px-2.5 pb-4 space-y-4">
        {query.trim() ? (
          <div className="space-y-1 pt-1">
            <div
              className="px-2 py-1 text-[11px] font-medium uppercase tracking-wider"
              style={{ color: "var(--orion-text-secondary)" }}
            >
              Search Results ({searchResults.length})
            </div>
            {searchResults.length === 0 ? (
              <div
                className="px-2 py-4 text-[12.5px]"
                style={{ color: "var(--orion-text-secondary)" }}
              >
                No matching settings found for &ldquo;{query}&rdquo;.
              </div>
            ) : (
              searchResults.map((hit) => (
                <button
                  key={hit.id}
                  type="button"
                  onClick={() => {
                    onSelectSection(hit.section, hit.id);
                    setQuery("");
                  }}
                  className="w-full text-left rounded-lg px-2.5 py-2 transition cursor-pointer focus:outline-none focus-visible:ring-2"
                  style={{
                    backgroundColor:
                      activeSection === hit.section ? "var(--orion-surface-selected)" : "transparent",
                  }}
                >
                  <div className="text-[13px] font-medium" style={{ color: "var(--orion-text)" }}>
                    {hit.title}
                  </div>
                  <div
                    className="text-[11px] mt-0.5 truncate"
                    style={{ color: "var(--orion-text-secondary)" }}
                  >
                    {hit.category} — {hit.description}
                  </div>
                </button>
              ))
            )}
          </div>
        ) : (
          <>
            {/* Top Account Profile Summary */}
            <button
              type="button"
              onClick={() => onSelectSection("profile")}
              aria-current={activeSection === "profile" ? "page" : undefined}
              className="w-full flex items-center gap-2.5 rounded-xl px-2.5 py-2 text-left transition cursor-pointer focus:outline-none focus-visible:ring-2"
              style={{
                backgroundColor:
                  activeSection === "profile" ? "var(--orion-surface-selected)" : "var(--orion-surface)",
                border: "1px solid var(--orion-border)",
              }}
            >
              <div
                className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-xs font-semibold overflow-hidden"
                style={{
                  backgroundColor: "var(--orion-accent)",
                  color: "var(--orion-accent-foreground)",
                }}
              >
                {user?.avatar_url ? (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img
                    src={user.avatar_url}
                    alt={user.display_name}
                    className="h-full w-full object-cover"
                  />
                ) : (
                  (user?.display_name || "OR").slice(0, 2).toUpperCase()
                )}
              </div>
              <div className="min-w-0 flex-1">
                <div className="truncate text-[13px] font-medium" style={{ color: "var(--orion-text)" }}>
                  {user?.display_name || "ORION Account"}
                </div>
                <div
                  className="truncate text-[11px]"
                  style={{ color: "var(--orion-text-secondary)" }}
                >
                  {user?.email || user?.workspaces?.[0]?.workspace_name || "Manage account"}
                </div>
              </div>
            </button>

            {/* Grouped Navigation */}
            {GROUPS.map((group) => {
              const items = SETTINGS_CATEGORIES.filter((c) => c.group === group);
              return (
                <div key={group} className="space-y-0.5">
                  <div
                    className="px-2.5 py-1 text-[11px] font-medium uppercase tracking-wider"
                    style={{ color: "var(--orion-text-secondary)" }}
                  >
                    {group}
                  </div>
                  {items.map((cat) => {
                    const Icon = SECTION_ICONS[cat.id];
                    const isActive = activeSection === cat.id;
                    return (
                      <button
                        key={cat.id}
                        type="button"
                        onClick={() => onSelectSection(cat.id)}
                        aria-current={isActive ? "page" : undefined}
                        className="w-full flex items-center gap-2.5 rounded-lg px-2.5 py-1.5 text-[13.5px] transition cursor-pointer focus:outline-none focus-visible:ring-2"
                        style={{
                          backgroundColor: isActive ? "var(--orion-surface-selected)" : "transparent",
                          color: isActive ? "var(--orion-text)" : "var(--orion-text-secondary)",
                          fontWeight: isActive ? 500 : 400,
                        }}
                      >
                        <Icon className="h-4 w-4 shrink-0" />
                        <span className="truncate">{cat.label}</span>
                      </button>
                    );
                  })}
                </div>
              );
            })}
          </>
        )}
      </div>
    </aside>
  );
}
