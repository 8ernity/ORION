"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { api } from "../../../lib/api-client";
import type { GitHubHealth } from "../../../types/api-generated";

export default function GitHubSetupPage() {
  const token = useRef("");
  const setupOutcome = useRef("");
  const [hasToken, setHasToken] = useState(false);
  const [health, setHealth] = useState<GitHubHealth | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [existing, setExisting] = useState(true);
  const [appId, setAppId] = useState("");
  const [clientId, setClientId] = useState("");
  const [clientSecret, setClientSecret] = useState("");
  const [webhookSecret, setWebhookSecret] = useState("");
  const keyInput = useRef<HTMLInputElement>(null);

  useEffect(() => {
    token.current = new URLSearchParams(window.location.hash.slice(1)).get("token") || token.current;
    setupOutcome.current = new URLSearchParams(window.location.search).get("setup") || setupOutcome.current;
    window.history.replaceState(null, "", window.location.pathname);
    let active = true;
    api.getGithubHealth().then((result) => {
      if (!active) return;
      setHealth(result);
      setHasToken(Boolean(token.current));
      const failures: Record<string, string> = {
        failed_exchange: "GitHub created the App, but ORION could not exchange the registration code. Check the API server's connection to GitHub. Keep the existing App; do not create another yet.",
        failed_response: "GitHub returned App credentials that ORION could not validate. Keep the existing App and report this message; do not create another yet.",
        failed_storage: "GitHub returned the App credentials, but ORION could not save them securely. Check the API service account and credential-directory permissions. Keep the existing App; do not create another yet.",
        failed: "GitHub registration did not finish in ORION. Keep the existing App and report this message; do not create another yet.",
      };
      if (failures[setupOutcome.current]) setError(failures[setupOutcome.current]);
    }).catch((reason: unknown) => {
      if (active) {
        setHasToken(Boolean(token.current));
        setError(`The ORION API is unavailable or outdated. Run start.bat to repair startup and open a fresh administrator setup page. ${reason instanceof Error ? reason.message : "Unable to reach ORION."}`);
      }
    }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, []);

  async function register() {
    setBusy(true);
    setError("");
    try {
      const setup = await api.startGitHubAppSetup({ token: token.current });
      const target = new URL(setup.registration_url);
      if (target.origin !== "https://github.com" || target.pathname !== "/settings/apps/new") {
        throw new Error("The API returned an invalid GitHub registration URL.");
      }
      const form = document.createElement("form");
      form.method = "POST";
      form.action = target.href;
      const manifest = document.createElement("input");
      manifest.type = "hidden";
      manifest.name = "manifest";
      manifest.value = JSON.stringify(setup.manifest);
      form.appendChild(manifest);
      document.body.appendChild(form);
      form.submit();
    } catch (reason: unknown) {
      setError(reason instanceof Error ? reason.message : "Unable to start GitHub registration.");
      setBusy(false);
    }
  }

  async function recover(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const file = keyInput.current?.files?.[0];
      if (!file || file.size > 32768) throw new Error("Choose the GitHub App private-key PEM file (maximum 32 KB).");
      await api.importGitHubApp({ token: token.current, app_id: appId.trim(), client_id: clientId.trim(), client_secret: clientSecret.trim(), private_key: await file.text(), webhook_secret: webhookSecret.trim() });
      setClientSecret("");
      setWebhookSecret("");
      if (keyInput.current) keyInput.current.value = "";
      setHealth(await api.getGithubHealth());
      token.current = "";
      setHasToken(false);
    } catch (reason: unknown) {
      setError(reason instanceof Error ? reason.message : "Could not save the existing App.");
    } finally {
      setBusy(false);
    }
  }

  const configured = health?.app_configured && health?.oauth_configured;
  return (
    <div className="overflow-y-auto p-6 md:p-10">
      <div className="mx-auto max-w-2xl space-y-6 rounded-xl border border-[#383838] bg-[#212121] p-6">
        <p className="text-xs uppercase tracking-widest text-[#949494]">ORION administrator</p>
        <h1 className="text-2xl font-semibold">Set up the shared GitHub App</h1>
        <p className="text-sm text-[#CCCCCC]">The server owner completes this once. Everyone else can then connect their own GitHub account and install the App for repositories they authorize.</p>
        {error && <p role="alert" className="rounded border border-red-900 p-3 text-sm text-red-300">{error}</p>}
        {loading ? <p role="status">Checking setup…</p> : configured ? (
          <div className="space-y-3">
            <p className="text-green-400">Shared App credentials are configured.</p>
            <p className="text-sm text-[#CCCCCC]">Next, connect your GitHub account, choose your workspace, and install the App. Account and repository access are verified during those steps.</p>
            <Link href="/integrations" className="inline-block rounded bg-[#238636] px-4 py-2 text-sm text-white">Continue to Connect GitHub</Link>
          </div>
        ) : hasToken ? (
          <div className="space-y-4">
            <div className="flex gap-3 text-sm">
              <button onClick={() => setExisting(true)} disabled={busy} aria-pressed={existing} className={existing ? "text-green-400 underline" : "text-[#CCCCCC]"}>Use existing App</button>
              <button onClick={() => setExisting(false)} disabled={busy} aria-pressed={!existing} className={!existing ? "text-green-400 underline" : "text-[#CCCCCC]"}>Create new App</button>
            </div>
            {existing ? <form onSubmit={recover} className="space-y-4 text-sm">
              <p className="text-[#CCCCCC]">Already created an App such as ORIONext? Keep it. Open its settings on GitHub and enter its credentials here once.</p>
              <a href="https://github.com/settings/apps" target="_blank" rel="noreferrer" className="inline-block text-green-400 underline">Open your GitHub App settings</a>
              <p className="text-[#949494]">On GitHub, click Edit beside your App. Copy App ID and Client ID from General. Open Credentials for Client secrets and Private keys (older GitHub layouts show these on General). Generate missing credentials there, then return to this ORION form. Select the downloaded PEM file below. Enter secrets only here, never in chat. You do not need to rename your App.</p>
              <label className="block">App ID<input required value={appId} onChange={(e) => setAppId(e.target.value)} inputMode="numeric" pattern="[0-9]+" maxLength={30} className="mt-1 block w-full rounded border border-[#444] bg-[#151515] p-2" /></label>
              <label className="block">Client ID<input required value={clientId} onChange={(e) => setClientId(e.target.value)} maxLength={100} className="mt-1 block w-full rounded border border-[#444] bg-[#151515] p-2" /></label>
              <label className="block">Client secret<input required type="password" autoComplete="off" value={clientSecret} onChange={(e) => setClientSecret(e.target.value)} maxLength={256} className="mt-1 block w-full rounded border border-[#444] bg-[#151515] p-2" /></label>
              <label className="block">Private key (.pem)<input ref={keyInput} required type="file" accept=".pem" className="mt-1 block w-full rounded border border-[#444] p-2" /></label>
              <details className="text-[#949494]"><summary>Webhook secret (only if webhooks are enabled)</summary>
                <label className="mt-2 block">Webhook secret<input type="password" autoComplete="off" value={webhookSecret} onChange={(e) => setWebhookSecret(e.target.value)} maxLength={256} className="mt-1 block w-full rounded border border-[#444] bg-[#151515] p-2" /></label>
                <p className="mt-2">Use the same secret as the GitHub App. For local setup without webhooks, leave this empty.</p>
              </details>
              <p className="text-[#949494]">ORION verifies the App identity with GitHub and encrypts these credentials on your server. OAuth verifies the client secret when you connect your account next.</p>
              <button type="submit" disabled={busy || !health} className="rounded bg-[#238636] px-4 py-2 text-white disabled:opacity-50">{busy ? "Verifying and saving…" : "Verify and save existing App"}</button>
            </form> : <>
            <ol className="list-decimal space-y-2 pl-5 text-sm text-[#CCCCCC]">
              <li>Continue to GitHub and choose a unique name for your shared ORION App.</li>
              <li>Review its permissions and approve creation on GitHub.</li>
              <li>Return here automatically. ORION encrypts the credentials on the server.</li>
            </ol>
            <p className="text-sm text-[#949494]">Local installations can connect and synchronize repositories. Automated CI events need a public HTTPS webhook address; localhost webhooks start disabled.</p>
            <button onClick={register} disabled={busy} className="rounded bg-[#238636] px-4 py-2 text-sm text-white disabled:opacity-50">
              {busy ? "Opening GitHub…" : "Create shared App on GitHub"}
            </button>
            </>}
          </div>
        ) : (
          <div className="space-y-3 text-sm text-[#CCCCCC]">
            <p>Open the private administrator link printed by the ORION launcher. Only someone with access to the server can create this link.</p>
            <p>To generate a fresh link, run this from the ORION directory on the server:</p>
            <pre className="overflow-x-auto rounded bg-[#111111] p-3">uv run python scripts/github_setup.py --open</pre>
            <p>No credentials need to be copied into configuration files.</p>
          </div>
        )}
        {hasToken && health?.diagnostics?.length ? <details className="text-sm text-[#949494]">
          <summary className="cursor-pointer">Server diagnostics</summary>
          <ul className="mt-3 list-disc space-y-1 pl-5">{health.diagnostics.map((item) => <li key={item}>{item}</li>)}</ul>
        </details> : null}
        <Link href="/integrations" className="block text-sm text-[#949494] underline">Back to integrations</Link>
      </div>
    </div>
  );
}
