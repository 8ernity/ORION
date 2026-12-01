import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  Copy,
  Minus,
  PanelLeft,
  Square,
  X,
} from "lucide-react";

type MenuId = "file" | "edit" | "view" | "help";

interface DesktopHeaderProps {
  backendUrl: string;
  isLocalBackend: boolean;
  dockerAvailable: boolean;
  backendReachable?: boolean;
  activeWorkspaceName?: string | null;
  onOpenSettings: (section?: string, highlight?: string) => void;
  onOpenConnectionModal: () => void;
  onRefreshStatus: () => void;
}

interface MenuItemSpec {
  id: string;
  label: string;
  shortcut?: string;
  danger?: boolean;
  dividerBefore?: boolean;
  action: () => void | Promise<void>;
}

const ZOOM_STORAGE_KEY = "orion_desktop_zoom";

export function DesktopHeader({
  backendUrl,
  isLocalBackend,
  dockerAvailable,
  backendReachable = true,
  activeWorkspaceName,
  onOpenSettings,
  onOpenConnectionModal,
  onRefreshStatus,
}: DesktopHeaderProps) {
  const [isMaximized, setIsMaximized] = useState(false);
  const [isTauri, setIsTauri] = useState(false);
  const [workModeActive, setWorkModeActive] = useState(false);
  const [openMenu, setOpenMenu] = useState<MenuId | null>(null);
  const [aboutOpen, setAboutOpen] = useState(false);
  const [docsOpen, setDocsOpen] = useState(false);
  const [canGoBack, setCanGoBack] = useState(false);
  const [canGoForward, setCanGoForward] = useState(false);
  const [zoomPct, setZoomPct] = useState<number>(() => {
    if (typeof window === "undefined") return 100;
    const saved = Number(localStorage.getItem(ZOOM_STORAGE_KEY) || "100");
    return Number.isFinite(saved) && saved >= 80 && saved <= 140 ? saved : 100;
  });

  const menuContainerRef = useRef<HTMLDivElement>(null);
  const navDepthRef = useRef(0);
  const navMaxRef = useRef(0);

  // Track Tauri window state
  useEffect(() => {
    let unlisten: (() => void) | undefined;
    const init = async () => {
      if (typeof window !== "undefined" && "__TAURI_INTERNALS__" in window) {
        setIsTauri(true);
        try {
          const { getCurrentWindow } = await import("@tauri-apps/api/window");
          const win = getCurrentWindow();
          setIsMaximized(await win.isMaximized());
          unlisten = await win.onResized(async () => {
            try {
              setIsMaximized(await win.isMaximized());
            } catch {
              // Ignore resize polling errors
            }
          });
        } catch {
          // Ignore non-window contexts
        }
      }
    };
    void init();
    return () => {
      if (unlisten) unlisten();
    };
  }, []);

  // Apply persisted zoom level
  useEffect(() => {
    if (typeof document !== "undefined") {
      (document.documentElement.style as CSSStyleDeclaration & { zoom?: string }).zoom =
        zoomPct === 100 ? "" : `${zoomPct}%`;
      try {
        localStorage.setItem(ZOOM_STORAGE_KEY, String(zoomPct));
      } catch {
        // Ignore storage quota errors
      }
    }
  }, [zoomPct]);

  // Track navigation capability lightly via popstate/history
  useEffect(() => {
    const origPush = window.history.pushState.bind(window.history);
    const updateFlags = () => {
      setCanGoBack(window.history.length > 1 && navDepthRef.current > 0);
      setCanGoForward(navDepthRef.current < navMaxRef.current);
    };
    window.history.pushState = function (...args) {
      origPush(...args);
      navDepthRef.current += 1;
      navMaxRef.current = navDepthRef.current;
      updateFlags();
    };
    const onPop = () => {
      setCanGoBack(window.history.length > 1);
      setCanGoForward(navDepthRef.current < navMaxRef.current);
    };
    window.addEventListener("popstate", onPop);
    return () => {
      window.history.pushState = origPush;
      window.removeEventListener("popstate", onPop);
    };
  }, []);

  // Listen for About / Docs triggers from other components
  useEffect(() => {
    const onOpenAbout = () => setAboutOpen(true);
    const onOpenDocs = () => setDocsOpen(true);
    window.addEventListener("orion:open-about", onOpenAbout);
    window.addEventListener("orion:open-docs", onOpenDocs);
    return () => {
      window.removeEventListener("orion:open-about", onOpenAbout);
      window.removeEventListener("orion:open-docs", onOpenDocs);
    };
  }, []);

  // Close menus on outside click or Escape
  useEffect(() => {
    if (!openMenu) return;
    const onDown = (e: MouseEvent) => {
      if (menuContainerRef.current && !menuContainerRef.current.contains(e.target as Node)) {
        setOpenMenu(null);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setOpenMenu(null);
      } else if (e.key === "ArrowRight") {
        const order: MenuId[] = ["file", "edit", "view", "help"];
        setOpenMenu(order[(order.indexOf(openMenu) + 1) % order.length]);
      } else if (e.key === "ArrowLeft") {
        const order: MenuId[] = ["file", "edit", "view", "help"];
        setOpenMenu(order[(order.indexOf(openMenu) - 1 + order.length) % order.length]);
      }
    };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [openMenu]);

  const navigateRoute = useCallback((target: string) => {
    window.history.pushState({}, "", target);
    window.dispatchEvent(new PopStateEvent("popstate"));
  }, []);

  const handleClose = useCallback(async () => {
    try {
      if (typeof window !== "undefined" && "__TAURI_INTERNALS__" in window) {
        const { getCurrentWindow } = await import("@tauri-apps/api/window");
        await getCurrentWindow().close();
        return;
      }
      window.close();
    } catch (err) {
      console.error("Failed to close window:", err);
    }
  }, []);

  const handleMinimize = async () => {
    try {
      if (typeof window !== "undefined" && "__TAURI_INTERNALS__" in window) {
        const { getCurrentWindow } = await import("@tauri-apps/api/window");
        await getCurrentWindow().minimize();
      }
    } catch (err) {
      console.error("Failed to minimize window:", err);
    }
  };

  const handleToggleMaximize = async () => {
    try {
      if (typeof window !== "undefined" && "__TAURI_INTERNALS__" in window) {
        const { getCurrentWindow } = await import("@tauri-apps/api/window");
        const win = getCurrentWindow();
        await win.toggleMaximize();
        setIsMaximized(await win.isMaximized());
      }
    } catch (err) {
      console.error("Failed to toggle maximize:", err);
    }
  };

  const runEditCommand = async (cmd: "undo" | "redo" | "cut" | "copy" | "paste" | "selectAll") => {
    const active = document.activeElement;
    if (cmd === "copy") {
      const sel = window.getSelection()?.toString() || "";
      if (sel && navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(sel).catch(() => {});
        return;
      }
    }
    if (
      cmd === "paste" &&
      (active instanceof HTMLInputElement || active instanceof HTMLTextAreaElement) &&
      navigator.clipboard?.readText
    ) {
      try {
        const clip = await navigator.clipboard.readText();
        const start = active.selectionStart ?? active.value.length;
        const end = active.selectionEnd ?? active.value.length;
        const nextVal = active.value.slice(0, start) + clip + active.value.slice(end);
        const proto =
          active instanceof HTMLTextAreaElement
            ? window.HTMLTextAreaElement.prototype
            : window.HTMLInputElement.prototype;
        const setter = Object.getOwnPropertyDescriptor(proto, "value")?.set;
        setter?.call(active, nextVal);
        active.dispatchEvent(new Event("input", { bubbles: true }));
        return;
      } catch {
        // Fallback to execCommand
      }
    }
    if (cmd === "selectAll" && (active instanceof HTMLInputElement || active instanceof HTMLTextAreaElement)) {
      active.select();
      return;
    }
    try {
      document.execCommand(cmd);
    } catch {
      // Unsupported by active element
    }
  };

  const menus: Record<MenuId, MenuItemSpec[]> = {
    file: [
      {
        id: "new-task",
        label: "New Task",
        shortcut: "Ctrl+N",
        action: () => {
          navigateRoute("/");
          window.dispatchEvent(new CustomEvent("orion:new-task"));
        },
      },
      {
        id: "open-repo",
        label: "Open Repository",
        action: () => navigateRoute("/repositories"),
      },
      {
        id: "open-settings",
        label: "Open Settings",
        shortcut: "Ctrl+,",
        dividerBefore: true,
        action: () => onOpenSettings("general"),
      },
      {
        id: "exit",
        label: "Exit ORION",
        shortcut: "Alt+F4",
        dividerBefore: true,
        danger: true,
        action: handleClose,
      },
    ],
    edit: [
      { id: "undo", label: "Undo", shortcut: "Ctrl+Z", action: () => runEditCommand("undo") },
      { id: "redo", label: "Redo", shortcut: "Ctrl+Y", action: () => runEditCommand("redo") },
      { id: "cut", label: "Cut", shortcut: "Ctrl+X", dividerBefore: true, action: () => runEditCommand("cut") },
      { id: "copy", label: "Copy", shortcut: "Ctrl+C", action: () => runEditCommand("copy") },
      { id: "paste", label: "Paste", shortcut: "Ctrl+V", action: () => runEditCommand("paste") },
      {
        id: "select-all",
        label: "Select All",
        shortcut: "Ctrl+A",
        dividerBefore: true,
        action: () => runEditCommand("selectAll"),
      },
    ],
    view: [
      {
        id: "toggle-sidebar",
        label: "Toggle Sidebar",
        shortcut: "Ctrl+B",
        action: () => window.dispatchEvent(new CustomEvent("orion:toggle-sidebar")),
      },
      {
        id: "chat-mode",
        label: "Chat Mode",
        dividerBefore: true,
        action: () => {
          if (window.location.pathname !== "/") navigateRoute("/");
          window.dispatchEvent(new CustomEvent("orion:set-mode", { detail: { mode: "chat" } }));
        },
      },
      {
        id: "work-mode",
        label: "Work Mode",
        action: () => {
          if (window.location.pathname !== "/" && !window.location.pathname.startsWith("/workspace")) {
            navigateRoute("/");
          }
          window.dispatchEvent(new CustomEvent("orion:set-mode", { detail: { mode: "work" } }));
        },
      },
      {
        id: "zoom-in",
        label: `Zoom In (${zoomPct}%)`,
        shortcut: "Ctrl++",
        dividerBefore: true,
        action: () => setZoomPct((z) => Math.min(140, z + 10)),
      },
      {
        id: "zoom-out",
        label: "Zoom Out",
        shortcut: "Ctrl+-",
        action: () => setZoomPct((z) => Math.max(80, z - 10)),
      },
      {
        id: "zoom-reset",
        label: "Reset Zoom (100%)",
        shortcut: "Ctrl+0",
        action: () => setZoomPct(100),
      },
    ],
    help: [
      {
        id: "docs",
        label: "Documentation & Workflow Guide",
        action: () => setDocsOpen(true),
      },
      {
        id: "shortcuts",
        label: "Keyboard Shortcuts",
        action: () => onOpenSettings("shortcuts"),
      },
      {
        id: "diagnostics",
        label: "Connection Diagnostics",
        dividerBefore: true,
        action: () => {
          onRefreshStatus();
          onOpenConnectionModal();
        },
      },
      {
        id: "about",
        label: "About ORION",
        dividerBefore: true,
        action: () => setAboutOpen(true),
      },
    ],
  };

  return (
    <>
      <header
        className="flex h-[42px] w-full shrink-0 items-center justify-between border-b select-none text-[12.5px] z-50"
        style={{
          backgroundColor: "var(--orion-rail)",
          borderColor: "var(--orion-border)",
          color: "var(--orion-text-secondary)",
        }}
      >
        {/* Left: Sidebar Toggle, History Navigation, Application Menu Bar */}
        <div ref={menuContainerRef} className="flex h-full items-center gap-0.5 pl-2">
          <button
            type="button"
            onClick={() => window.dispatchEvent(new CustomEvent("orion:toggle-sidebar"))}
            className="flex h-7 w-7 items-center justify-center rounded-md transition hover:bg-[var(--orion-surface-hover)] hover:text-[var(--orion-text)] cursor-pointer focus:outline-none focus-visible:ring-1"
            title="Toggle Sidebar (Ctrl+B)"
            aria-label="Toggle Sidebar"
          >
            <PanelLeft className="h-4 w-4" strokeWidth={1.75} />
          </button>

          <button
            type="button"
            disabled={!canGoBack}
            onClick={() => {
              if (navDepthRef.current > 0) navDepthRef.current -= 1;
              window.history.back();
            }}
            className="flex h-7 w-7 items-center justify-center rounded-md transition hover:bg-[var(--orion-surface-hover)] hover:text-[var(--orion-text)] disabled:opacity-35 disabled:pointer-events-none cursor-pointer focus:outline-none focus-visible:ring-1"
            title="Back"
            aria-label="Navigate Back"
          >
            <ArrowLeft className="h-3.5 w-3.5" strokeWidth={1.75} />
          </button>

          <button
            type="button"
            disabled={!canGoForward}
            onClick={() => {
              if (navDepthRef.current < navMaxRef.current) navDepthRef.current += 1;
              window.history.forward();
            }}
            className="flex h-7 w-7 items-center justify-center rounded-md transition hover:bg-[var(--orion-surface-hover)] hover:text-[var(--orion-text)] disabled:opacity-35 disabled:pointer-events-none cursor-pointer focus:outline-none focus-visible:ring-1"
            title="Forward"
            aria-label="Navigate Forward"
          >
            <ArrowRight className="h-3.5 w-3.5" strokeWidth={1.75} />
          </button>

          <div className="mx-1 h-3.5 w-px" style={{ backgroundColor: "var(--orion-border)" }} />

          <div role="menubar" aria-label="Application Menu" className="flex items-center gap-0.5">
            {(["file", "edit", "view", "help"] as MenuId[]).map((mId) => {
              const label = mId.charAt(0).toUpperCase() + mId.slice(1);
              const isOpen = openMenu === mId;
              return (
                <div key={mId} className="relative">
                  <button
                    type="button"
                    role="menuitem"
                    aria-haspopup="menu"
                    aria-expanded={isOpen}
                    onClick={() => setOpenMenu(isOpen ? null : mId)}
                    onMouseEnter={() => {
                      if (openMenu && openMenu !== mId) setOpenMenu(mId);
                    }}
                    className="rounded-md px-2.5 py-1 text-[12px] font-medium transition cursor-pointer focus:outline-none focus-visible:ring-1"
                    style={{
                      backgroundColor: isOpen ? "var(--orion-surface-hover)" : "transparent",
                      color: isOpen ? "var(--orion-text)" : "var(--orion-text-secondary)",
                    }}
                  >
                    {label}
                  </button>

                  {isOpen && (
                    <div
                      role="menu"
                      className="absolute left-0 top-full mt-1 min-w-[220px] rounded-xl border py-1.5 shadow-xl z-50"
                      style={{
                        backgroundColor: "var(--orion-surface)",
                        borderColor: "var(--orion-border)",
                        color: "var(--orion-text)",
                      }}
                    >
                      {menus[mId].map((item) => (
                        <React.Fragment key={item.id}>
                          {item.dividerBefore && (
                            <div
                              className="my-1 h-px"
                              style={{ backgroundColor: "var(--orion-border)" }}
                            />
                          )}
                          <button
                            type="button"
                            role="menuitem"
                            onClick={() => {
                              setOpenMenu(null);
                              void item.action();
                            }}
                            className="flex w-full items-center justify-between px-3 py-1.5 text-left text-[12.5px] transition hover:bg-[var(--orion-surface-hover)] cursor-pointer"
                            style={{
                              color: item.danger ? "#D96B6B" : "var(--orion-text)",
                            }}
                          >
                            <span>{item.label}</span>
                            {item.shortcut && (
                              <span
                                className="ml-4 text-[11px]"
                                style={{ color: "var(--orion-text-secondary)" }}
                              >
                                {item.shortcut}
                              </span>
                            )}
                          </button>
                        </React.Fragment>
                      ))}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>

        {/* Center: Clean Draggable Window Region */}
        <div
          data-tauri-drag-region
          onDoubleClick={handleToggleMaximize}
          className="flex h-full flex-1 items-center justify-center px-4 cursor-default"
        >
          {activeWorkspaceName && (
            <span
              data-tauri-drag-region
              className="pointer-events-none truncate max-w-[240px] text-[11.5px] font-medium opacity-75"
              style={{ color: "var(--orion-text-secondary)" }}
            >
              {activeWorkspaceName}
            </span>
          )}
        </div>

        {/* Right: Actionable Disconnect Alert (only when disconnected) + Window Controls */}
        <div className="flex h-full items-center">
          {!backendReachable && (
            <button
              type="button"
              onClick={onOpenConnectionModal}
              className="mr-2 flex items-center gap-1.5 rounded-md border border-[#D96B6B]/40 bg-[#D96B6B]/10 px-2 py-0.5 text-[11px] font-medium text-[#D96B6B] hover:bg-[#D96B6B]/20 transition cursor-pointer"
              title={`Cannot reach ORION API at ${backendUrl}. Click to open Connection Diagnostics.`}
            >
              <AlertTriangle className="h-3 w-3" />
              <span>API Disconnected</span>
            </button>
          )}

          {isTauri && (
            <div className="flex h-full items-center">
              <button
                type="button"
                onClick={handleMinimize}
                className="flex h-full w-11 items-center justify-center transition hover:bg-[var(--orion-surface-hover)] hover:text-[var(--orion-text)] cursor-pointer"
                title="Minimize"
                aria-label="Minimize window"
              >
                <Minus className="h-3.5 w-3.5" />
              </button>
              <button
                type="button"
                onClick={handleToggleMaximize}
                className="flex h-full w-11 items-center justify-center transition hover:bg-[var(--orion-surface-hover)] hover:text-[var(--orion-text)] cursor-pointer"
                title={isMaximized ? "Restore" : "Maximize"}
                aria-label={isMaximized ? "Restore window" : "Maximize window"}
              >
                {isMaximized ? <Copy className="h-3 w-3" /> : <Square className="h-3 w-3" />}
              </button>
              <button
                type="button"
                onClick={handleClose}
                className="flex h-full w-11 items-center justify-center transition hover:bg-[#E81123] hover:text-white cursor-pointer"
                title="Close"
                aria-label="Close window"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
          )}
        </div>
      </header>

      {/* About ORION Dialog */}
      {aboutOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4"
          onClick={() => setAboutOpen(false)}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-label="About ORION"
            onClick={(e) => e.stopPropagation()}
            className="w-full max-w-md rounded-2xl border p-6 shadow-2xl space-y-4"
            style={{
              backgroundColor: "var(--orion-surface)",
              borderColor: "var(--orion-border)",
              color: "var(--orion-text)",
            }}
          >
            <div className="flex items-center justify-between">
              <h2 className="text-[16px] font-semibold">About ORION Desktop</h2>
              <button
                type="button"
                onClick={() => setAboutOpen(false)}
                className="rounded-md p-1 hover:bg-[var(--orion-surface-hover)] cursor-pointer"
                aria-label="Close About dialog"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <p className="text-[13px] leading-relaxed" style={{ color: "var(--orion-text-secondary)" }}>
              ORION is an autonomous GitHub repository intelligence, security monitoring, and controlled engineering platform.
            </p>
            <div
              className="rounded-xl border p-3.5 text-[12.5px] space-y-1.5"
              style={{
                backgroundColor: "var(--orion-bg)",
                borderColor: "var(--orion-border)",
              }}
            >
              <div className="flex justify-between">
                <span style={{ color: "var(--orion-text-secondary)" }}>Application Version</span>
                <span className="font-mono">0.3.0 (Desktop 0.1.0)</span>
              </div>
              <div className="flex justify-between">
                <span style={{ color: "var(--orion-text-secondary)" }}>Backend Target</span>
                <span className="font-mono truncate max-w-[210px]">{backendUrl} ({isLocalBackend ? "Local" : "Cloud"})</span>
              </div>
              <div className="flex justify-between">
                <span style={{ color: "var(--orion-text-secondary)" }}>Docker Sandbox</span>
                <span>{dockerAvailable ? "Available" : "Unavailable"}</span>
              </div>
            </div>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => {
                  setAboutOpen(false);
                  onOpenConnectionModal();
                }}
                className="rounded-lg border px-3 py-1.5 text-[12.5px] font-medium hover:bg-[var(--orion-surface-hover)] cursor-pointer"
                style={{ borderColor: "var(--orion-border)" }}
              >
                Connection Diagnostics
              </button>
              <button
                type="button"
                onClick={() => setAboutOpen(false)}
                className="rounded-lg px-3.5 py-1.5 text-[12.5px] font-medium cursor-pointer"
                style={{
                  backgroundColor: "var(--orion-accent)",
                  color: "var(--orion-accent-foreground)",
                }}
              >
                Close
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Documentation & Quick Reference Modal */}
      {docsOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4"
          onClick={() => setDocsOpen(false)}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-label="ORION Documentation"
            onClick={(e) => e.stopPropagation()}
            className="w-full max-w-lg rounded-2xl border p-6 shadow-2xl space-y-4"
            style={{
              backgroundColor: "var(--orion-surface)",
              borderColor: "var(--orion-border)",
              color: "var(--orion-text)",
            }}
          >
            <div className="flex items-center justify-between">
              <h2 className="text-[16px] font-semibold">ORION Workflow Guide</h2>
              <button
                type="button"
                onClick={() => setDocsOpen(false)}
                className="rounded-md p-1 hover:bg-[var(--orion-surface-hover)] cursor-pointer"
                aria-label="Close Documentation dialog"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <ul className="space-y-2.5 text-[13px] leading-relaxed" style={{ color: "var(--orion-text-secondary)" }}>
              <li>
                <strong style={{ color: "var(--orion-text)" }}>Chat Mode:</strong> Interactive repository Q&amp;A, read-only source inspection via GitHub installation tokens, and architecture exploration.
              </li>
              <li>
                <strong style={{ color: "var(--orion-text)" }}>Work Mode:</strong> Autonomous coding workspace with file explorer, inline editor, git diffs, and isolated sandbox execution.
              </li>
              <li>
                <strong style={{ color: "var(--orion-text)" }}>Security &amp; CI Monitor:</strong> Event-driven vulnerability scanning (SAST/SCA/Secrets), automated failure repair, and approval-gated Draft PRs.
              </li>
            </ul>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => {
                  setDocsOpen(false);
                  onOpenSettings("shortcuts");
                }}
                className="rounded-lg border px-3 py-1.5 text-[12.5px] font-medium hover:bg-[var(--orion-surface-hover)] cursor-pointer"
                style={{ borderColor: "var(--orion-border)" }}
              >
                View Shortcuts
              </button>
              <button
                type="button"
                onClick={() => setDocsOpen(false)}
                className="rounded-lg px-3.5 py-1.5 text-[12.5px] font-medium cursor-pointer"
                style={{
                  backgroundColor: "var(--orion-accent)",
                  color: "var(--orion-accent-foreground)",
                }}
              >
                Got it
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
