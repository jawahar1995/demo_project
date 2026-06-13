import React, { useEffect, useState } from "react";
import { api, API } from "../lib/api";
import { Button } from "./ui/button";
import { History, X, ExternalLink, Loader2, AlertTriangle } from "lucide-react";

/**
 * Phase H-2 — In-app DOM time-travel viewer
 *
 * Embeds the vendored Playwright Trace Viewer (in /trace-viewer/) in
 * a fullscreen modal. On open we request a 15-min signed token
 * (POST /api/case-runs/:run_id/trace-token) so the viewer iframe can
 * fetch the trace.zip over CORS without exposing a session token.
 *
 * Props:
 *   - runId: case_run.id (e.g. "exec_abc123_case_xyz")
 *   - disabled?: boolean — pre-rendered disabled state for runs with no trace
 *   - onClose?: () => void
 *   - hashFragment?: string — appended to the trace viewer URL (e.g. "&action=2")
 */
export default function TraceViewerModal({ runId, disabled, hashFragment }) {
  const [open, setOpen] = useState(false);
  const [iframeUrl, setIframeUrl] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);

  const start = async () => {
    if (disabled || !runId) return;
    setOpen(true);
    setLoading(true);
    setError(null);
    setIframeUrl(null);
    try {
      const data = await api.request(
        "POST",
        `/case-runs/${encodeURIComponent(runId)}/trace-token`,
      );
      // Build the trace.zip URL the viewer iframe fetches.
      const traceUrl = `${API}/case-runs/${encodeURIComponent(runId)}/trace?token=${encodeURIComponent(data.token)}`;
      // Build the viewer URL — the trace param is read by the trace-viewer
      // bootstrap. Hash fragment lets the host page jump to a specific
      // action (Playwright trace viewer reads `#trace=...` from the hash).
      const base = `${window.location.origin}/trace-viewer/index.html`;
      const url = `${base}?trace=${encodeURIComponent(traceUrl)}${hashFragment || ""}`;
      setIframeUrl(url);
    } catch (e) {
      const detail = e?.response?.data?.detail || e?.message || "Failed to open trace";
      const code = e?.response?.status;
      if (code === 404) {
        setError("No trace.zip available for this case run.");
      } else if (code === 401 || code === 403) {
        setError("You don't have access to this trace.");
      } else {
        setError(String(detail));
      }
    } finally {
      setLoading(false);
    }
  };

  const close = () => {
    setOpen(false);
    setIframeUrl(null);
    setError(null);
  };

  // Esc to close
  useEffect(() => {
    if (!open) return;
    const handler = (e) => {
      if (e.key === "Escape") close();
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [open]);

  return (
    <>
      <Button
        size="sm"
        variant="outline"
        type="button"
        onClick={start}
        disabled={disabled}
        title={
          disabled
            ? "No trace available for this run"
            : "Open the in-app DOM time-travel viewer"
        }
        className="px-2 py-1 h-auto text-[11px] font-mono border-emerald-200 text-emerald-700 hover:bg-emerald-50 disabled:opacity-50"
        data-testid="open-trace-viewer-btn"
      >
        <History size={12} className="mr-1" />
        DOM time-travel
      </Button>

      {open && (
        <div
          className="fixed inset-0 z-50 bg-black/80 flex items-stretch justify-center"
          data-testid="trace-viewer-modal"
        >
          <div className="relative w-full h-full flex flex-col">
            <div className="flex items-center justify-between gap-3 px-4 py-2 bg-slate-900 text-slate-100 border-b border-slate-700">
              <div className="flex items-center gap-2">
                <History size={14} className="text-emerald-400" />
                <span className="font-mono text-xs">
                  DOM time-travel · {runId}
                </span>
              </div>
              <div className="flex items-center gap-2">
                {iframeUrl && (
                  <a
                    href={iframeUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="text-[11px] font-mono text-slate-300 hover:text-white inline-flex items-center gap-1"
                    title="Open in a new tab"
                  >
                    <ExternalLink size={12} /> new tab
                  </a>
                )}
                <button
                  type="button"
                  onClick={close}
                  className="text-slate-300 hover:text-white"
                  data-testid="close-trace-viewer-btn"
                  aria-label="Close"
                >
                  <X size={18} />
                </button>
              </div>
            </div>

            <div className="flex-1 bg-slate-950 relative">
              {loading && !iframeUrl && (
                <div className="absolute inset-0 flex items-center justify-center text-slate-300 font-mono text-xs gap-2">
                  <Loader2 size={14} className="animate-spin" />
                  Loading trace…
                </div>
              )}
              {error && (
                <div className="absolute inset-0 flex flex-col items-center justify-center gap-2 text-rose-300 font-mono text-xs px-6 text-center">
                  <AlertTriangle size={20} />
                  <div>{error}</div>
                  <button
                    type="button"
                    onClick={close}
                    className="mt-2 px-3 py-1 border border-rose-400 text-rose-200 hover:bg-rose-900/40"
                  >
                    Close
                  </button>
                </div>
              )}
              {iframeUrl && (
                <iframe
                  src={iframeUrl}
                  title="Playwright Trace Viewer"
                  className="w-full h-full border-0 bg-white"
                  sandbox="allow-scripts allow-same-origin allow-forms allow-popups allow-modals allow-downloads"
                  data-testid="trace-viewer-iframe"
                />
              )}
            </div>
          </div>
        </div>
      )}
    </>
  );
}
