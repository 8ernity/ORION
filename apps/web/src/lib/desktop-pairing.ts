import type { SupabaseClient } from "@supabase/supabase-js";
import { api } from "./api-client";
import { openExternalUrl } from "./desktop-bridge";

export interface DesktopPairingState {
  pairingId: string;
  clientNonce: string;
  clientSecret: string;
}

export function isDesktopEnvironment(): boolean {
  return typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;
}

async function computeSha256Hex(str: string): Promise<string> {
  const buffer = new TextEncoder().encode(str);
  const digest = await crypto.subtle.digest("SHA-256", buffer);
  return Array.from(new Uint8Array(digest))
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
}

export async function createPairingChallenge(): Promise<{ nonce: string; challenge: string }> {
  const nonceBytes = new Uint8Array(32);
  crypto.getRandomValues(nonceBytes);
  const nonce = Array.from(nonceBytes)
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
  const challenge = await computeSha256Hex(nonce);
  return { nonce, challenge };
}

export function parsePairingDeepLink(rawUrl: string): { code: string; state: string } | null {
  if (typeof rawUrl !== "string") return null;
  try {
    const parsed = new URL(rawUrl);
    if (parsed.protocol !== "orion:" || parsed.hostname !== "auth" || parsed.pathname !== "/callback") {
      return null;
    }
    const state = parsed.searchParams.get("state");
    const code = parsed.searchParams.get("code");
    if (state && code) {
      return { code, state };
    }
  } catch {
    // Ignore malformed payloads
  }
  return null;
}

export async function startDesktopOAuthPairing(
  sb: SupabaseClient,
  provider: "github" | "google"
): Promise<DesktopPairingState | null> {
  const { nonce, challenge } = await createPairingChallenge();
  const init = await api.initiateDesktopPairing(challenge);
  const apiBase = api.baseUrl.replace(/\/+$/, "");
  const redirectTo = `${apiBase}/auth/callback?pairing_id=${encodeURIComponent(init.pairing_id)}`;
  const { data, error: oauthError } = await sb.auth.signInWithOAuth({
    provider,
    options: {
      redirectTo,
      skipBrowserRedirect: true,
      ...(provider === "github" ? { scopes: "read:user user:email" } : {}),
    },
  });
  if (oauthError) {
    throw oauthError;
  }
  if (!data?.url) {
    return null;
  }
  await openExternalUrl(data.url);
  return {
    pairingId: init.pairing_id,
    clientNonce: nonce,
    clientSecret: init.client_secret,
  };
}
