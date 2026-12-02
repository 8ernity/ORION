import { StrictMode } from "react";
import ReactDOM from "react-dom/client";
import { App } from "./App";
import { api } from "@web/lib/api-client";
import "./index.css";

const DEFAULT_BACKEND_URL = "http://127.0.0.1:8000";

function normalizeUrl(url: string): string {
  return url.trim().replace(/\/+$/, "");
}

async function isBackendHealthy(url: string): Promise<boolean> {
  try {
    const response = await fetch(`${normalizeUrl(url)}/health/live`, {
      signal: AbortSignal.timeout(1500),
    });
    return response.ok;
  } catch {
    return false;
  }
}

/**
 * The desktop webview can retain an `orion_active_api_url` pointing at a port that
 * no longer serves the API. Resolve and verify the target before React mounts so
 * the first authenticated request already goes to a live backend.
 */
async function resolveDesktopBackend(): Promise<void> {
  if (typeof window === "undefined" || !("__TAURI_INTERNALS__" in window)) {
    return;
  }

  let profileUrl: string | null = null;
  try {
    const { invoke } = await import("@tauri-apps/api/core");
    const profile = await invoke<{ url?: string }>("get_backend_target");
    profileUrl = profile?.url ? normalizeUrl(profile.url) : null;
  } catch {
    // Fall through to the cached and default candidates.
  }

  const cached = normalizeUrl(localStorage.getItem("orion_active_api_url") ?? "");
  const candidates = [cached, profileUrl, DEFAULT_BACKEND_URL].filter(
    (url, index, all): url is string => Boolean(url) && all.indexOf(url) === index
  );

  // Probe in parallel so a dead cached port only costs one short timeout.
  const health = await Promise.all(candidates.map(isBackendHealthy));
  const healthy = candidates.filter((_, index) => health[index]);
  if (healthy.length > 0) {
    api.baseUrl = healthy[0];
    return;
  }

  // Nothing responded. Drop the stale override so the UI reports the real target
  // instead of silently failing against a port that is no longer served.
  api.baseUrl = profileUrl ?? DEFAULT_BACKEND_URL;
}

async function bootstrap(): Promise<void> {
  await resolveDesktopBackend();
  ReactDOM.createRoot(document.getElementById("root") as HTMLElement).render(
    <StrictMode>
      <App />
    </StrictMode>
  );
}

void bootstrap();
