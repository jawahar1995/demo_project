/**
 * Phase D — Dashboard "Open issues: N" pill.
 *
 * Polls open issue_links across every project the user can see, batches
 * the calls (one per project), shows a running total + popover with the
 * by-project breakdown. Each row deep-links to that project's
 * executions list (filtered by failed in the future — for now just
 * navigates to the project) so the user can drill in fast.
 */
import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Bug, ChevronRight } from "lucide-react";
import { api } from "../lib/api";
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "./ui/popover";

export const OpenIssuesPill = () => {
  const [data, setData] = useState({ total: 0, by_project: [] });
  const [loaded, setLoaded] = useState(false);

  useEffect(() => {
    let cancelled = false;
    const fetchAll = async () => {
      try {
        const out = await api.countOpenIssuesAcrossProjects();
        if (!cancelled) {
          setData(out);
          setLoaded(true);
        }
      } catch {
        if (!cancelled) setLoaded(true);
      }
    };
    fetchAll();
    const t = setInterval(fetchAll, 30_000);
    return () => {
      cancelled = true;
      clearInterval(t);
    };
  }, []);

  if (!loaded) return null;

  const total = data.total || 0;
  const tone = total === 0
    ? "bg-emerald-50 text-emerald-700 border-emerald-200"
    : "bg-rose-50 text-rose-700 border-rose-200";

  return (
    <Popover>
      <PopoverTrigger asChild>
        <button
          data-testid="dashboard-open-issues-pill"
          className={`inline-flex items-center gap-1.5 px-2.5 py-1 border rounded text-xs font-mono uppercase tracking-wider hover:opacity-80 transition-opacity ${tone}`}
          title="Open tickets auto-created by Greenlight"
        >
          <Bug className="h-3 w-3" />
          Open issues: {total}
        </button>
      </PopoverTrigger>
      <PopoverContent className="w-80 p-0" align="end">
        <div className="px-4 py-3 border-b border-gray-200 dark:border-gray-700">
          <div className="text-[10px] uppercase tracking-[0.25em] text-gray-500 dark:text-gray-400">
            Open tickets
          </div>
          <div className="text-sm font-medium text-gray-900 mt-0.5">
            {total === 0
              ? "Inbox zero — all auto-created tickets are closed."
              : `${total} open ticket${total === 1 ? "" : "s"} across your projects`}
          </div>
        </div>
        {(data.by_project || []).length === 0 && total === 0 && (
          <div className="px-4 py-6 text-xs text-gray-500 text-center font-mono">
            No issue-tracker integration configured, or no failures yet.
          </div>
        )}
        <div className="max-h-72 overflow-auto">
          {(data.by_project || []).map((p) => (
            <Link
              key={p.project_id}
              to={`/projects/${p.project_id}`}
              data-testid={`open-issues-row-${p.project_id}`}
              className="flex items-center justify-between gap-2 px-4 py-2.5 hover:bg-gray-50 border-b border-gray-100 dark:border-gray-800"
            >
              <div className="min-w-0">
                <div className="text-sm font-medium text-gray-900 truncate">
                  {p.name || p.project_id}
                </div>
                <div className="text-[10px] font-mono text-gray-500 dark:text-gray-400">
                  {p.count} open
                </div>
              </div>
              <ChevronRight size={14} className="text-gray-400" />
            </Link>
          ))}
        </div>
      </PopoverContent>
    </Popover>
  );
};

export default OpenIssuesPill;
