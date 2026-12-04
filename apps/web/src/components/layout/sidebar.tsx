"use client";

import Image from "next/image";
import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  Activity,
  ChevronDown,
  ChevronRight,
  Folder,
  FolderCode,
  FolderGit2,
  GitPullRequest,
  Globe,
  House,
  LogIn,
  LogOut,
  MessageSquare,
  MoreHorizontal,
  PanelLeft,
  PanelLeftClose,
  Plug,
  Plus,
  Search,
  Settings,
  ShieldCheck,
  SquarePen,
  Terminal,
  Trash2,
  Workflow,
  X,
} from "lucide-react";
import { api } from "../../lib/api-client";
import { RepositorySummary, SessionSummary } from "../../types/contracts";
import { useAuth } from "../auth/AuthProvider";
import { UserAvatar } from "../common/UserAvatar";
import { useSettingsTheme } from "../theme/ThemeProvider";

const DEFAULT_SIDEBAR_WIDTH = 308;
const MIN_SIDEBAR_WIDTH = 260;
const MAX_SIDEBAR_WIDTH = 400;

export function Sidebar() {
  const pathname = usePathname();
  const router = useRouter();
  const { user, openAuthModal, signOut } = useAuth();
  const { preferences } = useSettingsTheme();

  const [collapsed, setCollapsed] = useState<boolean>(false);
  const [sidebarWidth, setSidebarWidth] = useState<number>(() => {
    if (typeof window === "undefined") return DEFAULT_SIDEBAR_WIDTH;
    const saved = Number(localStorage.getItem("orion_sidebar_width") || String(DEFAULT_SIDEBAR_WIDTH));
    return Number.isFinite(saved) && saved >= MIN_SIDEBAR_WIDTH && saved <= MAX_SIDEBAR_WIDTH
      ? saved
      : DEFAULT_SIDEBAR_WIDTH;
  });
  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [repos, setRepos] = useState<RepositorySummary[]>([]);
  const [searchQuery, setSearchQuery] = useState("");
  const [isSearching, setIsSearching] = useState(false);
  const [showWorkspaceMenu, setShowWorkspaceMenu] = useState(false);
  const [showAllRepos, setShowAllRepos] = useState(false);
  const [openSessionMenuId, setOpenSessionMenuId] = useState<string | null>(null);
  const [workModeActive, setWorkModeActive] = useState(false);
  const [sandboxStatus, setSandboxStatus] = useState<{
    label: string;
    dotColor: string;
  }>({
    label: "Checking runtime...",
    dotColor: "bg-[#888888]",
  });

  const resizingRef = useRef(false);

  // Runtime health polling (single restrained status readout)
  useEffect(() => {
    let mounted = true;
    const checkSandboxHealth = async () => {
      try {
        const res = await fetch(`${api.baseUrl}/health/ready`).catch(() => null);
        if (!res) {
          if (mounted) {
            setSandboxStatus({ label: "Backend offline", dotColor: "bg-[#D96B6B]" });
          }
          return;
        }
        const data = await res.json().catch(() => null);
        const dockerDep = data?.dependencies?.find((d: { name: string }) => d.name === "sandbox_docker");
        const isDockerOk = dockerDep?.details?.docker_available === true;
        if (mounted) {
          setSandboxStatus(
            isDockerOk
              ? { label: "Sandbox ready", dotColor: "bg-[#4CAF74]" }
              : { label: "Docker unavailable", dotColor: "bg-[#D4A557]" }
          );
        }
      } catch {
        if (mounted) {
          setSandboxStatus({ label: "Backend offline", dotColor: "bg-[#D96B6B]" });
        }
      }
    };
    void checkSandboxHealth();
    const interval = setInterval(checkSandboxHealth, 15000);
    return () => {
      mounted = false;
      clearInterval(interval);
    };
  }, []);

  // Track active session
  const [activeSessionId, setActiveSessionId] = useState<string | null>(() => {
    if (typeof window !== "undefined") {
      const parts = window.location.pathname.split("/workspace/");
      if (parts[1]) return parts[1];
      return new URLSearchParams(window.location.search).get("session");
    }
    return null;
  });

  useEffect(() => {
    const syncActiveSession = () => {
      if (typeof window === "undefined") return;
      if (pathname.startsWith("/workspace/")) {
        const parts = pathname.split("/workspace/");
        if (parts[1]) {
          setActiveSessionId(parts[1]);
          return;
        }
      }
      setActiveSessionId(new URLSearchParams(window.location.search).get("session"));
    };
    syncActiveSession();

    const handleSessionSelected = (e: Event) => {
      const custom = e as CustomEvent<{ sessionId: string }>;
      if (custom.detail?.sessionId) setActiveSessionId(custom.detail.sessionId);
    };
    const handleNewTaskEvent = () => setActiveSessionId(null);

    window.addEventListener("popstate", syncActiveSession);
    window.addEventListener("orion:session-selected", handleSessionSelected);
    window.addEventListener("orion:new-task", handleNewTaskEvent);
    return () => {
      window.removeEventListener("popstate", syncActiveSession);
      window.removeEventListener("orion:session-selected", handleSessionSelected);
      window.removeEventListener("orion:new-task", handleNewTaskEvent);
    };
  }, [pathname]);

  useEffect(() => {
    const saved = localStorage.getItem("orion_sidebar_collapsed");
    if (saved !== null) {
      const frame = requestAnimationFrame(() => setCollapsed(saved === "true"));
      return () => cancelAnimationFrame(frame);
    }
  }, []);

  useEffect(() => {
    const onWorkMode = (event: Event) => {
      const detail = (event as CustomEvent<{ active?: boolean }>).detail;
      setWorkModeActive(Boolean(detail?.active));
    };
    window.addEventListener("orion:work-mode", onWorkMode);
    return () => window.removeEventListener("orion:work-mode", onWorkMode);
  }, []);

  useEffect(() => {
    const handleToggle = () => {
      setCollapsed((prev) => {
        const next = !prev;
        localStorage.setItem("orion_sidebar_collapsed", String(next));
        return next;
      });
    };
    const handleOpenSearch = () => {
      const settingsSearch = document.querySelector<HTMLInputElement>('input[placeholder="Search settings..."]');
      if (settingsSearch) {
        settingsSearch.focus();
        return;
      }
      setCollapsed(false);
      localStorage.setItem("orion_sidebar_collapsed", "false");
      setIsSearching(true);
    };
    window.addEventListener("orion:toggle-sidebar", handleToggle);
    window.addEventListener("orion:open-search", handleOpenSearch);
    return () => {
      window.removeEventListener("orion:toggle-sidebar", handleToggle);
      window.removeEventListener("orion:open-search", handleOpenSearch);
    };
  }, []);

  useEffect(() => {
    const handleNavigateSession = (event: Event) => {
      if (sessions.length === 0) return;
      const delta = (event as CustomEvent<{ delta?: number }>).detail?.delta ?? 1;
      const currentIdx = activeSessionId ? sessions.findIndex((s) => s.id === activeSessionId) : -1;
      const nextIdx =
        currentIdx < 0
          ? 0
          : (currentIdx + delta + sessions.length) % sessions.length;
      const next = sessions[nextIdx];
      if (!next) return;
      setActiveSessionId(next.id);
      if (pathname.startsWith("/workspace")) {
        router.push(`/workspace/${next.id}`);
      } else {
        window.dispatchEvent(new CustomEvent("orion:session-selected", { detail: { sessionId: next.id } }));
        router.push(`/?session=${encodeURIComponent(next.id)}`);
      }
    };
    window.addEventListener("orion:navigate-session", handleNavigateSession);
    return () => window.removeEventListener("orion:navigate-session", handleNavigateSession);
  }, [sessions, activeSessionId, pathname, router]);

  // Sidebar drag resize
  useEffect(() => {
    const onMove = (e: MouseEvent) => {
      if (!resizingRef.current) return;
      const next = Math.min(MAX_SIDEBAR_WIDTH, Math.max(MIN_SIDEBAR_WIDTH, e.clientX - 54));
      setSidebarWidth(next);
    };
    const onUp = () => {
      if (!resizingRef.current) return;
      resizingRef.current = false;
      document.body.style.cursor = "";
      localStorage.setItem("orion_sidebar_width", String(sidebarWidth));
    };
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
    return () => {
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
    };
  }, [sidebarWidth]);

  // Dismiss open context menu cleanly
  useEffect(() => {
    if (!openSessionMenuId) return;
    const close = () => setOpenSessionMenuId(null);
    document.addEventListener("click", close);
    return () => document.removeEventListener("click", close);
  }, [openSessionMenuId]);

  const toggleCollapsed = () => {
    const next = !collapsed;
    setCollapsed(next);
    localStorage.setItem("orion_sidebar_collapsed", String(next));
  };

  const loadData = useCallback(async () => {
    try {
      const [sessionsList, reposList] = await Promise.all([
        api.listSessions().catch(() => []),
        api.listRepos().catch(() => []),
      ]);
      setSessions(sessionsList);
      setRepos(reposList);
    } catch {
      // Keep clean state if backend temporarily unreachable
    }
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void loadData();
    }, 0);
    return () => window.clearTimeout(timer);
  }, [pathname, loadData]);

  useEffect(() => {
    const handleRefresh = () => void loadData();
    window.addEventListener("orion:session-created", handleRefresh);
    window.addEventListener("orion:new-task", handleRefresh);
    window.addEventListener("orion:sessions-changed", handleRefresh);
    return () => {
      window.removeEventListener("orion:session-created", handleRefresh);
      window.removeEventListener("orion:new-task", handleRefresh);
      window.removeEventListener("orion:sessions-changed", handleRefresh);
    };
  }, [loadData]);

  const filteredSessions = useMemo(
    () =>
      sessions.filter((s) =>
        s.title.toLowerCase().includes(searchQuery.trim().toLowerCase())
      ),
    [sessions, searchQuery]
  );

  const filteredRepos = useMemo(
    () =>
      repos.filter(
        (r) =>
          r.full_name.toLowerCase().includes(searchQuery.trim().toLowerCase()) ||
          (r.default_branch || "").toLowerCase().includes(searchQuery.trim().toLowerCase())
      ),
    [repos, searchQuery]
  );

  const workspaceGroups = useMemo(() => {
    const map = new Map<string, { label: string; items: RepositorySummary[] }>();
    const visibleRepos = showAllRepos ? filteredRepos : filteredRepos.slice(0, 6);
    for (const repo of visibleRepos) {
      const ws = user?.workspaces?.find((w) => w.workspace_id === repo.workspace_id);
      const label = ws?.workspace_name || "Connected";
      const existing = map.get(repo.workspace_id);
      if (existing) {
        existing.items.push(repo);
      } else {
        map.set(repo.workspace_id, { label, items: [repo] });
      }
    }
    return Array.from(map.values());
  }, [filteredRepos, showAllRepos, user]);

  if (pathname === "/landing") return null;

  const isSettingsActive = pathname.startsWith("/settings");
  const isWorkspaceRoute = pathname === "/workspace" || pathname.startsWith("/workspace/");
  const isWorkActive = isWorkspaceRoute || (workModeActive && (pathname === "/" || !pathname));
  const hideSecondarySidebar = isSettingsActive || isWorkActive;

  const handleSelectSession = (sessionId: string, targetMode?: "chat" | "work") => {
    setActiveSessionId(sessionId);
    window.dispatchEvent(new CustomEvent("orion:session-selected", { detail: { sessionId } }));
    if (targetMode === "work") {
      router.push(`/workspace/${sessionId}`);
      return;
    }
    router.push(`/?session=${sessionId}`);
  };

  const handleNewTask = () => {
    setActiveSessionId(null);
    window.dispatchEvent(new CustomEvent("orion:new-task"));
    router.push("/");
  };

  const handleDeleteSession = async (e: React.MouseEvent, s: SessionSummary) => {
    e.stopPropagation();
    setOpenSessionMenuId(null);
    const shouldConfirm = preferences?.general.confirm_destructive ?? true;
    if (shouldConfirm && !window.confirm(`Delete conversation "${s.title}"?`)) {
      return;
    }
    try {
      await api.deleteSession(s.id);
      setSessions((prev) => prev.filter((item) => item.id !== s.id));
      if (activeSessionId === s.id || pathname.includes(s.id)) {
        setActiveSessionId(null);
        window.dispatchEvent(new CustomEvent("orion:new-task"));
        router.push("/");
      }
    } catch (err) {
      console.error(err);
    }
  };

  const openSettingsWorkspace = (section = "general") => {
    if (typeof window !== "undefined" && !window.location.pathname.startsWith("/settings")) {
      sessionStorage.setItem(
        "orion_last_non_settings_url",
        window.location.pathname + window.location.search
      );
    }
    router.push(`/settings?section=${section}`);
  };

  const handleHomeOrLogoClick = (e: React.MouseEvent) => {
    if (isSettingsActive && typeof window !== "undefined") {
      const saved = sessionStorage.getItem("orion_last_non_settings_url");
      if (saved && !saved.startsWith("/settings")) {
        e.preventDefault();
        router.push(saved);
      }
    }
  };

  const railItems = [
    { label: "Home", href: "/", icon: House },
    { label: "Workspaces", href: "/workspace", icon: FolderCode },
    { label: "Repositories", href: "/repositories", icon: FolderGit2 },
    { label: "CI Monitor", href: "/ci-monitor", icon: Workflow },
    { label: "Mission Control", href: "/mission-control", icon: Activity },
    { label: "Pull Requests", href: "/pull-requests", icon: GitPullRequest },
    { label: "Security", href: "/security", icon: ShieldCheck },
    { label: "Integrations", href: "/integrations", icon: Plug },
    { label: "Landing Page", href: "/landing", icon: Globe },
  ];

  return (
    <div className="flex h-full shrink-0 select-none z-30">
      {/* 1. Primary Navigation Rail (54px) */}
      <aside
        aria-label="Primary navigation"
        className="w-[54px] h-full flex flex-col items-center justify-between border-r py-2.5 shrink-0 z-30"
        style={{
          backgroundColor: "var(--orion-rail)",
          borderColor: "var(--orion-border)",
        }}
      >
        <div className="flex flex-col items-center gap-1 w-full px-1.5">
          <Link
            href="/"
            onClick={handleHomeOrLogoClick}
            className="flex h-[38px] w-[38px] items-center justify-center rounded-xl hover:bg-[var(--orion-surface-hover)] transition mb-1.5 focus:outline-none focus-visible:ring-2"
            title="ORION Home"
            aria-label="ORION Home"
          >
            <Image
              unoptimized
              width={24}
              height={24}
              src="/logo.png"
              alt="ORION"
              className="h-6 w-6 object-contain"
            />
          </Link>

          {railItems.map((item) => {
            const Icon = item.icon;
            const isActive =
              item.href === "/"
                ? pathname === "/" && !isWorkActive
                : item.href === "/workspace"
                  ? isWorkActive
                  : pathname === item.href || pathname.startsWith(item.href + "/");

            return (
              <Link
                key={item.label}
                href={item.href}
                onClick={item.href === "/" ? handleHomeOrLogoClick : undefined}
                aria-current={isActive ? "page" : undefined}
                className={`group relative flex h-[38px] w-[38px] items-center justify-center rounded-xl transition duration-150 focus:outline-none focus-visible:ring-2 ${
                  isActive
                    ? "bg-[var(--orion-surface-selected)] text-[var(--orion-text)]"
                    : "text-[var(--orion-text-secondary)] hover:bg-[var(--orion-surface-hover)] hover:text-[var(--orion-text)]"
                }`}
                title={item.label}
                aria-label={item.label}
              >
                <Icon className="h-[19px] w-[19px]" strokeWidth={1.75} />
                <span
                  className="pointer-events-none absolute left-[56px] top-1/2 -translate-y-1/2 rounded-lg px-2.5 py-1 text-[11.5px] font-medium opacity-0 shadow-lg group-hover:opacity-100 transition duration-150 z-50 whitespace-nowrap border"
                  style={{
                    backgroundColor: "var(--orion-surface)",
                    color: "var(--orion-text)",
                    borderColor: "var(--orion-border)",
                  }}
                >
                  {item.label}
                </span>
              </Link>
            );
          })}
        </div>

        {/* Bottom Rail Actions */}
        <div className="flex flex-col items-center gap-2 w-full px-1.5">
          <button
            type="button"
            onClick={() => openSettingsWorkspace("general")}
            aria-current={isSettingsActive ? "page" : undefined}
            aria-label="Settings"
            className={`group relative flex h-[38px] w-[38px] items-center justify-center rounded-xl transition duration-150 cursor-pointer focus:outline-none focus-visible:ring-2 ${
              isSettingsActive
                ? "bg-[var(--orion-surface-selected)] text-[var(--orion-text)]"
                : "text-[var(--orion-text-secondary)] hover:bg-[var(--orion-surface-hover)] hover:text-[var(--orion-text)]"
            }`}
            title="Settings (Ctrl+,)"
          >
            <Settings className="h-[19px] w-[19px]" strokeWidth={1.75} />
            <span
              className="pointer-events-none absolute left-[56px] top-1/2 -translate-y-1/2 rounded-lg px-2.5 py-1 text-[11.5px] font-medium opacity-0 shadow-lg group-hover:opacity-100 transition duration-150 z-50 whitespace-nowrap border"
              style={{
                backgroundColor: "var(--orion-surface)",
                color: "var(--orion-text)",
                borderColor: "var(--orion-border)",
              }}
            >
              Settings
            </span>
          </button>

          <div className="relative">
            <button
              type="button"
              onClick={() => (user ? setShowWorkspaceMenu((v) => !v) : openAuthModal())}
              className="flex h-8 w-8 items-center justify-center rounded-full border text-[11px] font-medium transition hover:ring-2 hover:ring-[var(--orion-accent)] overflow-hidden cursor-pointer focus:outline-none focus-visible:ring-2"
              style={{
                backgroundColor: "var(--orion-surface)",
                borderColor: "var(--orion-border)",
                color: "var(--orion-text)",
              }}
              title={user ? `${user.display_name} (${user.email || "Online"})` : "Sign In"}
              aria-label="Account menu"
            >
              <UserAvatar
                src={user?.avatar_url}
                displayName={user?.display_name}
                isSignedIn={Boolean(user)}
                fallbackIconWhenSignedOut
              />
            </button>
            <span
              className={`absolute bottom-0 right-0 h-2 w-2 rounded-full ring-2 ring-[var(--orion-rail)] ${
                user ? "bg-[#4CAF74]" : "bg-[#888888]"
              }`}
            />
          </div>
        </div>
      </aside>

      {/* 2. Secondary Sidebar (Responsive Resizable 308px, Hidden on /settings and Work IDE mode) */}
      {!hideSecondarySidebar && (
        <aside
          aria-label="Workspace navigation"
          style={{
            width: collapsed ? 0 : sidebarWidth,
            backgroundColor: "var(--orion-sidebar)",
            borderColor: "var(--orion-border)",
            color: "var(--orion-text)",
          }}
          className={`relative h-full flex flex-col border-r transition-[width] duration-150 overflow-hidden shrink-0 ${
            collapsed ? "border-none" : ""
          }`}
        >
          {/* Header (50px height aligned with content header) */}
          <div
            className="flex h-[50px] items-center justify-between px-3 border-b shrink-0"
            style={{ borderColor: "var(--orion-border)" }}
          >
            <div className="relative min-w-0">
              <button
                type="button"
                onClick={() => setShowWorkspaceMenu((v) => !v)}
                className="flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-[13.5px] font-semibold transition hover:bg-[var(--orion-surface-hover)] cursor-pointer focus:outline-none focus-visible:ring-2"
                style={{ color: "var(--orion-text)" }}
              >
                <span className="truncate max-w-[170px]">
                  {user?.workspaces[0]?.workspace_name || "ORION"}
                </span>
                <ChevronDown className="h-3.5 w-3.5 shrink-0 opacity-60" />
              </button>

              {showWorkspaceMenu && (
                <div
                  className="absolute left-0 top-full mt-1 w-60 rounded-xl border py-1.5 text-[12.5px] shadow-2xl z-50"
                  style={{
                    backgroundColor: "var(--orion-surface)",
                    borderColor: "var(--orion-border)",
                    color: "var(--orion-text)",
                  }}
                  onClick={() => setShowWorkspaceMenu(false)}
                >
                  {user ? (
                    <>
                      <div className="px-3 py-2 border-b" style={{ borderColor: "var(--orion-border)" }}>
                        <div className="font-semibold truncate">{user.display_name}</div>
                        <div className="text-[11px] truncate" style={{ color: "var(--orion-text-secondary)" }}>
                          {user.email || "Authenticated User"}
                        </div>
                      </div>
                      <div
                        className="px-3 py-1.5 text-[11px] font-medium"
                        style={{ color: "var(--orion-text-secondary)" }}
                      >
                        Workspaces
                      </div>
                      {user.workspaces.map((ws) => (
                        <div
                          key={ws.workspace_id}
                          className="flex items-center justify-between px-3 py-1.5 hover:bg-[var(--orion-surface-hover)] cursor-pointer"
                        >
                          <span className="truncate">{ws.workspace_name}</span>
                          <span className="text-[11px] text-[#4CAF74] uppercase">{ws.role}</span>
                        </div>
                      ))}
                      <div className="my-1 border-t" style={{ borderColor: "var(--orion-border)" }} />
                      <button
                        type="button"
                        onClick={signOut}
                        className="flex w-full items-center gap-2 px-3 py-1.5 text-[#D96B6B] hover:bg-[var(--orion-surface-hover)] cursor-pointer"
                      >
                        <LogOut className="h-3.5 w-3.5" />
                        <span>Sign Out</span>
                      </button>
                    </>
                  ) : (
                    <>
                      <div className="px-3 py-2 border-b" style={{ borderColor: "var(--orion-border)" }}>
                        <div className="font-medium">Not Signed In</div>
                        <div className="text-[11px]" style={{ color: "var(--orion-text-secondary)" }}>
                          Sign in to access your workspaces
                        </div>
                      </div>
                      <button
                        type="button"
                        onClick={openAuthModal}
                        className="flex w-full items-center gap-2 px-3 py-2 text-[#4CAF74] font-medium hover:bg-[var(--orion-surface-hover)] cursor-pointer"
                      >
                        <LogIn className="h-3.5 w-3.5" />
                        <span>Sign In</span>
                      </button>
                    </>
                  )}
                  <div className="my-1 border-t" style={{ borderColor: "var(--orion-border)" }} />
                  <Link
                    href="/integrations"
                    className="flex w-full items-center px-3 py-1.5 hover:bg-[var(--orion-surface-hover)]"
                  >
                    Integrations &amp; Credentials
                  </Link>
                  <button
                    type="button"
                    onClick={() => openSettingsWorkspace("general")}
                    className="flex w-full items-center px-3 py-1.5 text-left hover:bg-[var(--orion-surface-hover)] cursor-pointer"
                  >
                    Settings
                  </button>
                </div>
              )}
            </div>

            <div className="flex items-center gap-1">
              <button
                type="button"
                onClick={() => setIsSearching((s) => !s)}
                aria-label="Search conversations and repositories"
                title="Search"
                className="flex h-8 w-8 items-center justify-center rounded-lg transition hover:bg-[var(--orion-surface-hover)] cursor-pointer"
                style={{
                  backgroundColor: isSearching ? "var(--orion-surface-selected)" : "transparent",
                  color: isSearching ? "var(--orion-text)" : "var(--orion-text-secondary)",
                }}
              >
                <Search className="h-4 w-4" />
              </button>
              <button
                type="button"
                onClick={toggleCollapsed}
                aria-label="Collapse sidebar"
                title="Collapse sidebar (Ctrl+B)"
                className="flex h-8 w-8 items-center justify-center rounded-lg transition hover:bg-[var(--orion-surface-hover)] cursor-pointer"
                style={{ color: "var(--orion-text-secondary)" }}
              >
                <PanelLeftClose className="h-4 w-4" />
              </button>
            </div>
          </div>

          {/* New Task CTA (40px height, clean ChatGPT-style row) */}
          <div className="px-3 pt-3 pb-2 shrink-0">
            <button
              type="button"
              onClick={handleNewTask}
              className="flex h-10 w-full items-center gap-2.5 rounded-xl px-3 text-[13.5px] font-medium transition hover:bg-[var(--orion-surface-hover)] cursor-pointer focus:outline-none focus-visible:ring-2"
              style={{
                backgroundColor: "var(--orion-surface)",
                color: "var(--orion-text)",
              }}
            >
              <SquarePen className="h-4 w-4 shrink-0" strokeWidth={1.8} />
              <span>New task</span>
            </button>
          </div>

          {/* Search Filter Input */}
          {isSearching && (
            <div className="px-3 pb-2 shrink-0">
              <div className="relative flex items-center">
                <Search
                  className="pointer-events-none absolute left-2.5 h-3.5 w-3.5"
                  style={{ color: "var(--orion-text-secondary)" }}
                />
                <input
                  type="text"
                  placeholder="Filter chats and repositories..."
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  autoFocus
                  className="w-full rounded-lg border pl-8 pr-7 py-1.5 text-[12.5px] focus:outline-none focus:border-[var(--orion-text-secondary)]"
                  style={{
                    backgroundColor: "var(--orion-input)",
                    borderColor: "var(--orion-border)",
                    color: "var(--orion-text)",
                  }}
                />
                {searchQuery && (
                  <button
                    type="button"
                    onClick={() => setSearchQuery("")}
                    aria-label="Clear filter"
                    className="absolute right-2 rounded p-0.5 hover:opacity-80 cursor-pointer"
                    style={{ color: "var(--orion-text-secondary)" }}
                  >
                    <X className="h-3 w-3" />
                  </button>
                )}
              </div>
            </div>
          )}

          {/* Independently Scrollable Chat History & Repositories */}
          <div className="flex-1 overflow-y-auto px-2.5 py-2 space-y-5">
            {/* Conversations */}
            <div>
              <div
                className="flex items-center justify-between px-2 pb-1.5 text-[11.5px] font-medium"
                style={{ color: "var(--orion-text-secondary)" }}
              >
                <span>Conversations</span>
                <span className="text-[11px]">{sessions.length}</span>
              </div>

              <div className="space-y-0.5">
                {filteredSessions.length === 0 ? (
                  <div className="px-2 py-3 text-[12.5px]" style={{ color: "var(--orion-text-secondary)" }}>
                    {searchQuery ? "No matching conversations." : "No conversations yet."}
                  </div>
                ) : (
                  filteredSessions.map((s) => {
                    const isCurrent = activeSessionId === s.id || pathname === `/workspace/${s.id}`;
                    const isWork = s.mode !== "interactive";
                    const menuOpen = openSessionMenuId === s.id;
                    return (
                      <div
                        key={s.id}
                        onClick={() => handleSelectSession(s.id)}
                        className="group relative flex h-9 items-center justify-between rounded-lg px-2.5 text-[13.5px] cursor-pointer transition hover:bg-[var(--orion-surface-hover)]"
                        style={{
                          backgroundColor: isCurrent ? "var(--orion-surface-selected)" : "transparent",
                          color: isCurrent ? "var(--orion-text)" : "var(--orion-text-secondary)",
                          fontWeight: isCurrent ? 500 : 400,
                        }}
                        title={s.title}
                      >
                        <div className="flex min-w-0 flex-1 items-center gap-2.5">
                          {isWork ? (
                            <Terminal className="h-3.5 w-3.5 shrink-0 opacity-75" />
                          ) : (
                            <MessageSquare className="h-3.5 w-3.5 shrink-0 opacity-75" />
                          )}
                          <span className="truncate">{s.title}</span>
                        </div>

                        <div className="flex shrink-0 items-center gap-0.5 ml-1">
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              setOpenSessionMenuId(menuOpen ? null : s.id);
                            }}
                            aria-label="Conversation actions"
                            className="opacity-0 group-hover:opacity-100 focus:opacity-100 rounded p-1 hover:bg-[var(--orion-surface)] cursor-pointer"
                            title="Actions"
                          >
                            <MoreHorizontal className="h-3.5 w-3.5" />
                          </button>
                        </div>

                        {menuOpen && (
                          <div
                            onClick={(e) => e.stopPropagation()}
                            className="absolute right-2 top-8 z-50 w-40 rounded-xl border py-1 text-[12.5px] shadow-xl"
                            style={{
                              backgroundColor: "var(--orion-surface)",
                              borderColor: "var(--orion-border)",
                              color: "var(--orion-text)",
                            }}
                          >
                            <button
                              type="button"
                              onClick={() => {
                                setOpenSessionMenuId(null);
                                handleSelectSession(s.id, "chat");
                              }}
                              className="flex w-full items-center gap-2 px-3 py-1.5 text-left hover:bg-[var(--orion-surface-hover)] cursor-pointer"
                            >
                              <MessageSquare className="h-3.5 w-3.5" />
                              Open in Chat
                            </button>
                            <button
                              type="button"
                              onClick={() => {
                                setOpenSessionMenuId(null);
                                handleSelectSession(s.id, "work");
                              }}
                              className="flex w-full items-center gap-2 px-3 py-1.5 text-left hover:bg-[var(--orion-surface-hover)] cursor-pointer"
                            >
                              <FolderCode className="h-3.5 w-3.5" />
                              Open in Work
                            </button>
                            <div className="my-1 border-t" style={{ borderColor: "var(--orion-border)" }} />
                            <button
                              type="button"
                              onClick={(e) => void handleDeleteSession(e, s)}
                              className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-[#D96B6B] hover:bg-[var(--orion-surface-hover)] cursor-pointer"
                            >
                              <Trash2 className="h-3.5 w-3.5" />
                              Delete
                            </button>
                          </div>
                        )}
                      </div>
                    );
                  })
                )}
              </div>
            </div>

            {/* Repositories */}
            <div className="border-t pt-3" style={{ borderColor: "var(--orion-border)" }}>
              <div
                className="flex items-center justify-between px-2 pb-1.5 text-[11.5px] font-medium"
                style={{ color: "var(--orion-text-secondary)" }}
              >
                <span>Repositories ({repos.length})</span>
                <Link
                  href="/integrations"
                  className="rounded p-1 hover:bg-[var(--orion-surface-hover)] transition"
                  title="Manage repositories"
                  aria-label="Manage repositories"
                >
                  <Plus className="h-3.5 w-3.5" />
                </Link>
              </div>

              {filteredRepos.length === 0 ? (
                <div className="px-2 py-2 text-[12.5px]" style={{ color: "var(--orion-text-secondary)" }}>
                  {searchQuery ? "No matching repositories." : "No repositories connected."}
                </div>
              ) : (
                <div className="space-y-2.5">
                  {workspaceGroups.map((group) => (
                    <div key={group.label} className="space-y-0.5">
                      {workspaceGroups.length > 1 && (
                        <div
                          className="px-2 text-[11px] font-medium truncate"
                          style={{ color: "var(--orion-text-secondary)" }}
                        >
                          {group.label}
                        </div>
                      )}
                      {group.items.map((repo) => {
                        const isRepoSelected = pathname === "/repositories" &&
                          typeof window !== "undefined" &&
                          window.location.search.includes(repo.id);
                        return (
                          <Link
                            key={repo.id}
                            href={`/repositories?repo=${repo.id}`}
                            className="flex h-9 items-center justify-between gap-2 rounded-lg px-2.5 text-[13px] transition hover:bg-[var(--orion-surface-hover)]"
                            style={{
                              backgroundColor: isRepoSelected ? "var(--orion-surface-selected)" : "transparent",
                              color: isRepoSelected ? "var(--orion-text)" : "var(--orion-text-secondary)",
                            }}
                            title={`${repo.full_name} (${repo.default_branch})`}
                          >
                            <div className="flex min-w-0 items-center gap-2.5">
                              <Folder className="h-3.5 w-3.5 shrink-0 opacity-75" />
                              <span className="truncate">{repo.full_name}</span>
                            </div>
                            <span
                              className="max-w-[68px] shrink-0 truncate font-mono text-[11px] opacity-65"
                            >
                              {repo.default_branch}
                            </span>
                          </Link>
                        );
                      })}
                    </div>
                  ))}
                  {filteredRepos.length > 6 && (
                    <button
                      type="button"
                      onClick={() => setShowAllRepos((v) => !v)}
                      className="flex w-full items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-[12px] transition hover:bg-[var(--orion-surface-hover)] cursor-pointer"
                      style={{ color: "var(--orion-text-secondary)" }}
                    >
                      {showAllRepos ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
                      <span>{showAllRepos ? "Show fewer" : `Show all (${filteredRepos.length})`}</span>
                    </button>
                  )}
                </div>
              )}
            </div>
          </div>

          {/* Footer Runtime Trigger */}
          <div className="border-t px-3 py-2 shrink-0" style={{ borderColor: "var(--orion-border)" }}>
            <Link
              href="/settings?section=sandbox"
              className="flex items-center justify-between rounded-lg px-2 py-1 text-[12px] transition hover:bg-[var(--orion-surface-hover)]"
              style={{ color: "var(--orion-text-secondary)" }}
              title="Open Runtime & Sandbox settings"
            >
              <span className="flex items-center gap-2">
                <span className={`h-2 w-2 rounded-full ${sandboxStatus.dotColor}`} />
                <span>{sandboxStatus.label}</span>
              </span>
              <span className="text-[11px] opacity-70">v0.3.0</span>
            </Link>
          </div>

          {/* Drag resize handle */}
          {!collapsed && (
            <div
              role="separator"
              aria-orientation="vertical"
              aria-label="Resize sidebar"
              onMouseDown={() => {
                resizingRef.current = true;
                document.body.style.cursor = "col-resize";
              }}
              className="absolute right-0 top-0 h-full w-1 cursor-col-resize hover:bg-[var(--orion-accent)]/40 transition-colors"
            />
          )}
        </aside>
      )}

      {/* Re-open Sidebar Button when collapsed */}
      {!isSettingsActive && collapsed && (
        <div className="absolute left-[64px] top-2.5 z-40">
          <button
            type="button"
            onClick={toggleCollapsed}
            className="flex h-8 w-8 items-center justify-center rounded-lg border shadow-sm transition hover:bg-[var(--orion-surface-hover)] cursor-pointer"
            style={{
              backgroundColor: "var(--orion-surface)",
              borderColor: "var(--orion-border)",
              color: "var(--orion-text-secondary)",
            }}
            title="Expand sidebar (Ctrl+B)"
            aria-label="Expand sidebar"
          >
            <PanelLeft className="h-4 w-4" />
          </button>
        </div>
      )}
    </div>
  );
}
