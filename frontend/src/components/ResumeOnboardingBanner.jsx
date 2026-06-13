/**
 * Chunk C1 — Resume onboarding banner.
 *
 * Small dismissible affordance that shows when a user abandoned the
 * 2-minute onboarding wizard mid-flow (status = "in_progress"). One
 * click deep-links back into the wizard at the saved step.
 *
 * Mounted globally in <AppLayout>. Self-hides on:
 *   • the /onboarding route itself,
 *   • when the API reports no in_progress state,
 *   • when the user dismisses it (per-session via sessionStorage).
 *
 * Fire-and-forget GET — a 401 or network blip just hides the banner.
 */
import React, { useEffect, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { Link } from "react-router-dom";
import { Sparkles, X } from "lucide-react";
import { getDemoWizardPath } from "../lib/demo";
import { api } from "../lib/api";

const DISMISS_KEY = "greenlight.resume_onboarding_dismissed";
const TOTAL_STEPS = 4;

export default function ResumeOnboardingBanner() {
  const location = useLocation();
  const navigate = useNavigate();
  const [state, setState] = useState(null);
  const [dismissed, setDismissed] = useState(() => {
    try {
      return sessionStorage.getItem(DISMISS_KEY) === "1";
    } catch {
      return false;
    }
  });

  useEffect(() => {
    // Don't query when on the wizard itself.
    if (location.pathname.startsWith("/onboarding")) return;
    if (dismissed) return;
    let cancelled = false;
    (async () => {
      try {
        const s = await api.getOnboardingState();
        if (cancelled) return;
        if (s && s.status === "in_progress" && Number(s.step) >= 1) {
          setState({ step: Number(s.step) });
        } else {
          setState(null);
        }
      } catch {
        setState(null);
      }
    })();
    return () => { cancelled = true; };
  }, [location.pathname, dismissed]);

  if (!state || dismissed) return null;
  if (location.pathname.startsWith("/onboarding")) return null;

  const dismiss = () => {
    setDismissed(true);
    try { sessionStorage.setItem(DISMISS_KEY, "1"); } catch { /* best-effort */ }
  };

  const resume = () => {
    navigate(`/onboarding?resume=${state.step}`);
  };

  return (
    <div
      className="border-b border-emerald-200 dark:border-emerald-900 bg-emerald-50 dark:bg-emerald-900/20 px-4 sm:px-6 py-2 flex items-center justify-between gap-3"
      data-testid="resume-onboarding-banner"
      role="status"
    >
      <div className="flex items-center gap-2 text-xs text-emerald-900 dark:text-emerald-200 min-w-0">
        <Sparkles size={14} className="text-emerald-600 shrink-0" aria-hidden="true" />
        <span className="font-medium truncate">
          Pick up where you left off — Step {Math.min(state.step, TOTAL_STEPS)} of {TOTAL_STEPS}
        </span>
        <button
          type="button"
          onClick={resume}
          className="ml-1 text-emerald-700 dark:text-emerald-300 underline underline-offset-2 font-semibold hover:no-underline"
          data-testid="resume-onboarding-cta"
        >
          Resume →
        </button>
        <span className="text-emerald-700/60">·</span>
        <Link
          to={getDemoWizardPath()}
          className="text-emerald-700 dark:text-emerald-300 underline underline-offset-2 font-semibold hover:no-underline shrink-0"
          data-testid="resume-onboarding-try-demo"
        >
          Try demo app
        </Link>
      </div>
      <button
        type="button"
        onClick={dismiss}
        aria-label="Dismiss"
        className="p-1 -mr-1 text-emerald-700 dark:text-emerald-300 hover:bg-emerald-100 dark:hover:bg-emerald-800/40 rounded"
        data-testid="resume-onboarding-dismiss"
      >
        <X size={14} />
      </button>
    </div>
  );
}
