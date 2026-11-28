"use client";

import React, { useState } from "react";
import Image from "next/image";
import { usePathname } from "next/navigation";
import {
  Lock,
  Mail,
  ArrowRight,
  CheckCircle,
  AlertCircle,
  Loader2,
  Laptop,
} from "lucide-react";
import { useAuth } from "./AuthProvider";
import { getSupabaseClient, setSupabaseAccessToken } from "../../lib/supabase";
import { api } from "../../lib/api-client";
import { Sidebar } from "../layout/sidebar";

export function AuthGate({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const {
    user,
    loading,
    setSessionUser,
  } = useAuth();

  // Mode: Sign In vs Create Account
  const [authMode, setAuthMode] = useState<"signin" | "signup">("signin");

  // Email and Password state
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");

  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  // Desktop pairing state
  const [pairingState, setPairingState] = useState<{
    pairingId: string;
    clientNonce: string;
    clientSecret: string;
  } | null>(null);
  const [manualPairingCode, setManualPairingCode] = useState("");

  // Detect desktop Tauri shell vs full browser viewport
  const isDesktop = typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;
  const containerClass = isDesktop ? "h-full w-full" : "h-screen w-screen";
  const [workModeActive, setWorkModeActive] = useState(false);

  React.useEffect(() => {
    const handleWorkMode = (event: Event) => {
      const detail = (event as CustomEvent<{ active?: boolean }>).detail;
      setWorkModeActive(Boolean(detail?.active));
    };
    window.addEventListener("orion:work-mode", handleWorkMode);
    return () => window.removeEventListener("orion:work-mode", handleWorkMode);
  }, []);

  const isWorkspaceRoute =
    pathname === "/workspace" ||
    Boolean(pathname?.startsWith("/workspace/")) ||
    (typeof window !== "undefined" &&
      (window.location.pathname === "/workspace" || window.location.pathname.startsWith("/workspace/")));
  const hideGlobalSidebar = isWorkspaceRoute || (workModeActive && (pathname === "/" || !pathname));

  // Helper to hash string to hex SHA-256
  const computeSha256Hex = async (str: string): Promise<string> => {
    const buffer = new TextEncoder().encode(str);
    const digest = await crypto.subtle.digest("SHA-256", buffer);
    return Array.from(new Uint8Array(digest)).map(b => b.toString(16).padStart(2, "0")).join("");
  };

  const completeDesktopPairingExchange = React.useCallback(
    async (code: string) => {
      if (!pairingState) return;
      const trimmedCode = code.trim();
      if (!trimmedCode) {
        setError("Please enter the one-time verification code shown in your browser.");
        return;
      }
      setSubmitting(true);
      setError(null);
      try {
        const syncedUser = await api.exchangeDesktopPairing(
          pairingState.pairingId,
          pairingState.clientNonce,
          trimmedCode,
          pairingState.clientSecret
        );
        if (syncedUser) {
          setSuccess(`Connected as ${syncedUser.display_name}! Entering workspace...`);
          setSessionUser(syncedUser);
          setPairingState(null);
          setManualPairingCode("");
        }
      } catch (err: unknown) {
        const msg = err instanceof Error ? err.message : String(err);
        setError(msg);
        if (msg.includes("PAIRING_EXPIRED") || msg.includes("PAIRING_NOT_FOUND") || msg.includes("PAIRING_ALREADY_USED")) {
          setPairingState(null);
          setManualPairingCode("");
        }
      } finally {
        setSubmitting(false);
      }
    },
    [pairingState, setSessionUser]
  );

  // Listen for OS deep-link callback (orion://auth/callback?code=...&state=...) carrying the single-use authorization code
  React.useEffect(() => {
    if (!pairingState || !isDesktop) return;
    let active = true;
    let unlisten: (() => void) | null = null;

    const handleDeepLinkPayload = (rawUrl: string) => {
      if (!active || typeof rawUrl !== "string") return;
      try {
        const parsed = new URL(rawUrl);
        if (parsed.protocol !== "orion:" || parsed.hostname !== "auth" || parsed.pathname !== "/callback") {
          return;
        }
        const state = parsed.searchParams.get("state");
        const code = parsed.searchParams.get("code");
        if (state === pairingState.pairingId && code) {
          void completeDesktopPairingExchange(code);
        }
      } catch {
        // Ignore malformed payloads
      }
    };

    void (async () => {
      try {
        // @ts-expect-error Tauri event dynamic import
        const { listen } = await import("@tauri-apps/api/event");
        if (!active) return;
        unlisten = await listen("deep-link-received", (event: { payload: string }) => {
          handleDeepLinkPayload(event.payload);
        });
      } catch {
        // Not running in Tauri desktop environment
      }
    })();

    return () => {
      active = false;
      if (unlisten) unlisten();
    };
  }, [pairingState, isDesktop, completeDesktopPairingExchange]);

  // 1. Landing page is public
  if (pathname === "/landing") {
    return <>{children}</>;
  }

  // 2. Loading state: sleek verification splash
  if (loading) {
    return (
      <div
        className={`flex ${containerClass} flex-col items-center justify-center select-none`}
        style={{ backgroundColor: "var(--orion-bg)", color: "var(--orion-text)" }}
      >
        <div className="relative flex flex-col items-center">
          <div
            className="relative mb-5 flex h-16 w-16 items-center justify-center rounded-2xl border shadow-[0_0_40px_rgba(76,175,116,0.15)] animate-pulse"
            style={{ backgroundColor: "var(--orion-surface)", borderColor: "var(--orion-border)" }}
          >
            <Image
              unoptimized
              width={40}
              height={40}
              src="/logo.png"
              alt="ORION"
              className="h-10 w-10 object-contain"
            />
          </div>
          <div className="text-base font-semibold tracking-wide" style={{ color: "var(--orion-text)" }}>ORION</div>
          <div className="text-xs mt-1" style={{ color: "var(--orion-text-secondary)" }}>Autonomous AI Software Engineering</div>
          <div className="flex items-center gap-2 mt-6 text-xs" style={{ color: "var(--orion-text-secondary)" }}>
            <Loader2 className="h-3.5 w-3.5 animate-spin" style={{ color: "var(--orion-accent)" }} />
            <span>Verifying secure workspace session...</span>
          </div>
        </div>
      </div>
    );
  }

  // 3. Authenticated: Render protected app layout
  if (user) {
    return (
      <div
        className={`flex ${containerClass} overflow-hidden`}
        style={{ backgroundColor: "var(--orion-bg)", color: "var(--orion-text)" }}
      >
        {!hideGlobalSidebar && <Sidebar />}
        <main
          className="flex-1 flex flex-col h-full min-w-0 overflow-hidden"
          style={{ backgroundColor: "var(--orion-bg)" }}
        >
          {children}
        </main>
      </div>
    );
  }

  // 4. Primary: Email & Password Authentication
  const handleEmailAuth = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSuccess(null);
    setSubmitting(true);

    try {
      const sb = getSupabaseClient();
      if (!sb) {
        setError("Authentication service is not connected yet. Please check .env configuration.");
        return;
      }

      if (authMode === "signup") {
        const { data, error: signUpErr } = await sb.auth.signUp({
          email: email.trim(),
          password,
        });
        if (signUpErr) throw signUpErr;

        if (data.session?.access_token) {
          setSupabaseAccessToken(data.session.access_token);
          setSuccess("Account registered! Synchronizing workspace session...");
          const synced = await api.syncSupabaseSession(data.session.access_token);
          setSessionUser(synced);
        } else {
          setSuccess(
            "Account created! If your project has email confirmation enabled, click the link sent to your email, or toggle off 'Confirm email' in Supabase Auth settings to sign in immediately."
          );
        }
      } else {
        const { data, error: signInErr } = await sb.auth.signInWithPassword({
          email: email.trim(),
          password,
        });
        if (signInErr) throw signInErr;

        if (data.session?.access_token) {
          setSupabaseAccessToken(data.session.access_token);
          setSuccess("Signed in! Loading your workspace...");
          const synced = await api.syncSupabaseSession(data.session.access_token);
          setSessionUser(synced);
        }
      }
    } catch (err: unknown) {
      const message = err instanceof Error ? err.message : "Authentication failed";
      if (message.toLowerCase().includes("email not confirmed")) {
        setError(
          "Email not confirmed yet. Please verify your email via the link sent to you, or disable 'Confirm email' under Supabase Dashboard -> Authentication -> Providers -> Email."
        );
      } else {
        setError(message);
      }
    } finally {
      setSubmitting(false);
    }
  };

  // Helper to generate PKCE-style pairing nonce + SHA-256 challenge
  const createPairingChallenge = async (): Promise<{ nonce: string; challenge: string }> => {
    const nonceBytes = new Uint8Array(32);
    crypto.getRandomValues(nonceBytes);
    const nonce = Array.from(nonceBytes).map(b => b.toString(16).padStart(2, "0")).join("");
    const challenge = await computeSha256Hex(nonce);
    return { nonce, challenge };
  };

  // 5. Desktop Secure Browser Session Pairing (PKCE / Proof-of-Possession)
  const handleDesktopBrowserPairing = async () => {
    setError(null);
    setSuccess(null);
    setSubmitting(true);
    try {
      const { nonce, challenge } = await createPairingChallenge();

      const init = await api.initiateDesktopPairing(challenge);
      const apiBase = api.baseUrl.replace(/\/+$/, "");
      const fullAuthUrl = `${apiBase}${init.authorize_url}`;

      try {
        // @ts-expect-error Tauri shell dynamic import
        const { open } = await import("@tauri-apps/plugin-shell");
        await open(fullAuthUrl);
      } catch {
        window.open(fullAuthUrl, "_blank");
      }

      setPairingState({
        pairingId: init.pairing_id,
        clientNonce: nonce,
        clientSecret: init.client_secret,
      });
      setManualPairingCode("");
      setSuccess("Opened external browser for secure authentication. Approve access there—Desktop will complete sign-in automatically or via the one-time code shown in your browser.");
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Failed to initiate secure desktop pairing";
      setError(msg);
    } finally {
      setSubmitting(false);
    }
  };

  // 6. Social SSO (Google & GitHub)
  const handleOAuth = async (provider: "github" | "google") => {
    setError(null);
    setSuccess(null);
    setSubmitting(true);
    try {
      const sb = getSupabaseClient();
      if (!sb) {
        setError("Authentication service is not connected yet. Please check .env configuration.");
        return;
      }

      if (isDesktop) {
        // Pair this OAuth browser login back to the specific Desktop challenge via PKCE + one-time code.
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

        if (oauthError) throw oauthError;

        if (data?.url) {
          setPairingState({
            pairingId: init.pairing_id,
            clientNonce: nonce,
            clientSecret: init.client_secret,
          });
          setManualPairingCode("");
          try {
            // @ts-expect-error Tauri shell dynamic import
            const { open } = await import("@tauri-apps/plugin-shell");
            await open(data.url);
          } catch {
            window.open(data.url, "_blank");
          }
          setSuccess(
            `Opened ${provider === "google" ? "Google" : "GitHub"} in your browser. Complete sign-in there—ORION Desktop will unlock automatically.`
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
      const message = err instanceof Error ? err.message : `${providerName} sign-in failed`;
      setError(message);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className={`min-h-full ${containerClass} flex flex-col items-center justify-center bg-[#121212] text-[#F5F5F5] p-4 relative overflow-y-auto selection:bg-[#4CAF74]/30`}>
      {/* Background ambient radial glow */}
      <div className="pointer-events-none absolute inset-0 flex items-center justify-center">
        <div className="h-[480px] w-[480px] rounded-full bg-[#4CAF74]/5 blur-[120px]" />
      </div>

      <div className="relative z-10 w-full max-w-md my-8">
        {/* Main Auth Card */}
        <div className="rounded-2xl border border-[#303030] bg-[#1C1C1C] p-7 shadow-2xl backdrop-blur-md">
          {/* Brand Header */}
          <div className="flex flex-col items-center text-center mb-6">
            <div className="flex h-14 w-14 items-center justify-center rounded-2xl bg-[#242424] border border-[#3A3A3A] shadow-lg mb-3">
              <Image
                unoptimized
                width={38}
                height={38}
                src="/logo.png"
                alt="ORION"
                className="h-9 w-9 object-contain"
              />
            </div>
            <div className="flex items-center gap-1.5 text-lg font-bold tracking-tight text-[#F5F5F5]">
              <span>ORION</span>
              <span className="text-[10px] uppercase font-mono px-1.5 py-0.5 rounded bg-[#2D2D2D] border border-[#404040] text-[#4CAF74]">
                v0.3
              </span>
            </div>
            <p className="text-xs text-[#949494] mt-1 max-w-[280px]">
              Autonomous Repository Intelligence & Operations Network
            </p>
          </div>

          {/* Mode Tabs: Sign In / Create Account */}
          <div className="flex rounded-xl bg-[#262626] p-1 mb-5 border border-[#333333]">
            <button
              type="button"
              onClick={() => {
                setAuthMode("signin");
                setError(null);
                setSuccess(null);
              }}
              className={`flex-1 py-1.5 text-xs font-medium rounded-lg transition duration-150 cursor-pointer ${
                authMode === "signin"
                  ? "bg-[#333333] text-[#F5F5F5] shadow-xs"
                  : "text-[#949494] hover:text-[#F5F5F5]"
              }`}
            >
              Sign In
            </button>
            <button
              type="button"
              onClick={() => {
                setAuthMode("signup");
                setError(null);
                setSuccess(null);
              }}
              className={`flex-1 py-1.5 text-xs font-medium rounded-lg transition duration-150 cursor-pointer ${
                authMode === "signup"
                  ? "bg-[#333333] text-[#F5F5F5] shadow-xs"
                  : "text-[#949494] hover:text-[#F5F5F5]"
              }`}
            >
              Create Account
            </button>
          </div>

          {/* Error & Success Alerts */}
          {error && (
            <div className="mb-4 p-3 rounded-xl bg-[#3A1D1D]/90 border border-[#662828] text-[#F87171] text-xs flex items-start gap-2.5 animate-in fade-in duration-150">
              <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
              <div className="leading-relaxed">{error}</div>
            </div>
          )}

          {success && (
            <div className="mb-4 p-3 rounded-xl bg-[#1C3625]/90 border border-[#235835] text-[#4ADE80] text-xs flex items-start gap-2.5 animate-in fade-in duration-150">
              <CheckCircle className="h-4 w-4 shrink-0 mt-0.5" />
              <div className="leading-relaxed">{success}</div>
            </div>
          )}

          {/* Desktop Secure Browser Authentication */}
          {isDesktop && (
            <div className="mb-4 space-y-2.5">
              <button
                type="button"
                onClick={handleDesktopBrowserPairing}
                disabled={submitting || !!pairingState}
                className="w-full flex items-center justify-center gap-2.5 py-2.5 px-3 rounded-xl bg-[#1C3625] hover:bg-[#23452f] active:scale-[0.99] border border-[#235835] text-[#4ADE80] font-medium text-xs transition duration-150 disabled:opacity-50 cursor-pointer shadow-md"
              >
                {pairingState ? (
                  <>
                    <Loader2 className="h-4 w-4 shrink-0 animate-spin text-[#4ADE80]" />
                    <span>Waiting for Browser Authorization...</span>
                  </>
                ) : (
                  <>
                    <Laptop className="h-4 w-4 shrink-0 text-[#4ADE80]" />
                    <span>Sign In via System Browser (PKCE Pairing)</span>
                  </>
                )}
              </button>

              {pairingState && (
                <div className="rounded-xl border border-[#303030] bg-[#181818] p-3 space-y-2">
                  <div className="text-[11px] text-[#949494]">
                    If the browser did not automatically return to Desktop, paste the one-time code shown in the browser:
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
                      disabled={submitting || !manualPairingCode.trim()}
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
            </div>
          )}

          {/* OAuth Buttons: Google & GitHub */}
          <div className="grid grid-cols-2 gap-3 mb-4">
            {/* Google */}
            <button
              type="button"
              onClick={() => handleOAuth("google")}
              disabled={submitting}
              className="flex items-center justify-center gap-2 py-2.5 px-3 rounded-xl bg-[#262626] hover:bg-[#303030] active:scale-[0.99] text-[#F5F5F5] font-medium text-xs border border-[#383838] shadow-sm transition disabled:opacity-50 cursor-pointer"
            >
              <svg className="h-4 w-4 shrink-0" viewBox="0 0 24 24">
                <path
                  fill="#4285F4"
                  d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z"
                />
                <path
                  fill="#34A853"
                  d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z"
                />
                <path
                  fill="#FBBC05"
                  d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.06H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.94l2.85-2.22.81-.63z"
                />
                <path
                  fill="#EA4335"
                  d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.06l3.66 2.84c.87-2.6 3.3-4.52 6.16-4.52z"
                />
              </svg>
              <span>Google</span>
            </button>

            {/* GitHub */}
            <button
              type="button"
              onClick={() => handleOAuth("github")}
              disabled={submitting}
              className="flex items-center justify-center gap-2 py-2.5 px-3 rounded-xl bg-[#262626] hover:bg-[#303030] active:scale-[0.99] text-[#F5F5F5] font-medium text-xs border border-[#383838] shadow-sm transition disabled:opacity-50 cursor-pointer"
            >
              <svg className="h-4 w-4 shrink-0 fill-current text-white" viewBox="0 0 24 24">
                <path
                  fillRule="evenodd"
                  clipRule="evenodd"
                  d="M12 2C6.477 2 2 6.484 2 12.017c0 4.425 2.865 8.18 6.839 9.504.5.092.682-.217.682-.483 0-.237-.008-.868-.013-1.703-2.782.605-3.369-1.343-3.369-1.343-.454-1.158-1.11-1.466-1.11-1.466-.908-.62.069-.608.069-.608 1.003.07 1.53 1.032 1.53 1.032.892 1.53 2.341 1.088 2.91.832.092-.647.35-1.088.636-1.338-2.22-.253-4.555-1.113-4.555-4.951 0-1.093.39-1.988 1.029-2.688-.103-.253-.446-1.272.098-2.65 0 0 .84-.27 2.75 1.026A9.564 9.564 0 0112 6.844c.85.004 1.705.115 2.504.337 1.909-1.296 2.747-1.027 2.747-1.027.546 1.379.202 2.398.1 2.651.64.7 1.028 1.595 1.028 2.688 0 3.848-2.339 4.695-4.566 4.943.359.309.678.92.678 1.855 0 1.338-.012 2.419-.012 2.747 0 .268.18.58.688.482A10.019 10.019 0 0022 12.017C22 6.484 17.522 2 12 2z"
                />
              </svg>
              <span>GitHub</span>
            </button>
          </div>

          {/* Divider */}
          <div className="flex items-center gap-3 my-4">
            <div className="flex-1 h-px bg-[#303030]" />
            <span className="text-[10px] uppercase tracking-wider text-[#666666] font-medium">
              or sign in with email
            </span>
            <div className="flex-1 h-px bg-[#303030]" />
          </div>

          {/* Email / Password Form */}
          <form onSubmit={handleEmailAuth} className="space-y-3.5">
            <div>
              <label className="block text-[11px] font-medium text-[#C7C7C7] mb-1">
                Email address
              </label>
              <div className="relative">
                <Mail className="absolute left-3 top-2.5 h-4 w-4 text-[#666666]" />
                <input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="developer@company.com"
                  className="w-full pl-9 pr-3 py-2 rounded-xl bg-[#262626] border border-[#383838] text-xs text-[#F5F5F5] placeholder-[#666666] focus:outline-none focus:border-[#4CAF74] focus:ring-1 focus:ring-[#4CAF74] transition"
                />
              </div>
            </div>

            <div>
              <label className="block text-[11px] font-medium text-[#C7C7C7] mb-1">
                Password
              </label>
              <div className="relative">
                <Lock className="absolute left-3 top-2.5 h-4 w-4 text-[#666666]" />
                <input
                  type="password"
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••••••••"
                  className="w-full pl-9 pr-3 py-2 rounded-xl bg-[#262626] border border-[#383838] text-xs text-[#F5F5F5] placeholder-[#666666] focus:outline-none focus:border-[#4CAF74] focus:ring-1 focus:ring-[#4CAF74] transition"
                />
              </div>
            </div>

            <button
              type="submit"
              disabled={submitting}
              className="w-full flex items-center justify-center gap-2 py-2.5 px-4 rounded-xl bg-[#238636] hover:bg-[#2EA043] active:scale-[0.99] text-white font-medium text-xs transition duration-150 disabled:opacity-50 cursor-pointer shadow-md mt-2"
            >
              {submitting ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <>
                  <span>{authMode === "signin" ? "Sign In to ORION" : "Create Free Account"}</span>
                  <ArrowRight className="h-3.5 w-3.5" />
                </>
              )}
            </button>
          </form>

          {/* Toggle between Sign In / Sign Up */}
          <div className="text-center text-[11px] text-[#949494] pt-3.5 mt-2 border-t border-[#292929]">
            {authMode === "signin" ? (
              <button
                type="button"
                onClick={() => setAuthMode("signup")}
                className="hover:text-[#4CAF74] transition cursor-pointer"
              >
                Don&apos;t have an account? <span className="text-[#F5F5F5] underline">Create one</span>
              </button>
            ) : (
              <button
                type="button"
                onClick={() => setAuthMode("signin")}
                className="hover:text-[#4CAF74] transition cursor-pointer"
              >
                Already registered? <span className="text-[#F5F5F5] underline">Sign in</span>
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
