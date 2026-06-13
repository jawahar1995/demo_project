import React from "react";
import { CheckCircle2, XCircle, Clock, Loader2, Minus, StopCircle, PauseCircle } from "lucide-react";

const map = {
  passed: { cls: "badge-pass", Icon: CheckCircle2, label: "Passed" },
  failed: { cls: "badge-fail", Icon: XCircle, label: "Failed" },
  running: { cls: "badge-running", Icon: Loader2, label: "Running" },
  queued: { cls: "badge-pending", Icon: Clock, label: "Queued" },
  pending: { cls: "badge-pending", Icon: Clock, label: "Pending" },
  skipped: { cls: "badge-skipped", Icon: Minus, label: "Skipped" },
  aborted: { cls: "badge-skipped", Icon: StopCircle, label: "Aborted" },
  stopped: { cls: "badge-skipped", Icon: StopCircle, label: "Stopped" },
  paused: { cls: "badge-pending", Icon: PauseCircle, label: "Paused" },
};

export const StatusBadge = ({ status, size = "sm" }) => {
  const conf = map[status] || map.pending;
  const Icon = conf.Icon;
  return (
    <span
      data-testid={`status-badge-${status}`}
      className={`inline-flex items-center gap-1.5 px-2 py-0.5 ${conf.cls} font-mono text-[11px] uppercase tracking-wider rounded-sm`}
    >
      <Icon
        size={12}
        className={status === "running" ? "animate-spin" : ""}
        aria-hidden="true"
      />
      {conf.label}
    </span>
  );
};
