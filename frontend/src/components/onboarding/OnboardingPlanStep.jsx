/**
 * OnboardingPlanStep — Phase 8 Step 3.
 *
 * Dedicated wizard step that calls `api.nlGeneratePlan` directly
 * twice (preview + auto-commit) WITHOUT rendering the preview-tree
 * UI. Trades the cherry-pick UX for a "one-click → plan ready"
 * activation moment.
 *
 * On success, calls `onGenerated()` to let the wizard advance to
 * Step 4. On error, shows a friendly message + "Take me to my
 * project" CTA that calls `onError()`.
 */
import React, { useEffect, useRef, useState } from "react";
import { Sparkles, Loader2, AlertCircle } from "lucide-react";
import { api } from "../../lib/api";
import { track } from "../../lib/analytics";
import { formatApiErrorDetail } from "../../lib/utils";

const NARRATION = [
  "Reading your site…",
  "Drafting test cases…",
  "Defining assertions…",
  "Saving plan…",
];

export default function OnboardingPlanStep({
  projectId,
  description,
  onDescriptionChange,
  onGenerated,
  onError,
}) {
  const [generating, setGenerating] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const [error, setError] = useState(null);
  const tickRef = useRef(null);

  useEffect(() => {
    if (!generating) {
      if (tickRef.current) clearInterval(tickRef.current);
      tickRef.current = null;
      setElapsed(0);
      return undefined;
    }
    setElapsed(0);
    tickRef.current = setInterval(() => setElapsed((n) => n + 1), 1000);
    return () => { if (tickRef.current) clearInterval(tickRef.current); };
  }, [generating]);

  const narrationLine = NARRATION[Math.min(NARRATION.length - 1, Math.floor(elapsed / 4))];

  const submit = async () => {
    const desc = (description || "").trim();
    if (desc.length < 10 || !projectId) return;
    setGenerating(true);
    setError(null);
    try {
      const preview = await api.nlGeneratePlan(projectId, { description: desc });
      await api.nlGeneratePlan(projectId, { commit: true, plan: preview });
      track("onboarding_step_advanced", { from_step: 3, to_step: 4, kind: "plan_generated" });
      setGenerating(false);
      onGenerated?.();
    } catch (e) {
      setGenerating(false);
      const detail = formatApiErrorDetail(e?.response?.data?.detail) || e?.message || "Plan generation failed";
      setError(detail);
      track("onboarding_aborted", { at_step: 3, reason: `plan_failed_${e?.response?.status || "?"}` });
    }
  };

  return (
    <div
      className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 p-6 sm:p-8"
      data-testid="onboarding-step-3"
    >
      <div className="flex items-center gap-2 mb-3">
        <Sparkles size={16} className="text-emerald-600" />
        <h2 className="font-heading text-xl font-bold">What flows matter most?</h2>
      </div>
      <p className="text-sm text-gray-600 dark:text-gray-400 mb-4">
        Describe the user journey in plain English. We'll draft a test plan in 10–20 s.
      </p>

      <textarea
        value={description}
        onChange={(e) => onDescriptionChange?.(e.target.value)}
        rows={4}
        readOnly={generating}
        placeholder="e.g. Sign up, log in, place an order"
        className="w-full border border-gray-300 dark:border-gray-700 bg-white dark:bg-gray-900 p-3 text-sm font-mono leading-relaxed focus:outline-none focus:border-emerald-500 disabled:opacity-50"
        data-testid="onboarding-step-3-textarea"
      />

      {error && (
        <div
          className="mt-3 p-3 bg-red-50 dark:bg-red-900/20 border border-red-200 dark:border-red-800 text-xs text-red-800 dark:text-red-300 flex items-start gap-2"
          data-testid="onboarding-step-3-error"
        >
          <AlertCircle size={14} className="shrink-0 mt-0.5" />
          <div>
            <strong>We're having trouble generating a plan.</strong>
            <div className="mt-1 font-mono break-all">{error}</div>
            <button
              type="button"
              onClick={onError}
              className="mt-2 underline font-semibold"
              data-testid="onboarding-step-3-fallback"
            >
              Take me to my project →
            </button>
          </div>
        </div>
      )}

      <div className="mt-6 flex items-center justify-between gap-3 flex-wrap">
        {generating ? (
          <div className="text-xs font-mono text-gray-500 dark:text-gray-400 flex items-center gap-2" data-testid="onboarding-step-3-narration">
            <Loader2 size={12} className="animate-spin" />
            <span>{narrationLine}</span>
            <span className="opacity-60">{elapsed}s</span>
          </div>
        ) : <span />}
        <button
          type="button"
          onClick={submit}
          disabled={(description || "").trim().length < 10 || generating || !projectId}
          className="inline-flex items-center gap-2 bg-emerald-600 hover:bg-emerald-700 disabled:bg-gray-300 dark:disabled:bg-gray-700 disabled:cursor-not-allowed text-white text-sm font-semibold px-5 py-2.5 transition-colors"
          data-testid="onboarding-step-3-generate"
        >
          {generating ? <><Loader2 size={14} className="animate-spin" /> Generating…</> : <><Sparkles size={14} /> Generate my test plan</>}
        </button>
      </div>
    </div>
  );
}
