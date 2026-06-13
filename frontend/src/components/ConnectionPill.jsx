/**
 * Phase B — Connection state pill ("Live" / "Reconnecting…" / "Replay").
 */
import React from "react";

const STATES = {
  connecting:   { label: "Connecting…",  cls: "bg-gray-50 border-gray-200 text-gray-700 dark:text-gray-200",      dot: "bg-gray-400 animate-pulse" },
  live:         { label: "Live",          cls: "bg-emerald-50 border-emerald-200 text-emerald-800", dot: "bg-emerald-500 animate-pulse" },
  replay:       { label: "Replay",        cls: "bg-gray-50 border-gray-200 text-gray-700 dark:text-gray-200",      dot: "bg-gray-400" },
  reconnecting: { label: "Reconnecting…", cls: "bg-amber-50 border-amber-200 text-amber-800",   dot: "bg-amber-500 animate-pulse" },
  error:        { label: "Disconnected",  cls: "bg-rose-50 border-rose-200 text-rose-800",      dot: "bg-rose-500" },
  idle:         { label: "Idle",          cls: "bg-gray-50 border-gray-200 text-gray-500 dark:text-gray-400",      dot: "bg-gray-300" },
};

export default function ConnectionPill({ status }) {
  const s = STATES[status] || STATES.idle;
  return (
    <span
      className={`inline-flex items-center gap-1.5 px-2 py-0.5 text-[11px] font-mono border ${s.cls}`}
      data-testid="execution-stream-pill"
      data-stream-status={status}
      title={`Live event stream · ${s.label}`}
    >
      <span className={`w-1.5 h-1.5 rounded-full ${s.dot}`} />
      {s.label}
    </span>
  );
}
