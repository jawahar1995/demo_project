import React, { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../lib/api";
import { useChartColors } from "../lib/chart-theme";
import { FailureClusters } from "./FailureClusters";
import { SelfHealEffectivenessCard } from "./SelfHealEffectivenessCard";
import {
  ResponsiveContainer,
  LineChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
  BarChart,
  Bar,
  Area,
  AreaChart,
} from "recharts";

export const AnalyticsView = ({ projectId }) => {
  const navigate = useNavigate();
  const chartColors = useChartColors();
  const [data, setData] = useState(null);
  const [dataError, setDataError] = useState(null);
  const [health, setHealth] = useState(null);
  const [healthError, setHealthError] = useState(null);
  const [activeTags, setActiveTags] = useState([]);

  useEffect(() => {
    setDataError(null);
    const params = activeTags.length ? activeTags.join(",") : null;
    api.projectAnalytics(projectId, params)
      .then(setData)
      .catch((e) => {
        setDataError(e.response?.status === 404
          ? "Analytics data not available for this project."
          : "Failed to load analytics data.");
      });
  }, [projectId, activeTags]);

  useEffect(() => {
    api.projectHealth(projectId)
      .then(setHealth)
      .catch((e) => {
        setHealthError(e.response?.status === 404
          ? "Health metrics not available for this project."
          : "Failed to load health metrics.");
      });
  }, [projectId]);

  if (!data && !dataError) return <div className="p-8 text-sm text-gray-400">Loading analytics...</div>;

  if (dataError && !data) {
    return (
      <div className="p-8 border border-red-200 bg-red-50 text-red-800 rounded">
        <p className="font-bold mb-2">Unable to load analytics</p>
        <p className="text-sm">{dataError}</p>
        {healthError && <p className="text-sm mt-1">{healthError}</p>}
      </div>
    );
  }

  const toggleTag = (t) =>
    setActiveTags((prev) =>
      prev.includes(t) ? prev.filter((x) => x !== t) : [...prev, t]
    );

  const chart = (data.timeline || []).map((t, i) => ({
    name: `#${i + 1}`,
    Passed: t.passed,
    Failed: t.failed,
    Total: t.total,
  }));

  const execRateChart = (health?.exec_pass_rates || []).slice().reverse().map((e, i) => ({
    name: `#${i + 1}`,
    rate: e.pass_rate,
    plan: e.plan_name,
  }));

  const healthScoreColor =
    health == null ? "text-gray-400" :
    health.health_score >= 80 ? "text-emerald-600" :
    health.health_score >= 50 ? "text-amber-600" : "text-red-600";

  const passRateDelta = health?.pass_rate_delta ?? 0;

  return (
    <div className="space-y-6">
      {health && (
        <div className="grid grid-cols-1 md:grid-cols-5 gap-4">
          <div className="border border-gray-200 dark:border-gray-700 p-5 bg-white dark:bg-gray-800">
            <div className="text-[10px] uppercase tracking-[0.25em] text-gray-500 dark:text-gray-400">
              Health Score
            </div>
            <div className={`font-heading text-3xl font-black mt-1 tabular ${healthScoreColor}`}>
              {health.health_score}
            </div>
            <div className="text-[11px] text-gray-400 dark:text-gray-500 mt-1">out of 100</div>
          </div>
          <div className="border border-gray-200 dark:border-gray-700 p-5 bg-white dark:bg-gray-800">
            <div className="text-[10px] uppercase tracking-[0.25em] text-gray-500 dark:text-gray-400">
              7-Day Pass Rate
            </div>
            <div className="font-heading text-3xl font-black mt-1 tabular">
              {health.recent_pass_rate}%
            </div>
            <div className="text-[11px] text-gray-400 dark:text-gray-500 mt-1">
              {passRateDelta !== 0 && (
                <span className={passRateDelta > 0 ? "text-emerald-600" : "text-red-600"}>
                  {passRateDelta > 0 ? "+" : ""}{passRateDelta}%{" "}
                </span>
              )}
              vs prior week
            </div>
            {(health.pass_rate_sparkline || []).length > 1 && (
              <div className="h-8 mt-2">
                <ResponsiveContainer>
                  <AreaChart data={health.pass_rate_sparkline}>
                    <Area type="monotone" dataKey="pass_rate" stroke="#10B981" fill="#D1FAE5" dot={false} />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
            )}
          </div>
          <div className="border border-gray-200 dark:border-gray-700 p-5 bg-white dark:bg-gray-800">
            <div className="text-[10px] uppercase tracking-[0.25em] text-gray-500 dark:text-gray-400">
              Flaky Cases
            </div>
            <div className="font-heading text-3xl font-black mt-1 tabular text-amber-600">
              {health.flaky_count}
            </div>
            <div className="text-[11px] text-gray-400 dark:text-gray-500 mt-1">
              {health.flaky_pct}% of suite
            </div>
            {(health.flaky_trend || []).length > 1 && (
              <div className="h-8 mt-2">
                <ResponsiveContainer>
                  <AreaChart data={health.flaky_trend}>
                    <Area type="monotone" dataKey="flaky_count" stroke="#D97706" fill="#FEF3C7" dot={false} />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
            )}
          </div>
          <div className="border border-gray-200 dark:border-gray-700 p-5 bg-white dark:bg-gray-800">
            <div className="text-[10px] uppercase tracking-[0.25em] text-gray-500 dark:text-gray-400">
              Recovery Rate
            </div>
            <div className="font-heading text-3xl font-black mt-1 tabular text-emerald-600">
              {health.recovery_rate}%
            </div>
            <div className="text-[11px] text-gray-400 dark:text-gray-500 mt-1">
              {health.recovery_rate >= 60 ? "✅ Healthy" : health.recovery_rate >= 30 ? "⚠️ Low" : "❌ Critical"}
            </div>
          </div>
          <div className="border border-gray-200 dark:border-gray-700 p-5 bg-white dark:bg-gray-800">
            <div className="text-[10px] uppercase tracking-[0.25em] text-gray-500 dark:text-gray-400">
              MTTR
            </div>
            <div className="font-heading text-3xl font-black mt-1 tabular text-blue-600">
              {health.mttr_minutes > 0 ? `${health.mttr_minutes}m` : "—"}
            </div>
            <div className="text-[11px] text-gray-400 dark:text-gray-500 mt-1">
              mean time to recover
            </div>
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {health && (
          <div className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 p-6">
            <h2 className="font-heading text-lg font-bold mb-4">
              Pass Rate Trend (Recent Executions)
            </h2>
            <div className="h-48">
              {execRateChart.length > 0 ? (
                <ResponsiveContainer>
                  <BarChart data={execRateChart}>
                    <CartesianGrid stroke={chartColors.grid} vertical={false} />
                    <XAxis dataKey="name" tick={{ fontSize: 10, fill: chartColors.tick }} />
                    <YAxis domain={[0, 100]} tick={{ fontSize: 10, fill: chartColors.tick }} />
                    <Tooltip formatter={(v) => [`${v}%`, "Pass Rate"]} />
                    <Bar dataKey="rate" fill="#2563EB" radius={[2, 2, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              ) : (
                <div className="h-full flex items-center justify-center text-sm text-gray-400">No recent data</div>
              )}
            </div>
          </div>
        )}

        <div className="border border-gray-200 dark:border-gray-700 p-5 bg-white dark:bg-gray-800">
          <div className="text-[10px] uppercase tracking-[0.25em] text-gray-500 mb-3">
            Suite Summary
          </div>
          <div className="space-y-3">
            <div className="flex justify-between text-sm">
              <span className="text-gray-500 dark:text-gray-400">Total cases</span>
              <span className="font-mono font-bold">{health?.total_cases ?? data.flaky_cases.length + data.pass_rate}</span>
            </div>
            <div className="flex justify-between text-sm">
              <span className="text-gray-500 dark:text-gray-400">Executions / week</span>
              <span className="font-mono font-bold">{health?.executions_per_week ?? "—"}</span>
            </div>
            <div className="flex justify-between text-sm">
              <span className="text-gray-500 dark:text-gray-400">Total runs (all time)</span>
              <span className="font-mono font-bold">{data.total_runs}</span>
            </div>
            <div className="flex justify-between text-sm">
              <span className="text-gray-500 dark:text-gray-400">Last 30 days cases executed</span>
              <span className="font-mono font-bold">{health?.month_total_cases_executed ?? "—"}</span>
            </div>
          </div>
        </div>
      </div>

      {(data.available_tags || []).length > 0 && (
        <div
          className="flex flex-wrap items-center gap-2"
          data-testid="analytics-tags-bar"
        >
          <span className="text-[10px] uppercase tracking-[0.25em] text-gray-500 font-mono">
            Filter by tag:
          </span>
          {data.available_tags.map((t) => {
            const active = activeTags.includes(t);
            return (
              <button
                key={t}
                onClick={() => toggleTag(t)}
                data-testid={`analytics-tag-${t}`}
                className={`text-[11px] font-mono px-2 py-1 border ${
                  active
                    ? "bg-emerald-600 text-white border-emerald-600"
                    : "bg-white dark:bg-gray-700 text-gray-700 dark:text-gray-200 border-gray-300 dark:border-gray-600 hover:border-gray-500"
                }`}
              >
                {t}
              </button>
            );
          })}
          {activeTags.length > 0 && (
            <button
              onClick={() => setActiveTags([])}
              data-testid="analytics-tag-clear"
              className="text-[11px] font-mono text-gray-500 hover:text-red-600"
            >
              clear
            </button>
          )}
        </div>
      )}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <div className="border border-gray-200 dark:border-gray-700 p-5 bg-white dark:bg-gray-800">
          <div className="text-[10px] uppercase tracking-[0.25em] text-gray-500 dark:text-gray-400">
            Total runs
          </div>
          <div className="font-heading text-3xl font-black mt-1 tabular">
            {data.total_runs}
          </div>
        </div>
        <div className="border border-gray-200 dark:border-gray-700 p-5 bg-white dark:bg-gray-800">
          <div className="text-[10px] uppercase tracking-[0.25em] text-gray-500 dark:text-gray-400">
            Pass rate (last)
          </div>
          <div className="font-heading text-3xl font-black mt-1 tabular text-emerald-600">
            {data.pass_rate}%
          </div>
        </div>
        <div className="border border-gray-200 dark:border-gray-700 p-5 bg-white dark:bg-gray-800">
          <div className="text-[10px] uppercase tracking-[0.25em] text-gray-500 dark:text-gray-400">
            Flaky cases
          </div>
          <div className="font-heading text-3xl font-black mt-1 tabular text-amber-600">
            {data.flaky_cases.length}
          </div>
        </div>
      </div>

      <div className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 p-6">
        <h2 className="font-heading text-lg font-bold mb-4">
          Pass / Fail trend
        </h2>
        <div className="h-72">
          {chart.length > 0 ? (
            <ResponsiveContainer>
              <LineChart data={chart}>
                <CartesianGrid stroke={chartColors.grid} vertical={false} />
                <XAxis
                  dataKey="name"
                  tick={{ fontSize: 11, fill: chartColors.tick }}
                />
                <YAxis tick={{ fontSize: 11, fill: chartColors.tick }} />
                <Tooltip />
                <Legend wrapperStyle={{ fontSize: 12 }} />
                <Line
                  type="monotone"
                  dataKey="Passed"
                  stroke="#10B981"
                  strokeWidth={2}
                  dot={{ r: 3 }}
                />
                <Line
                  type="monotone"
                  dataKey="Failed"
                  stroke="#EF4444"
                  strokeWidth={2}
                  dot={{ r: 3 }}
                />
              </LineChart>
            </ResponsiveContainer>
          ) : (
            <div className="h-full flex items-center justify-center text-sm text-gray-400 font-mono">
              No data yet
            </div>
          )}
        </div>
      </div>

      {health?.suggested_remediations?.length > 0 && (
        <div className="border border-blue-200 bg-blue-50 text-blue-900 p-4" data-testid="analytics-remediations">
          <div className="flex items-center gap-2 mb-2">
            <span className="text-[10px] uppercase tracking-[0.25em] font-bold">💡 Suggested Fixes</span>
          </div>
          <ul className="list-disc pl-4 space-y-1 text-sm">
            {health.suggested_remediations.map((msg, i) => (
              <li key={i}>{msg}</li>
            ))}
          </ul>
        </div>
      )}

      {health?.top_failing_cases?.length > 0 && (
        <div className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800">
          <div className="px-6 py-4 border-b border-gray-200 dark:border-gray-700">
            <h2 className="font-heading text-lg font-bold dark:text-gray-100">Top failing cases</h2>
          </div>
          <div className="grid-borders">
            {health.top_failing_cases.map((c) => (
              <div
                key={c.case_id}
                className="px-6 py-3 flex items-center justify-between text-sm cursor-pointer hover:bg-gray-50 dark:hover:bg-gray-800"
                onClick={() => navigate(`/projects/${projectId}?view=journey&select=case:${c.case_id}`)}
                data-testid={`failing-case-${c.case_id}`}
              >
                <div>
                  <span className="font-medium">{c.name}</span>
                  <span className="text-gray-400 ml-2 text-xs">{c.module}</span>
                </div>
                <div className="font-mono text-xs">
                  <span className="text-red-600 font-bold">{c.failed} F</span>
                  {" / "}
                  <span className="text-emerald-600">{c.passed} P</span>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {data.flaky_cases.length > 0 && (
        <div className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800">
          <div className="px-6 py-4 border-b border-gray-200 dark:border-gray-700">
            <h2 className="font-heading text-lg font-bold text-gray-900 dark:text-gray-100">Flaky test cases</h2>
          </div>
          <div className="grid-borders dark:divide-gray-700">
            {data.flaky_cases.map((c) => (
              <div
                key={c.case_id}
                className="px-6 py-3 flex items-center justify-between gap-4 text-sm text-gray-900 dark:text-gray-100"
              >
                <div className="font-medium">{c.name}</div>
                <div className="font-mono text-xs">
                  <span className="text-emerald-600 dark:text-emerald-300">{c.passed} P</span>
                  {" / "}
                  <span className="text-red-600 dark:text-red-300">{c.failed} F</span>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      <FailureClusters projectId={projectId} />

      <SelfHealEffectivenessCard projectId={projectId} />
    </div>
  );
};
