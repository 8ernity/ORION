export interface DesktopRoute {
  name:
    | "dashboard"
    | "workspace"
    | "security"
    | "ci-monitor"
    | "integrations"
    | "repositories"
    | "pull-requests"
    | "mission-control"
    | "settings";
  sessionId?: string;
  queryParams: Record<string, string>;
}

export function parseDesktopRoute(rawUrlOrPath: string): DesktopRoute {
  let path = rawUrlOrPath;
  let queryString = "";

  const qIdx = rawUrlOrPath.indexOf("?");
  if (qIdx !== -1) {
    path = rawUrlOrPath.substring(0, qIdx);
    queryString = rawUrlOrPath.substring(qIdx + 1);
  }

  const queryParams: Record<string, string> = {};
  if (queryString) {
    const pairs = queryString.split("&");
    for (const pair of pairs) {
      const [k, v] = pair.split("=");
      if (k) {
        queryParams[decodeURIComponent(k)] = v ? decodeURIComponent(v) : "";
      }
    }
  }

  // Normalize path
  const cleanPath = path.trim().replace(/^https?:\/\/[^/]+/, "").replace(/\/+$/, "") || "/";

  let name: DesktopRoute["name"] = "dashboard";
  if (cleanPath.startsWith("/workspace")) {
    name = "workspace";
  } else if (cleanPath.startsWith("/security")) {
    name = "security";
  } else if (cleanPath.startsWith("/ci-monitor")) {
    name = "ci-monitor";
  } else if (cleanPath.startsWith("/integrations")) {
    name = "integrations";
  } else if (cleanPath.startsWith("/repositories")) {
    name = "repositories";
  } else if (cleanPath.startsWith("/pull-requests")) {
    name = "pull-requests";
  } else if (cleanPath.startsWith("/mission-control")) {
    name = "mission-control";
  } else if (cleanPath.startsWith("/settings")) {
    name = "settings";
  }

  const pathSessionMatch = cleanPath.match(/^\/workspace\/([^/?#]+)$/);
  const sessionId =
    queryParams.session ||
    queryParams.sessionId ||
    (pathSessionMatch ? decodeURIComponent(pathSessionMatch[1]) : undefined);

  return {
    name,
    sessionId,
    queryParams,
  };
}
