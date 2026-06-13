import React, { useCallback, useEffect, useState } from "react";
import { api } from "../lib/api";
import { Button } from "./ui/button";
import { Sparkles, RefreshCw } from "lucide-react";
import { toast } from "sonner";
import { formatApiErrorDetail } from "../lib/utils";

/**
 * Post-run agent summary (Wave 1.2).
 */
export default function AgentSummaryCard({ executionId, executionStatus }) {
  const [data, setData] = useState(null);
  const [status, setStatus] = useState("pending");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const r = await api.get(`/executions/${executionId}/agent-summary`);
      setData(r.data?.summary || null);
      setStatus(r.data?.status || "pending");
    } catch {
      setData(null);
    }
  }, [executionId]);

  useEffect(() => {
    if (!executionId) return;
    load();
    if (executionStatus === "running" || executionStatus === "queued") return undefined;
    const t = setInterval(load, 8000);
    return () => clearInterval(t);
  }, [executionId, executionStatus, load]);

  const regenerate = async () => {
    setBusy(true);
    try {
      const r = await api.post(`/executions/${executionId}/agent-summary/generate`);
      setData(r.data?.summary || null);
      setStatus("ready");
      toast.success("Agent summary updated");
    } catch (e) {
      toast.error(formatApiErrorDetail(e.response?.data?.detail) || "Could not generate summary");
    } finally {
      setBusy(false);
    }
  };

  const terminal =
    executionStatus === "passed" ||
    executionStatus === "failed" ||
    executionStatus === "stopped";

  if (!terminal && !data) return null;

  return (
    <div
      className="mb-4 border border-violet-200 bg-violet-50/80 dark:border-violet-800 dark:bg-violet-950/30 px-4 py-3"
      data-testid="agent-summary-card"
    >
      <div className="flex items-start justify-between gap-2 mb-2">
        <div className="flex items-center gap-2 text-[10px] font-mono uppercase tracking-wider text-violet-800 dark:text-violet-200">
          <Sparkles size={14} />
          Agent summary
          {status === "pending" && !data && (
            <span className="normal-case text-violet-600">generating…</span>
          )}
        </div>
        <Button
          size="sm"
          variant="ghost"
          className="h-7 text-[11px]"
          disabled={busy}
          onClick={regenerate}
          data-testid="agent-summary-refresh"
        >
          <RefreshCw size={12} className={busy ? "animate-spin mr-1" : "mr-1"} />
          Refresh
        </Button>
      </div>
      {data?.headline ? (
        <>
          <p className="text-sm font-medium text-violet-950 dark:text-violet-100">
            {data.headline}
          </p>
          {data.bullets?.length > 0 && (
            <ul className="mt-2 list-disc pl-5 text-[13px] text-violet-900/90 space-y-1">
              {data.bullets.map((b, i) => (
                <li key={i}>{b}</li>
              ))}
            </ul>
          )}
          {data.top_failure && (
            <p className="mt-2 text-[12px] font-mono text-violet-800 dark:text-violet-200">
              Fix first: {data.top_failure}
            </p>
          )}
          {data.release_ready != null && (
            <p className="mt-2 text-[11px] uppercase tracking-wider font-mono opacity-70">
              Release ready: {data.release_ready ? "yes" : "no"}
              {data.confidence ? ` · confidence ${data.confidence}` : ""}
            </p>
          )}
        </>
      ) : data?.error ? (
        <p className="text-sm text-violet-800">{data.headline || "Summary unavailable"}</p>
      ) : (
        <p className="text-sm text-violet-700">
          Summary will appear when the run finishes and the agent has analyzed results.
        </p>
      )}
    </div>
  );
}