import { useState, useEffect, Suspense } from "react";
import { parseDesktopRoute, DesktopRoute } from "./router";
import { DesktopHeader } from "./components/DesktopHeader";
import { BackendConnectionModal } from "./components/BackendConnectionModal";
import { AuthProvider } from "@web/components/auth/AuthProvider";
import { AuthGate } from "@web/components/auth/AuthGate";
import { ThemeProvider } from "@web/components/theme/ThemeProvider";
import OrionHomePage from "@web/app/page";
import WorkspaceDefaultPage from "@web/app/workspace/page";
import RepositoriesPage from "@web/app/repositories/page";
import SecurityPage from "@web/app/security/page";
import CIMonitorPage from "@web/app/ci-monitor/page";
import PullRequestsPage from "@web/app/pull-requests/page";
import IntegrationsPage from "@web/app/integrations/page";
import MissionControlPage from "@web/app/mission-control/page";
import SettingsRoutePage from "@web/app/settings/page";

function renderRouteContent(route: DesktopRoute) {
  switch (route.name) {
    case "settings":
      return <SettingsRoutePage />;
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

  const navigateToSettings = (section = "general", highlight?: string) => {
    const current = window.location.pathname + window.location.search;
    if (!current.startsWith("/settings")) {
      try {
        sessionStorage.setItem("orion_last_non_settings_url", current || "/");
      } catch {
        // Ignore storage errors
      }
    }
    const params = new URLSearchParams({ section });
    if (highlight) params.set("highlight", highlight);
    const target = `/settings?${params.toString()}`;
    window.history.pushState(null, "", target);
    window.dispatchEvent(new PopStateEvent("popstate"));
  };

  useEffect(() => {
    refreshStatus();
    const handlePopState = () => {
      setCurrentRoute(parseDesktopRoute(window.location.pathname + window.location.search));
    };
    const handleOpenConnectionModal = () => setIsModalOpen(true);
    const handleOpenSettings = () => navigateToSettings("sandbox", "sandbox-limits");
    const handleKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key === ",") {
        e.preventDefault();
        navigateToSettings("general");
      }
    };

    window.addEventListener("popstate", handlePopState);
    window.addEventListener("orion:open-connection-settings", handleOpenSettings);
    window.addEventListener("orion:open-backend-modal", handleOpenConnectionModal);
    window.addEventListener("keydown", handleKeyDown);

    return () => {
      window.removeEventListener("popstate", handlePopState);
      window.removeEventListener("orion:open-connection-settings", handleOpenSettings);
      window.removeEventListener("orion:open-backend-modal", handleOpenConnectionModal);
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
    <div
      className="flex h-screen w-screen flex-col overflow-hidden select-none"
      style={{
        backgroundColor: "var(--orion-bg)",
        color: "var(--orion-text)",
      }}
    >
      <DesktopHeader
        backendUrl={backendUrl}
        isLocalBackend={backendUrl.includes("8001") || backendUrl.includes("localhost") || backendUrl.includes("127.0.0.1")}
        dockerAvailable={dockerAvailable}
        onOpenSettings={() => navigateToSettings("sandbox", "sandbox-limits")}
        onRefreshStatus={refreshStatus}
      />
      <div className="flex-1 min-h-0 overflow-hidden relative">
        <AuthProvider>
          <ThemeProvider>
            <AuthGate>
              <Suspense
                fallback={
                  <div
                    className="flex-1"
                    style={{ backgroundColor: "var(--orion-bg)" }}
                  />
                }
              >
                {renderRouteContent(currentRoute)}
              </Suspense>
            </AuthGate>
          </ThemeProvider>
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
