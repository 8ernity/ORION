/**
 * Persists the user's currently selected repository across routes and dropdowns.
 */

export const ACTIVE_REPO_STORAGE_KEY = "orion_active_repo_id";
export const ACTIVE_REPO_EVENT = "orion:active-repo-changed";

export function getStoredActiveRepoId(): string | null {
  if (typeof window === "undefined") return null;
  try {
    return window.localStorage?.getItem(ACTIVE_REPO_STORAGE_KEY) || null;
  } catch {
    return null;
  }
}

export function setStoredActiveRepoId(repoId: string | null): void {
  if (typeof window === "undefined") return;
  try {
    if (repoId) {
      window.localStorage?.setItem(ACTIVE_REPO_STORAGE_KEY, repoId);
    } else {
      window.localStorage?.removeItem(ACTIVE_REPO_STORAGE_KEY);
    }
    window.dispatchEvent?.(
      new CustomEvent(ACTIVE_REPO_EVENT, { detail: { repoId: repoId || "" } }),
    );
  } catch {
    // Ignore storage or dispatch errors in restricted sandboxes
  }
}

export function pickPreferredRepoId(
  repos: ReadonlyArray<{ id: string }>,
  ...candidates: Array<string | null | undefined>
): string | null {
  for (const candidate of candidates) {
    if (candidate && repos.some((r) => r.id === candidate)) {
      return candidate;
    }
  }
  return repos[0]?.id ?? null;
}
