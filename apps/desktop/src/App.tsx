import { useState, useEffect, Suspense } from "react";
import { parseDesktopRoute, DesktopRoute } from "./router";
import { DesktopHeader } from "./components/DesktopHeader";
import { BackendConnectionModal } from "./components/BackendConnectionModal";
import { AuthProvider } from "@web/components/auth/AuthProvider";
import { AuthGate } from "@web/components/auth/AuthGate";
import OrionHomePage from "@web/app/page";
import WorkspaceDefaultPage from "@web/app/workspace/page";
import RepositoriesPage from "@web/app/repositories/page";
import SecurityPage from "@web/app/security/page";
import CIMonitorPage from "@web/app/ci-monitor/page";
import PullRequestsPage from "@web/app/pull-requests/page";
import IntegrationsPage from "@web/app/integrations/page";
import MissionControlPage from "@web/app/mission-control/page";

function renderRouteContent(route: DesktopRoute) {
  switch (route.name) {
    case "workspace":
      return <WorkspaceDefaultPage />;
    case "repositories":
      return <RepositoriesPage />;
    case "security":
      return <SecurityPage />;
    case "ci-monitor":
      return <CIMonitorPage />;
    case "pull-requests":
      return <PullRequestsPage />;
    case "integrations":
      return <IntegrationsPage />;
    case "mission-control":
      return <MissionControlPage />;
    case "dashboard":
    default:
      return <OrionHomePage />;
  }
}

export function App() {
  const [currentRoute, setCurrentRoute] = useState<DesktopRoute>(() =>
    parseDesktopRoute(window.location.pathname + window.location.search)
  );
  const [backendUrl, setBackendUrl] = useState(() => {
    if (typeof window !== "undefined") {
      const cached = localStorage.getItem("orion_active_api_url");
      if (cached && !cached.includes("8001")) return cached;
    }
    return "http://127.0.0.1:8000";
  });
  const [dockerAvailable, setDockerAvailable] = useState(false);
  const [isModalOpen, setIsModalOpen] = useState(false);

  const refreshStatus = async () => {
    try {
      if (typeof window !== "undefined" && "__TAURI_INTERNALS__" in window) {
        const { invoke } = await import("@tauri-apps/api/core");
        const status = await invoke<{ docker_available: boolean }>("check_local_runtime_status");
        setDockerAvailable(status.docker_available);
        const profile = await invoke<{ url: string }>("get_backend_target");
        if (profile?.url) {
          setBackendUrl(profile.url);
          localStorage.setItem("orion_active_api_url", profile.url);
        }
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
    const handleOpenSettings = () => setIsModalOpen(true);
    const handleKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key === ",") {
        e.preventDefault();
        setIsModalOpen(true);
      }
    };

    window.addEventListener("popstate", handlePopState);
    window.addEventListener("orion:open-connection-settings", handleOpenSettings);
    window.addEventListener("keydown", handleKeyDown);

    return () => {
      window.removeEventListener("popstate", handlePopState);
      window.removeEventListener("orion:open-connection-settings", handleOpenSettings);
      window.removeEventListener("keydown", handleKeyDown);
    };
  }, []);

  const handleSaveBackend = async (newUrl: string) => {
    if (typeof window !== "undefined" && "__TAURI_INTERNALS__" in window) {
      const { invoke } = await import("@tauri-apps/api/core");
      await invoke("set_backend_target", { url: newUrl });
    }
    setBackendUrl(newUrl);
    localStorage.setItem("orion_active_api_url", newUrl);
  };

  return (
    <div className="flex h-screen w-screen flex-col bg-[#171717] text-[#ECECEC] overflow-hidden select-none">
      <DesktopHeader
        backendUrl={backendUrl}
        isLocalBackend={backendUrl.includes("8001") || backendUrl.includes("localhost") || backendUrl.includes("127.0.0.1")}
        dockerAvailable={dockerAvailable}
        onOpenSettings={() => setIsModalOpen(true)}
        onRefreshStatus={refreshStatus}
      />
      <div className="flex-1 min-h-0 overflow-hidden relative">
        <AuthProvider>
          <AuthGate>
            <Suspense fallback={<div className="flex-1 bg-[#171717]" />}>
              {renderRouteContent(currentRoute)}
            </Suspense>
          </AuthGate>
        </AuthProvider>
      </div>

      <BackendConnectionModal
        isOpen={isModalOpen}
        currentUrl={backendUrl}
        onClose={() => setIsModalOpen(false)}
        onSave={handleSaveBackend}
      />
    </div>
  );
}
