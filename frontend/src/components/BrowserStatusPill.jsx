import React, { useEffect, useRef, useState, useCallback } from "react";
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "./ui/popover";
import { Button } from "./ui/button";
import { api } from "../lib/api";
import { Loader2, CheckCircle2, AlertTriangle, XCircle } from "lucide-react";
import { toast } from "sonner";

// Polls /api/system/browser-status every 60s + auto-runs a one-time verify
// probe on first mount so the pill goes from "unknown" → "ready" without
// the user having to do anything. If the probe finds the binary missing
// the wrapper auto-installs it; the pill reflects that progression in
// real-time.
//
// States:
//   verified=true                                → 🟢 ready          (silent dot)
//   tried_install + verified=false + no error    → 🟡 installing     (amber, animated)
//   last_error set                               → 🔴 missing/broken (red, opens popover w/ install)
//   verified=false + tried=false + no error      → ⚪ probing        (gray, runs verify)
export function BrowserStatusPill() {
  const [state, setState] = useState(null);
  const [verifying, setVerifying] = useState(false);
  const [installing, setInstalling] = useState(false);
  const probedRef = useRef(false);
  const pollRef = useRef(null);

  const fetchStatus = useCallback(async () => {
    try {
      const s = await api.browserStatus();
      setState(s);
      return s;
    } catch (e) {
      // Backend down — pill stays in last-known state, no spam.
      return null;
    }
  }, []);

  const runVerify = useCallback(async () => {
    setVerifying(true);
    try {
      const r = await api.browserVerify();
      setState(r.state);
      if (!r.ok && r.error) {
        // Surface non-missing errors (sandbox, etc.) — missing-browser cases
        // self-heal silently via the wrapper.
        if (!/Executable doesn't exist|playwright install/i.test(r.error)) {
          toast.error("Browser probe failed", {
            description: r.error.slice(0, 200),
          });
        }
      }
    } catch (e) {
      // ignore
    } finally {
      setVerifying(false);
    }
  }, []);

  const runInstall = useCallback(async () => {
    setInstalling(true);
    try {
      const r = await api.browserInstall();
      setState(r.state);
      if (r.ok) {
        toast.success("Chromium installed. You're ready to run tests.");
        // Re-probe to flip verified=true now that the binary exists.
        await runVerify();
      } else {
        toast.error("Install failed — see details");
      }
    } catch (e) {
      toast.error("Install request failed");
    } finally {
      setInstalling(false);
    }
  }, [runVerify]);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      const s = await fetchStatus();
      if (cancelled) return;
      // First-mount auto-probe: only if nothing has touched the runner yet
      // AND there's no recorded error. This makes the pill go green on a
      // fresh deploy without the user clicking anything.
      if (
        s &&
        !probedRef.current &&
        !s.verified &&
        !s.tried_install &&
        !s.last_error
      ) {
        probedRef.current = true;
        await runVerify();
      }
    })();
    pollRef.current = setInterval(fetchStatus, 60_000);
    return () => {
      cancelled = true;
      if (pollRef.current) clearInterval(pollRef.current);
    };
  }, [fetchStatus, runVerify]);

  if (!state) return null;

  const verified = !!state.verified;
  const triedInstall = !!state.tried_install;
  const lastError = state.last_error;
  const isInstalling =
    installing || (triedInstall && !verified && !lastError);
  const isMissing =
    !!lastError ||
    (triedInstall && !verified) ||
    /Executable doesn't exist|playwright install/i.test(lastError || "");

  // 🟢 Verified — quiet green dot, no popover noise.
  if (verified && !isInstalling && !isMissing) {
    return (
      <div
        className="hidden md:inline-flex items-center gap-1.5 px-2 py-1 text-[11px] font-mono text-emerald-700"
        title="Playwright chromium ready"
        data-testid="browser-status-pill-ready"
      >
        <CheckCircle2 size={12} />
        <span>Browser ready</span>
      </div>
    );
  }

  // 🟡 Installing — amber + spinner.
  if (isInstalling) {
    return (
      <div
        className="hidden md:inline-flex items-center gap-1.5 px-2 py-1 text-[11px] font-mono text-amber-700 bg-amber-50 border border-amber-200"
        data-testid="browser-status-pill-installing"
      >
        <Loader2 size={12} className="animate-spin" />
        <span>Installing chromium…</span>
      </div>
    );
  }

  // 🔴 Missing / broken — clickable popover with Install button.
  if (isMissing) {
    return (
      <Popover>
        <PopoverTrigger asChild>
          <button
            className="inline-flex items-center gap-1.5 px-2 py-1 text-[11px] font-mono text-red-700 bg-red-50 border border-red-200 hover:bg-red-100 transition-colors"
            data-testid="browser-status-pill-missing"
            aria-label="Browser binary missing — click to fix"
          >
            <XCircle size={12} />
            <span className="hidden md:inline">Browser missing</span>
            <span className="md:hidden">!</span>
          </button>
        </PopoverTrigger>
        <PopoverContent align="end" className="w-80">
          <div className="text-sm">
            <div className="flex items-center gap-2 font-semibold text-red-700">
              <XCircle size={14} /> Chromium binary missing
            </div>
            <p className="text-[12px] text-gray-700 dark:text-gray-200 mt-2">
              Test executions will fail until chromium is installed on the
              backend (~200 MB · 30–60 s · one-time per deploy).
            </p>
            {lastError && (
              <div className="mt-2 font-mono text-[10px] bg-red-50 border border-red-200 p-2 max-h-24 overflow-auto whitespace-pre-wrap break-all">
                {lastError.slice(0, 600)}
              </div>
            )}
            <div className="mt-3 flex items-center gap-2">
              <Button
                size="sm"
                onClick={runInstall}
                disabled={installing}
                className="bg-red-700 hover:bg-red-800 text-white"
                data-testid="pill-install-chromium-btn"
              >
                {installing ? "Installing…" : "Install chromium"}
              </Button>
              <Button
                size="sm"
                variant="outline"
                onClick={runVerify}
                disabled={verifying || installing}
                data-testid="pill-verify-btn"
              >
                {verifying ? "Probing…" : "Re-probe"}
              </Button>
            </div>
          </div>
        </PopoverContent>
      </Popover>
    );
  }

  // ⚪ Unknown / probing — small gray pill.
  return (
    <div
      className="hidden md:inline-flex items-center gap-1.5 px-2 py-1 text-[11px] font-mono text-gray-500 dark:text-gray-400"
      data-testid="browser-status-pill-probing"
    >
      <Loader2 size={12} className={verifying ? "animate-spin" : ""} />
      <span>{verifying ? "Probing browser…" : "Browser: checking"}</span>
    </div>
  );
}

// Status indicator (small dot) for the sidebar Status section.
export function BrowserStatusDot() {
  const [state, setState] = useState(null);
  useEffect(() => {
    let mounted = true;
    api.browserStatus().then((s) => mounted && setState(s)).catch(() => {});
    const id = setInterval(
      () => api.browserStatus().then((s) => mounted && setState(s)).catch(() => {}),
      60_000,
    );
    return () => {
      mounted = false;
      clearInterval(id);
    };
  }, []);
  if (!state) return null;
  const verified = !!state.verified;
  const error = !!state.last_error;
  const installing = state.tried_install && !verified && !error;
  const cls = error
    ? "bg-red-500"
    : installing
      ? "bg-amber-500 animate-pulse"
      : verified
        ? "bg-emerald-500"
        : "bg-gray-300";
  const label = error
    ? "Browser missing"
    : installing
      ? "Installing chromium"
      : verified
        ? "Browser ready"
        : "Browser unknown";
  return (
    <div
      className="flex items-center gap-2"
      data-testid="browser-status-dot"
      title={label}
    >
      <span className={`w-2 h-2 rounded-full ${cls}`} />
      {label}
    </div>
  );
}
