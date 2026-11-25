"use client";

import Image from "next/image";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  House,
  FolderCode,
  FolderGit2,
  Activity,
  GitPullRequest,
  ShieldCheck,
  Plug,
  Settings,
  SquarePen,
  Search,
  Trash2,
  PanelLeftClose,
  PanelLeft,
  ChevronDown,
  ChevronRight,
  Folder,
  Plus,
  Terminal,
  Globe,
  Workflow,
  LogIn,
  LogOut,
  User as UserIcon,
  MessageSquare,
} from "lucide-react";
import { api } from "../../lib/api-client";
import { RepositorySummary, SessionSummary } from "../../types/contracts";
import { useAuth } from "../auth/AuthProvider";

export function Sidebar() {
  const pathname = usePathname();
  const router = useRouter();
  const { user, openAuthModal, signOut } = useAuth();

  // Collapsible state (persisted in localStorage)
  const [collapsed, setCollapsed] = useState<boolean>(false);
  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [repos, setRepos] = useState<RepositorySummary[]>([]);
  const [searchQuery, setSearchQuery] = useState("");
  const [isSearching, setIsSearching] = useState(false);
  const [showWorkspaceMenu, setShowWorkspaceMenu] = useState(false);
  const [showAllRepos, setShowAllRepos] = useState(false);
  const [sandboxStatus, setSandboxStatus] = useState<{
    label: string;
    dotColor: string;
  }>({
    label: "Checking Sandbox...",
    dotColor: "bg-[#888888]",
  });

  useEffect(() => {
    let mounted = true;
    const checkSandboxHealth = async () => {
      try {
        const res = await fetch(`${api.baseUrl}/health/ready`).catch(() => null);
        if (!res) {
          if (mounted) {
            setSandboxStatus({
              label: "Backend Offline",
              dotColor: "bg-[#EF4444]",
            });
          }
          return;
        }
        const data = await res.json().catch(() => null);
        const dockerDep = data?.dependencies?.find((d: { name: string }) => d.name === "sandbox_docker");
        const isDockerOk = dockerDep?.details?.docker_available === true;
        if (mounted) {
          if (isDockerOk) {
            setSandboxStatus({
              label: "Sandbox Online (Docker)",
              dotColor: "bg-[#4CAF74]",
            });
          } else {
            setSandboxStatus({
              label: "Docker Unavailable",
              dotColor: "bg-[#F59E0B]",
            });
          }
        }
      } catch {
        if (mounted) {
          setSandboxStatus({
            label: "Backend Offline",
            dotColor: "bg-[#EF4444]",
          });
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

  // Active session tracking state (reactive to clicks, URL query, and custom events)
  const [activeSessionId, setActiveSessionId] = useState<string | null>(() => {
    if (typeof window !== "undefined") {
      const parts = window.location.pathname.split("/workspace/");
      if (parts[1]) return parts[1];
      return new URLSearchParams(window.location.search).get("session");
    }
    return null;
  });

  // Keep activeSessionId synchronized with pathname, popstate, orion:session-selected, and orion:new-task
  useEffect(() => {
    const syncActiveSession = () => {
      if (typeof window !== "undefined") {
        if (pathname.startsWith("/workspace/")) {
          const parts = pathname.split("/workspace/");
          if (parts[1]) {
            setActiveSessionId(parts[1]);
            return;
          }
        }
        const sess = new URLSearchParams(window.location.search).get("session");
        setActiveSessionId(sess);
      }
    };

    syncActiveSession();

    const handleSessionSelected = (e: Event) => {
      const custom = e as CustomEvent<{ sessionId: string }>;
      if (custom.detail?.sessionId) {
        setActiveSessionId(custom.detail.sessionId);
      }
    };

    const handleNewTaskEvent = () => {
      setActiveSessionId(null);
    };

    if (typeof window !== "undefined") {
      window.addEventListener("popstate", syncActiveSession);
      window.addEventListener("orion:session-selected", handleSessionSelected);
      window.addEventListener("orion:new-task", handleNewTaskEvent);
    }

    return () => {
      if (typeof window !== "undefined") {
        window.removeEventListener("popstate", syncActiveSession);
        window.removeEventListener("orion:session-selected", handleSessionSelected);
        window.removeEventListener("orion:new-task", handleNewTaskEvent);
      }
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
    const handleToggle = () => {
      setCollapsed((prev) => {
        const next = !prev;
        localStorage.setItem("orion_sidebar_collapsed", String(next));
        return next;
      });
    };
    window.addEventListener("orion:toggle-sidebar", handleToggle);
    return () => window.removeEventListener("orion:toggle-sidebar", handleToggle);
  }, []);

  const toggleCollapsed = () => {
    const next = !collapsed;
    setCollapsed(next);
    localStorage.setItem("orion_sidebar_collapsed", String(next));
  };

  const loadData = async () => {
    try {
      const [sessionsList, reposList] = await Promise.all([
        api.listSessions().catch(() => []),
        api.listRepos().catch(() => []),
      ]);
      setSessions(sessionsList);
      setRepos(reposList);
    } catch {
      // Keep state clean on backend lag
    }
  };

  useEffect(() => {
    const timer = setTimeout(() => { void loadData(); }, 0);
    return () => clearTimeout(timer);
  }, [pathname]);

  // Synchronize immediately on new session creations
  useEffect(() => {
    const handleSessionCreated = () => {
      void loadData();
    };
    if (typeof window !== "undefined") {
      window.addEventListener("orion:session-created", handleSessionCreated);
      window.addEventListener("orion:new-task", handleSessionCreated);
      window.addEventListener("orion:sessions-changed", handleSessionCreated);
    }
    return () => {
      if (typeof window !== "undefined") {
        window.removeEventListener("orion:session-created", handleSessionCreated);
        window.removeEventListener("orion:new-task", handleSessionCreated);
        window.removeEventListener("orion:sessions-changed", handleSessionCreated);
      }
    };
  }, []);

  if (pathname === "/landing") return null;

  const handleSelectSession = (sessionId: string) => {
    setActiveSessionId(sessionId);
    if (typeof window !== "undefined") {
      window.dispatchEvent(
        new CustomEvent("orion:session-selected", { detail: { sessionId } })
      );
    }
    router.push(`/?session=${sessionId}`);
  };

  const handleNewTask = () => {
    setActiveSessionId(null);
    if (typeof window !== "undefined") {
      window.dispatchEvent(new CustomEvent("orion:new-task"));
    }
    router.push("/");
  };

  const handleDeleteSession = async (e: React.MouseEvent, id: string) => {
    e.stopPropagation();
    try {
      await api.deleteSession(id);
      setSessions((prev) => prev.filter((s) => s.id !== id));
      if (activeSessionId === id || pathname.includes(id)) {
        setActiveSessionId(null);
        if (typeof window !== "undefined") {
          window.dispatchEvent(new CustomEvent("orion:new-task"));
        }
        router.push("/");
      }
    } catch (err) {
      console.error(err);
    }
  };

  // 1. Navigation Rail items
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

  const filteredSessions = sessions.filter((s) =>
    s.title.toLowerCase().includes(searchQuery.toLowerCase())
  );

  const isSettingsActive = pathname.startsWith("/settings");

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

  return (
    <>
      <div className="flex h-full select-none shrink-0 z-30">
        {/* ========================================================= */}
        {/* 1. LEFT NAVIGATION RAIL (52px)                            */}
        {/* ========================================================= */}
        <aside
          className="w-[52px] h-full flex flex-col items-center justify-between border-r py-3 z-30 shrink-0"
          style={{
            backgroundColor: "var(--orion-rail)",
            borderColor: "var(--orion-border)",
          }}
        >
          {/* Top Rail Navigation */}
          <div className="flex flex-col items-center gap-1 w-full px-1.5">
            {/* Logo */}
            <Link
              href="/"
              onClick={handleHomeOrLogoClick}
              className="flex h-9 w-9 items-center justify-center rounded-lg hover:bg-[var(--orion-surface-hover)] transition mb-2"
              title="ORION Home"
            >
              <Image unoptimized width={128} height={128} src="/logo.png" alt="ORION Logo" className="h-6 w-6 object-contain" />
            </Link>

            {/* Nav Items */}
            {railItems.map((item) => {
              const Icon = item.icon;
              const isActive =
                item.href === "/"
                  ? pathname === "/"
                  : pathname === item.href || pathname.startsWith(item.href + "/");

              return (
                <Link
                  key={item.label}
                  href={item.href}
                  onClick={item.href === "/" ? handleHomeOrLogoClick : undefined}
                  className={`group relative flex h-9 w-9 items-center justify-center rounded-lg transition duration-150 ${
                    isActive
                      ? "bg-[var(--orion-surface-selected)] text-[var(--orion-text)]"
                      : "text-[var(--orion-text-secondary)] hover:bg-[var(--orion-surface-hover)] hover:text-[var(--orion-text)]"
                  }`}
                  title={item.label}
                >
                  <Icon className="h-[18px] w-[18px]" strokeWidth={1.75} />
                  {/* Tooltip */}
                  <span
                    className="pointer-events-none absolute left-[56px] top-1/2 -translate-y-1/2 rounded px-2 py-1 text-[11px] font-medium opacity-0 shadow-lg group-hover:opacity-100 transition duration-150 z-50 whitespace-nowrap border"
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
            {/* Settings Trigger */}
            <button
              type="button"
              onClick={() => openSettingsWorkspace("general")}
              aria-current={isSettingsActive ? "page" : undefined}
              className={`group relative flex h-9 w-9 items-center justify-center rounded-lg transition duration-150 cursor-pointer ${
                isSettingsActive
                  ? "bg-[var(--orion-surface-selected)] text-[var(--orion-text)]"
                  : "text-[var(--orion-text-secondary)] hover:bg-[var(--orion-surface-hover)] hover:text-[var(--orion-text)]"
              }`}
              title="Settings"
            >
              <Settings className="h-[18px] w-[18px]" strokeWidth={1.75} />
              <span
                className="pointer-events-none absolute left-[56px] top-1/2 -translate-y-1/2 rounded px-2 py-1 text-[11px] font-medium opacity-0 shadow-lg group-hover:opacity-100 transition duration-150 z-50 whitespace-nowrap border"
                style={{
                  backgroundColor: "var(--orion-surface)",
                  color: "var(--orion-text)",
                  borderColor: "var(--orion-border)",
                }}
              >
                Settings
              </span>
            </button>

            {/* User Avatar */}
            <div className="relative group">
              <button
                onClick={() => {
                  if (user) {
                    setShowWorkspaceMenu(!showWorkspaceMenu);
                  } else {
                    openAuthModal();
                  }
                }}
                className="flex h-7 w-7 items-center justify-center rounded-full bg-[#262626] border border-[#383838] text-[11px] font-medium text-[#F5F5F5] hover:ring-1 hover:ring-[#4CAF74] transition overflow-hidden"
                title={user ? `${user.display_name} (${user.email || "Online"})` : "Sign In"}
              >
                {user?.avatar_url ? (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img src={user.avatar_url} alt={user.display_name} className="h-full w-full object-cover" />
                ) : user ? (
                  user.display_name.slice(0, 2).toUpperCase()
                ) : (
                  <UserIcon className="h-3.5 w-3.5 text-[#949494]" />
                )}
              </button>
              <span className={`absolute bottom-0 right-0 h-2 w-2 rounded-full ring-1 ring-[#1D1D1D] ${user ? "bg-[#4CAF74]" : "bg-[#888888]"}`} />
            </div>
          </div>
        </aside>

        {/* ========================================================= */}
        {/* 2. SECONDARY SIDEBAR (Hidden on /settings to avoid stacking) */}
        {/* ========================================================= */}
        {!isSettingsActive && (
        <aside
          className={`h-full flex flex-col border-r transition-all duration-200 overflow-hidden shrink-0 ${
            collapsed ? "w-0 border-none" : "w-[260px]"
          }`}
          style={{
            backgroundColor: "var(--orion-sidebar)",
            borderColor: "var(--orion-border)",
          }}
        >
          {/* Header */}
          <div className="flex h-12 items-center justify-between px-3 border-b border-[#303030] shrink-0">
            {/* Workspace Switcher */}
            <div className="relative">
              <button
                onClick={() => setShowWorkspaceMenu(!showWorkspaceMenu)}
                className="flex items-center gap-1.5 px-2 py-1 rounded-md text-xs font-semibold text-[#F5F5F5] hover:bg-[#2D2D2D] transition"
              >
                <span className="truncate max-w-[130px]">{user?.workspaces[0]?.workspace_name || "ORION"}</span>
                <ChevronDown className="h-3.5 w-3.5 text-[#949494] shrink-0" />
              </button>

              {/* Dropdown Menu */}
              {showWorkspaceMenu && (
                <div
                  className="absolute left-0 top-9 w-56 rounded-lg border border-[#303030] bg-[#262626] py-1 text-xs text-[#C7C7C7] shadow-xl z-50"
                  onClick={() => setShowWorkspaceMenu(false)}
                >
                  {user ? (
                    <>
                      <div className="px-3 py-2 border-b border-[#303030]">
                        <div className="font-semibold text-[#F5F5F5] truncate">{user.display_name}</div>
                        <div className="text-[10px] text-[#949494] truncate">{user.email || "Authenticated User"}</div>
                      </div>
                      <div className="px-3 py-1.5 text-[10px] uppercase tracking-wider text-[#949494] font-medium">
                        Workspaces
                      </div>
                      {user.workspaces.map((ws) => (
                        <div
                          key={ws.workspace_id}
                          className="flex items-center justify-between px-3 py-1.5 text-[#F5F5F5] hover:bg-[#333333] transition cursor-pointer"
                        >
                          <span className="truncate">{ws.workspace_name}</span>
                          <span className="text-[10px] text-[#4CAF74] uppercase">{ws.role}</span>
                        </div>
                      ))}
                      <div className="my-1 border-t border-[#303030]" />
                      <button
                        onClick={signOut}
                        className="flex w-full items-center gap-2 px-3 py-1.5 text-[#D96B6B] hover:bg-[#2D2D2D] transition cursor-pointer"
                      >
                        <LogOut className="h-3.5 w-3.5" />
                        <span>Sign Out</span>
                      </button>
                    </>
                  ) : (
                    <>
                      <div className="px-3 py-2 border-b border-[#303030]">
                        <div className="font-medium text-[#949494]">Not Signed In</div>
                        <div className="text-[10px] text-[#666666]">Sign in to access your workspaces & repos</div>
                      </div>
                      <button
                        onClick={openAuthModal}
                        className="flex w-full items-center gap-2 px-3 py-2 text-[#4CAF74] font-medium hover:bg-[#2D2D2D] transition cursor-pointer"
                      >
                        <LogIn className="h-3.5 w-3.5" />
                        <span>Sign In</span>
                      </button>
                    </>
                  )}
                  <div className="my-1 border-t border-[#303030]" />
                  <Link
                    href="/integrations"
                    className="flex w-full items-center px-3 py-1.5 hover:bg-[#2D2D2D] hover:text-[#F5F5F5]"
                  >
                    Integrations & Keys
                  </Link>
                  <button
                    onClick={() => openSettingsWorkspace("general")}
                    className="flex w-full items-center px-3 py-1.5 hover:bg-[#2D2D2D] hover:text-[#F5F5F5]"
                  >
                    Preferences
                  </button>
                  <div className="my-1 border-t border-[#303030]" />
                  <a
                    href="http://localhost:8000/docs"
                    target="_blank"
                    rel="noreferrer"
                    className="flex w-full items-center px-3 py-1.5 text-[#949494] hover:bg-[#2D2D2D] hover:text-[#F5F5F5]"
                  >
                    API Documentation
                  </a>
                </div>
              )}
            </div>

            {/* Quick Actions in Header */}
            <div className="flex items-center gap-0.5">
              <button
                onClick={() => setIsSearching(!isSearching)}
                className={`p-1.5 rounded-md transition ${
                  isSearching
                    ? "bg-[#333333] text-[#F5F5F5]"
                    : "text-[#949494] hover:bg-[#2D2D2D] hover:text-[#F5F5F5]"
                }`}
                title="Search tasks & repos"
              >
                <Search className="h-3.5 w-3.5" />
              </button>
              <button
                onClick={toggleCollapsed}
                className="p-1.5 rounded-md text-[#949494] hover:bg-[#2D2D2D] hover:text-[#F5F5F5] transition"
                title="Collapse sidebar"
              >
                <PanelLeftClose className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>

          {/* New Task Action */}
          <div className="p-2.5 shrink-0">
            <button
              onClick={handleNewTask}
              className="flex w-full items-center gap-2 rounded-lg border border-[#303030] bg-[#262626] px-3 py-2 text-xs font-medium text-[#F5F5F5] hover:bg-[#2D2D2D] transition active:scale-[0.99]"
            >
              <SquarePen className="h-3.5 w-3.5 text-[#C7C7C7]" />
              <span>New task</span>
            </button>
          </div>

          {/* Search Bar (if activated) */}
          {isSearching && (
            <div className="px-2.5 pb-2 shrink-0">
              <div className="relative">
                <Search className="absolute left-2.5 top-2 h-3 w-3 text-[#949494]" />
                <input
                  type="text"
                  placeholder="Filter tasks..."
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  autoFocus
                  className="w-full rounded-md border border-[#303030] bg-[#262626] pl-7 pr-2 py-1 text-xs text-[#F5F5F5] placeholder-[#949494] focus:outline-none focus:border-[#404040]"
                />
              </div>
            </div>
          )}

          {/* Scrollable Content (Chat History & Repositories) */}
          <div className="flex-1 overflow-y-auto px-2 space-y-4">
            {/* Section 1: CHAT HISTORY */}
            <div>
              <div className="flex items-center justify-between px-2 py-1 text-[11px] font-semibold tracking-wider text-[#949494] uppercase">
                <span className="flex items-center gap-1.5">
                  <MessageSquare className="h-3 w-3 text-[#949494]" />
                  Chat History
                </span>
                <span className="text-[10px] font-mono text-[#666666]">
                  {sessions.length}
                </span>
              </div>

              <div className="space-y-0.5 pt-0.5">
                {filteredSessions.length === 0 ? (
                  <div className="px-2 py-3 text-center text-xs text-[#666666]">
                    No chat history yet.
                  </div>
                ) : (
                  filteredSessions.map((s) => {
                    const isCurrent =
                      activeSessionId === s.id ||
                      pathname === `/workspace/${s.id}`;
                    return (
                      <div
                        key={s.id}
                        onClick={() => handleSelectSession(s.id)}
                        className={`group flex items-center justify-between rounded-md px-2 py-1.5 text-xs cursor-pointer transition ${
                          isCurrent
                            ? "bg-[#2F2F2F] text-[#F5F5F5] font-medium border-l-2 border-[#10A37F]"
                            : "text-[#C7C7C7] hover:bg-[#2D2D2D] hover:text-[#F5F5F5]"
                        }`}
                        title={s.title}
                      >
                        <div className="flex items-center gap-2 truncate flex-1 min-w-0">
                          <Terminal className="h-3.5 w-3.5 text-[#949494] group-hover:text-[#F5F5F5] shrink-0" />
                          <span className="truncate">{s.title}</span>
                        </div>
                        <button
                          onClick={(e) => handleDeleteSession(e, s.id)}
                          className="opacity-0 group-hover:opacity-100 p-0.5 text-[#949494] hover:text-[#D96B6B] transition shrink-0 ml-1"
                          title="Delete Chat"
                        >
                          <Trash2 className="h-3 w-3" />
                        </button>
                      </div>
                    );
                  })
                )}
              </div>
            </div>

            {/* Section 2: REPOSITORIES */}
            <div className="pt-2 border-t border-[#2A2A2A]">
              <div className="flex items-center justify-between px-2 py-1 text-[11px] font-semibold tracking-wider text-[#949494] uppercase">
                <span className="flex items-center gap-1.5">
                  <FolderGit2 className="h-3 w-3 text-[#949494]" />
                  Repositories
                </span>
                <div className="flex items-center gap-1">
                  <span className="text-[10px] font-mono text-[#666666]">
                    {repos.length}
                  </span>
                  <Link
                    href="/pull-requests"
                    className="text-[#949494] hover:text-[#F5F5F5] p-0.5 rounded hover:bg-[#2D2D2D] transition"
                    title="Connect repository"
                  >
                    <Plus className="h-3 w-3" />
                  </Link>
                </div>
              </div>

              <div className="space-y-0.5 pt-0.5">
                {repos.length === 0 ? (
                  <div className="px-2 py-2 text-xs text-[#666666]">
                    No repositories connected.
                  </div>
                ) : (
                  <>
                    {(showAllRepos ? repos : repos.slice(0, 5)).map((repo) => (
                      <Link
                        key={repo.id}
                        href={`/pull-requests?repo=${repo.id}`}
                        className="group flex items-center justify-between rounded-md px-2 py-1.5 text-xs text-[#C7C7C7] hover:bg-[#2D2D2D] hover:text-[#F5F5F5] transition"
                      >
                        <div className="flex items-center gap-2 truncate">
                          <Folder className="h-3.5 w-3.5 text-[#949494] group-hover:text-[#F5F5F5] shrink-0" />
                          <span className="truncate">{repo.full_name}</span>
                        </div>
                        <span className="text-[10px] text-[#666666] font-mono shrink-0">
                          {repo.default_branch}
                        </span>
                      </Link>
                    ))}
                    {repos.length > 5 && (
                      <button
                        type="button"
                        onClick={() => setShowAllRepos(!showAllRepos)}
                        className="w-full text-left px-2 py-1 text-[11px] text-[#9E9E9E] hover:text-[#ECECEC] transition flex items-center gap-1 mt-1 cursor-pointer"
                      >
                        {showAllRepos ? (
                          <>
                            <ChevronDown className="h-3 w-3" />
                            <span>Show fewer repos</span>
                          </>
                        ) : (
                          <>
                            <ChevronRight className="h-3 w-3" />
                            <span>Show all ({repos.length}) repositories</span>
                          </>
                        )}
                      </button>
                    )}
                  </>
                )}
              </div>
            </div>
          </div>

          {/* Footer Status */}
          <div className="p-2.5 border-t border-[#303030] bg-[#1D1D1D] shrink-0">
            <div className="flex items-center justify-between text-[11px]">
              <div className="flex items-center gap-2 text-[#949494]">
                <span className={`h-1.5 w-1.5 rounded-full ${sandboxStatus.dotColor}`} />
                <span>{sandboxStatus.label}</span>
              </div>
              <span className="font-mono text-[#666666]">v0.3.0</span>
            </div>
          </div>
        </aside>
        )}

        {/* Collapsed Sidebar Toggle (when secondary sidebar is collapsed) */}
        {!isSettingsActive && collapsed && (
          <div className="absolute left-[56px] top-3 z-40">
            <button
              onClick={toggleCollapsed}
              className="flex h-8 w-8 items-center justify-center rounded-lg border border-[#303030] bg-[#202020] text-[#949494] hover:bg-[#2D2D2D] hover:text-[#F5F5F5] shadow-lg transition"
              title="Open sidebar"
            >
              <PanelLeft className="h-4 w-4" />
            </button>
          </div>
        )}
      </div>
    </>
  );
}
