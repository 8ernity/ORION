"use client";

import React, { useCallback, useEffect, useState } from "react";
import Image from "next/image";
import {
  X,
  Mail,
  Lock,
  ArrowRight,
  ShieldCheck,
  CheckCircle,
  AlertCircle,
  Loader2,
  KeyRound,
  ExternalLink,
} from "lucide-react";
import { api } from "../../lib/api-client";
import { listenDesktopDeepLink } from "../../lib/desktop-bridge";
import {
  DesktopPairingState,
  isDesktopEnvironment,
  parsePairingDeepLink,
  startDesktopOAuthPairing,
} from "../../lib/desktop-pairing";
import { useAuth } from "./AuthProvider";
import { getSupabaseClient } from "../../lib/supabase";

interface SupabaseAuthModalProps {
  isOpen: boolean;
  onClose: () => void;
}

export function SupabaseAuthModal({ isOpen, onClose }: SupabaseAuthModalProps) {
  const { isConfigured, saveSupabaseConfig, refreshUser, setSessionUser } = useAuth();
  const [activeTab, setActiveTab] = useState<"auth" | "config">("auth");
  const [authMode, setAuthMode] = useState<"signin" | "signup" | "magiclink">("signin");

  // Form states
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [url, setUrl] = useState("");
  const [anonKey, setAnonKey] = useState("");
  const [jwtSecret, setJwtSecret] = useState("");

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [pairingState, setPairingState] = useState<DesktopPairingState | null>(null);
  const [manualPairingCode, setManualPairingCode] = useState("");
  const isDesktop = isDesktopEnvironment();

  const completeDesktopPairingExchange = useCallback(
    async (code: string) => {
      if (!pairingState) return;
      const trimmedCode = code.trim();
      if (!trimmedCode) {
        setError("Please enter the one-time verification code shown in your browser.");
        return;
      }
      setLoading(true);
      setError(null);
      try {
        const syncedUser = await api.exchangeDesktopPairing(
          pairingState.pairingId,
          pairingState.clientNonce,
          trimmedCode,
          pairingState.clientSecret
        );
        if (syncedUser) {
          setSuccess(`Switched to ${syncedUser.display_name}!`);
          setSessionUser(syncedUser);
          setPairingState(null);
          setManualPairingCode("");
          setTimeout(onClose, 800);
        }
      } catch (err: unknown) {
        const msg = err instanceof Error ? err.message : String(err);
        setError(msg);
        if (msg.includes("PAIRING_EXPIRED") || msg.includes("PAIRING_NOT_FOUND") || msg.includes("PAIRING_ALREADY_USED")) {
          setPairingState(null);
          setManualPairingCode("");
        }
      } finally {
        setLoading(false);
      }
    },
    [pairingState, setSessionUser, onClose]
  );

  useEffect(() => {
    if (!isOpen || !pairingState || !isDesktop) return;
    let active = true;
    let unlisten: (() => void) | null = null;

    void (async () => {
      try {
        const stop = await listenDesktopDeepLink((rawUrl) => {
          if (!active) return;
          const parsed = parsePairingDeepLink(rawUrl);
          if (parsed && parsed.state === pairingState.pairingId) {
            void completeDesktopPairingExchange(parsed.code);
          }
        });
        if (!active) {
          stop();
          return;
        }
        unlisten = stop;
      } catch {
        // Ignore non-Tauri contexts
      }
    })();

    return () => {
      active = false;
      if (unlisten) unlisten();
    };
  }, [isOpen, pairingState, isDesktop, completeDesktopPairingExchange]);

  if (!isOpen) return null;

  const handleOAuth = async (provider: "github" | "google") => {
    setError(null);
    setSuccess(null);
    setLoading(true);
    try {
      const sb = getSupabaseClient();
      if (!sb) {
        setError("Supabase is not configured yet. Please configure Project URL and Anon Key first.");
        setActiveTab("config");
        return;
      }

      if (isDesktop) {
        const started = await startDesktopOAuthPairing(sb, provider);
        if (started) {
          setPairingState(started);
          setManualPairingCode("");
          setSuccess(
            `Opened ${provider === "google" ? "Google" : "GitHub"} in your browser. Complete sign-in there—ORION Desktop will switch accounts automatically.`
          );
        }
        return;
      }

      const redirectTo = typeof window !== "undefined" ? window.location.origin : undefined;
      const { error: oauthError } = await sb.auth.signInWithOAuth({
        provider,
        options: {
          redirectTo,
          ...(provider === "github" ? { scopes: "read:user user:email" } : {}),
        },
      });

      if (oauthError) {
        throw oauthError;
      }
    } catch (err: unknown) {
      const providerName = provider === "google" ? "Google" : "GitHub";
      const message = err instanceof Error ? err.message : `${providerName} OAuth failed`;
      setError(message);
    } finally {
      setLoading(false);
    }
  };

  const handleEmailAuth = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSuccess(null);
    setLoading(true);

    try {
      const sb = getSupabaseClient();
      if (!sb) {
        setError("Supabase is not configured yet. Please configure your project credentials first.");
        setActiveTab("config");
        return;
      }

      if (authMode === "magiclink") {
        const emailRedirectTo = isDesktop
          ? `${api.baseUrl.replace(/\/+$/, "")}/auth/callback`
          : typeof window !== "undefined"
          ? window.location.origin
          : undefined;
        const { error: magicErr } = await sb.auth.signInWithOtp({
          email,
          options: {
            emailRedirectTo,
          },
        });
        if (magicErr) throw magicErr;
        setSuccess("Magic login link sent! Check your email inbox to sign in.");
      } else if (authMode === "signup") {
        const { data, error: signUpErr } = await sb.auth.signUp({
          email,
          password,
        });
        if (signUpErr) throw signUpErr;
        if (data.session) {
          setSuccess("Account created successfully!");
          await refreshUser();
          setTimeout(onClose, 1200);
        } else {
          setSuccess("Confirmation email sent! Please check your email to confirm registration.");
        }
      } else {
        const { error: signInErr } = await sb.auth.signInWithPassword({
          email,
          password,
        });
        if (signInErr) throw signInErr;
        setSuccess("Signed in successfully!");
        await refreshUser();
        setTimeout(onClose, 1000);
      }
    } catch (err: unknown) {
      const message = err instanceof Error ? err.message : "Authentication failed";
      setError(message);
    } finally {
      setLoading(false);
    }
  };

  const handleSaveConfig = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSuccess(null);
    setLoading(true);

    try {
      if (!url.trim() || !anonKey.trim()) {
        throw new Error("Supabase Project URL and Anon Key are required.");
      }
      await saveSupabaseConfig(url.trim(), anonKey.trim(), jwtSecret.trim() || undefined);
      setSuccess("Supabase credentials configured and activated successfully!");
      setTimeout(() => {
        setSuccess(null);
        setActiveTab("auth");
      }, 1000);
    } catch (err: unknown) {
      const message = err instanceof Error ? err.message : "Failed to save Supabase configuration";
      setError(message);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-xs p-4">
      <div
        className="w-full max-w-md rounded-2xl border border-[#303030] bg-[#1E1E1E] text-[#F5F5F5] shadow-2xl overflow-hidden animate-in fade-in zoom-in-95 duration-150"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="flex items-center justify-between px-6 pt-5 pb-3">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-[#262626] border border-[#383838]">
              <Image unoptimized width={24} height={24} src="/logo.png" alt="ORION" className="h-5 w-5 object-contain" />
            </div>
            <div>
              <div className="text-sm font-semibold text-[#F5F5F5]">ORION Identity & Auth</div>
              <div className="text-[11px] text-[#949494]">Secure Cloud Authentication</div>
            </div>
          </div>
          <button
            onClick={onClose}
            className="rounded p-1 text-[#949494] hover:bg-[#2D2D2D] hover:text-[#F5F5F5] transition"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Tab Switcher */}
        <div className="flex border-b border-[#303030] px-6 text-xs">
          <button
            onClick={() => setActiveTab("auth")}
            className={`py-2.5 px-3 font-medium border-b-2 transition ${
              activeTab === "auth"
                ? "border-[#4CAF74] text-[#F5F5F5]"
                : "border-transparent text-[#949494] hover:text-[#F5F5F5]"
            }`}
          >
            Sign In / Sign Up
          </button>
          <button
            onClick={() => setActiveTab("config")}
            className={`py-2.5 px-3 font-medium border-b-2 transition flex items-center gap-1.5 ${
              activeTab === "config"
                ? "border-[#4CAF74] text-[#F5F5F5]"
                : "border-transparent text-[#949494] hover:text-[#F5F5F5]"
            }`}
          >
            <span>Connection Settings</span>
            {!isConfigured && (
              <span className="h-1.5 w-1.5 rounded-full bg-[#E58C3A]" title="Setup required" />
            )}
          </button>
        </div>

        {/* Alerts */}
        {error && (
          <div className="mx-6 mt-4 p-3 rounded-lg bg-[#3A1D1D] border border-[#662828] text-[#F87171] text-xs flex items-start gap-2">
            <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
            <span>{error}</span>
          </div>
        )}

        {success && (
          <div className="mx-6 mt-4 p-3 rounded-lg bg-[#1C3625] border border-[#235835] text-[#4ADE80] text-xs flex items-start gap-2">
            <CheckCircle className="h-4 w-4 shrink-0 mt-0.5" />
            <span>{success}</span>
          </div>
        )}

        {/* Tab 1: Auth Options */}
        {activeTab === "auth" && (
          <div className="p-6 space-y-4">
            {/* Social OAuth Buttons: Google & GitHub */}
            <div className="grid grid-cols-2 gap-3">
              <button
                type="button"
                onClick={() => void handleOAuth("google")}
                disabled={loading}
                className="flex items-center justify-center gap-2 py-2.5 px-3 rounded-xl bg-[#262626] hover:bg-[#303030] text-[#F5F5F5] font-medium text-xs border border-[#383838] shadow-sm transition disabled:opacity-50 cursor-pointer"
              >
                <svg className="h-4 w-4 shrink-0" viewBox="0 0 24 24">
                  <path fill="#4285F4" d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z" />
                  <path fill="#34A853" d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z" />
                  <path fill="#FBBC05" d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l2.85-2.22.81-.62z" />
                  <path fill="#EA4335" d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z" />
                </svg>
                <span>Google</span>
              </button>
              <button
                type="button"
                onClick={() => void handleOAuth("github")}
                disabled={loading}
                className="flex items-center justify-center gap-2 py-2.5 px-3 rounded-xl bg-[#24292F] hover:bg-[#2F363D] text-white font-medium text-xs border border-[#3E454E] shadow-sm transition disabled:opacity-50 cursor-pointer"
              >
                {loading ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <svg className="h-4 w-4 fill-current shrink-0" viewBox="0 0 24 24">
                    <path fillRule="evenodd" clipRule="evenodd" d="M12 2C6.477 2 2 6.484 2 12.017c0 4.425 2.865 8.18 6.839 9.504.5.092.682-.217.682-.483 0-.237-.008-.868-.013-1.703-2.782.605-3.369-1.343-3.369-1.343-.454-1.158-1.11-1.466-1.11-1.466-.908-.62.069-.608.069-.608 1.003.07 1.53 1.032 1.53 1.032.892 1.53 2.341 1.088 2.91.832.092-.647.35-1.088.636-1.338-2.22-.253-4.555-1.113-4.555-4.951 0-1.093.39-1.988 1.029-2.688-.103-.253-.446-1.272.098-2.65 0 0 .84-.27 2.75 1.026A9.564 9.564 0 0112 6.844c.85.004 1.705.115 2.504.337 1.909-1.296 2.747-1.027 2.747-1.027.546 1.379.202 2.398.1 2.651.64.7 1.028 1.595 1.028 2.688 0 3.848-2.339 4.695-4.566 4.943.359.309.678.92.678 1.855 0 1.338-.012 2.419-.012 2.747 0 .268.18.58.688.482A10.019 10.019 0 0022 12.017C22 6.484 17.522 2 12 2z" />
                  </svg>
                )}
                <span>GitHub</span>
              </button>
            </div>

            {isDesktop && pairingState && (
              <div className="rounded-xl border border-[#303030] bg-[#181818] p-3 space-y-2">
                <div className="text-[11px] text-[#949494]">
                  If the browser did not automatically return to Desktop, paste the one-time code shown in your browser:
                </div>
                <div className="flex gap-2">
                  <input
                    type="text"
                    value={manualPairingCode}
                    onChange={(e) => setManualPairingCode(e.target.value)}
                    placeholder="Paste verification code..."
                    className="flex-1 rounded-lg border border-[#333333] bg-[#121212] px-2.5 py-1.5 text-xs text-[#F5F5F5] focus:outline-none focus:border-[#4CAF74]"
                  />
                  <button
                    type="button"
                    disabled={loading || !manualPairingCode.trim()}
                    onClick={() => void completeDesktopPairingExchange(manualPairingCode)}
                    className="rounded-lg bg-[#238636] hover:bg-[#2EA043] disabled:opacity-50 px-3 py-1.5 text-xs font-medium text-white cursor-pointer"
                  >
                    Verify
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setPairingState(null);
                      setManualPairingCode("");
                    }}
                    className="rounded-lg border border-[#383838] bg-[#262626] px-2.5 py-1.5 text-xs text-[#C7C7C7] cursor-pointer"
                  >
                    Cancel
                  </button>
                </div>
              </div>
            )}

            <div className="flex items-center gap-3">
              <div className="flex-1 h-px bg-[#303030]" />
              <span className="text-[11px] uppercase tracking-wider text-[#666666] font-medium">Or email</span>
              <div className="flex-1 h-px bg-[#303030]" />
            </div>

            {/* Email form */}
            <form onSubmit={handleEmailAuth} className="space-y-3">
              <div>
                <label className="block text-[11px] font-medium text-[#C7C7C7] mb-1">Email address</label>
                <div className="relative">
                  <Mail className="absolute left-3 top-2.5 h-4 w-4 text-[#666666]" />
                  <input
                    type="email"
                    required
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="you@company.com"
                    className="w-full pl-9 pr-3 py-2 rounded-lg bg-[#262626] border border-[#383838] text-xs text-[#F5F5F5] placeholder-[#666666] focus:outline-none focus:border-[#4CAF74] transition"
                  />
                </div>
              </div>

              {authMode !== "magiclink" && (
                <div>
                  <label className="block text-[11px] font-medium text-[#C7C7C7] mb-1">Password</label>
                  <div className="relative">
                    <Lock className="absolute left-3 top-2.5 h-4 w-4 text-[#666666]" />
                    <input
                      type="password"
                      required
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      placeholder="••••••••••••"
                      className="w-full pl-9 pr-3 py-2 rounded-lg bg-[#262626] border border-[#383838] text-xs text-[#F5F5F5] placeholder-[#666666] focus:outline-none focus:border-[#4CAF74] transition"
                    />
                  </div>
                </div>
              )}

              <button
                type="submit"
                disabled={loading}
                className="w-full flex items-center justify-center gap-2 py-2.5 px-4 rounded-xl bg-[#238636] hover:bg-[#2EA043] text-white font-medium text-xs transition duration-150 disabled:opacity-50 cursor-pointer shadow-md"
              >
                {loading ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <>
                    <span>
                      {authMode === "signin"
                        ? "Sign In"
                        : authMode === "signup"
                        ? "Create Account"
                        : "Send Magic Link"}
                    </span>
                    <ArrowRight className="h-3.5 w-3.5" />
                  </>
                )}
              </button>
            </form>

            {/* Toggle Modes */}
            <div className="flex items-center justify-between text-[11px] text-[#949494] pt-1">
              {authMode === "signin" ? (
                <>
                  <button
                    type="button"
                    onClick={() => setAuthMode("signup")}
                    className="hover:text-[#4CAF74] transition"
                  >
                    Don&apos;t have an account? Sign up
                  </button>
                  <button
                    type="button"
                    onClick={() => setAuthMode("magiclink")}
                    className="hover:text-[#F5F5F5] transition"
                  >
                    Use Magic Link
                  </button>
                </>
              ) : authMode === "signup" ? (
                <button
                  type="button"
                  onClick={() => setAuthMode("signin")}
                  className="hover:text-[#4CAF74] transition"
                >
                  Already have an account? Sign in
                </button>
              ) : (
                <button
                  type="button"
                  onClick={() => setAuthMode("signin")}
                  className="hover:text-[#4CAF74] transition"
                >
                  Return to password sign-in
                </button>
              )}
            </div>
          </div>
        )}

        {/* Tab 2: Config Panel */}
        {activeTab === "config" && (
          <form onSubmit={handleSaveConfig} className="p-6 space-y-4">
            <div className="p-3 rounded-lg bg-[#262626] border border-[#383838] text-xs text-[#C7C7C7] flex items-start gap-2.5">
              <KeyRound className="h-4 w-4 text-[#4CAF74] shrink-0 mt-0.5" />
              <div className="text-[11px] leading-relaxed">
                Connect your cloud authentication project to enable user accounts, session tokens, and multi-tenant workspaces.
              </div>
            </div>

            <div>
              <label className="block text-[11px] font-medium text-[#C7C7C7] mb-1">
                Auth Project URL
              </label>
              <input
                type="url"
                required
                value={url}
                onChange={(e) => setUrl(e.target.value)}
                placeholder="https://xyzcompany.supabase.co"
                className="w-full px-3 py-2 rounded-lg bg-[#262626] border border-[#383838] text-xs text-[#F5F5F5] placeholder-[#666666] focus:outline-none focus:border-[#4CAF74] transition font-mono"
              />
            </div>

            <div>
              <label className="block text-[11px] font-medium text-[#C7C7C7] mb-1">
                Public Anon API Key
              </label>
              <textarea
                rows={2}
                required
                value={anonKey}
                onChange={(e) => setAnonKey(e.target.value)}
                placeholder="eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9..."
                className="w-full px-3 py-2 rounded-lg bg-[#262626] border border-[#383838] text-xs text-[#F5F5F5] placeholder-[#666666] focus:outline-none focus:border-[#4CAF74] transition font-mono"
              />
            </div>

            <div>
              <label className="block text-[11px] font-medium text-[#C7C7C7] mb-1">
                JWT Secret <span className="text-[#666666] font-normal">(optional, for local HMAC validation)</span>
              </label>
              <input
                type="password"
                value={jwtSecret}
                onChange={(e) => setJwtSecret(e.target.value)}
                placeholder="super-secret-jwt-token-with-at-least-32-characters"
                className="w-full px-3 py-2 rounded-lg bg-[#262626] border border-[#383838] text-xs text-[#F5F5F5] placeholder-[#666666] focus:outline-none focus:border-[#4CAF74] transition font-mono"
              />
            </div>

            <div className="flex items-center justify-between pt-2">
              <a
                href="https://supabase.com/dashboard"
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 text-[11px] text-[#949494] hover:text-[#4CAF74] transition"
              >
                <span>Open Cloud Console</span>
                <ExternalLink className="h-3 w-3" />
              </a>

              <button
                type="submit"
                disabled={loading}
                className="flex items-center gap-2 py-2 px-4 rounded-xl bg-[#238636] hover:bg-[#2EA043] text-white font-medium text-xs transition duration-150 disabled:opacity-50 cursor-pointer shadow-md"
              >
                {loading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <ShieldCheck className="h-3.5 w-3.5" />}
                <span>Save Credentials</span>
              </button>
            </div>
          </form>
        )}
      </div>
    </div>
  );
}
