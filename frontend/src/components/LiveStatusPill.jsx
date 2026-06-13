/**
 * LiveStatusPill — Phase 7.3 (UX #7).
 *
 * A small header chip on `/projects/:id` that gives QA leads at-a-glance
 * visibility of whether anything is currently running for the project,
 * without forcing them to open the Executions tab.
 *
 * Three states:
 *
 *   ▶ Running (N)   pulsing red dot   one or more executions are live
 *   ⏸ Paused         amber dot          all live runs are paused
 *   ✓ Idle           grey dot           no live runs
 *
 * Polls `GET /api/projects/{id}/executions?status=running,paused,queued&limit=10`
 * every 5 s but **only while the tab is visible** — when the user
 * switches tabs the visibility listener pauses polling so we don't waste
 * a request every 5 s on every background tab.
 */
import React, { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api";

const POLL_INTERVAL_MS = 5000;

export default function LiveStatusPill({ projectId }) {
  const [items, setItems] = useState(null); // null = first load, [] = idle
  const inFlightRef = useRef(false);

  const fetchOnce = useCallback(async () => {
    if (inFlightRef.current) return;
    if (typeof document !== "undefined" && document.hidden) return;
    inFlightRef.current = true;
    try {
      const data = await api.listExecutions(projectId, {
        status: "running,paused,queued",
        limit: 10,
      });
      setItems(Array.isArray(data) ? data : []);
    } catch {
      // Non-fatal — keep the pill in its last-known state.
    } finally {
      inFlightRef.current = false;
    }
  }, [projectId]);

  useEffect(() => {
    if (!projectId) return undefined;
    fetchOnce();
    const fallbackId = setTimeout(() => {
      setItems((current) => (current === null ? [] : current));
    }, 2500);
    const id = setInterval(fetchOnce, POLL_INTERVAL_MS);
    const onVisibility = () => {
      if (!document.hidden) fetchOnce();
    };
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      clearTimeout(fallbackId);
      clearInterval(id);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [projectId, fetchOnce]);

  // First paint while the status poll resolves. A bounded fallback above
  // prevents the project header from sitting on "loading" indefinitely.
  if (items === null) {
    return (
      <span
        className="inline-flex items-center gap-1.5 px-2 py-1 text-[11px] font-mono uppercase tracking-wider bg-gray-100 dark:bg-gray-800 border border-gray-200 dark:border-gray-700 text-gray-500 dark:text-gray-400"
        data-testid="live-status-pill-loading"
      >
        <span className="w-1.5 h-1.5 rounded-full bg-gray-400" />
        Checking...
      </span>
    );
  }

  const running = items.filter((e) => e.status === "running" || e.status === "queued");
  const paused = items.filter((e) => e.status === "paused");

  if (running.length > 0) {
    // Deep-link to the first running execution so a single click jumps
    // QA leads straight to the live timeline.
    const head = running[0];
    return (
      <Link
        to={`/projects/${projectId}/executions/${head.id}`}
        className="inline-flex items-center gap-1.5 px-2 py-1 text-[11px] font-mono uppercase tracking-wider bg-red-50 dark:bg-red-900/30 border border-red-300 dark:border-red-700 text-red-800 dark:text-red-300 hover:bg-red-100 dark:hover:bg-red-900/40 transition-colors"
        data-testid="live-status-pill-running"
        title={`${running.length} execution${running.length === 1 ? "" : "s"} running — click to view`}
      >
        <span className="relative flex w-1.5 h-1.5">
          <span className="absolute inline-flex w-full h-full rounded-full bg-red-500 opacity-75 animate-ping" />
          <span className="relative inline-flex w-1.5 h-1.5 rounded-full bg-red-600" />
        </span>
        Running ({running.length})
      </Link>
    );
  }

  if (paused.length > 0) {
    return (
      <span
        className="inline-flex items-center gap-1.5 px-2 py-1 text-[11px] font-mono uppercase tracking-wider bg-amber-50 dark:bg-amber-900/20 border border-amber-300 dark:border-amber-700 text-amber-800 dark:text-amber-300"
        data-testid="live-status-pill-paused"
        title={`${paused.length} execution${paused.length === 1 ? "" : "s"} paused`}
      >
        <span className="w-1.5 h-1.5 rounded-full bg-amber-500" />
        Paused ({paused.length})
      </span>
    );
  }

  return (
    <span
      className="inline-flex items-center gap-1.5 px-2 py-1 text-[11px] font-mono uppercase tracking-wider bg-gray-100 dark:bg-gray-800 border border-gray-200 dark:border-gray-700 text-gray-500 dark:text-gray-400"
      data-testid="live-status-pill-idle"
      title="No executions in flight"
    >
      <span className="w-1.5 h-1.5 rounded-full bg-gray-400" />
      Idle
    </span>
  );
}
