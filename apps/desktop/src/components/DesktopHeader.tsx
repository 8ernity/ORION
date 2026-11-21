import { useState } from "react";
import { Shield, Server, Box, RefreshCw, ExternalLink, Settings } from "lucide-react";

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

  const handleRefresh = async () => {
    setIsRefreshing(true);
    await onRefreshStatus();
    setTimeout(() => setIsRefreshing(false), 500);
  };

  return (
    <header
      data-tauri-drag-region
      className="flex h-11 w-full items-center justify-between border-b border-[#262626] bg-[#121212] px-3 select-none text-xs"
    >
      {/* Brand & Connection Profile Badge */}
      <div className="flex items-center gap-3">
        <div className="flex items-center gap-1.5 font-bold text-white tracking-wide">
          <Shield className="h-4 w-4 text-[#10A37F]" />
          <span>ORION</span>
          <span className="rounded bg-[#202020] px-1.5 py-0.5 text-[10px] font-medium text-[#10A37F] border border-[#333]">
            DESKTOP
          </span>
        </div>

        <div className="h-4 w-[1px] bg-[#2A2A2A]" />

        {/* Backend Endpoint Indicator */}
        <div className="flex items-center gap-1.5 rounded-full bg-[#1A1A1A] px-2.5 py-1 text-[11px] border border-[#2D2D2D]">
          <span className={`h-2 w-2 rounded-full ${isLocalBackend ? "bg-[#10A37F]" : "bg-[#38BDF8]"}`} />
          <Server className="h-3 w-3 text-[#888]" />
          <span className="font-mono text-[#D4D4D4] max-w-[180px] truncate">{backendUrl}</span>
          <span className="text-[10px] text-[#777]">({isLocalBackend ? "Local" : "Cloud"})</span>
        </div>

        {/* Local Docker Sandbox Indicator */}
        <div
          className={`flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[11px] border ${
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
          <span>{dockerAvailable ? "Local Sandbox: Active" : "Docker Unavailable"}</span>
        </div>
      </div>

      {/* Actions */}
      <div className="flex items-center gap-1">
        <button
          onClick={handleRefresh}
          className="p-1.5 text-[#888] hover:text-white rounded hover:bg-[#222] transition-colors"
          title="Refresh connection & sandbox status"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${isRefreshing ? "animate-spin text-[#10A37F]" : ""}`} />
        </button>
        <button
          onClick={onOpenSettings}
          className="flex items-center gap-1.5 rounded px-2 py-1 text-[#AAA] hover:text-white hover:bg-[#222] transition-colors"
        >
          <Settings className="h-3.5 w-3.5" />
          <span>Connection</span>
        </button>
        <a
          href={backendUrl.includes("8001") ? "http://localhost:3001" : "http://localhost:3000"}
          target="_blank"
          rel="noreferrer"
          className="flex items-center gap-1 rounded px-2 py-1 text-[#888] hover:text-[#58A6FF] hover:bg-[#222] transition-colors"
          title="Open web platform in browser"
        >
          <ExternalLink className="h-3.5 w-3.5" />
          <span>Open Web</span>
        </a>
      </div>
    </header>
  );
}
