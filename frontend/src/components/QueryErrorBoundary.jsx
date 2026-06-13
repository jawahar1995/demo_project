/**
 * QueryErrorBoundary — Phase 7.2 (UX #8).
 *
 * Wraps a data-fetching subtree. Unlike `ErrorBoundary` (which only
 * catches render-time React errors), this component:
 *
 *   1. accepts an `error` prop (a fetch/axios error or null/undefined)
 *      and renders a status-aware fallback when truthy;
 *   2. renders children otherwise.
 *
 * Status-aware behaviour:
 *   - 401 → auto-redirects to `/login?next=<current>` after a 1.5 s
 *     "Session expired, redirecting…" banner (preserves existing auth
 *     UX pattern; no Retry button).
 *   - 403 → red panel: "Permission denied" + the server message if any.
 *     No retry — refreshing won't help.
 *   - 404 → neutral panel: "Not found".
 *   - 5xx → red panel: "Couldn't load — Retry". `onRetry` callback
 *     refires the request.
 *   - other / network → red panel: "Couldn't reach the server" + Retry.
 *
 * Usage (in a data-loading page):
 *
 *   const { data, error, refetch } = useFoo();
 *   return (
 *     <QueryErrorBoundary error={error} onRetry={refetch}>
 *       {data && <FooView data={data} />}
 *     </QueryErrorBoundary>
 *   );
 */
import React from "react";
import { AlertTriangle, Lock, FileQuestion, RefreshCw } from "lucide-react";
import { Button } from "./ui/button";
import { formatApiErrorDetail } from "../lib/utils";

function _extractStatus(err) {
  if (!err) return null;
  if (typeof err.status === "number") return err.status;
  if (err.response && typeof err.response.status === "number") return err.response.status;
  return null;
}

function _extractMessage(err) {
  if (!err) return null;
  return (
    formatApiErrorDetail(err.response?.data?.detail) ||
    err.response?.data?.message ||
    err.message ||
    String(err)
  );
}

export default function QueryErrorBoundary({ error, onRetry, children }) {
  const [redirecting, setRedirecting] = React.useState(false);
  const status = _extractStatus(error);
  const message = _extractMessage(error);

  React.useEffect(() => {
    if (status === 401 && !redirecting) {
      setRedirecting(true);
      const t = setTimeout(() => {
        const here =
          typeof window !== "undefined" ? window.location.pathname + window.location.search : "/";
        window.location.assign(`/login?next=${encodeURIComponent(here)}`);
      }, 1500);
      return () => clearTimeout(t);
    }
  }, [status, redirecting]);

  if (!error) return children;

  // 401 — session expired, redirect.
  if (status === 401) {
    return (
      <div
        className="flex flex-col items-center justify-center min-h-[300px] gap-3 p-8"
        data-testid="query-error-401"
      >
        <Lock className="w-8 h-8 text-amber-600" />
        <p className="font-mono text-sm font-semibold">Session expired</p>
        <p className="text-xs text-gray-500">Redirecting to login…</p>
      </div>
    );
  }

  // 403 — permission denied, no retry.
  if (status === 403) {
    return (
      <div
        className="flex flex-col items-center justify-center min-h-[300px] gap-3 p-8 border border-red-200 bg-red-50 dark:bg-red-900/10 rounded-sm"
        data-testid="query-error-403"
      >
        <Lock className="w-8 h-8 text-red-600" />
        <p className="font-mono text-sm font-semibold text-red-700 dark:text-red-300">
          Permission denied
        </p>
        <p className="text-xs text-red-600 dark:text-red-400 max-w-md text-center">
          {message || "You don't have access to this resource."}
        </p>
      </div>
    );
  }

  // 404 — not found, no retry.
  if (status === 404) {
    return (
      <div
        className="flex flex-col items-center justify-center min-h-[300px] gap-3 p-8"
        data-testid="query-error-404"
      >
        <FileQuestion className="w-8 h-8 text-gray-400" />
        <p className="font-mono text-sm font-semibold">Not found</p>
        <p className="text-xs text-gray-500 max-w-md text-center">
          {message || "The thing you asked for doesn't exist."}
        </p>
      </div>
    );
  }

  // 5xx + network/other — retry.
  const isServerError = status && status >= 500 && status < 600;
  return (
    <div
      className="flex flex-col items-center justify-center min-h-[300px] gap-3 p-8 border border-red-200 bg-red-50 dark:bg-red-900/10 rounded-sm"
      data-testid="query-error-retry"
    >
      <AlertTriangle className="w-8 h-8 text-red-600" />
      <p className="font-mono text-sm font-semibold text-red-700 dark:text-red-300">
        {isServerError
          ? "Couldn't load — the server is having trouble"
          : "Couldn't reach the server"}
      </p>
      <p className="text-xs text-red-600 dark:text-red-400 max-w-md text-center">
        {message}
        {status ? ` · HTTP ${status}` : ""}
      </p>
      {onRetry && (
        <Button
          onClick={onRetry}
          size="sm"
          variant="outline"
          className="mt-2"
          data-testid="error-retry"
        >
          <RefreshCw size={12} className="mr-1.5" />
          Retry
        </Button>
      )}
    </div>
  );
}
