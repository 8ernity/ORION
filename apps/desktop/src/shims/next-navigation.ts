import { useState, useEffect, useMemo } from "react";

const LOCATION_EVENT = "orion:locationchange";
let historyPatched = false;

function ensureHistoryPatched() {
  if (historyPatched || typeof window === "undefined") return;
  historyPatched = true;
  const rawPushState = window.history.pushState.bind(window.history);
  const rawReplaceState = window.history.replaceState.bind(window.history);

  window.history.pushState = function (data: unknown, unused: string, url?: string | URL | null) {
    rawPushState(data, unused, url);
    window.dispatchEvent(new Event(LOCATION_EVENT));
  };

  window.history.replaceState = function (data: unknown, unused: string, url?: string | URL | null) {
    rawReplaceState(data, unused, url);
    window.dispatchEvent(new Event(LOCATION_EVENT));
  };
}

export function usePathname(): string {
  const [pathname, setPathname] = useState(() => (typeof window !== "undefined" ? window.location.pathname : "/"));

  useEffect(() => {
    ensureHistoryPatched();
    const syncPathname = () => {
      setPathname(window.location.pathname);
    };
    window.addEventListener("popstate", syncPathname);
    window.addEventListener(LOCATION_EVENT, syncPathname);
    return () => {
      window.removeEventListener("popstate", syncPathname);
      window.removeEventListener(LOCATION_EVENT, syncPathname);
    };
  }, []);

  return pathname;
}

export function useSearchParams(): URLSearchParams {
  const [search, setSearch] = useState(() => (typeof window !== "undefined" ? window.location.search : ""));

  useEffect(() => {
    ensureHistoryPatched();
    const syncSearch = () => {
      setSearch(window.location.search);
    };
    window.addEventListener("popstate", syncSearch);
    window.addEventListener(LOCATION_EVENT, syncSearch);
    return () => {
      window.removeEventListener("popstate", syncSearch);
      window.removeEventListener(LOCATION_EVENT, syncSearch);
    };
  }, []);

  return useMemo(() => new URLSearchParams(search), [search]);
}

export function useParams(): Record<string, string> {
  const pathname = usePathname();
  const match = pathname.match(/\/workspace\/([^/]+)/);
  if (match) {
    return { sessionId: match[1] };
  }
  return {};
}

export function useRouter() {
  return {
    push: (url: string) => {
      window.history.pushState({}, "", url);
      window.dispatchEvent(new PopStateEvent("popstate"));
    },
    replace: (url: string) => {
      window.history.replaceState({}, "", url);
      window.dispatchEvent(new PopStateEvent("popstate"));
    },
    back: () => window.history.back(),
    forward: () => window.history.forward(),
    refresh: () => window.dispatchEvent(new PopStateEvent("popstate")),
    prefetch: () => {},
  };
}
