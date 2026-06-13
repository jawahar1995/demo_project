import React, { useEffect, useState } from "react";
import { api } from "../lib/api";
import AccessibilityAuditPanel from "./AccessibilityAuditPanel";

/**
 * Execution-level rollup of assert_accessibility step results.
 */
export default function ExecutionAccessibilitySummary({
  executionId,
  executionStatus,
}) {
  const [data, setData] = useState(null);

  useEffect(() => {
    if (!executionId) return undefined;
    if (executionStatus === "running" || executionStatus === "queued") {
      return undefined;
    }
    let cancelled = false;
    (async () => {
      try {
        const r = await api.get(`/executions/${executionId}/accessibility-summary`);
        if (!cancelled) setData(r.data);
      } catch {
        if (!cancelled) setData(null);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [executionId, executionStatus]);

  if (!data || !data.steps_audited) return null;

  return (
    <div
      className="mt-4 border border-violet-200 dark:border-violet-800 bg-violet-50/50 dark:bg-violet-950/20 px-4 py-3"
      data-testid="execution-accessibility-summary"
    >
      <h3 className="text-sm font-semibold text-violet-900 dark:text-violet-100 mb-2">
        Accessibility summary
      </h3>
      <AccessibilityAuditPanel
        audit={{
          ok: data.ok,
          message: data.message,
          violation_count: data.violation_count,
          violations: data.violations,
        }}
      />
    </div>
  );
}