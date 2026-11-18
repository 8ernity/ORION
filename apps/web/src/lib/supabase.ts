import { createClient, SupabaseClient } from "@supabase/supabase-js";

const DEFAULT_URL = process.env.NEXT_PUBLIC_SUPABASE_URL || "";
const DEFAULT_KEY =
  process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY ||
  process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY ||
  "";

let clientInstance: SupabaseClient | null = null;
let currentAccessToken: string | null = null;

export function getSupabaseClient(dynamicUrl?: string, dynamicKey?: string): SupabaseClient | null {
  const url =
    dynamicUrl ||
    (typeof window !== "undefined" ? localStorage.getItem("orion_supabase_url") || DEFAULT_URL : DEFAULT_URL);
  const key =
    dynamicKey ||
    (typeof window !== "undefined" ? localStorage.getItem("orion_supabase_anon_key") || DEFAULT_KEY : DEFAULT_KEY);

  if (!url || !key) {
    return null;
  }

  if (!clientInstance) {
    clientInstance = createClient(url, key, {
      auth: {
        persistSession: true,
        autoRefreshToken: true,
        detectSessionInUrl: true,
      },
    });

    clientInstance.auth.onAuthStateChange((_event, session) => {
      currentAccessToken = session?.access_token || null;
      if (typeof window !== "undefined") {
        if (session?.access_token) {
          localStorage.setItem("orion_sb_token", session.access_token);
        } else {
          localStorage.removeItem("orion_sb_token");
        }
      }
    });
  }

  return clientInstance;
}

export function setSupabaseConfig(url: string, key: string): SupabaseClient | null {
  if (typeof window !== "undefined") {
    localStorage.setItem("orion_supabase_url", url);
    localStorage.setItem("orion_supabase_anon_key", key);
  }
  clientInstance = null;
  return getSupabaseClient(url, key);
}

export function setSupabaseAccessToken(token: string | null): void {
  currentAccessToken = token;
  if (typeof window !== "undefined") {
    if (token) {
      localStorage.setItem("orion_sb_token", token);
    } else {
      localStorage.removeItem("orion_sb_token");
    }
  }
}

export function getSupabaseAccessToken(): string | null {
  if (currentAccessToken) return currentAccessToken;
  if (typeof window !== "undefined") {
    return localStorage.getItem("orion_sb_token");
  }
  return null;
}
