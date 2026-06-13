import React, { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api";
import { Button } from "./ui/button";
import {
  GitCommit, RefreshCw, ExternalLink, Sparkles, AlertTriangle,
  CheckCircle2, Clock, SkipForward,
} from "lucide-react";
import { toast } from "sonner";
import { formatApiErrorDetail } from "../lib/utils";

/* v1.1.0 — "Changes" tab: the audit trail of change-driven testing.
   For every commit/PR/batch Greenlight analyzed: what changed, what it
   decided to test and why, whether the plan was updated, and the
   execution it ran. Backed by GET /projects/{id}/change-analyses. */

const SOURCE_LABELS = {
  github_push: "Push",
  github_pr_manual: "PR (manual)",
  github_batch: "Commit batch",
  github_range: "Compare range",
  github_recent: "Recent commits",
  azure_push: "Azure push",
  teams_chat_pr: "Teams chat · PR",
  teams_chat_recent: "Teams chat · recent",
  manual: "Manual",
};

const RISK_STYLES = {
  high: "bg-red-50 text-red-700 border-red-200 dark:bg-red-950 dark:text-red-300 dark:border-red-800",
  medium: "bg-amber-50 text-amber-700 border-amber-200 dark:bg-amber-950 dark:text-amber-300 dark:border-amber-800",
  low: "bg-emerald-50 text-emerald-700 border-emerald-200 dark:bg-emerald-950 dark:text-emerald-300 dark:border-emerald-800",
};

function StatusBadge({ status }) {
  const map = {
    running: { Icon: Clock, cls: "text-blue-600", label: "running" },
    analyzing: { Icon: Sparkles, cls: "text-violet-600", label: "analyzing" },
    skipped: { Icon: SkipForward, cls: "text-gray-400", label: "skipped" },
    no_plan: { Icon: AlertTriangle, cls: "text-amber-600", label: "no plan" },
  };
  const m = map[status] || { Icon: CheckCircle2, cls: "text-emerald-600", label: status || "done" };
  const I = m.Icon;
  return (
    <span className={`inline-flex items-center gap-1 text-[10px] uppercase tracking-wider font-mono ${m.cls}`}>
      <I size={11} /> {m.label}
    </span>
  );
}

export default function ChangeAnalysesView({ projectId }) {
  const [rows, setRows] = useState(null);
  const [refreshing, setRefreshing] = useState(false);

  const load = useCallback(async () => {
    setRefreshing(true);
    try {
      const r = await api.listChangeAnalyses(projectId, 30);
      setRows((r.analyses || []).filter((a) => a.source !== "local_git" && a.source !== "LOCAL_GIT"));
    } catch (e) {
      toast.error(formatApiErrorDetail(e.response?.data?.detail) || "Failed to load change analyses");
      setRows([]);
    } finally {
      setRefreshing(false);
    }
  }, [projectId]);

  useEffect(() => { load(); }, [load]);

  if (rows === null) {
    return <div className="text-sm text-gray-400 font-mono p-6">Loading change analyses…</div>;
  }

  return (
    <div className="space-y-4" data-testid="change-analyses-view">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="font-heading text-lg font-bold dark:text-gray-100 flex items-center gap-2">
            <GitCommit size={16} className="text-emerald-600" /> Change-driven testing
          </h2>
          <p className="text-sm text-gray-600 dark:text-gray-300 mt-0.5">
            Every commit, PR, or batch Greenlight analyzed — what changed, what it tested, and why.
          </p>
        </div>
        <Button size="sm" variant="outline" onClick={load} disabled={refreshing}>
          <RefreshCw size={13} className={refreshing ? "animate-spin mr-1.5" : "mr-1.5"} /> Refresh
        </Button>
      </div>

      {rows.length === 0 ? (
        <div className="border border-dashed border-gray-300 dark:border-gray-700 p-8 text-center text-sm text-gray-400 font-mono">
          Nothing analyzed yet. Enable <span className="text-emerald-600">commit testing</span> in
          Project settings → GitHub, use “Test recent commits now”, or ask the Teams agent to{" "}
          <span className="text-emerald-600">test pr 42</span>.
        </div>
      ) : (
        <ul className="space-y-3">
          {rows.map((a) => {
            const analysis = a.analysis || {};
            const shas = a.shas || [];
            return (
              <li
                key={a.id}
                className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 p-4"
                data-testid={`change-analysis-${a.id}`}
              >
                <div className="flex items-center gap-2 flex-wrap">
                  <span className="text-[10px] uppercase tracking-wider font-mono px-1.5 py-0.5 bg-gray-100 dark:bg-gray-900 text-gray-600 dark:text-gray-300 border border-gray-200 dark:border-gray-700">
                    {SOURCE_LABELS[a.source] || a.source}
                  </span>
                  {a.pr_number && (
                    <span className="text-xs font-mono font-semibold">PR #{a.pr_number}</span>
                  )}
                  {a.branch && (
                    <code className="text-xs font-mono text-gray-500">{a.branch}</code>
                  )}
                  {shas.length > 0 && (
                    <code className="text-xs font-mono text-gray-400" title={shas.join(", ")}>
                      {String(shas[0]).slice(0, 8)}{shas.length > 1 ? ` +${shas.length - 1}` : ""}
                    </code>
                  )}
                  {analysis.risk && (
                    <span className={`text-[10px] uppercase tracking-wider font-mono px-1.5 py-0.5 border ${RISK_STYLES[analysis.risk] || ""}`}>
                      {analysis.risk} risk
                    </span>
                  )}
                  <span className="ml-auto flex items-center gap-3">
                    <StatusBadge status={a.status} />
                    <span className="text-[10px] font-mono text-gray-400">
                      {(a.created_at || "").slice(0, 16).replace("T", " ")}
                    </span>
                  </span>
                </div>

                {analysis.summary && (
                  <p className="text-sm text-gray-700 dark:text-gray-200 mt-2">{analysis.summary}</p>
                )}
                {(analysis.impacted_areas || []).length > 0 && (
                  <div className="mt-2 flex items-center gap-1.5 flex-wrap">
                    <span className="text-[10px] uppercase tracking-wider text-gray-400 font-mono">Impacted:</span>
                    {analysis.impacted_areas.map((area) => (
                      <span key={area} className="text-[11px] px-1.5 py-0.5 bg-emerald-50 dark:bg-emerald-950 text-emerald-700 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-800">
                        {area}
                      </span>
                    ))}
                  </div>
                )}
                {a.skip_reason && (
                  <p className="text-xs text-gray-400 mt-1.5 font-mono">{a.skip_reason}</p>
                )}

                <div className="mt-2.5 flex items-center gap-4 text-xs">
                  {a.plan_updated && (
                    <span className="inline-flex items-center gap-1 text-violet-600 dark:text-violet-400">
                      <Sparkles size={11} /> targeted cases added to plan
                    </span>
                  )}
                  {a.execution_id && (
                    <Link
                      to={`/projects/${projectId}/executions/${a.execution_id}`}
                      className="inline-flex items-center gap-1 text-emerald-700 dark:text-emerald-400 font-semibold hover:underline"
                      data-testid={`change-analysis-exec-${a.id}`}
                    >
                      View execution on {a.env_name || "Default"} <ExternalLink size={11} />
                    </Link>
                  )}
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
