/**
 * OnboardingWizard — Phase 8.
 *
 * "2-minute first test" activation flow. Lands a new user on a green
 * (or red — feedback either way) test run against their own URL in
 * under 2 minutes. Reflect.run-style.
 *
 * Four sequential steps in a single overlay route at /onboarding:
 *
 *   1. "What do you want to test?" — URL input + HEAD-probe + demo link
 *   2. "Anything we need to sign in?" — three radios (public / form / skip)
 *   3. "What flows matter most?" — prose textarea + generate plan
 *   4. "Running your first test" — auto-execute + redirect to /executions
 *
 * State machine via useReducer. Local state only for v1; if user
 * closes the wizard mid-flow, state is lost. Tracking that gap in
 * ROADMAP.md ## Later ("Persist wizard progress to user_prefs").
 *
 * Telemetry: emits 5 events via analytics.js per the design doc —
 * onboarding_started, onboarding_step_advanced, onboarding_skipped,
 * onboarding_completed, onboarding_aborted. Step transitions are
 * the only growth-loop instrumentation we get; treat as primary
 * data source for funnel analysis.
 *
 * Email verification is enforced by the auth entry flow. This wizard
 * assumes the user has already passed the app-level auth gate.
 */
import React, { useEffect, useReducer, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../lib/api";
import { track } from "../lib/analytics";
import OnboardingPlanStep from "../components/onboarding/OnboardingPlanStep";
import { Loader2, ArrowRight, Globe, KeyRound, Sparkles, CheckCircle2, XCircle } from "lucide-react";
import { toast } from "sonner";
import {
  getDemoStubLoginUrl,
  DEMO_STUB_DEFAULT_DESCRIPTION,
  DEMO_STUB_CREDENTIALS,
  isDemoStubUrl,
} from "../lib/demo";
import { formatApiErrorDetail } from "../lib/utils";

const DEMO_URL = getDemoStubLoginUrl();

const initial = {
  step: 1,                  // 1..4
  url: "",
  urlProbe: null,           // null | "checking" | "ok" | "warn"
  authMode: "public",       // "public" | "form" | "skip"
  authUsername: "",
  authPassword: "",
  description: "",
  projectId: null,
  executionId: null,
  generating: false,
  error: null,
};

function reducer(state, action) {
  switch (action.type) {
    case "set_url": return { ...state, url: action.value, urlProbe: null };
    case "probe": return { ...state, urlProbe: action.value };
    case "set_auth_mode": return { ...state, authMode: action.value };
    case "set_auth_creds": return { ...state, ...action.value };
    case "set_description": return { ...state, description: action.value };
    case "set_project": return { ...state, projectId: action.value };
    case "set_execution": return { ...state, executionId: action.value };
    case "advance": return { ...state, step: state.step + 1, error: null };
    case "set_step": return { ...state, step: action.value, error: null };
    case "generating": return { ...state, generating: action.value };
    case "error": return { ...state, error: action.value };
    default: return state;
  }
}

function isValidUrl(s) {
  try {
    const u = new URL(s);
    return u.protocol === "http:" || u.protocol === "https:";
  } catch { return false; }
}

function buildTargetDescription(url, authMode = "public") {
  if (isDemoStubUrl(url)) return DEMO_STUB_DEFAULT_DESCRIPTION;
  try {
    const parsed = new URL(url);
    const host = parsed.hostname.replace(/^www\./, "") || "this app";
    const authHint = authMode === "form"
      ? " Include the sign-in flow using the saved test credentials before checking protected areas."
      : "";
    return `Test ${host} as a first-time visitor: confirm the homepage loads, primary navigation works, pricing or demo calls-to-action are reachable, and the sign-up or sign-in entry points are visible.${authHint}`;
  } catch {
    return "";
  }
}

export default function OnboardingWizard() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const isDemoMode = searchParams.get("demo") === "1";
  // Chunk C1 bug-fix A — honour `?resume=N` from the resume banner.
  // Clamped to the valid wizard range (1..4). Demo mode still wins
  // (see startedRef effect below).
  const resumeStep = (() => {
    const raw = parseInt(searchParams.get("resume") || "", 10);
    if (!Number.isFinite(raw)) return null;
    return Math.min(Math.max(raw, 1), 4);
  })();
  const [state, dispatch] = useReducer(
    reducer,
    initial,
    (base) => (resumeStep && !isDemoMode ? { ...base, step: resumeStep } : base),
  );
  const startedRef = useRef(false);
  const demoBootstrapRef = useRef(false);
  const hydratedRef = useRef(false);
  // Chunk C1 bug-fix B — when we deep-link via `?resume=N` the
  // initial state IS already the hydrated state; skip the GET so the
  // hydration step doesn't double-write a stale value back.
  const skipHydrationRef = useRef(!!resumeStep);

  // Fire `onboarding_started` exactly once.
  useEffect(() => {
    if (!startedRef.current) {
      startedRef.current = true;
      track("onboarding_started", { variant: isDemoMode ? "demo" : "standard" });
    }
  }, [isDemoMode]);

  // Demo mode (?demo=1): create project + save form auth, then land on Step 3.
  useEffect(() => {
    if (!isDemoMode || state.projectId || demoBootstrapRef.current) return;
    demoBootstrapRef.current = true;
    (async () => {
      dispatch({ type: "set_url", value: DEMO_URL });
      dispatch({
        type: "set_auth_creds",
        value: {
          authUsername: DEMO_STUB_CREDENTIALS.username,
          authPassword: DEMO_STUB_CREDENTIALS.password,
        },
      });
      dispatch({ type: "set_auth_mode", value: "form" });
      dispatch({ type: "set_description", value: DEMO_STUB_DEFAULT_DESCRIPTION });
      try {
        const proj = await api.createProject({
          name: "Demo app (stub)",
          url: DEMO_URL,
          description: DEMO_STUB_DEFAULT_DESCRIPTION,
          tech_stack: "",
          auth_creds: "",
          notes: "greenlight-demo-stub",
          template_id: null,
        });
        dispatch({ type: "set_project", value: proj.id });
        try {
          await api.updateProject(proj.id, {
            auth_type: "form",
            auth_username: DEMO_STUB_CREDENTIALS.username,
            auth_password: DEMO_STUB_CREDENTIALS.password,
          });
        } catch {
          /* best-effort */
        }
        dispatch({ type: "set_step", value: 3 });
      } catch (e) {
        dispatch({
          type: "error",
          value: formatApiErrorDetail(e?.response?.data?.detail) || "Could not create demo project",
        });
        dispatch({ type: "set_step", value: 1 });
        demoBootstrapRef.current = false;
      }
    })();
  }, [isDemoMode, state.projectId]);

  // Chunk C1 — hydrate from server-side wizard progress on mount.
  // Demo mode explicitly overrides — it always lands on Step 3 even
  // if the user had an `in_progress` state on a different step.
  useEffect(() => {
    if (hydratedRef.current || isDemoMode) return;
    hydratedRef.current = true;
    (async () => {
      try {
        const s = await api.getOnboardingState();
        if (s && s.status === "in_progress" && Number(s.step) > 1) {
          dispatch({ type: "set_step", value: Math.min(Number(s.step), 4) });
        }
      } catch {
        // Best-effort — UI still works without persisted state.
      }
    })();
  }, [isDemoMode]);

  // Chunk C1 — persist the latest reached step + status="in_progress"
  // so the resume banner has something to deep-link to. Fired on every
  // step change, fire-and-forget; ignored when on the demo-stamped
  // step-4 success path (status flips to "completed" via patchStatus
  // below).
  useEffect(() => {
    if (state.step <= 0 || state.step > 4) return;
    (async () => {
      try {
        await api.patchOnboardingState({ step: state.step, status: "in_progress" });
      } catch {
        /* best-effort */
      }
    })();
  }, [state.step]);

  useEffect(() => {
    if (state.step === 2 && isDemoStubUrl(state.url)) {
      dispatch({ type: "set_auth_mode", value: "form" });
      dispatch({
        type: "set_auth_creds",
        value: {
          authUsername: DEMO_STUB_CREDENTIALS.username,
          authPassword: DEMO_STUB_CREDENTIALS.password,
        },
      });
    }
  }, [state.step, state.url]);

  const patchStatus = async (status) => {
    try {
      await api.patchOnboardingState({ step: state.step, status });
    } catch {
      /* best-effort */
    }
  };

  const advance = (toStep) => {
    track("onboarding_step_advanced", { from_step: state.step, to_step: toStep });
    dispatch({ type: "set_step", value: toStep });
  };

  const skip = async (reason) => {
    track("onboarding_skipped", { at_step: state.step, reason: reason || "user_skip" });
    // Chunk C1 — record the skip so the resume banner doesn't reappear.
    try { await api.patchOnboardingState({ step: state.step, status: "skipped" }); } catch { /* best-effort */ }
    try { await api.onboardingSkip(); } catch { /* best-effort */ }
    navigate("/dashboard", { replace: true });
  };

  // ─── Step 1 — URL ───────────────────────────────────────────
  const submitStep1 = async () => {
    const v = state.url.trim();
    if (!isValidUrl(v)) {
      dispatch({ type: "error", value: "That doesn't look like an http(s) URL." });
      return;
    }
    dispatch({ type: "probe", value: "checking" });
    let probe = "ok";
    if (!isDemoStubUrl(v)) {
      try {
        const r = await api.urlProbe(v);
        if (!r?.ok) probe = "warn";
      } catch {
        probe = "warn";
      }
    }
    dispatch({ type: "probe", value: probe });
    // Don't auto-advance on warn — show the warning and let user click "Continue anyway".
    if (probe === "ok") {
      // Create the project NOW so Step 2/3 have something to attach to.
      try {
        const proj = await api.createProject({
          name: "My first project",
          url: v,
          description: "",
          tech_stack: "",
          auth_creds: "",
          notes: "",
          template_id: null,
        });
        dispatch({ type: "set_project", value: proj.id });
        dispatch({ type: "set_description", value: buildTargetDescription(v, state.authMode) });
        advance(2);
      } catch (e) {
        dispatch({ type: "error", value: formatApiErrorDetail(e?.response?.data?.detail) || "Failed to create project" });
      }
    }
  };

  const startWithDemoStub = async () => {
    track("onboarding_demo_stub_chosen", { location: "wizard_step_1" });
    dispatch({ type: "set_url", value: DEMO_URL });
    dispatch({ type: "set_description", value: DEMO_STUB_DEFAULT_DESCRIPTION });
    dispatch({
      type: "set_auth_creds",
      value: {
        authUsername: DEMO_STUB_CREDENTIALS.username,
        authPassword: DEMO_STUB_CREDENTIALS.password,
      },
    });
    dispatch({ type: "set_auth_mode", value: "form" });
    dispatch({ type: "probe", value: "ok" });
    try {
      const proj = await api.createProject({
        name: "Demo app (stub)",
        url: DEMO_URL,
        description: DEMO_STUB_DEFAULT_DESCRIPTION,
        tech_stack: "",
        auth_creds: "",
        notes: "greenlight-demo-stub",
        template_id: null,
      });
      dispatch({ type: "set_project", value: proj.id });
      try {
        await api.updateProject(proj.id, {
          auth_type: "form",
          auth_username: DEMO_STUB_CREDENTIALS.username,
          auth_password: DEMO_STUB_CREDENTIALS.password,
        });
      } catch {
        /* best-effort */
      }
      advance(3);
    } catch (e) {
      dispatch({
        type: "error",
        value: formatApiErrorDetail(e?.response?.data?.detail) || "Failed to create demo project",
      });
    }
  };

  const continueAnyway = async () => {
    try {
      const proj = await api.createProject({
        name: "My first project",
        url: state.url.trim(),
        description: "",
        tech_stack: "",
        auth_creds: "",
        notes: "",
        template_id: null,
      });
      dispatch({ type: "set_project", value: proj.id });
      dispatch({
        type: "set_description",
        value: buildTargetDescription(state.url.trim(), state.authMode),
      });
      advance(2);
    } catch (e) {
      dispatch({ type: "error", value: formatApiErrorDetail(e?.response?.data?.detail) || "Failed to create project" });
    }
  };

  // ─── Step 2 — auth ──────────────────────────────────────────
  const submitStep2 = async () => {
    if (state.authMode === "form" && state.projectId) {
      try {
        await api.updateProject(state.projectId, {
          auth_type: "form",
          auth_username: state.authUsername,
          auth_password: state.authPassword,
        });
      } catch {
        toast.error("Could not save credentials. Add them in project settings before running protected flows.");
      }
    }
    if (!isDemoStubUrl(state.url)) {
      const current = (state.description || "").trim();
      const publicDefault = buildTargetDescription(state.url, "public");
      if (!current || current === publicDefault) {
        dispatch({
          type: "set_description",
          value: buildTargetDescription(state.url, state.authMode),
        });
      }
    }
    advance(3);
  };

  // ─── Step 3 — generate plan ─────────────────────────────────
  const onPlanGenerated = () => advance(4);

  // ─── Step 4 — start execution ───────────────────────────────
  useEffect(() => {
    if (state.step !== 4 || !state.projectId || state.executionId) return;
    let cancelled = false;
    (async () => {
      try {
        const r = await api.onboardingStartFirstRun(state.projectId);
        if (cancelled) return;
        dispatch({ type: "set_execution", value: r.execution_id });
        track("onboarding_completed", { project_id: state.projectId, execution_id: r.execution_id });
        // Chunk C1 — mark the wizard COMPLETED so the resume banner
        // disappears. Fire-and-forget; the navigation below is the
        // critical UX.
        patchStatus("completed");
        // Hand off to ExecutionDetail.
        navigate(`/projects/${state.projectId}/executions/${r.execution_id}?wizard=1`, {
          replace: true,
        });
      } catch (e) {
        const detail = formatApiErrorDetail(e?.response?.data?.detail) || "Couldn't start the run";
        const status = e?.response?.status;
        dispatch({ type: "error", value: detail });
        track("onboarding_aborted", { at_step: 4, reason: `start_run_failed_${status || "?"}` });
        // Graceful fallback — land on the project so the user has
        // something to do.
        setTimeout(() => navigate(`/projects/${state.projectId}`), 1500);
      }
    })();
    return () => { cancelled = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [state.step, state.projectId, state.executionId, navigate]);

  // ─── Render ──────────────────────────────────────────────────
  return (
    <div
      className="min-h-screen bg-gray-50 dark:bg-gray-950 flex items-center justify-center p-4"
      data-testid="onboarding-wizard"
    >
      <div className="w-full max-w-xl">
        <div className="text-center mb-6">
          <div className="text-[10px] uppercase tracking-[0.25em] text-gray-500 dark:text-gray-400 font-mono mb-1">
            Step {state.step} of 4
          </div>
          <div className="flex justify-center gap-1.5">
            {[1, 2, 3, 4].map((n) => (
              <div
                key={n}
                className={`h-1.5 w-12 ${n <= state.step ? "bg-emerald-500" : "bg-gray-200 dark:bg-gray-800"}`}
                data-testid={`onboarding-progress-${n}`}
              />
            ))}
          </div>
        </div>

        {isDemoMode && (
          <div
            className="mb-3 text-center text-xs font-mono text-emerald-800 dark:text-emerald-200 bg-emerald-50 dark:bg-emerald-950 border border-emerald-200 dark:border-emerald-800 px-3 py-2"
            data-testid="onboarding-demo-banner"
          >
            Demo mode — testing the bundled stub app, not your production URL
          </div>
        )}
        {state.step === 1 && (
          <Step1
            state={state}
            dispatch={dispatch}
            onSubmit={submitStep1}
            onContinueAnyway={continueAnyway}
            onStartDemo={startWithDemoStub}
            onUseDemo={() => dispatch({ type: "set_url", value: DEMO_URL })}
          />
        )}
        {state.step === 2 && <Step2 state={state} dispatch={dispatch} onSubmit={submitStep2} />}
        {state.step === 3 && (
          <OnboardingPlanStep
            projectId={state.projectId}
            description={state.description}
            onDescriptionChange={(v) => dispatch({ type: "set_description", value: v })}
            onGenerated={onPlanGenerated}
            onError={() => navigate(`/projects/${state.projectId}`)}
          />
        )}
        {state.step === 4 && <Step4 state={state} />}

        <div className="text-center mt-6">
          <button
            type="button"
            onClick={() => skip()}
            className="text-xs font-mono text-gray-500 dark:text-gray-400 hover:underline"
            data-testid="onboarding-skip-link"
          >
            Skip onboarding
          </button>
        </div>
      </div>
    </div>
  );
}

// ────────────────────────────────────────────────────────────────
// Step 1 — URL input + HEAD probe
// ────────────────────────────────────────────────────────────────
function Step1({ state, dispatch, onSubmit, onContinueAnyway, onStartDemo, onUseDemo }) {
  return (
    <div className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 p-6 sm:p-8" data-testid="onboarding-step-1">
      <div className="flex items-center gap-2 mb-3">
        <Globe size={16} className="text-emerald-600" />
        <h2 className="font-heading text-xl font-bold">What do you want to test?</h2>
      </div>
      <p className="text-sm text-gray-600 dark:text-gray-400 mb-4">
        Anything publicly reachable — or start with our bundled demo app (recommended for first run).
      </p>

      <div
        className="mb-5 border border-emerald-300 dark:border-emerald-700 bg-emerald-50 dark:bg-emerald-950/50 p-4"
        data-testid="onboarding-step-1-demo-card"
      >
        <div className="flex items-start gap-2">
          <Sparkles size={16} className="text-emerald-600 shrink-0 mt-0.5" />
          <div className="min-w-0 flex-1">
            <div className="text-sm font-semibold text-emerald-900 dark:text-emerald-100">
              Try the demo app (no setup)
            </div>
            <p className="text-xs text-emerald-800/90 dark:text-emerald-200/90 mt-1">
              Static login at <span className="font-mono">/demo-stub</span> — credentials{" "}
              <span className="font-mono">demo / demo-secret</span>. Skips aiming the wizard at your own product.
            </p>
            <button
              type="button"
              onClick={onStartDemo}
              className="mt-3 inline-flex items-center gap-1.5 bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold px-3 py-2"
              data-testid="onboarding-step-1-demo-start"
            >
              Start with demo app <ArrowRight size={12} />
            </button>
          </div>
        </div>
      </div>

      <input
        type="url"
        value={state.url}
        onChange={(e) => dispatch({ type: "set_url", value: e.target.value })}
        placeholder="https://your-app.com"
        className="w-full border border-gray-300 dark:border-gray-700 bg-white dark:bg-gray-900 p-3 text-sm font-mono focus:outline-none focus:border-emerald-500"
        data-testid="onboarding-step-1-url"
        autoFocus
      />
      <div className="mt-2 text-xs">
        <button
          type="button"
          onClick={onUseDemo}
          className="text-emerald-700 dark:text-emerald-400 hover:underline font-mono"
          data-testid="onboarding-step-1-demo-link"
        >
          Use the demo app URL
        </button>
        <span className="text-gray-400 dark:text-gray-500"> — login demo / demo-secret</span>
      </div>

      {state.urlProbe === "warn" && (
        <div className="mt-3 p-3 bg-amber-50 dark:bg-amber-900/20 border border-amber-200 dark:border-amber-800 text-xs text-amber-800 dark:text-amber-300" data-testid="onboarding-step-1-warn">
          We couldn't reach this URL in 3 seconds. It might be down or blocking
          HEAD requests. You can continue anyway — the test run will surface
          the failure clearly.
          <button
            type="button"
            onClick={onContinueAnyway}
            className="ml-2 underline font-semibold"
            data-testid="onboarding-step-1-continue-anyway"
          >
            Continue anyway →
          </button>
        </div>
      )}
      {state.error && (
        <div className="mt-3 text-xs text-red-700 dark:text-red-400" data-testid="onboarding-step-1-error">
          {state.error}
        </div>
      )}

      <div className="mt-6 flex justify-end">
        <button
          type="button"
          onClick={onSubmit}
          disabled={!isValidUrl(state.url) || state.urlProbe === "checking"}
          className="inline-flex items-center gap-2 bg-emerald-600 hover:bg-emerald-700 disabled:bg-gray-300 dark:disabled:bg-gray-700 disabled:cursor-not-allowed text-white text-sm font-semibold px-5 py-2.5 transition-colors"
          data-testid="onboarding-step-1-continue"
        >
          {state.urlProbe === "checking" ? <><Loader2 size={14} className="animate-spin" /> Checking…</> : <>Continue <ArrowRight size={14} /></>}
        </button>
      </div>
    </div>
  );
}

// ────────────────────────────────────────────────────────────────
// Step 2 — auth radios
// ────────────────────────────────────────────────────────────────
function Step2({ state, dispatch, onSubmit }) {
  return (
    <div className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 p-6 sm:p-8" data-testid="onboarding-step-2">
      <div className="flex items-center gap-2 mb-3">
        <KeyRound size={16} className="text-emerald-600" />
        <h2 className="font-heading text-xl font-bold">Anything we need to sign in?</h2>
      </div>
      <p className="text-sm text-gray-600 dark:text-gray-400 mb-4">
        If your app needs a login, paste a test account. We encrypt credentials at rest.
      </p>

      <div className="space-y-2" data-testid="onboarding-step-2-auth-mode">
        {[
          { v: "public", label: "It's public — no login needed", hint: "Best for marketing sites, landing pages, public dashboards." },
          { v: "form", label: "I'll paste a test login", hint: "Standard username/password form login. We use the credentials for the test run." },
          { v: "skip", label: "Skip for now", hint: "Add login details later from project settings." },
        ].map((opt) => (
          <label
            key={opt.v}
            className={`flex items-start gap-3 p-3 border cursor-pointer transition-colors ${state.authMode === opt.v
              ? "border-emerald-500 bg-emerald-50 dark:bg-emerald-900/20"
              : "border-gray-200 dark:border-gray-700 hover:border-gray-400"
              }`}
            data-testid={`onboarding-step-2-radio-${opt.v}`}
          >
            <input
              type="radio"
              name="auth_mode"
              value={opt.v}
              checked={state.authMode === opt.v}
              onChange={() => dispatch({ type: "set_auth_mode", value: opt.v })}
              className="mt-0.5"
            />
            <div className="min-w-0">
              <div className="text-sm font-medium">{opt.label}</div>
              <div className="text-xs text-gray-500 dark:text-gray-400 mt-0.5">{opt.hint}</div>
            </div>
          </label>
        ))}
      </div>

      {state.authMode === "form" && (
        <div className="mt-3 space-y-2" data-testid="onboarding-step-2-form-fields">
          <input
            type="text"
            placeholder="username or email"
            value={state.authUsername}
            onChange={(e) => dispatch({ type: "set_auth_creds", value: { authUsername: e.target.value } })}
            className="w-full border border-gray-300 dark:border-gray-700 bg-white dark:bg-gray-900 p-2 text-sm font-mono focus:outline-none focus:border-emerald-500"
            data-testid="onboarding-step-2-username"
          />
          <input
            type="password"
            placeholder="password"
            value={state.authPassword}
            onChange={(e) => dispatch({ type: "set_auth_creds", value: { authPassword: e.target.value } })}
            className="w-full border border-gray-300 dark:border-gray-700 bg-white dark:bg-gray-900 p-2 text-sm font-mono focus:outline-none focus:border-emerald-500"
            data-testid="onboarding-step-2-password"
          />
        </div>
      )}

      <div className="mt-6 flex justify-end">
        <button
          type="button"
          onClick={onSubmit}
          className="inline-flex items-center gap-2 bg-emerald-600 hover:bg-emerald-700 text-white text-sm font-semibold px-5 py-2.5 transition-colors"
          data-testid="onboarding-step-2-continue"
        >
          Continue <ArrowRight size={14} />
        </button>
      </div>
    </div>
  );
}

// ────────────────────────────────────────────────────────────────
// Step 4 — auto-execute + handoff
// ────────────────────────────────────────────────────────────────
function Step4({ state }) {
  return (
    <div className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 p-6 sm:p-8 text-center" data-testid="onboarding-step-4">
      <div className="flex items-center justify-center gap-2 mb-3">
        <Sparkles size={16} className="text-emerald-600" />
        <h2 className="font-heading text-xl font-bold">Starting your first run…</h2>
      </div>
      {!state.error ? (
        <>
          <Loader2 size={28} className="animate-spin mx-auto mt-4 text-emerald-600" />
          <p className="text-sm text-gray-600 dark:text-gray-400 mt-4">
            Spinning up a headless browser and walking through your plan. You'll land on
            the live execution page in a moment.
          </p>
          <div
            className="mt-4 p-3 bg-emerald-50 dark:bg-emerald-900/20 border border-emerald-200 dark:border-emerald-800 text-xs text-emerald-900 dark:text-emerald-300 text-left"
            data-testid="onboarding-step-4-banner"
          >
            <strong>This is your first live run.</strong> Watch the browser pane on the
            right — that's real Chromium playing back your plan.
          </div>
        </>
      ) : (
        <div className="mt-4" data-testid="onboarding-step-4-error">
          <XCircle size={28} className="text-red-600 mx-auto" />
          <p className="text-sm text-red-700 dark:text-red-400 mt-3">{state.error}</p>
          <p className="text-xs text-gray-500 mt-2">
            Taking you to your project so you can try again manually…
          </p>
        </div>
      )}
    </div>
  );
}