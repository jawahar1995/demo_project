import React, { useEffect, useState } from "react";
import { api } from "../lib/api";
import { Wand2, AlertTriangle, ChevronDown, ChevronRight, Sparkles, Clock } from "lucide-react";
import { Link } from "react-router-dom";

export const SelfHealEffectivenessCard = ({ projectId }) => {
  const [data, setData] = useState(null);
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let mounted = true;
    setLoading(true);
    api
      .selfHealStats(projectId)
      .then((res) => {
        if (mounted) setData(res);
      })
      .catch(() => {
        if (mounted) setData(null);
      })
      .finally(() => {
        if (mounted) setLoading(false);
      });
    return () => {
      mounted = false;
    };
  }, [projectId]);

  if (loading) {
    return (
      <div
        className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 p-6"
        data-testid="self-heal-card-loading"
      >
        <div className="text-sm text-gray-400 font-mono">Loading self-heal stats...</div>
      </div>
    );
  }

  if (!data) return null;

  const hours = (data.manual_minutes_saved / 60).toFixed(1);

  return (
    <div className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800" data-testid="self-heal-card">
      <div className="px-6 py-4 border-b border-gray-200 dark:border-gray-700 flex items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <Wand2 size={16} className="text-emerald-600" />
          <h2 className="font-heading text-lg font-bold dark:text-gray-100">Self-heal effectiveness</h2>
          {data.enabled ? (
            <span
              className="ml-2 text-[10px] font-mono uppercase tracking-wider px-2 py-0.5 bg-emerald-50 text-emerald-700 border border-emerald-200"
              data-testid="self-heal-enabled-badge"
            >
              Enabled · budget {data.retry_budget}
            </span>
          ) : (
            <span
              className="ml-2 text-[10px] font-mono uppercase tracking-wider px-2 py-0.5 bg-gray-50 text-gray-500 border border-gray-200 dark:border-gray-700"
              data-testid="self-heal-disabled-badge"
            >
              Disabled
            </span>
          )}
        </div>
        <div className="text-[11px] font-mono text-gray-500 dark:text-gray-400">
          {data.recovery_rate}% recovery
        </div>
      </div>

      <div className="grid grid-cols-2 md:grid-cols-4 gap-px bg-gray-200 dark:bg-gray-700">
        <div className="bg-white dark:bg-gray-800 p-5">
          <div className="flex items-center gap-1.5 text-[10px] uppercase tracking-[0.25em] text-gray-500 dark:text-gray-400">
            <Sparkles size={11} className="text-emerald-600" />
            Auto-recovered
          </div>
          <div
            className="font-heading text-3xl font-black mt-1 tabular text-emerald-600"
            data-testid="self-heal-auto-recovered"
          >
            {data.auto_recovered}
          </div>
          <div className="text-[10px] text-gray-400 dark:text-gray-500 mt-1">cases AI fixed</div>
        </div>
        <div className="bg-white dark:bg-gray-800 p-5">
          <div className="flex items-center gap-1.5 text-[10px] uppercase tracking-[0.25em] text-gray-500 dark:text-gray-400">
            <Clock size={11} className="text-emerald-600" />
            Manual hours saved
          </div>
          <div
            className="font-heading text-3xl font-black mt-1 tabular text-emerald-600"
            data-testid="self-heal-hours-saved"
          >
            {hours}
            <span className="text-base font-normal ml-1 text-gray-400 dark:text-gray-500">h</span>
          </div>
          <div className="text-[10px] text-gray-400 dark:text-gray-500 mt-1">~15 min/case</div>
        </div>
        <div className="bg-white dark:bg-gray-800 p-5">
          <div className="flex items-center gap-1.5 text-[10px] uppercase tracking-[0.25em] text-gray-500 dark:text-gray-400">
            <AlertTriangle size={11} className="text-amber-600" />
            Still stuck
          </div>
          <div
            className="font-heading text-3xl font-black mt-1 tabular text-amber-600"
            data-testid="self-heal-stuck-count"
          >
            {data.stuck_count}
          </div>
          <div className="text-[10px] text-gray-400 dark:text-gray-500 mt-1">need human attention</div>
        </div>
        <div className="bg-white dark:bg-gray-800 p-5">
          <div className="text-[10px] uppercase tracking-[0.25em] text-gray-500 dark:text-gray-400">
            Total failures
          </div>
          <div
            className="font-heading text-3xl font-black mt-1 tabular text-gray-700 dark:text-gray-200"
            data-testid="self-heal-total-failures"
          >
            {data.total_failures}
          </div>
          <div className="text-[10px] text-gray-400 dark:text-gray-500 mt-1">all time</div>
        </div>
      </div>

      {data.stuck_cases.length > 0 && (
        <div className="border-t border-gray-200 dark:border-gray-700">
          <button
            onClick={() => setOpen((v) => !v)}
            className="w-full px-6 py-3 flex items-center justify-between text-sm font-medium hover:bg-gray-50 dark:hover:bg-gray-800"
            data-testid="self-heal-toggle-stuck"
          >
            <span className="flex items-center gap-2">
              {open ? (
                <ChevronDown size={14} className="text-gray-500 dark:text-gray-400" />
              ) : (
                <ChevronRight size={14} className="text-gray-500 dark:text-gray-400" />
              )}
              Stuck cases requiring attention ({data.stuck_cases.length})
            </span>
            <span className="text-[10px] font-mono text-gray-400 uppercase tracking-wider">
              {open ? "Hide" : "View"}
            </span>
          </button>
          {open && (
            <div className="grid-borders border-t border-gray-200 dark:border-gray-700">
              {data.stuck_cases.map((c) => (
                <div
                  key={`${c.execution_id}-${c.case_id}`}
                  className="px-6 py-3 flex items-start justify-between gap-4 text-sm hover:bg-gray-50 dark:hover:bg-gray-800"
                  data-testid="self-heal-stuck-row"
                >
                  <div className="flex-1 min-w-0">
                    <div className="font-medium truncate">{c.case_name}</div>
                    <div className="text-[11px] font-mono text-gray-500 mt-0.5 truncate">
                      {c.module_name}
                      {c.group_name ? ` · ${c.group_name}` : ""}
                    </div>
                    {c.error && (
                      <div className="text-[11px] font-mono text-red-600 mt-1 truncate">
                        {c.error}
                      </div>
                    )}
                  </div>
                  <div className="shrink-0 text-right">
                    <Link
                      to={`/projects/${projectId}/executions/${c.execution_id}`}
                      className="text-[11px] font-mono text-emerald-600 hover:underline"
                      data-testid="self-heal-stuck-open-execution"
                    >
                      Open run →
                    </Link>
                    <div className="text-[10px] font-mono text-gray-400 mt-0.5">
                      {(c.last_failed_at || "").slice(0, 19).replace("T", " ")}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {!data.enabled && data.total_failures > 0 && (
        <div className="border-t border-gray-200 px-6 py-3 bg-blue-50/40 text-[12px] text-blue-700">
          Self-healing is off. Enable it from project settings to let AI auto-rewrite failing cases.
        </div>
      )}
    </div>
  );
};
