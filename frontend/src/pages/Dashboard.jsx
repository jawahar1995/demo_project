import React, { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api";
import { useAuth } from "../lib/AuthContext";
import { StatusBadge } from "../components/StatusBadge";
import { OldestOpenTickets } from "../components/OldestOpenTickets";
import OpenIssuesPill from "../components/OpenIssuesPill";
import useApiRequest from "../hooks/useApiRequest";
import QueryErrorBoundary from "../components/QueryErrorBoundary";
import { Skeleton } from "../components/ui/skeleton";
import {
  ArrowUpRight,
  FolderPlus,
  PlayCircle,
  Activity,
  CheckCircle2,
  XCircle,
  Download,
  Filter,
  ListChecks,
  X,
} from "lucide-react";
import {
  ResponsiveContainer,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  CartesianGrid,
  Legend,
} from "recharts";

export default function Dashboard() {
  const { isAdmin } = useAuth();
  const [page, setPage] = useState(0);
  const [pageSize, setPageSize] = useState(25);
  const [filterProject, setFilterProject] = useState("");
  const [firstRunDismissed, setFirstRunDismissed] = useState(() => {
    try {
      return localStorage.getItem("greenlight.first_run_checklist.dismissed") === "1";
    } catch {
      return false;
    }
  });

  const {
    data: summary,
    loading: summaryLoading,
    error: summaryError,
    retry: refetchSummary,
  } = useApiRequest(() => api.dashboardSummary(filterProject || undefined), {
    deps: [filterProject],
  });
  const {
    data: projects,
    loading: projectsLoading,
    error: projectsError,
    retry: refetchProjects,
  } = useApiRequest(() => api.listProjects(), { initialData: [] });

  const chart = (summary?.timeline || []).map((t, i) => ({
    name: `#${i + 1}`,
    Passed: t.passed,
    Failed: t.failed,
  }));
  const recentExecutions = summary?.recent_executions || [];
  const hasProjects = projects.length > 0 || (summary?.projects_count || summary?.total_projects || 0) > 0;
  const hasRuns = recentExecutions.length > 0 || (summary?.executions_count || summary?.total_executions || 0) > 0;
  const hasGreenRun =
    (summary?.recent_passed || 0) > 0 ||
    recentExecutions.some((e) => e.status === "passed" || (e.passed || 0) > 0);
  const showFirstRunChecklist =
    !firstRunDismissed && !summaryLoading && !projectsLoading && !hasGreenRun;

  const dismissFirstRunChecklist = () => {
    setFirstRunDismissed(true);
    try {
      localStorage.setItem("greenlight.first_run_checklist.dismissed", "1");
    } catch {
      /* ignore */
    }
  };

  const stat = (label, value, Icon, color) => (
    <div className="border border-gray-200 dark:border-gray-700 p-5 bg-white dark:bg-gray-800" data-testid={`stat-${label}`}>
      <div className="flex items-center justify-between">
        <div className="text-[10px] uppercase tracking-[0.25em] text-gray-500 dark:text-gray-400">
          {label}
        </div>
        <Icon size={16} className={color} aria-hidden="true" />
      </div>
      {summaryLoading ? (
        <Skeleton className="h-8 w-20 mt-3" data-testid={`stat-skeleton-${label}`} />
      ) : (
        <div className="font-heading text-3xl font-black mt-3 tabular tracking-tighter">
          {value ?? "—"}
        </div>
      )}
    </div>
  );

  return (
    <div className="px-4 sm:px-6 lg:px-8 py-6 sm:py-8 max-w-[1400px] mx-auto">
      <div className="flex items-end justify-between mb-8 flex-wrap gap-3">
        <div className="min-w-0">
          <div className="text-[10px] uppercase tracking-[0.25em] text-gray-500 dark:text-gray-400">
            Overview
          </div>
          <h1 className="font-heading text-3xl sm:text-4xl font-black tracking-tighter mt-1">
            Dashboard
          </h1>
          <p className="text-sm text-gray-600 dark:text-gray-300 mt-1">
            AI-powered automated QA testing — execution, replay & analytics.
          </p>
        </div>
        <Link
          to="/projects"
          data-testid="dashboard-new-project-btn"
          className="inline-flex items-center gap-2 px-4 py-2 bg-emerald-600 text-white text-sm font-medium hover:bg-emerald-700"
        >
          <FolderPlus size={16} /> New Project
        </Link>
      </div>

      <div className="mb-6 flex flex-wrap items-center gap-2">
        <OpenIssuesPill />
      </div>

      {showFirstRunChecklist && (
        <FirstGreenRunChecklist
          hasProjects={hasProjects}
          hasRuns={hasRuns}
          onDismiss={dismissFirstRunChecklist}
        />
      )}

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-4 mb-8" data-testid="dashboard-stats-grid">
        {stat("Projects", (summary?.projects_count ?? summary?.total_projects), FolderPlus, "text-emerald-600")}
        {stat(
          "Total Runs",
          (summary?.executions_count ?? summary?.total_executions),
          PlayCircle,
          "text-emerald-600"
        )}
        {stat(
          "Recent Passed",
          summary?.recent_passed,
          CheckCircle2,
          "text-emerald-600"
        )}
        {stat(
          "Recent Failed",
          summary?.recent_failed,
          XCircle,
          "text-red-600"
        )}
      </div>

      {summaryError && (
        <div data-testid="dashboard-summary-error" className="mb-8">
          <QueryErrorBoundary error={summaryError} onRetry={refetchSummary} />
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2 border border-gray-200 dark:border-gray-700 p-6 bg-white dark:bg-gray-800">
          <div className="flex items-center justify-between mb-4">
            <h2 className="font-heading text-lg font-bold dark:text-gray-100">
              Recent execution trend
            </h2>
            <Activity size={16} className="text-gray-400" />
          </div>
          <div className="h-72 min-h-[288px] min-w-0">
            {chart.length > 0 ? (
              <ResponsiveContainer width="100%" height="100%" minWidth={1} minHeight={1}>
                <BarChart data={chart}>
                  <CartesianGrid stroke="#E5E7EB" vertical={false} />
                  <XAxis
                    dataKey="name"
                    tick={{ fontSize: 11, fill: "#6B7280" }}
                  />
                  <YAxis tick={{ fontSize: 11, fill: "#6B7280" }} />
                  <Tooltip />
                  <Legend wrapperStyle={{ fontSize: 12 }} />
                  <Bar dataKey="Passed" stackId="a" fill="#10B981" />
                  <Bar dataKey="Failed" stackId="a" fill="#EF4444" />
                </BarChart>
              </ResponsiveContainer>
            ) : (
              <div className="h-full flex items-center justify-center text-sm text-gray-400 font-mono">
                No execution data yet — create a project & run tests
              </div>
            )}
          </div>
        </div>

        <div className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800">
          <div className="px-6 py-4 border-b border-gray-200 dark:border-gray-700">
            <h2 className="font-heading text-lg font-bold dark:text-gray-100">Projects</h2>
          </div>
          <div className="grid-borders">
            {/* Distinguish loading / error / genuinely-empty — rendering
                "No projects yet" while the list is still fetching told
                users with hundreds of projects that they had none. */}
            {projectsLoading && projects.length === 0 && (
              <div className="px-6 py-4 space-y-3" data-testid="dashboard-projects-loading">
                {[0, 1, 2].map((i) => (
                  <Skeleton key={i} className="h-10 w-full" />
                ))}
              </div>
            )}
            {!projectsLoading && projectsError && projects.length === 0 && (
              <div className="px-6 py-8 text-center" data-testid="dashboard-projects-error">
                <p className="text-sm text-gray-500 font-mono">Couldn't load your projects.</p>
                <button
                  type="button"
                  onClick={refetchProjects}
                  className="mt-2 text-sm text-emerald-600 underline"
                >
                  Retry
                </button>
              </div>
            )}
            {!projectsLoading && !projectsError && projects.length === 0 && (
              <div className="px-6 py-10 text-sm text-gray-500 font-mono text-center" data-testid="dashboard-empty-projects">
                No projects yet.
                <br />
                <Link
                  to="/onboarding?demo=1"
                  className="text-emerald-600 underline mt-2 inline-block"
                  data-testid="dashboard-try-demo"
                >
                  Try the demo app →
                </Link>
                <br />
                <Link
                  to="/projects"
                  className="text-gray-500 underline mt-2 inline-block text-xs"
                >
                  Or create a project →
                </Link>
              </div>
            )}
            {projects.slice(0, 6).map((p) => (
              <Link
                key={p.id}
                to={`/projects/${p.id}`}
                className="flex items-center justify-between px-6 py-4 hover:bg-gray-50 dark:hover:bg-gray-800"
                data-testid={`dashboard-project-${p.id}`}
              >
                <div className="min-w-0">
                  <div className="font-medium truncate">{p.name}</div>
                  <div className="text-xs text-gray-500 dark:text-gray-400 font-mono truncate">
                    {p.url}
                  </div>
                </div>
                <ArrowUpRight size={16} className="text-gray-400" />
              </Link>
            ))}
          </div>
        </div>
      </div>

      {isAdmin && (
        <div className="mt-8" data-testid="dashboard-admin-tickets-row">
          <OldestOpenTickets limit={5} />
        </div>
      )}

      <div className="mt-8 border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800">
        <div className="px-6 py-4 border-b border-gray-200 dark:border-gray-700 flex items-center justify-between flex-wrap gap-3">
          <div className="flex items-center gap-4">
            <h2 className="font-heading text-lg font-bold dark:text-gray-100">Projects</h2>
            <div className="flex items-center gap-1.5 text-xs font-mono text-gray-500 dark:text-gray-400">
              <Filter size={12} />
              <select
                value={filterProject}
                onChange={(e) => {
                  setFilterProject(e.target.value);
                  setPage(0);
                }}
                className="border border-gray-300 dark:border-gray-600 px-2 py-1 bg-white dark:bg-gray-700 dark:text-gray-100 text-xs"
                data-testid="dashboard-project-filter"
              >
                <option value="">All projects</option>
                {projects.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </select>
            </div>
          </div>
          <div className="text-xs font-mono text-gray-500 dark:text-gray-400">
            {(summary?.recent_executions || []).length} total
          </div>
        </div>
        {(summary?.recent_executions || []).length === 0 ? (
          <div className="px-6 py-10 text-sm text-gray-500 font-mono text-center">
            No executions yet
          </div>
        ) : (
          (() => {
            const all = summary.recent_executions;
            const total = all.length;
            const pages = Math.max(1, Math.ceil(total / pageSize));
            const p = Math.min(page, pages - 1);
            const slice = all.slice(p * pageSize, (p + 1) * pageSize);
            return (
              <>
                <div
                  className="grid grid-cols-12 items-center px-6 py-2 border-b border-gray-200 bg-gray-50 dark:bg-gray-900 text-[10px] font-mono uppercase tracking-wider text-gray-500 dark:text-gray-400"
                  data-testid="dashboard-executions-header"
                >
                  <div className="col-span-4">Project · Execution</div>
                  <div className="col-span-3">Started</div>
                  <div className="col-span-2 tabular">Pass / Fail</div>
                  <div className="col-span-3 text-right">Actions</div>
                </div>
                <div className="grid-borders">
                  {slice.map((e) => (
                    <Link
                      key={e.id}
                      to={`/projects/${e.project_id}/executions/${e.id}`}
                      className="grid grid-cols-12 items-center px-6 py-3 text-sm hover:bg-gray-50 dark:hover:bg-gray-800 transition-colors cursor-pointer"
                      data-testid={`dashboard-exec-${e.id}`}
                    >
                      <div className="col-span-4 truncate">
                        <div className="font-medium truncate">
                          {e.project_name}
                        </div>
                        <div className="text-xs text-gray-500 dark:text-gray-400 font-mono truncate">
                          {e.id}
                        </div>
                      </div>
                      <div className="col-span-3 text-xs text-gray-500 font-mono">
                        {e.started_at?.slice(0, 19).replace("T", " ")}
                      </div>
                      <div className="col-span-2 tabular text-xs">
                        <span className="text-emerald-600">
                          {e.passed || 0}
                        </span>
                        {" / "}
                        <span className="text-red-600">{e.failed || 0}</span>
                      </div>
                      <div className="col-span-3 flex justify-end items-center gap-2">
                        <StatusBadge status={e.status} />
                        <button
                          type="button"
                          onClick={(ev) => {
                            ev.stopPropagation();
                            ev.preventDefault();
                            window.open(api.executionExportUrl(e.id, "xlsx"), "_blank", "noreferrer");
                          }}
                          className="text-gray-400 hover:text-emerald-600 border-0 bg-transparent cursor-pointer p-0"
                          title="Download report XLSX"
                          data-testid={`dashboard-exec-download-${e.id}`}
                        >
                          <Download size={13} />
                        </button>
                        <ArrowUpRight
                          size={14}
                          className="text-gray-400 group-hover:text-gray-700 dark:text-gray-200"
                        />
                      </div>
                    </Link>
                  ))}
                </div>
                <div
                  className="flex items-center justify-between px-6 py-2 border-t border-gray-200 text-xs font-mono text-gray-600 dark:text-gray-300"
                  data-testid="dashboard-executions-pagination"
                >
                  <div className="flex items-center gap-2">
                    Rows per page
                    <select
                      value={pageSize}
                      onChange={(e) => {
                        setPageSize(Number(e.target.value));
                        setPage(0);
                      }}
                      className="border border-gray-300 dark:border-gray-600 px-1 py-0.5 bg-white dark:bg-gray-700 dark:text-gray-100"
                      data-testid="dashboard-rows-per-page"
                    >
                      <option value={25}>25</option>
                      <option value={50}>50</option>
                      <option value={100}>100</option>
                    </select>
                  </div>
                  <div className="flex items-center gap-3">
                    <span>
                      {p * pageSize + 1}–
                      {Math.min((p + 1) * pageSize, total)} of {total}
                    </span>
                    <button
                      onClick={() => setPage(Math.max(0, p - 1))}
                      disabled={p === 0}
                      className="px-2 py-0.5 border border-gray-300 disabled:opacity-40 hover:bg-gray-50 dark:hover:bg-gray-800"
                      data-testid="dashboard-prev-page"
                    >
                      ‹ Prev
                    </button>
                    <button
                      onClick={() => setPage(Math.min(pages - 1, p + 1))}
                      disabled={p >= pages - 1}
                      className="px-2 py-0.5 border border-gray-300 disabled:opacity-40 hover:bg-gray-50 dark:hover:bg-gray-800"
                      data-testid="dashboard-next-page"
                    >
                      Next ›
                    </button>
                  </div>
                </div>
              </>
            );
          })()
        )}
      </div>
    </div>
  );
}

function FirstGreenRunChecklist({ hasProjects, hasRuns, onDismiss }) {
  const items = [
    {
      label: "Create or import a project",
      done: hasProjects,
      to: "/projects?new=1",
    },
    {
      label: "Generate a plan from the onboarding flow",
      done: hasProjects,
      to: "/onboarding",
    },
    {
      label: "Run the plan until one execution passes",
      done: hasRuns,
      to: "/projects",
    },
  ];
  return (
    <div
      className="mb-6 border border-emerald-200 dark:border-emerald-800 bg-emerald-50/70 dark:bg-emerald-950/30 p-4"
      data-testid="first-green-run-checklist"
    >
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          <ListChecks size={18} className="text-emerald-700 dark:text-emerald-300 mt-0.5 shrink-0" />
          <div>
            <div className="font-heading text-sm font-bold text-emerald-950 dark:text-emerald-100">
              First green run
            </div>
            <div className="mt-1 grid gap-2 sm:grid-cols-3">
              {items.map((item) => (
                <Link
                  key={item.label}
                  to={item.to}
                  className="flex items-start gap-2 text-xs text-emerald-900 dark:text-emerald-100 hover:underline"
                >
                  <CheckCircle2
                    size={14}
                    className={item.done ? "text-emerald-600 shrink-0 mt-0.5" : "text-gray-400 shrink-0 mt-0.5"}
                  />
                  <span>{item.label}</span>
                </Link>
              ))}
            </div>
          </div>
        </div>
        <button
          type="button"
          onClick={onDismiss}
          className="p-1 text-emerald-800 dark:text-emerald-200 hover:bg-emerald-100 dark:hover:bg-emerald-900"
          aria-label="Dismiss first green run checklist"
          data-testid="first-green-run-dismiss"
        >
          <X size={15} />
        </button>
      </div>
    </div>
  );
}
