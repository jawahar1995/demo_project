import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { LifeBuoy, AlertOctagon, ArrowUpRight, Clock } from "lucide-react";
import { api } from "../lib/api";

// Format an `age_seconds` integer into a compact "3d 4h" / "2h 15m" string.
function fmtAge(secs) {
  if (secs == null || isNaN(secs)) return "—";
  const days = Math.floor(secs / 86400);
  if (days >= 1) {
    const h = Math.floor((secs - days * 86400) / 3600);
    return `${days}d ${h}h`;
  }
  const hrs = Math.floor(secs / 3600);
  if (hrs >= 1) {
    const m = Math.floor((secs - hrs * 3600) / 60);
    return `${hrs}h ${m}m`;
  }
  const m = Math.floor(secs / 60);
  return `${m}m`;
}

const PRIORITY_PILL = {
  urgent: "bg-red-100 text-red-800 border-red-300",
  high: "bg-amber-100 text-amber-800 border-amber-300",
  medium: "bg-emerald-100 text-emerald-800 border-emerald-300",
  low: "bg-gray-100 text-gray-700 dark:text-gray-200 border-gray-300 dark:border-gray-600",
};

// Admin Dashboard widget: surfaces the N oldest still-open tickets so an
// admin lands on stale work instantly. Hides itself on error / empty so
// the dashboard layout stays calm.
export function OldestOpenTickets({ limit = 5 }) {
  const [tickets, setTickets] = useState(null);
  const [busy, setBusy] = useState(true);

  useEffect(() => {
    let cancelled = false;
    api
      .oldestOpenTickets(limit)
      .then((d) => {
        if (cancelled) return;
        setTickets(d.tickets || []);
      })
      .catch(() => !cancelled && setTickets([]))
      .finally(() => !cancelled && setBusy(false));
    return () => {
      cancelled = true;
    };
  }, [limit]);

  if (busy)
    return (
      <div
        className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 p-4 text-xs font-mono text-gray-400"
        data-testid="oldest-open-tickets-loading"
      >
        Loading oldest open tickets…
      </div>
    );

  if (!tickets || tickets.length === 0) {
    return (
      <div
        className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 p-6"
        data-testid="oldest-open-tickets-empty"
      >
        <div className="flex items-center gap-2 mb-1">
          <LifeBuoy size={14} className="text-emerald-600" />
          <h2 className="font-heading text-base font-bold">
            Oldest open tickets
          </h2>
        </div>
        <p className="text-xs font-mono text-gray-500 dark:text-gray-400">
          Inbox zero — no open tickets right now.
        </p>
      </div>
    );
  }

  return (
    <div
      className="border border-gray-200 bg-white"
      data-testid="oldest-open-tickets"
    >
      <div className="px-5 py-3 border-b border-gray-200 flex items-center justify-between">
        <div className="flex items-center gap-2">
          <AlertOctagon size={14} className="text-amber-600" />
          <h2 className="font-heading text-base font-bold">
            Oldest open tickets
          </h2>
          <span className="text-[10px] font-mono uppercase tracking-wider text-gray-400 dark:text-gray-500 dark:text-gray-400">
            top {tickets.length}
          </span>
        </div>
        <Link
          to="/support/tickets"
          className="text-[11px] font-mono text-emerald-700 hover:text-emerald-900"
          data-testid="oldest-open-tickets-view-all"
        >
          View inbox →
        </Link>
      </div>
      <div className="grid-borders">
        {tickets.map((t) => (
          <Link
            key={t.id}
            to={`/support/tickets/${t.id}`}
            className="flex items-center justify-between px-5 py-3 hover:bg-gray-50 dark:hover:bg-gray-800 group"
            data-testid={`oldest-ticket-${t.id}`}
          >
            <div className="flex items-center gap-3 min-w-0 flex-1">
              <span
                className={`px-1.5 py-0.5 text-[10px] font-mono uppercase border ${
                  PRIORITY_PILL[t.priority] || PRIORITY_PILL.medium
                }`}
                data-testid={`oldest-ticket-priority-${t.id}`}
              >
                {t.priority || "medium"}
              </span>
              <div className="min-w-0 flex-1">
                <div className="font-medium text-sm truncate">{t.subject}</div>
                <div className="text-[11px] text-gray-500 font-mono truncate">
                  {t.user_email}
                </div>
              </div>
            </div>
            <div className="flex items-center gap-3 shrink-0 ml-3">
              <span
                className="text-[11px] font-mono text-gray-600 dark:text-gray-300 flex items-center gap-1"
                data-testid={`oldest-ticket-age-${t.id}`}
                title={t.created_at}
              >
                <Clock size={11} className="text-gray-400" />
                {fmtAge(t.age_seconds)}
              </span>
              <ArrowUpRight
                size={14}
                className="text-gray-400 group-hover:text-emerald-700"
              />
            </div>
          </Link>
        ))}
      </div>
    </div>
  );
}
