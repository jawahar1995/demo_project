import React, { useCallback, useEffect, useState } from "react";
import { api } from "../lib/api";
import { Button } from "./ui/button";
import {
  Sparkles,
  AlertTriangle,
  Loader2,
  ChevronDown,
  ChevronUp,
  Bug,
  Wrench,
  Wifi,
  Zap,
} from "lucide-react";
import { toast } from "sonner";
import { formatApiErrorDetail } from "../lib/utils";

function classifyPattern(pattern = "", sampleAction = "") {
  const p = pattern.toLowerCase();

  if (
    /\b(4\d\d|5\d\d)\b/.test(pattern) ||
    p.includes("net::err") ||
    p.includes("connection") ||
    p.includes("socket hang up") ||
    p.includes("econnrefused") ||
    p.includes("failed to fetch")
  ) {
    return {
      verdict: "Product issue",
      label: "Backend / network error",
      hint: "Likely a real product bug — API is down, CORS, or 5xx. Ping devs before regenerating the test.",
      Icon: Wifi,
      color: "text-red-700 dark:text-red-300 bg-red-50 dark:bg-red-950 border-red-200 dark:border-red-800",
    };
  }

  if (
    sampleAction === "assert_text" ||
    sampleAction === "assert_url" ||
    p.includes("not found on page") ||
    p.includes("does not contain")
  ) {
    return {
      verdict: "Product issue",
      label: "Expected outcome missing",
      hint: "The page loaded but didn't show what the test expects. Likely a product-side regression or copy change.",
      Icon: Bug,
      color: "text-red-700 dark:text-red-300 bg-red-50 dark:bg-red-950 border-red-200 dark:border-red-800",
    };
  }

  if (
    p.includes("unexpected token") ||
    p.includes("invalid selector") ||
    p.includes("unknown engine") ||
    p.includes("css.escape")
  ) {
    return {
      verdict: "Test bug",
      label: "Invalid selector syntax",
      hint: "The test case's selector is malformed. Fix-with-AI should rewrite it — not a product issue.",
      Icon: Wrench,
      color: "text-blue-700 dark:text-blue-300 bg-blue-50 dark:bg-blue-950 border-blue-200 dark:border-blue-800",
    };
  }

  if (
    p.includes("waiting for") ||
    p.includes("timeout") ||
    p.includes("locator.click") ||
    p.includes("element is not attached") ||
    p.includes("not visible")
  ) {
    return {
      verdict: "Likely flaky",
      label: "Timing / element not ready",
      hint: "Element didn't appear in time. Often a race condition; add wait_for or assert_url to anchor. Could also be a product issue if the element is gone entirely.",
      Icon: Zap,
      color: "text-amber-700 dark:text-amber-300 bg-amber-50 dark:bg-amber-950 border-amber-200 dark:border-amber-800",
    };
  }

  if (p.includes("authentication failed") || p.includes("login")) {
    return {
      verdict: "Config issue",
      label: "Authentication failure",
      hint: "Login couldn't complete. Verify the auth config in Project Settings → Authentication.",
      Icon: Wrench,
      color: "text-blue-700 dark:text-blue-300 bg-blue-50 dark:bg-blue-950 border-blue-200 dark:border-blue-800",
    };
  }

  return {
    verdict: "Unknown",
    label: "Uncategorised failure",
    hint: "Open the affected case to see page context (URL, console, visible text) to decide whether this is a product bug or a test bug.",
    Icon: AlertTriangle,
    color: "text-gray-700 dark:text-gray-200 bg-gray-50 dark:bg-gray-800 border-gray-200 dark:border-gray-700",
  };
}

export const FailureClusters = ({ projectId }) => {
  const [clusters, setClusters] = useState([]);
  const [error, setError] = useState(null);
  const [expanded, setExpanded] = useState({});
  const [busy, setBusy] = useState({});
  const [job, setJob] = useState(null);

  const load = useCallback(
    () => api.failureClusters(projectId)
      .then((r) => { setClusters(r.clusters || []); setError(null); })
      .catch(() => setError("Failed to load failure clusters.")),
    [projectId],
  );

  useEffect(() => {
    load();
  }, [load]);

  // poll active job
  const jobId = job?.id;
  const jobStatus = job?.status;
  useEffect(() => {
    if (!jobId || jobStatus === "done") return;
    const t = setInterval(async () => {
      try {
        const j = await api.getClusterFixJob(jobId);
        setJob(j);
        if (j.status === "done") {
          toast.success(
            `Fix complete: ${j.succeeded} cases rewritten, ${j.failed} failed`
          );
          clearInterval(t);
          load();
        }
      } catch (e) {
        clearInterval(t);
      }
    }, 1500);
    return () => clearInterval(t);
  }, [jobId, jobStatus, load]);

  const fixCluster = async (cluster) => {
    const ids = cluster.affected_cases.map((c) => c.case_id);
    setBusy({ ...busy, [cluster.pattern]: true });
    try {
      const inst = `Cases hit error pattern: ${cluster.pattern}. Rewrite to avoid this failure (better selector, add wait, etc).`;
      const res = await api.fixCluster(projectId, ids, inst);
      toast.success(`Queued AI fix for ${ids.length} cases`);
      setJob({ id: res.job_id, total: res.total, completed: 0, status: "running" });
    } catch (e) {
      toast.error(formatApiErrorDetail(e.response?.data?.detail) || "Fix queue failed");
    } finally {
      setBusy({ ...busy, [cluster.pattern]: false });
    }
  };

  if (error) {
    return (
      <div className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 p-6">
        <div className="flex items-center gap-2 mb-2">
          <AlertTriangle size={14} className="text-red-500" />
          <h2 className="font-heading text-lg font-bold">Failure clusters</h2>
        </div>
        <div className="text-sm text-red-600">{error}</div>
      </div>
    );
  }

  if (clusters.length === 0) {
    return (
      <div className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 p-6">
        <div className="flex items-center gap-2 mb-2">
          <AlertTriangle size={14} className="text-amber-500" />
          <h2 className="font-heading text-lg font-bold">Failure clusters</h2>
        </div>
        <div className="text-sm text-gray-400 font-mono">
          No recurring failures detected — your tests are healthy.
        </div>
      </div>
    );
  }

  return (
    <div
      className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800"
      data-testid="failure-clusters"
    >
      <div className="px-6 py-4 border-b border-gray-200 dark:border-gray-700 flex items-center justify-between">
        <div className="flex items-center gap-2">
          <AlertTriangle size={14} className="text-amber-500" />
          <h2 className="font-heading text-lg font-bold dark:text-gray-100">Failure clusters</h2>
          <span className="text-xs font-mono text-gray-500 dark:text-gray-400">
            {clusters.length} pattern{clusters.length !== 1 ? "s" : ""}
          </span>
        </div>
        {job && job.status !== "done" && (
          <div className="text-xs font-mono text-blue-700 inline-flex items-center gap-1">
            <Loader2 size={12} className="animate-spin" /> AI fixing{" "}
            {job.completed}/{job.total}
          </div>
        )}
      </div>

      <div className="grid-borders">
        {clusters.map((c, idx) => {
          const isOpen = expanded[idx];
          const cls = classifyPattern(c.pattern, c.sample_action);
          const V = cls.Icon;
          return (
            <div
              key={idx}
              className="px-6 py-4"
              data-testid={`cluster-${idx}`}
            >
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0 flex-1">
                  <button
                    onClick={() =>
                      setExpanded({ ...expanded, [idx]: !isOpen })
                    }
                    className="flex items-center gap-2 text-left flex-wrap"
                    data-testid={`cluster-toggle-${idx}`}
                  >
                    {isOpen ? (
                      <ChevronUp size={14} />
                    ) : (
                      <ChevronDown size={14} />
                    )}
                    <span
                      className={`inline-flex items-center gap-1 text-[10px] font-mono uppercase tracking-wider border px-1.5 py-0.5 ${cls.color}`}
                      data-testid={`cluster-verdict-${idx}`}
                    >
                      <V size={10} /> {cls.verdict}
                    </span>
                    <span className="text-[11px] font-medium text-gray-900 dark:text-gray-100">
                      {cls.label}
                    </span>
                    <span className="text-[10px] font-mono text-gray-500 dark:text-gray-400">
                      {c.occurrences} occurrence{c.occurrences > 1 ? "s" : ""} · {c.affected_count} case{c.affected_count > 1 ? "s" : ""}
                    </span>
                  </button>
                  <p className="mt-1 text-xs text-gray-700 dark:text-gray-300 ml-6">{cls.hint}</p>
                  <details className="ml-6 mt-2">
                    <summary
                      className="cursor-pointer text-[10px] uppercase tracking-wider text-gray-500 font-mono"
                      data-testid={`cluster-raw-toggle-${idx}`}
                    >
                      Technical error
                    </summary>
                    <div
                      className="mt-1 text-[11px] font-mono text-gray-600 dark:text-gray-300 break-words bg-gray-50 dark:bg-gray-800 border border-gray-200 dark:border-gray-700 p-2 whitespace-pre-wrap"
                      data-testid={`cluster-pattern-${idx}`}
                    >
                      {c.pattern}
                    </div>
                  </details>
                </div>
                <Button
                  size="sm"
                  onClick={() => fixCluster(c)}
                  disabled={busy[c.pattern] || (job && job.status !== "done")}
                  className="bg-emerald-600 hover:bg-emerald-700 shrink-0"
                  data-testid={`cluster-fix-btn-${idx}`}
                >
                  <Sparkles size={12} className="mr-1.5" />
                  Fix all with AI
                </Button>
              </div>
              {isOpen && (
                <div className="mt-3 ml-6 space-y-1">
                  {c.affected_cases.map((ac) => (
                    <div
                      key={ac.case_id}
                      className="text-xs flex items-center justify-between border border-gray-100 dark:border-gray-800 px-2 py-1.5"
                    >
                      <div className="min-w-0 truncate">
                        <span className="font-medium">{ac.case_name}</span>
                        <span className="text-gray-400 ml-2 font-mono">
                          {ac.module_name} → {ac.group_name}
                        </span>
                      </div>
                      <span className="text-red-600 font-mono">
                        {ac.fail_count}× failed
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
};
