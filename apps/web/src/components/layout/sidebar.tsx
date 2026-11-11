"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  Code2,
  Terminal,
  Shield,
  Layers,
  Settings,
  GitPullRequest,
  Plus,
  Search,
  Trash2,
  ChevronLeft,
  ChevronRight,
  FolderGit2,
  Bot,
  PlayCircle,
  ExternalLink,
} from "lucide-react";
import { api } from "../../lib/api-client";
import { SessionSummary } from "../../types/contracts";

export function Sidebar() {
  const pathname = usePathname();
  const router = useRouter();
  const [collapsed, setCollapsed] = useState(false);
  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [searchQuery, setSearchQuery] = useState("");
  const [loading, setLoading] = useState(false);

  const loadSessions = async () => {
    try {
      setLoading(true);
      const data = await api.listSessions();
      setSessions(data);
    } catch {
      // In local dev without backend, keep clean
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadSessions();
  }, [pathname]);

  const handleNewSession = async () => {
    try {
      const newSession = await api.createSession({
        title: "New Session",
        mode: "autonomous",
        model: "claude-3-5-sonnet-latest",
      });
      router.push(`/workspace/${newSession.id}`);
    } catch (err) {
      router.push("/workspace");
    }
  };

  const handleDeleteSession = async (e: React.MouseEvent, id: string) => {
    e.stopPropagation();
    if (confirm("Delete this session and its sandbox?")) {
      try {
        await api.deleteSession(id);
        setSessions((prev) => prev.filter((s) => s.id !== id));
        if (pathname.includes(id)) {
          router.push("/");
        }
      } catch (err) {
        console.error(err);
      }
    }
  };

  const navItems = [
    { label: "Home", href: "/", icon: Bot },
    { label: "Workspace", href: "/workspace", icon: Code2 },
    { label: "Mission Control", href: "/mission-control", icon: Layers },
    { label: "Pull Requests", href: "/pull-requests", icon: GitPullRequest },
    { label: "Security & Policy", href: "/security", icon: Shield },
  ];

  const filteredSessions = sessions.filter((s) =>
    s.title.toLowerCase().includes(searchQuery.toLowerCase())
  );

  return (
    <aside
      className={`relative flex flex-col border-r border-[#26262a] bg-[#141416] transition-all duration-300 z-30 select-none ${
        collapsed ? "w-16" : "w-64"
      }`}
    >
      {/* Brand Header */}
      <div className="flex h-14 items-center justify-between px-3 border-b border-[#26262a]">
        <Link
          href="/"
          className="flex items-center gap-2.5 cursor-pointer overflow-hidden"
        >
          <div className="flex h-8 w-8 items-center justify-center rounded-lg overflow-hidden shrink-0">
            <img src="/logo.png" alt="ORION Logo" className="h-7 w-7 object-contain" />
          </div>
          {!collapsed && (
            <div className="flex flex-col">
              <span className="text-sm font-semibold tracking-wider text-zinc-100">
                ORION
              </span>
              <span className="text-[10px] text-zinc-500 font-mono tracking-tight">
                AUTONOMOUS SE
              </span>
            </div>
          )}
        </Link>

        <button
          onClick={() => setCollapsed(!collapsed)}
          className="rounded p-1 text-zinc-400 hover:bg-[#202024] hover:text-zinc-200 transition"
          title={collapsed ? "Expand sidebar (Ctrl+\\)" : "Collapse sidebar (Ctrl+\\)"}
        >
          {collapsed ? (
            <ChevronRight className="h-4 w-4" />
          ) : (
            <ChevronLeft className="h-4 w-4" />
          )}
        </button>
      </div>

      {/* New Session Button */}
      <div className="p-3">
        <button
          onClick={handleNewSession}
          className={`flex w-full items-center justify-center gap-2 rounded-lg bg-violet-600 px-3 py-2 text-xs font-medium text-white shadow hover:bg-violet-500 transition active:scale-[0.98] ${
            collapsed ? "px-0" : ""
          }`}
          title="Start New Engineering Session"
        >
          <Plus className="h-4 w-4" />
          {!collapsed && <span>New Session</span>}
        </button>
      </div>

      {/* Main Navigation */}
      <nav className="flex-1 space-y-0.5 px-2 overflow-y-auto">
        <div className="py-1">
          {navItems.map((item) => {
            const Icon = item.icon;
            const isActive =
              item.href === "/"
                ? pathname === "/"
                : pathname === item.href || pathname.startsWith(item.href + "/");

            return (
              <Link
                key={item.label}
                href={item.href}
                className={`group flex w-full items-center gap-2.5 rounded-md px-2.5 py-1.5 text-xs font-medium transition ${
                  isActive
                    ? "bg-[#222228] text-violet-300 border-l-2 border-violet-500"
                    : "text-zinc-400 hover:bg-[#1a1a1e] hover:text-zinc-200"
                }`}
                title={collapsed ? item.label : undefined}
              >
                <Icon className={`h-4 w-4 shrink-0 ${isActive ? "text-violet-400" : "text-zinc-400 group-hover:text-zinc-200"}`} />
                {!collapsed && <span>{item.label}</span>}
              </Link>
            );
          })}
        </div>

        {/* Recent Sessions List */}
        {!collapsed && (
          <div className="pt-3 border-t border-[#222226]">
            <div className="flex items-center justify-between px-2 mb-1.5">
              <span className="text-[11px] font-medium tracking-wider text-zinc-500 uppercase">
                Recent Sessions
              </span>
              <span className="text-[10px] text-zinc-600 font-mono">
                {sessions.length}
              </span>
            </div>

            {/* Session Search */}
            <div className="relative mb-2 px-1">
              <Search className="absolute left-3 top-2 h-3 w-3 text-zinc-500" />
              <input
                type="text"
                placeholder="Search sessions..."
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                className="w-full rounded-md border border-[#2a2a30] bg-[#1a1a1e] pl-7 pr-2 py-1 text-xs text-zinc-200 placeholder-zinc-500 focus:border-violet-500 focus:outline-none"
              />
            </div>

            <div className="space-y-0.5 max-h-56 overflow-y-auto pr-1">
              {filteredSessions.length === 0 ? (
                <div className="px-2 py-3 text-center text-xs text-zinc-500">
                  {loading ? "Loading..." : "No sessions yet."}
                </div>
              ) : (
                filteredSessions.map((s) => {
                  const isCurrent = pathname === `/workspace/${s.id}`;
                  return (
                    <div
                      key={s.id}
                      onClick={() => router.push(`/workspace/${s.id}`)}
                      className={`group flex items-center justify-between rounded-md px-2.5 py-1.5 text-xs cursor-pointer transition ${
                        isCurrent
                          ? "bg-[#24242c] text-violet-300 font-medium"
                          : "text-zinc-400 hover:bg-[#1c1c20] hover:text-zinc-200"
                      }`}
                    >
                      <div className="flex items-center gap-2 truncate">
                        <Terminal className="h-3 w-3 shrink-0 text-zinc-500 group-hover:text-violet-400" />
                        <span className="truncate">{s.title}</span>
                      </div>
                      <button
                        onClick={(e) => handleDeleteSession(e, s.id)}
                        className="opacity-0 group-hover:opacity-100 p-0.5 text-zinc-500 hover:text-red-400 transition"
                        title="Delete Session"
                      >
                        <Trash2 className="h-3 w-3" />
                      </button>
                    </div>
                  );
                })
              )}
            </div>
          </div>
        )}
      </nav>

      {/* Footer Profile & Status */}
      <div className="p-3 border-t border-[#26262a] bg-[#111113]">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2 overflow-hidden">
            <div className="h-2 w-2 rounded-full bg-emerald-500 animate-pulse shrink-0" />
            {!collapsed && (
              <div className="flex flex-col truncate">
                <span className="text-xs text-zinc-200 truncate font-medium">
                  Isolated Sandbox
                </span>
                <span className="text-[10px] text-zinc-500 font-mono">
                  Online (v0.3.0)
                </span>
              </div>
            )}
          </div>
          {!collapsed && (
            <button
              onClick={() => router.push("/mission-control")}
              className="text-zinc-500 hover:text-zinc-300 p-1"
              title="System Health"
            >
              <ExternalLink className="h-3.5 w-3.5" />
            </button>
          )}
        </div>
      </div>
    </aside>
  );
}
