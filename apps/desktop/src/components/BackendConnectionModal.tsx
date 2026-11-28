import { useState } from "react";
import { Server, X, CheckCircle, AlertTriangle } from "lucide-react";

interface BackendConnectionModalProps {
  isOpen: boolean;
  currentUrl: string;
  onClose: () => void;
  onSave: (url: string) => Promise<void>;
}

export function BackendConnectionModal({
  isOpen,
  currentUrl,
  onClose,
  onSave,
}: BackendConnectionModalProps) {
  const [targetUrl, setTargetUrl] = useState(currentUrl);
  const [error, setError] = useState<string | null>(null);
  const [isSaving, setIsSaving] = useState(false);

  if (!isOpen) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setIsSaving(true);
    try {
      await onSave(targetUrl);
      onClose();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setIsSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm p-4">
      <div className="w-full max-w-md rounded-xl border border-[#2D2D2D] bg-[#171717] p-5 shadow-2xl">
        <div className="flex items-center justify-between border-b border-[#282828] pb-3">
          <div className="flex items-center gap-2 text-white font-semibold text-sm">
            <Server className="h-4 w-4 text-[#10A37F]" />
            <span>Target Backend Configuration</span>
          </div>
          <button onClick={onClose} className="text-[#888] hover:text-white">
            <X className="h-4 w-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="mt-4 space-y-4">
          <div>
            <label className="block text-xs font-medium text-[#BBB] mb-1.5">
              ORION API Server URL
            </label>
            <input
              type="text"
              value={targetUrl}
              onChange={(e) => setTargetUrl(e.target.value)}
              placeholder="https://api.orion-platform.io or http://127.0.0.1:8000"
              className="w-full rounded-lg border border-[#333] bg-[#0E0E0E] px-3 py-2 text-xs font-mono text-white placeholder-[#666] focus:border-[#10A37F] focus:outline-none"
            />
            <p className="mt-1.5 text-[11px] text-[#777]">
              Loopback addresses (`127.0.0.1:8000`) allow local HTTP. Remote endpoints must use HTTPS.
            </p>
          </div>

          <div className="space-y-2">
            <button
              type="button"
              onClick={() => setTargetUrl("http://127.0.0.1:8000")}
              className="w-full text-left rounded border border-[#2D2D2D] bg-[#1E1E1E] p-2 hover:border-[#10A37F]/50 transition-colors"
            >
              <div className="text-xs font-medium text-white flex items-center justify-between">
                <span>Local Server (Port 8000)</span>
                <span className="text-[10px] text-[#10A37F]">Default Port</span>
              </div>
              <div className="text-[11px] font-mono text-[#888]">http://127.0.0.1:8000</div>
            </button>
            <button
              type="button"
              onClick={() => setTargetUrl("http://127.0.0.1:8001")}
              className="w-full text-left rounded border border-[#2D2D2D] bg-[#1E1E1E] p-2 hover:border-[#10A37F]/50 transition-colors"
            >
              <div className="text-xs font-medium text-white flex items-center justify-between">
                <span>Local Server (Port 8001)</span>
                <span className="text-[10px] text-[#4CAF74]">Multi-app Fallback</span>
              </div>
              <div className="text-[11px] font-mono text-[#888]">http://127.0.0.1:8001</div>
            </button>
          </div>

          {targetUrl.trim().replace(/\/+$/, "") !== currentUrl.trim().replace(/\/+$/, "") && (
            <div className="flex items-start gap-2 rounded-lg border border-[#F59E0B]/30 bg-[#451A03]/25 p-2.5 text-xs text-[#FCD34D]">
              <AlertTriangle className="h-4 w-4 shrink-0 text-[#F59E0B]" />
              <span>
                Switching backends clears the current desktop session and requires signing in against the new server.
              </span>
            </div>
          )}

          {error && (
            <div className="flex items-start gap-2 rounded-lg border border-[#EF4444]/30 bg-[#450A0A]/20 p-2.5 text-xs text-[#FCA5A5]">
              <AlertTriangle className="h-4 w-4 shrink-0 text-[#EF4444]" />
              <span>{error}</span>
            </div>
          )}

          <div className="flex items-center justify-end gap-2 pt-2 border-t border-[#262626]">
            <button
              type="button"
              onClick={onClose}
              className="rounded-lg px-3 py-1.5 text-xs text-[#AAA] hover:bg-[#222]"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={isSaving}
              className="flex items-center gap-1.5 rounded-lg bg-[#10A37F] px-4 py-1.5 text-xs font-medium text-white hover:bg-[#0E906F] disabled:opacity-50"
            >
              <CheckCircle className="h-3.5 w-3.5" />
              <span>{isSaving ? "Saving..." : "Save Target"}</span>
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
