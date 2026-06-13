import React, { useState } from "react";
import { Button } from "./ui/button";
import { api, API, BACKEND_URL } from "../lib/api";
import { toast } from "sonner";
import { formatApiErrorDetail } from "../lib/utils";
import { Check, ImageIcon } from "lucide-react";

/**
 * Side-by-side visual regression review for assert_visual_diff steps.
 */
export default function VisualDiffPanel({
  projectId,
  visualDiff,
  executionId,
  caseId,
  stepScreenshot,
}) {
  const [busy, setBusy] = useState(false);
  if (!visualDiff) return null;

  const name = visualDiff.baseline || "baseline";
  const urls = visualDiff.image_urls || {};
  const base = BACKEND_URL || "";
  const img = (variant) => {
    const rel = urls[variant];
    if (rel) return `${base}${rel}`;
    if (projectId) {
      return `${API}/projects/${projectId}/visual-baselines/${encodeURIComponent(name)}/image?variant=${variant}`;
    }
    return null;
  };

  const approve = async () => {
    if (!projectId) return;
    setBusy(true);
    try {
      await api.post(
        `/projects/${projectId}/visual-baselines/${encodeURIComponent(name)}/approve`,
        {
          execution_id: executionId || undefined,
          case_id: caseId || undefined,
          step_filename: stepScreenshot || undefined,
        },
      );
      toast.success(`Baseline "${name}" approved — future runs will compare against this image.`);
    } catch (e) {
      toast.error(formatApiErrorDetail(e.response?.data?.detail) || "Could not approve baseline");
    } finally {
      setBusy(false);
    }
  };

  const failed = visualDiff.ok === false;
  const ratio = visualDiff.diff_ratio != null
    ? `${(visualDiff.diff_ratio * 100).toFixed(2)}%`
    : null;

  return (
    <div
      className={
        "mt-2 border px-3 py-3 text-[12px] " +
        (failed
          ? "border-amber-300 bg-amber-50 text-amber-950 dark:border-amber-700 dark:bg-amber-950/40"
          : "border-emerald-200 bg-emerald-50 text-emerald-900")
      }
      data-testid="visual-diff-panel"
    >
      <div className="flex items-start justify-between gap-2 mb-2">
        <div className="flex items-center gap-1.5 font-mono text-[10px] uppercase tracking-wider opacity-80">
          <ImageIcon size={12} />
          Visual regression · {name}
          {ratio != null && <span className="normal-case">({ratio} diff)</span>}
        </div>
        {failed && projectId && (
          <Button
            size="sm"
            variant="outline"
            className="h-7 text-[11px] shrink-0"
            disabled={busy}
            onClick={approve}
            data-testid="visual-diff-approve-btn"
          >
            <Check size={12} className="mr-1" />
            Accept as baseline
          </Button>
        )}
      </div>
      <p className="mb-2">{visualDiff.message}</p>
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
        {["baseline", "current", "diff"].map((variant) => {
          const src = img(variant);
          if (!src) return null;
          return (
            <div key={variant} className="min-w-0">
              <div className="text-[10px] uppercase tracking-wider opacity-60 mb-1">
                {variant}
              </div>
              <a href={src} target="_blank" rel="noreferrer">
                <img
                  src={src}
                  alt={`${variant} ${name}`}
                  className="w-full max-h-40 object-contain border border-gray-200 dark:border-gray-700 bg-white"
                  data-testid={`visual-diff-img-${variant}`}
                />
              </a>
            </div>
          );
        })}
      </div>
    </div>
  );
}