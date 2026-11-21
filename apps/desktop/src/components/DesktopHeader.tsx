import { useState, useEffect } from "react";
import {
  Shield,
  Server,
  Box,
  RefreshCw,
  ExternalLink,
  Settings,
  Minus,
  Square,
  Copy,
  X,
} from "lucide-react";

interface DesktopHeaderProps {
  backendUrl: string;
  isLocalBackend: boolean;
  dockerAvailable: boolean;
  onOpenSettings: () => void;
  onRefreshStatus: () => void;
}

export function DesktopHeader({
  backendUrl,
  isLocalBackend,
  dockerAvailable,
  onOpenSettings,
  onRefreshStatus,
}: DesktopHeaderProps) {
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [isMaximized, setIsMaximized] = useState(false);
  const [isTauri, setIsTauri] = useState(false);

  useEffect(() => {
    let unlisten: (() => void) | undefined;

    const initTauriWindow = async () => {
      if (typeof window !== "undefined" && "__TAURI_INTERNALS__" in window) {
        setIsTauri(true);
        try {
          const { getCurrentWindow } = await import("@tauri-apps/api/window");
          const appWindow = getCurrentWindow();
          setIsMaximized(await appWindow.isMaximized());
          unlisten = await appWindow.onResized(async () => {
            try {
              setIsMaximized(await appWindow.isMaximized());
            } catch {
              // Ignore resize polling error
            }
          });
        } catch (err) {
          console.warn("Could not attach window resize listener:", err);
        }
      }
    };

    initTauriWindow();

    return () => {
      if (unlisten) unlisten();
    };
  }, []);

  const handleRefresh = async (e: React.MouseEvent) => {
    e.stopPropagation();
    setIsRefreshing(true);
    await onRefreshStatus();
    setTimeout(() => setIsRefreshing(false), 500);
  };

  const handleMinimize = async (e: React.MouseEvent) => {
    e.stopPropagation();
    try {
      if (typeof window !== "undefined" && "__TAURI_INTERNALS__" in window) {
        const { getCurrentWindow } = await import("@tauri-apps/api/window");
        await getCurrentWindow().minimize();
      }
    } catch (err) {
      console.error("Failed to minimize window:", err);
    }
  };

  const handleToggleMaximize = async (e: React.MouseEvent) => {
    e.stopPropagation();
    try {
      if (typeof window !== "undefined" && "__TAURI_INTERNALS__" in window) {
        const { getCurrentWindow } = await import("@tauri-apps/api/window");
        await getCurrentWindow().toggleMaximize();
        setIsMaximized(await getCurrentWindow().isMaximized());
      }
    } catch (err) {
      console.error("Failed to toggle maximize:", err);
    }
  };

  const handleClose = async (e: React.MouseEvent) => {
    e.stopPropagation();
    try {
      if (typeof window !== "undefined" && "__TAURI_INTERNALS__" in window) {
        const { getCurrentWindow } = await import("@tauri-apps/api/window");
        await getCurrentWindow().close();
      }
    } catch (err) {
      console.error("Failed to close window:", err);
    }
  };

  return (
    <header
      data-tauri-drag-region
      className="flex h-10 w-full items-center justify-between border-b border-[#262626] bg-[#121212] select-none text-xs shrink-0 z-50"
    >
      {/* Brand & Connection Profile Badge (Left) */}
      <div className="flex items-center gap-3 pl-3" data-tauri-drag-region>
        <div className="flex items-center gap-1.5 font-bold text-white tracking-wide" data-tauri-drag-region>
          <Shield className="h-4 w-4 text-[#10A37F]" />
          <span>ORION</span>
          <span className="rounded bg-[#202020] px-1.5 py-0.5 text-[10px] font-medium text-[#10A37F] border border-[#333]">
            DESKTOP
          </span>
        </div>

        <div className="h-4 w-[1px] bg-[#2A2A2A]" />

        {/* Backend Endpoint Indicator */}
        <div className="flex items-center gap-1.5 rounded-full bg-[#1A1A1A] px-2.5 py-0.5 text-[11px] border border-[#2D2D2D]">
          <span className={`h-2 w-2 rounded-full ${isLocalBackend ? "bg-[#10A37F]" : "bg-[#38BDF8]"}`} />
          <Server className="h-3 w-3 text-[#888]" />
          <span className="font-mono text-[#D4D4D4] max-w-[160px] truncate">{backendUrl}</span>
          <span className="text-[10px] text-[#777]">({isLocalBackend ? "Local" : "Cloud"})</span>
        </div>

        {/* Local Docker Sandbox Indicator */}
        <div
          className={`flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-[11px] border ${
            dockerAvailable
              ? "bg-[#064E3B]/30 border-[#10B981]/40 text-[#34D399]"
              : "bg-[#450A0A]/30 border-[#EF4444]/40 text-[#FCA5A5]"
          }`}
          title={
            dockerAvailable
              ? "Local Docker Sandbox Active"
              : "Docker Desktop stopped: Local execution disabled (Fail-Closed Safety Gate active)"
          }
        >
          <Box className="h-3 w-3" />
          <span>{dockerAvailable ? "Sandbox Active" : "Docker Unavailable"}</span>
        </div>
      </div>

      {/* Middle Drag Region */}
      <div className="flex-1 h-full cursor-default" data-tauri-drag-region />

      {/* Right Actions & Custom Window Controls */}
      <div className="flex items-center h-full">
        {/* Quick Toolbar */}
        <div className="flex items-center gap-1 pr-2">
          <button
            onClick={handleRefresh}
            className="p-1.5 text-[#888] hover:text-white rounded hover:bg-[#222] transition-colors"
            title="Refresh connection & sandbox status"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${isRefreshing ? "animate-spin text-[#10A37F]" : ""}`} />
          </button>
          <button
            onClick={(e) => {
              e.stopPropagation();
              onOpenSettings();
            }}
            className="flex items-center gap-1.5 rounded px-2 py-1 text-[#AAA] hover:text-white hover:bg-[#222] transition-colors"
          >
            <Settings className="h-3.5 w-3.5" />
            <span>Connection</span>
          </button>
          <a
            href="http://localhost:3000"
            target="_blank"
            rel="noreferrer"
            onClick={(e) => e.stopPropagation()}
            className="flex items-center gap-1 rounded px-2 py-1 text-[#888] hover:text-[#58A6FF] hover:bg-[#222] transition-colors"
            title="Open web platform in browser"
          >
            <ExternalLink className="h-3.5 w-3.5" />
            <span>Open Web</span>
          </a>
        </div>

        {/* Native Frameless Window Controls */}
        {isTauri && (
          <div className="flex items-center h-full border-l border-[#262626]">
            <button
              onClick={handleMinimize}
              className="flex h-full w-11 items-center justify-center text-[#888] hover:bg-[#222] hover:text-white transition-colors"
              title="Minimize"
              aria-label="Minimize"
            >
              <Minus className="h-3.5 w-3.5" />
            </button>
            <button
              onClick={handleToggleMaximize}
              className="flex h-full w-11 items-center justify-center text-[#888] hover:bg-[#222] hover:text-white transition-colors"
              title={isMaximized ? "Restore" : "Maximize"}
              aria-label={isMaximized ? "Restore" : "Maximize"}
            >
              {isMaximized ? <Copy className="h-3.5 w-3.5" /> : <Square className="h-3.5 w-3.5" />}
            </button>
            <button
              onClick={handleClose}
              className="flex h-full w-11 items-center justify-center text-[#888] hover:bg-[#E81123] hover:text-white transition-colors"
              title="Close"
              aria-label="Close"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        )}
      </div>
    </header>
  );
}
