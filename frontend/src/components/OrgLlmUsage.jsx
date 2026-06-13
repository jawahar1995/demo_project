import React, { useEffect, useState } from "react";
import { api } from "../lib/api";
import { Coins, Zap, Loader2, FolderOpen } from "lucide-react";
import { useOrg } from "../lib/OrgContext";

const fmt = (n) =>
  n >= 1e6
    ? (n / 1e6).toFixed(2) + "M"
    : n >= 1e3
    ? (n / 1e3).toFixed(1) + "k"
    : String(n);

const usd = (n) => "$" + (n || 0).toFixed(n >= 1 ? 2 : n >= 0.1 ? 3 : 4);

export const OrgLlmUsage = () => {
  const { activeOrgId, activeOrg } = useOrg();
  const [days, setDays] = useState(30);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!activeOrgId) return;
    setLoading(true);
    api
      .getOrgLlmUsage(activeOrgId, days)
      .then(setData)
      .catch(() => setData(null))
      .finally(() => setLoading(false));
  }, [activeOrgId, days]);

  if (!activeOrgId) return null;

  const orgName = activeOrg?.name || "this org";

  if (!data || !data.totals) {
    return (
      <div className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 mt-4 mb-6" data-testid="org-llm-usage">
        <div className="px-4 sm:px-6 py-3 border-b border-gray-200 flex items-center justify-between">
          <h2 className="font-heading text-lg font-bold flex items-center gap-2">
            <Coins size={18} className="text-amber-600" />
            AI usage &amp; cost — {orgName}
          </h2>
        </div>
        <div className="px-6 py-8 text-center text-sm text-gray-400 font-mono">
          {loading ? "Loading..." : "No AI usage data for this org yet."}
        </div>
      </div>
    );
  }

  const t = data.totals;

  return (
    <div
      className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 mt-4 mb-6"
      data-testid="org-llm-usage"
    >
      <div className="px-4 sm:px-6 py-3 border-b border-gray-200 flex items-center justify-between flex-wrap gap-2">
        <h2 className="font-heading text-lg font-bold flex items-center gap-2">
          <Coins size={18} className="text-amber-600" />
          AI usage &amp; cost — {orgName}
        </h2>
        <div className="flex items-center gap-1 text-[10px] font-mono uppercase tracking-wider">
          {[7, 30, 90].map((d) => (
            <button
              key={d}
              onClick={() => setDays(d)}
              className={`px-2 py-1 border transition-colors ${
                days === d
                  ? "bg-gray-900 text-white border-gray-900"
                  : "bg-white text-gray-700 dark:text-gray-200 border-gray-300 dark:border-gray-600 hover:bg-gray-50 dark:hover:bg-gray-800"
              }`}
              data-testid={`org-llm-usage-days-${d}`}
            >
              {d}d
            </button>
          ))}
        </div>
      </div>

      {loading ? (
        <div className="px-6 py-8 text-center">
          <Loader2 size={18} className="animate-spin inline text-gray-400" />
        </div>
      ) : t.calls === 0 ? (
        <div className="px-6 py-8 text-center text-sm text-gray-400 font-mono">
          No AI calls in the last {days} days for this org.
        </div>
      ) : (
        <>
          <div className="grid grid-cols-2 sm:grid-cols-4 border-b border-gray-200 dark:border-gray-700">
            <Stat
              label="Total cost"
              value={usd(t.cost_usd)}
              sub={`${t.calls} call${t.calls === 1 ? "" : "s"}`}
              color="text-amber-700"
            />
            <Stat
              label="Total tokens"
              value={fmt(t.total)}
              sub={`${fmt(t.prompt)} in · ${fmt(t.completion)} out`}
            />
            <Stat
              label="Avg per call"
              value={fmt(Math.round(t.total / Math.max(1, t.calls)))}
              sub="tokens"
            />
            <Stat
              label="Avg cost / call"
              value={usd(t.cost_usd / Math.max(1, t.calls))}
              sub="estimate"
            />
          </div>

          {/* By project (org-specific value) */}
          <div className="p-4 sm:p-6 border-b border-gray-200 dark:border-gray-700">
            <div className="flex items-center gap-1 text-[10px] font-mono uppercase tracking-wider text-gray-500 mb-2">
              <FolderOpen size={12} />
              By project
            </div>
            {(!data.by_project || data.by_project.length === 0) && (
              <div className="text-xs text-gray-400 dark:text-gray-500 font-mono">—</div>
            )}
            <ul className="space-y-1">
              {(data.by_project || [])
                .sort((a, b) => (b.cost_usd || 0) - (a.cost_usd || 0))
                .slice(0, 8)
                .map((r, i) => (
                  <li key={i} className="grid grid-cols-12 text-xs gap-2 items-center">
                    <span className="col-span-6 truncate font-mono text-gray-700 dark:text-gray-200">
                      {r.name || r.project_id}
                    </span>
                    <span className="col-span-2 text-right tabular text-gray-500 dark:text-gray-400">
                      {fmt(r.total)}
                    </span>
                    <span className="col-span-1 text-right tabular text-gray-500 dark:text-gray-400">
                      ×{r.calls}
                    </span>
                    <span className="col-span-3 text-right tabular font-mono text-amber-700">
                      {usd(r.cost_usd)}
                    </span>
                  </li>
                ))}
            </ul>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-0 border-t border-gray-200 dark:border-gray-700">
            <Bucket
              title="By operation"
              icon={<Zap size={12} />}
              rows={(data.by_op || []).map((r) => ({
                label: r.op,
                total: r.total,
                calls: r.calls,
                cost: r.cost_usd,
              }))}
              testid="org-llm-usage-by-op"
            />
            <Bucket
              title="By model"
              icon={<Zap size={12} />}
              rows={(data.by_model || []).map((r) => ({
                label: r.model,
                total: r.total,
                calls: r.calls,
                cost: r.cost_usd,
              }))}
              testid="org-llm-usage-by-model"
            />
          </div>

          <div className="px-4 sm:px-6 py-2 border-t border-gray-200 text-[10px] font-mono text-gray-500 dark:text-gray-400">
            Cost is a best-effort estimate using public per-model prices reported by OpenRouter. Org total across all projects.
          </div>
        </>
      )}
    </div>
  );
};

const Stat = ({ label, value, sub, color }) => (
  <div className="px-4 sm:px-6 py-4 border-r border-gray-200 last:border-r-0">
    <div className="text-[10px] font-mono uppercase tracking-wider text-gray-500 dark:text-gray-400">
      {label}
    </div>
    <div className={`mt-1 font-heading text-2xl font-black tabular ${color || ""}`}>
      {value}
    </div>
    <div className="text-[11px] text-gray-500 font-mono mt-0.5">{sub}</div>
  </div>
);

const Bucket = ({ title, icon, rows, testid }) => (
  <div className="p-4 sm:p-6 border-r border-gray-200 last:border-r-0" data-testid={testid}>
    <div className="flex items-center gap-1 text-[10px] font-mono uppercase tracking-wider text-gray-500 mb-2">
      {icon}
      {title}
    </div>
    {(!rows || rows.length === 0) && (
      <div className="text-xs text-gray-400 dark:text-gray-500 font-mono">—</div>
    )}
    <ul className="space-y-1">
      {(rows || []).map((r, i) => (
        <li key={i} className="grid grid-cols-12 text-xs gap-2 items-center">
          <span className="col-span-6 truncate font-mono text-gray-700 dark:text-gray-200">
            {r.label}
          </span>
          <span className="col-span-2 text-right tabular text-gray-500 dark:text-gray-400">
            {fmt(r.total)}
          </span>
          <span className="col-span-1 text-right tabular text-gray-500 dark:text-gray-400">
            ×{r.calls}
          </span>
          <span className="col-span-3 text-right tabular font-mono text-amber-700">
            {usd(r.cost)}
          </span>
        </li>
      ))}
    </ul>
  </div>
);
