import { useState, useEffect, useMemo } from "react";

export function usePathname(): string {
  const [pathname, setPathname] = useState(() => (typeof window !== "undefined" ? window.location.pathname : "/"));

  useEffect(() => {
    const handlePopState = () => {
      setPathname(window.location.pathname);
    };
    window.addEventListener("popstate", handlePopState);
    return () => window.removeEventListener("popstate", handlePopState);
  }, []);

  return pathname;
}

export function useSearchParams(): URLSearchParams {
  const [search, setSearch] = useState(() => (typeof window !== "undefined" ? window.location.search : ""));

  useEffect(() => {
    const handlePopState = () => {
      setSearch(window.location.search);
    };
    window.addEventListener("popstate", handlePopState);
    return () => window.removeEventListener("popstate", handlePopState);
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
