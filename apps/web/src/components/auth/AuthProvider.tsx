"use client";

import React, { createContext, useContext, useEffect, useState, useCallback } from "react";
import { CurrentUser, SupabaseConfig } from "../../types/contracts";
import { api } from "../../lib/api-client";
import { getSupabaseClient, setSupabaseConfig, setSupabaseAccessToken } from "../../lib/supabase";
import { SupabaseAuthModal } from "./SupabaseAuthModal";

interface AuthContextType {
  user: CurrentUser | null;
  loading: boolean;
  supabaseConfig: SupabaseConfig | null;
  isConfigured: boolean;
  isAuthModalOpen: boolean;
  openAuthModal: () => void;
  closeAuthModal: () => void;
  setSessionUser: (user: CurrentUser | null) => void;
  signOut: () => Promise<void>;
  refreshUser: () => Promise<void>;
  saveSupabaseConfig: (url: string, anonKey: string, jwtSecret?: string) => Promise<void>;
}

const AuthContext = createContext<AuthContextType>({
  user: null,
  loading: true,
  supabaseConfig: null,
  isConfigured: false,
  isAuthModalOpen: false,
  openAuthModal: () => {},
  closeAuthModal: () => {},
  setSessionUser: () => {},
  signOut: async () => {},
  refreshUser: async () => {},
  saveSupabaseConfig: async () => {},
});

export function useAuth() {
  return useContext(AuthContext);
}

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<CurrentUser | null>(null);
  const [loading, setLoading] = useState(true);
  const [supabaseConfig, setConfig] = useState<SupabaseConfig | null>(null);
  const [isAuthModalOpen, setIsAuthModalOpen] = useState(false);

  const setSessionUser = useCallback((currentUser: CurrentUser | null) => {
    setUser(currentUser);
    setLoading(false);
  }, []);

  const refreshUser = useCallback(async () => {
    try {
      const currentUser = await api.getCurrentUser();
      setUser(currentUser);
    } catch {
      setUser(null);
    } finally {
      setLoading(false);
    }
  }, []);

  // 1. Initial configuration load & session check
  useEffect(() => {
    let mounted = true;

    async function initAuth() {
      try {
        // Fetch server-configured Supabase settings
        const config = await api.getSupabaseConfig().catch(() => ({
          supabase_url: "",
          supabase_anon_key: "",
          configured: false,
        }));

        if (mounted) {
          setConfig(config);
          if (config.configured) {
            setSupabaseConfig(config.supabase_url, config.supabase_anon_key);
          }
        }

        const sb = getSupabaseClient(config.supabase_url, config.supabase_anon_key);
        if (sb) {
          const { data } = await sb.auth.getSession();
          if (data?.session?.access_token) {
            setSupabaseAccessToken(data.session.access_token);
            try {
              const synced = await api.syncSupabaseSession(data.session.access_token);
              if (mounted) {
                setUser(synced);
                setLoading(false);
              }
            } catch (err) {
              console.warn("Initial Supabase session sync note:", err);
              await refreshUser();
            }
          } else {
            await refreshUser();
          }

          // Listen for auth state changes (OAuth redirects, logins, token refresh)
          sb.auth.onAuthStateChange(async (event, session) => {
            if (
              (event === "SIGNED_IN" || event === "INITIAL_SESSION" || event === "TOKEN_REFRESHED") &&
              session?.access_token
            ) {
              setSupabaseAccessToken(session.access_token);
              try {
                const synced = await api.syncSupabaseSession(session.access_token);
                if (mounted) {
                  setUser(synced);
                  setLoading(false);
                }
              } catch (err) {
                console.warn("Auth state change sync note:", err);
                await refreshUser();
              }
            } else if (event === "SIGNED_OUT") {
              setSupabaseAccessToken(null);
              if (mounted) {
                setUser(null);
                setLoading(false);
              }
            }
          });
        } else {
          await refreshUser();
        }
      } catch {
        await refreshUser();
      }
    }

    void initAuth();

    return () => {
      mounted = false;
    };
  }, [refreshUser]);

  const signOut = async () => {
    try {
      const sb = getSupabaseClient();
      if (sb) {
        await sb.auth.signOut().catch(() => {});
      }
      await api.logout().catch(() => {});
      if (typeof localStorage !== "undefined") {
        localStorage.removeItem("orion_desktop_session_token");
        localStorage.removeItem("orion_csrf_token");
      }
      setUser(null);
      setSupabaseAccessToken(null);
    } catch (err) {
      console.error("Sign out error:", err);
    }
  };

  const saveSupabaseConfig = async (url: string, anonKey: string, jwtSecret?: string) => {
    await api.configureSupabase({
      supabase_url: url,
      supabase_anon_key: anonKey,
      supabase_jwt_secret: jwtSecret,
    });
    setSupabaseConfig(url, anonKey);
    setConfig({
      supabase_url: url,
      supabase_anon_key: anonKey,
      configured: true,
    });
  };

  const isConfigured = Boolean(
    supabaseConfig?.configured ||
      (typeof window !== "undefined" && localStorage.getItem("orion_supabase_url"))
  );

  return (
    <AuthContext.Provider
      value={{
        user,
        loading,
        supabaseConfig,
        isConfigured,
        isAuthModalOpen,
        openAuthModal: () => setIsAuthModalOpen(true),
        closeAuthModal: () => setIsAuthModalOpen(false),
        setSessionUser,
        signOut,
        refreshUser,
        saveSupabaseConfig,
      }}
    >
      {children}
      <SupabaseAuthModal
        isOpen={isAuthModalOpen}
        onClose={() => setIsAuthModalOpen(false)}
      />
    </AuthContext.Provider>
  );
}
