import { useState, useEffect } from "react";
import { parseDesktopRoute, DesktopRoute } from "./router";
import { DesktopHeader } from "./components/DesktopHeader";
import { BackendConnectionModal } from "./components/BackendConnectionModal";
import { Box, ShieldCheck, Terminal, Cpu, CheckCircle } from "lucide-react";

export function App() {
  const [currentRoute, setCurrentRoute] = useState<DesktopRoute>(() =>
    parseDesktopRoute(window.location.pathname + window.location.search)
  );
  const [backendUrl, setBackendUrl] = useState("http://127.0.0.1:8000");
  const [dockerAvailable, setDockerAvailable] = useState(false);
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [useLocalSandbox, setUseLocalSandbox] = useState(false);

  const refreshStatus = async () => {
    try {
      // Check if Tauri is present
      if (typeof window !== "undefined" && "__TAURI_INTERNALS__" in window) {
        const { invoke } = await import("@tauri-apps/api/core");
        const status = await invoke<{ docker_available: boolean }>("check_local_runtime_status");
        setDockerAvailable(status.docker_available);
        const profile = await invoke<{ url: string }>("get_backend_target");
        setBackendUrl(profile.url);
      } else {
        // Fallback probe in webview
        setDockerAvailable(false);
      }
    } catch {
      setDockerAvailable(false);
    }
  };

  useEffect(() => {
    refreshStatus();
    const handlePopState = () => {
      setCurrentRoute(parseDesktopRoute(window.location.pathname + window.location.search));
    };
    window.addEventListener("popstate", handlePopState);
    return () => window.removeEventListener("popstate", handlePopState);
  }, []);

  const handleSaveBackend = async (newUrl: string) => {
    if (typeof window !== "undefined" && "__TAURI_INTERNALS__" in window) {
      const { invoke } = await import("@tauri-apps/api/core");
      await invoke("set_backend_target", { url: newUrl });
    }
    setBackendUrl(newUrl);
  };

  const isLocalBackend = backendUrl.includes("127.0.0.1") || backendUrl.includes("localhost");

  return (
    <div className="flex h-screen w-screen flex-col bg-[#0D0D0D] text-[#ECECEC] overflow-hidden">
      <DesktopHeader
        backendUrl={backendUrl}
        isLocalBackend={isLocalBackend}
        dockerAvailable={dockerAvailable}
        onOpenSettings={() => setIsModalOpen(true)}
        onRefreshStatus={refreshStatus}
      />

      <main className="flex-1 overflow-auto p-6">
        <div className="max-w-4xl mx-auto space-y-6">
          <div className="flex items-center justify-between border-b border-[#222] pb-4">
            <div>
              <h1 className="text-xl font-bold text-white flex items-center gap-2">
                <span>ORION Desktop Command Center</span>
                <span className="rounded bg-[#10A37F]/10 border border-[#10A37F]/30 px-2 py-0.5 text-xs text-[#10A37F]">
                  Tauri 2 Native
                </span>
              </h1>
              <p className="text-xs text-[#888] mt-1">
                Connected Hybrid Desktop Client — Zero-Prerequisite Runtime & Local Sandbox Isolation
              </p>
            </div>

            {/* Sandbox Execution Selector */}
            <div className="flex items-center gap-2 rounded-lg border border-[#2D2D2D] bg-[#161616] p-1.5 text-xs">
              <span className="text-[#888] text-[11px] px-1">Runner:</span>
              <button
                onClick={() => setUseLocalSandbox(false)}
                className={`rounded px-2.5 py-1 transition-colors ${
                  !useLocalSandbox
                    ? "bg-[#10A37F] text-white font-medium"
                    : "text-[#888] hover:text-white"
                }`}
              >
                Hosted Workers
              </button>
              <button
                onClick={() => dockerAvailable && setUseLocalSandbox(true)}
                disabled={!dockerAvailable}
                className={`flex items-center gap-1 rounded px-2.5 py-1 transition-colors ${
                  useLocalSandbox
                    ? "bg-[#38BDF8] text-white font-medium"
                    : dockerAvailable
                    ? "text-[#888] hover:text-white"
                    : "text-[#555] cursor-not-allowed"
                }`}
                title={dockerAvailable ? "Execute in local Docker container" : "Docker Desktop required"}
              >
                <Box className="h-3 w-3" />
                <span>Local Sandbox</span>
              </button>
            </div>
          </div>

          {/* Runtime Status Cards */}
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            <div className="rounded-xl border border-[#262626] bg-[#141414] p-4 space-y-2">
              <div className="flex items-center gap-2 text-xs font-semibold text-white">
                <ShieldCheck className="h-4 w-4 text-[#10A37F]" />
                <span>Backend Platform</span>
              </div>
              <div className="text-sm font-bold text-white">{isLocalBackend ? "Local Development" : "Cloud Hosted"}</div>
              <div className="text-[11px] font-mono text-[#888] truncate">{backendUrl}</div>
            </div>

            <div className="rounded-xl border border-[#262626] bg-[#141414] p-4 space-y-2">
              <div className="flex items-center gap-2 text-xs font-semibold text-white">
                <Cpu className="h-4 w-4 text-[#38BDF8]" />
                <span>Local Container Engine</span>
              </div>
              <div className="text-sm font-bold text-white">
                {dockerAvailable ? "Docker Desktop Active" : "Daemon Stopped"}
              </div>
              <div className="text-[11px] text-[#888]">
                {dockerAvailable
                  ? "Containers isolated via --net=none and memory bounds"
                  : "Fail-closed safety gate: host execution blocked"}
              </div>
            </div>

            <div className="rounded-xl border border-[#262626] bg-[#141414] p-4 space-y-2">
              <div className="flex items-center gap-2 text-xs font-semibold text-white">
                <Terminal className="h-4 w-4 text-[#C084FC]" />
                <span>Active Route</span>
              </div>
              <div className="text-sm font-bold text-white uppercase">{currentRoute.name}</div>
              <div className="text-[11px] font-mono text-[#888]">
                Session: {currentRoute.sessionId || "None"}
              </div>
            </div>
          </div>

          {/* Quick Actions */}
          <div className="rounded-xl border border-[#222] bg-[#131313] p-4 space-y-3">
            <div className="text-xs font-semibold text-white flex items-center gap-2">
              <CheckCircle className="h-3.5 w-3.5 text-[#10A37F]" />
              <span>Hybrid Platform Guarantees</span>
            </div>
            <ul className="text-xs text-[#999] space-y-1.5 list-disc list-inside">
              <li>Zero Python / Node prerequisite required for this desktop client.</li>
              <li>Hosted Celery workers manage continuous 24/7 GitHub monitoring even when this desktop app is closed.</li>
              <li>Untrusted repository commands execute in hardened Docker containers or fail closed safely.</li>
            </ul>
          </div>
        </div>
      </main>

      <BackendConnectionModal
        isOpen={isModalOpen}
        currentUrl={backendUrl}
        onClose={() => setIsModalOpen(false)}
        onSave={handleSaveBackend}
      />
    </div>
  );
}
