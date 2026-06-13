import React, { useEffect, useState, useRef } from "react";
import { useParams, Link, useLocation, useNavigate } from "react-router-dom";
import { api } from "../lib/api";
import { StatusBadge } from "../components/StatusBadge";
import { AIFixDialog } from "../components/AIFixDialog";
import { ExecutionLlmUsage } from "../components/ExecutionLlmUsage";
import ExecutionTimelineV2 from "../components/ExecutionTimelineV2";
import ConnectionPill from "../components/ConnectionPill";
import LiveBrowserViewer from "../components/LiveBrowserViewer";
import ExecutionAccessibilitySummary from "../components/ExecutionAccessibilitySummary";
import VisualBaselinesPanel from "../components/VisualBaselinesPanel";
import AgentSummaryCard from "../components/AgentSummaryCard";
import useExecutionStream from "../hooks/useExecutionStream";
import { Button } from "../components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "../components/ui/dropdown-menu";
import { toast } from "sonner";
import { formatApiErrorDetail } from "../lib/utils";
import {
  ArrowLeft,
  Play,
  Pause,
  Square,
  ChevronLeft,
  ChevronRight,
  RotateCcw,
  Download,
  Github,
  Wand2,
  Activity,
  RotateCw,
  ChevronDown,
  Eye,
  EyeOff,
  AlertTriangle,
  XCircle,
  ShieldAlert,
  Loader2,
} from "lucide-react";

// ---------- Display-time secret masking ---------------------------------
// Even with the server-side redactor (v1.26), UI-level masking is a
// defence-in-depth layer for (a) old executions persisted before the
// redactor shipped, (b) hardcoded passwords in step params that aren't
// stored in the project's secret vault, and (c) any future fill()
// action someone adds to a password-looking field that we missed.

const SECRET_SELECTOR_RE = /password|pwd|\bpass\b|secret|\btoken\b|api[_-]?key/i;
const SECRET_FILL_ACTIONS = new Set(["fill", "type", "press_sequentially"]);

function isSecretFillStep(step) {
  if (!step || typeof step !== "object") return false;
  const action = String(step.action || "").toLowerCase();
  if (!SECRET_FILL_ACTIONS.has(action)) return false;
  const haystacks = [
    step.params?.selector,
    step.params?.name,
    step.params?.label,
    step.resolved_selector,
    step.selector_used,
    step.description,
  ];
  return haystacks.some(
    (h) => typeof h === "string" && SECRET_SELECTOR_RE.test(h),
  );
}

function maskParams(params) {
  if (!params || typeof params !== "object") return params;
  const out = { ...params };
  for (const k of ["value", "text", "token", "password", "secret"]) {
    if (typeof out[k] === "string" && out[k].length) {
      out[k] = "••••••••";
    }
  }
  return out;
}

function StepParamsBlock({ step }) {
  const [revealed, setRevealed] = useState(false);
  useEffect(() => {
    if (!revealed) return;
    const t = setTimeout(() => setRevealed(false), 10_000);
    return () => clearTimeout(t);
  }, [revealed]);

  if (!step.params) return null;
  const secret = isSecretFillStep(step);
  const displayed =
    secret && !revealed ? maskParams(step.params) : step.params;

  return (
    <div className="relative mt-2">
      <pre className="text-[10px] font-mono text-gray-500 overflow-x-auto">
{JSON.stringify(displayed, null, 2)}
      </pre>
      {secret && (
        <button
          type="button"
          onClick={() => setRevealed((v) => !v)}
          data-testid={`step-secret-toggle-${step.step_index ?? ""}`}
          title={
            revealed
              ? "Hide secret (auto-hides after 10s)"
              : "Reveal secret for 10 seconds"
          }
          className="absolute top-1 right-1 inline-flex items-center gap-1 px-2 py-0.5 text-[10px] font-mono uppercase tracking-wider bg-white border border-gray-300 text-gray-600 dark:text-gray-300 hover:text-gray-900 hover:border-emerald-500 transition-colors"
        >
          {revealed ? <EyeOff size={11} /> : <Eye size={11} />}
          {revealed ? "Hide" : "Secret · reveal"}
        </button>
      )}
    </div>
  );
}

export default function ExecutionDetail() {
  const { projectId, executionId } = useParams();
  const location = useLocation();
  const navigate = useNavigate();
  const [execution, setExec] = useState(null);
  const [showLiveViewer, setShowLiveViewer] = useState(false);
  const pollingRef = useRef(null);

  // One page-level SSE subscription feeds both the connection pill and
  // Timeline V2. We still poll case_runs every 2.5 s as a fallback.
  const { events: liveEvents, status: streamStatus } = useExecutionStream(
    executionId,
  );

  const load = async () => {
    const e = await api.getExecution(executionId);
    setExec(e);
    if (e.status !== "running" && e.status !== "queued") {
      if (pollingRef.current) {
        clearInterval(pollingRef.current);
        pollingRef.current = null;
      }
    }
  };

  useEffect(() => {
    load();
    pollingRef.current = setInterval(load, 2500);
    return () => pollingRef.current && clearInterval(pollingRef.current);
    // eslint-disable-next-line
  }, [executionId]);

  if (!execution) return <div className="p-8">Loading...</div>;
  const isTerminal = !["queued", "running", "paused"].includes(execution.status);
  const caseRuns = execution.case_runs || [];
  const liveStats = caseRuns.reduce(
    (acc, r) => {
      const status = r?.status;
      if (status === "passed") acc.passed += 1;
      else if (status === "failed") acc.failed += 1;
      else if (status === "skipped") acc.skipped += 1;
      else if (status === "aborted") acc.aborted += 1;
      if (["passed", "failed", "skipped", "aborted"].includes(status)) {
        acc.completed += 1;
      }
      return acc;
    },
    { passed: 0, failed: 0, skipped: 0, aborted: 0, completed: 0 },
  );
  const completedCases = Math.max(
    execution.completed_cases || 0,
    liveStats.completed,
  );
  const passedCases = Math.max(execution.passed || 0, liveStats.passed);
  const failedCases = Math.max(execution.failed || 0, liveStats.failed);
  const skippedCases = Math.max(execution.skipped || 0, liveStats.skipped);

  const control = async (action, opts = {}) => {
    try {
      await api.controlExecution(executionId, action, opts);
      toast.success(
        opts.force ? "Force-abort sent" : `Execution ${action} requested`
      );
      if (action === "resume" && !pollingRef.current) {
        pollingRef.current = setInterval(load, 2500);
      }
      load();
    } catch (e) {
      toast.error(formatApiErrorDetail(e.response?.data?.detail) || `Failed to ${action}`);
    }
  };

  return (
    <div className="max-w-[1500px] mx-auto px-4 sm:px-6 lg:px-8 py-6 sm:py-8">
      <Link
        to={`/projects/${projectId}`}
        className="inline-flex items-center gap-1 text-xs text-gray-500 hover:text-gray-900 font-mono mb-4"
        data-testid="back-project-link"
      >
        <ArrowLeft size={12} /> Back to project
      </Link>

      <div className="flex items-end justify-between mb-2">
        <div>
          <div className="text-[10px] uppercase tracking-[0.25em] text-gray-500 dark:text-gray-400 font-mono">
            {execution.id}
          </div>
          <h1 className="font-heading text-3xl font-black tracking-tighter mt-1">
            Execution report
          </h1>
          <div className="text-sm text-gray-500 dark:text-gray-400 font-mono mt-1">
            started {execution.started_at?.slice(0, 19).replace("T", " ")}
          </div>
        </div>
        <div className="flex items-center gap-2 flex-wrap">
          {(execution.status === "running" || execution.status === "queued") && (
            <>
              <Button
                size="sm"
                variant="outline"
                onClick={() => control("pause")}
                data-testid="exec-pause-btn"
                title="Pause after current case"
              >
                <Pause size={14} className="mr-1.5" /> Pause
              </Button>
              <DropdownMenu>
                <DropdownMenuTrigger asChild>
                  <Button
                    size="sm"
                    variant="outline"
                    data-testid="exec-stop-btn"
                    className="text-red-600 gap-1"
                  >
                    <Square size={14} /> Stop
                    <ChevronDown size={12} className="opacity-60" />
                  </Button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="end" className="w-60">
                  <DropdownMenuItem
                    onClick={() => control("stop")}
                    data-testid="exec-stop-graceful-btn"
                    className="cursor-pointer"
                  >
                    <Square size={12} className="mr-2 opacity-60" />
                    <div className="flex flex-col">
                      <span>Stop (graceful)</span>
                      <span className="text-[10px] text-gray-500 dark:text-gray-400">
                        finishes current case first
                      </span>
                    </div>
                  </DropdownMenuItem>
                  <DropdownMenuItem
                    onClick={() => {
                      if (
                        window.confirm(
                          "Force-abort will kill the browser mid-step and mark the running case as aborted. Continue?"
                        )
                      ) {
                        control("stop", { force: true });
                      }
                    }}
                    data-testid="exec-stop-force-btn"
                    className="cursor-pointer text-red-600"
                  >
                    <Square size={12} className="mr-2 opacity-60 fill-red-600" />
                    <div className="flex flex-col">
                      <span>Force abort (kill browser)</span>
                      <span className="text-[10px] text-gray-500 dark:text-gray-400">
                        for runaway hangs · bad selectors
                      </span>
                    </div>
                  </DropdownMenuItem>
                </DropdownMenuContent>
              </DropdownMenu>
              <Button
                size="sm"
                variant={showLiveViewer ? "default" : "outline"}
                onClick={() => setShowLiveViewer(!showLiveViewer)}
                data-testid="exec-watch-live-btn"
                title="Watch live browser"
              >
                <Eye size={14} className="mr-1.5" /> {showLiveViewer ? "Hide" : "Watch Live"}
              </Button>
            </>
          )}
          {execution.status === "paused" && (
            <Button
              size="sm"
              onClick={() => control("resume")}
              className="bg-emerald-600 hover:bg-emerald-700"
              data-testid="exec-resume-btn"
            >
              <RotateCw size={14} className="mr-1.5" /> Resume
            </Button>
          )}
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button
                size="sm"
                data-testid="download-report-btn"
                disabled={!isTerminal}
                title={isTerminal ? "Download final report" : "Final report is available after the execution finishes"}
                className="gap-1 bg-emerald-600 hover:bg-emerald-700 text-white ml-auto"
              >
                <Download size={14} /> Download test report
                <ChevronDown size={12} className="opacity-80" />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="w-44">
              <DropdownMenuItem asChild>
                <a
                  href={isTerminal ? api.pdfReportUrl(executionId) : undefined}
                  target="_blank"
                  rel="noreferrer"
                  data-testid="download-pdf-btn"
                  className="flex items-center gap-2 cursor-pointer"
                >
                  <Download size={12} className="opacity-60" /> PDF
                </a>
              </DropdownMenuItem>
              <DropdownMenuItem asChild>
                <a
                  href={isTerminal ? api.executionExportUrl(executionId, "xlsx") : undefined}
                  data-testid="download-xlsx-btn"
                  className="flex items-center gap-2 cursor-pointer"
                >
                  <Download size={12} className="opacity-60" /> XLSX
                  <span className="text-[10px] text-gray-500 ml-auto font-mono">
                    per group
                  </span>
                </a>
              </DropdownMenuItem>
              <DropdownMenuItem asChild>
                <a
                  href={isTerminal ? api.executionExportUrl(executionId, "csv") : undefined}
                  data-testid="download-csv-btn"
                  className="flex items-center gap-2 cursor-pointer"
                >
                  <Download size={12} className="opacity-60" /> CSV
                </a>
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
          <StatusBadge status={execution.status} />
          <ConnectionPill status={streamStatus} />
          {(execution.status === "running" ? (execution.parallelism_in_flight ?? 0) : 0) > 0 && (
              <span
                className="inline-flex items-center gap-1 px-2 py-0.5 text-[11px] font-mono bg-emerald-50 dark:bg-emerald-900/40 border border-emerald-200 dark:border-emerald-700 text-emerald-800 dark:text-emerald-300"
                data-testid="parallelism-in-flight-pill"
                title={`${execution.parallelism_in_flight} case${
                  execution.parallelism_in_flight === 1 ? "" : "s"
                } running concurrently · cap ${execution.parallelism || 4}`}
              >
                <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 animate-pulse" />
                {execution.parallelism_in_flight}/{execution.parallelism || 4} parallel
              </span>
            )}
        </div>
      </div>

      {execution.status === "running" && (
        <LiveProgress execution={execution} executionId={executionId} />
      )}

      {execution.github && (
        <div
          className="mt-3 flex items-center gap-2 text-xs font-mono px-3 py-2 bg-gray-50 dark:bg-gray-900 border border-gray-200 dark:border-gray-700 inline-flex"
          data-testid="github-trigger-info"
        >
          <Github size={12} />
          Triggered by PR #{execution.github.pr_number} · {execution.github.repo} ·
          branch <b>{execution.github.branch}</b>
          {execution.github.comment_posted && (
            <span className="text-emerald-600">· comment posted</span>
          )}
        </div>
      )}

      <ExecutionFailureBanner execution={execution} onReload={load} />

      {/* Phase 7.3 UX #6 — pin the first failing step's screenshot at the
          top of the page so QA leads see "what broke" before they click
          a single tab. Falls back to the error/network panel when the
          step has no screenshot. Hidden while the run is still in
          progress (no point pinning a transient first failure). */}
      <AgentSummaryCard
        executionId={executionId}
        executionStatus={execution.status}
      />
      <ExecutionAccessibilitySummary
        executionId={executionId}
        executionStatus={execution.status}
      />
      <details className="mt-3 border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-900 px-3 py-2 text-sm">
        <summary className="cursor-pointer font-medium text-gray-700 dark:text-gray-300 list-none flex items-center justify-between gap-2">
          <span>Visual regression baselines</span>
          <ChevronDown size={14} className="text-gray-400" />
        </summary>
        <div className="mt-2">
          <VisualBaselinesPanel projectId={projectId} />
        </div>
      </details>
      <FailingStepHero execution={execution} executionId={executionId} projectId={projectId} />

      <div className="grid grid-cols-1 md:grid-cols-5 gap-4 mt-6 mb-6">
        <Stat
          label="Cases"
          value={`${Math.min(completedCases, execution.total_cases || 0)}/${execution.total_cases || 0}`}
        />
        <Stat label="Passed" value={passedCases} color="text-emerald-600" />
        <Stat label="Failed" value={failedCases} color="text-red-600" />
        <Stat label="Skipped" value={skippedCases} color="text-amber-600" />
        <Stat
          label="Duration"
          value={duration(execution.started_at, execution.finished_at)}
        />
      </div>

      <SharedTestDataCard execution={execution} />

      <details
        className="mt-6 border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-900 px-3 py-2 text-sm"
        data-testid="exec-ai-usage-disclosure"
      >
        <summary className="cursor-pointer font-medium text-gray-700 dark:text-gray-300 list-none flex items-center justify-between gap-2">
          <span>AI usage for this execution</span>
          <ChevronDown size={14} className="text-gray-400" />
        </summary>
        <div className="mt-3">
          <ExecutionLlmUsage executionId={executionId} />
        </div>
      </details>

      <ExecutionTimelineV2
        executionId={executionId}
        execution={execution}
        projectId={projectId}
        liveEvents={liveEvents}
      />

      <LiveBrowserViewer
        executionId={executionId}
        vncPort={execution?.vnc_port}
        open={showLiveViewer}
        onClose={() => setShowLiveViewer(false)}
        executionStatus={execution?.status}
      />
    </div>
  );
}

// ---- Browser-missing self-heal banner ---------------------------------
// Cloud deploys (Vercel, Railway, Render, etc.) often ship Playwright
// without the chromium binary. The error reads "Executable doesn't exist
// at /pw-browsers/.../chrome-headless-shell". Backend has a self-healing
// wrapper, but if the runner already crashed once, the user lands here
// stranded. This banner gives them a 1-click "Install chromium" recovery.
function BrowserMissingBanner({ rawError }) {
  const [installing, setInstalling] = useState(false);
  const [done, setDone] = useState(null); // {ok, log}

  const install = async () => {
    setInstalling(true);
    setDone(null);
    try {
      const res = await api.request("POST", "/system/browser-install");
      setDone({ ok: !!res?.ok, log: res?.log_tail || "" });
      if (res?.ok) {
        toast.success(
          "Chromium installed. Re-run the execution to retry — this only happens once per deploy."
        );
      } else {
        toast.error("Install failed. See log below.");
      }
    } catch (e) {
      setDone({ ok: false, log: e?.message || "request failed" });
      toast.error("Install request failed");
    } finally {
      setInstalling(false);
    }
  };

  return (
    <div
      className="mt-4 border border-red-300 dark:border-red-800 bg-red-50 dark:bg-red-950/40 p-4"
      data-testid="exec-failure-banner-browser-missing"
    >
      <div className="flex items-start gap-3">
        <XCircle size={18} className="text-red-700 mt-0.5 shrink-0" />
        <div className="text-sm text-red-900 dark:text-red-200 min-w-0 flex-1">
          <div className="font-semibold">
            Playwright browser binary is missing on the server
          </div>
          <div className="mt-1 text-[13px]">
            Your deploy image has the Playwright Python library but{" "}
            <b>no chromium binary</b> at{" "}
            <code className="font-mono text-[11px]">
              PLAYWRIGHT_BROWSERS_PATH
            </code>
            . This is a common one-time bootstrap step on cloud platforms.
            Click below to install it now (~200 MB download · 30–60 s).
          </div>
          <div className="mt-3">
            <Button
              size="sm"
              onClick={install}
              disabled={installing}
              className="bg-red-700 hover:bg-red-800 text-white"
              data-testid="install-chromium-btn"
            >
              {installing ? "Installing chromium…" : "Install chromium now"}
            </Button>
            <span className="ml-3 text-[11px] text-red-800/80">
              You only have to do this once per deploy.
            </span>
          </div>
          {done && (
            <div
              className={`mt-3 font-mono text-[11px] border p-2 max-h-40 overflow-auto whitespace-pre-wrap ${
                done.ok
                  ? "bg-emerald-50 border-emerald-200 text-emerald-900"
                  : "bg-white border-red-200"
              }`}
              data-testid="install-chromium-log"
            >
              {done.ok
                ? "✓ Chromium installed. Re-run the execution."
                : done.log || "Install failed."}
            </div>
          )}
          <details className="mt-3">
            <summary className="cursor-pointer text-[11px] text-red-800/70 hover:text-red-900">
              Show original error
            </summary>
            <div className="mt-1 font-mono text-[11px] bg-white dark:bg-gray-900 border border-red-200 dark:border-red-800 p-2 break-all whitespace-pre-wrap max-h-32 overflow-auto">
              {rawError}
            </div>
          </details>
        </div>
      </div>
    </div>
  );
}

// ---- Zombie case runs banner ------------------------------------------
// Shows up when a terminal execution (failed / stopped / passed) still
// has case_runs stuck at "running" or "queued". This happens when the
// backend process dies mid-run — the parent execution gets reconciled on
// reboot but individual cases are orphaned.
function ZombieCasesBanner({ executionId, stuckCases, onReloaded }) {
  const [fixing, setFixing] = useState(false);
  const reconcile = async () => {
    setFixing(true);
    try {
      const r = await api.reconcileExecution(executionId);
      toast.success(
        `Reconciled ${r.reconciled_case_runs || 0} stuck case${
          r.reconciled_case_runs === 1 ? "" : "s"
        }. Counts refreshed.`,
      );
      onReloaded?.();
    } catch (e) {
      toast.error(
        e?.response?.data?.detail || "Reconcile failed — try again in a moment.",
      );
    } finally {
      setFixing(false);
    }
  };
  return (
    <div
      className="mt-4 border border-amber-300 dark:border-amber-800 bg-amber-50 dark:bg-amber-950/40 p-4"
      data-testid="exec-zombie-cases-banner"
    >
      <div className="flex items-start gap-3">
        <AlertTriangle size={18} className="text-amber-700 mt-0.5 shrink-0" />
        <div className="text-sm text-amber-900 dark:text-amber-200 min-w-0 flex-1">
          <div className="font-semibold">
            {stuckCases.length} case{stuckCases.length === 1 ? "" : "s"} stuck
            at "running"
          </div>
          <div className="mt-1 text-[13px]">
            The execution is terminal but these case runs never closed out.
            Typically happens when the backend restarts mid-run. Click below
            to mark them failed and recompute the pass/fail counters.
          </div>
          <ul className="mt-2 text-[11px] font-mono text-amber-900/80 list-disc pl-5 max-h-24 overflow-auto">
            {stuckCases.slice(0, 6).map((c) => (
              <li key={c.id || c.case_id}>
                {c.case_name || c.case_id}{" "}
                <span className="opacity-60">· {c.status}</span>
              </li>
            ))}
            {stuckCases.length > 6 && (
              <li className="opacity-60">+{stuckCases.length - 6} more…</li>
            )}
          </ul>
          <div className="mt-3">
            <Button
              size="sm"
              onClick={reconcile}
              disabled={fixing}
              className="bg-amber-700 hover:bg-amber-800 text-white"
              data-testid="reconcile-execution-btn"
            >
              {fixing
                ? "Reconciling…"
                : `Reconcile ${stuckCases.length} stuck case${
                    stuckCases.length === 1 ? "" : "s"
                  }`}
            </Button>
          </div>
        </div>
      </div>
    </div>
  );
}

// ---- Failing-step hero (Phase 7.3, UX #6) ------------------------------
// Renders a large image of the first failing step's screenshot at the
// top of the page. The goal: tell QA leads "this is what broke" before
// they click anything. Hidden while the run is still going.
function FailingStepHero({ execution, executionId, projectId }) {
  // Audit A6 follow-through: with the classic view (and its CaseReplayPanel)
  // removed, the hero is now the AI-fix entry point. Hook stays above the
  // early returns per rules-of-hooks.
  const [fixOpen, setFixOpen] = useState(false);
  if (!execution) return null;
  const status = execution.status;
  // Don't pin a hero while the run is still in flight — the "first
  // failure" we'd land on can move as cases retry / self-heal. Wait
  // until the run is terminal so the hero is stable.
  if (status === "running" || status === "queued" || status === "paused") {
    return null;
  }
  const cases = execution.case_runs || [];
  const stuckCases = cases.filter(
    (r) => r.status === "running" || r.status === "queued",
  );
  const execIsTerminal =
    status === "failed" || status === "stopped" || status === "passed";
  if (execIsTerminal && stuckCases.length > 0) return null;
  const firstFailed = cases.find((r) => r.status === "failed");
  if (!firstFailed) return null;
  const firstFailedStep = (firstFailed.step_results || []).find(
    (s) => s.status === "failed",
  );
  if (!firstFailedStep) return null;

  const screenshotUrl =
    firstFailedStep.screenshot &&
    api.screenshotUrl(executionId, firstFailed.case_id, firstFailedStep.screenshot);
  const stepNum = (firstFailedStep.index ?? 0) + 1;
  const networkErrors =
    firstFailedStep.context && Array.isArray(firstFailedStep.context.network)
      ? firstFailedStep.context.network
      : [];

  return (
    <div
      className="mt-4 border border-red-300 bg-white dark:bg-gray-800"
      data-testid="failing-step-hero"
    >
      <div className="px-4 py-2 border-b border-red-200 bg-red-50 dark:bg-red-900/20 flex items-center justify-between flex-wrap gap-2">
        <div className="flex items-center gap-2 text-sm">
          <XCircle size={14} className="text-red-700 shrink-0" />
          <span className="font-semibold text-red-900 dark:text-red-200">
            First failure
          </span>
          <span className="text-red-800 dark:text-red-300 truncate max-w-[280px]">
            {firstFailed.case_name}
          </span>
          <span className="font-mono text-[11px] text-red-700 dark:text-red-300">
            · step {stepNum} ({firstFailedStep.action || "?"})
          </span>
        </div>
        <a
          href={`#timeline-card-case-finished-${firstFailed.id}`}
          onClick={(e) => {
            e.preventDefault();
            const el =
              document.querySelector(
                `[data-testid="timeline-card-step-finished-${firstFailed.id}-${firstFailedStep.index}"]`,
              ) ||
              document.querySelector(
                `[data-testid="timeline-card-case-finished-${firstFailed.id}"]`,
              );
            if (el && el.scrollIntoView) {
              el.scrollIntoView({ behavior: "smooth", block: "center" });
            }
          }}
          className="text-xs font-mono text-red-700 hover:underline"
          data-testid="failing-step-hero-jump"
        >
          Jump to case →
        </a>
      </div>
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-0">
        <div className="lg:col-span-2 border-r border-gray-200 dark:border-gray-700 p-3 min-h-[260px] flex items-center justify-center bg-gray-50 dark:bg-gray-900">
          {screenshotUrl ? (
            <img
              src={screenshotUrl}
              alt={`Failure screenshot of step ${stepNum}`}
              className="max-h-[420px] w-auto border border-gray-300 dark:border-gray-700 shadow-sm"
              data-testid="failing-step-hero-screenshot"
              loading="lazy"
            />
          ) : (
            <div
              className="text-center text-xs font-mono text-gray-500 dark:text-gray-400 px-6"
              data-testid="failing-step-hero-no-screenshot"
            >
              No screenshot captured for this step.
              <br />
              Falling back to the error + network panel →
            </div>
          )}
        </div>
        <div className="p-4 text-sm" data-testid="failing-step-hero-details">
          <div className="text-[10px] uppercase tracking-[0.25em] text-gray-500 dark:text-gray-400 mb-1">
            Error message
          </div>
          <div className="font-mono text-[12px] bg-red-50 dark:bg-red-900/20 border border-red-200 dark:border-red-800 p-2 break-all whitespace-pre-wrap max-h-32 overflow-auto">
            {firstFailedStep.error || "(no error message captured)"}
          </div>
          <Button
            size="sm"
            onClick={() => setFixOpen(true)}
            className="mt-3 bg-emerald-600 hover:bg-emerald-700"
            data-testid="failing-step-hero-fix-with-ai-btn"
          >
            <Wand2 size={12} className="mr-1.5" /> Fix this with AI
          </Button>
          {networkErrors.length > 0 && (
            <>
              <div className="text-[10px] uppercase tracking-[0.25em] text-gray-500 dark:text-gray-400 mt-3 mb-1">
                Network errors ({networkErrors.length})
              </div>
              <pre
                className="font-mono text-[11px] bg-gray-100 dark:bg-gray-900 border border-gray-200 dark:border-gray-700 p-2 max-h-28 overflow-auto whitespace-pre-wrap"
                data-testid="failing-step-hero-network"
              >
{networkErrors.join("\n")}
              </pre>
            </>
          )}
        </div>
      </div>
      <AIFixDialog
        open={fixOpen}
        onOpenChange={setFixOpen}
        projectId={projectId}
        caseRun={firstFailed}
        failedStep={firstFailedStep}
      />
    </div>
  );
}


// ---- Execution-level failure banner ------------------------------------
// When the runner crashes or auth fails BEFORE any case can run, the
// execution doc holds a top-level `error` / `auth_error` / `abort_reason`
// but the case list is empty. Surface that here so users get a clear
// reason instead of a silent "failed" status.
function ExecutionFailureBanner({ execution, onReload }) {
  if (!execution) return null;
  const status = execution.status;
  const cases = execution.case_runs || [];
  const failedCount = execution.failed || 0;
  const totalCount = execution.total_cases || 0;
  const stuckCases = cases.filter(
    (r) => r.status === "running" || r.status === "queued",
  );
  const execIsTerminal =
    status === "failed" || status === "stopped" || status === "passed";

  // Find the first failed case run with an error to surface as a fallback.
  const firstFailed = cases.find((r) => r.status === "failed");
  const firstFailedStep = firstFailed
    ? (firstFailed.step_results || []).find((s) => s.status === "failed")
    : null;
  const renderSummaryBanner = false; // First-failure details render in FailingStepHero.

  // 0) Orphaned "still running" case_runs inside a terminal execution.
  //    This is the single top-priority triage slot: reconciliation must happen
  //    before any lower-level auth/error/failed-step advice can be trusted.
  if (execIsTerminal && stuckCases.length > 0) {
    return (
      <ZombieCasesBanner
        executionId={execution.id}
        stuckCases={stuckCases}
        onReloaded={onReload}
      />
    );
  }

  // 1) Auth setup failed before any case ran
  let reasonBanner = null;
  if (execution.auth_error) {
    reasonBanner = (
      <div
        className="mt-4 border border-red-300 dark:border-red-800 bg-red-50 dark:bg-red-950/40 p-4"
        data-testid="exec-failure-banner-auth"
      >
        <div className="flex items-start gap-3">
          <ShieldAlert size={18} className="text-red-700 mt-0.5 shrink-0" />
          <div className="text-sm text-red-900 dark:text-red-200">
            <div className="font-semibold">
              Authentication failed before the run started
            </div>
            <div className="mt-1 text-[13px]">{execution.auth_error}</div>
            <div className="mt-2 text-[12px] text-red-800/90 dark:text-red-300/90">
              Likely causes: wrong test credentials, the login form changed, or
              the auth selectors no longer match. Open{" "}
              <b>Project settings → Auth</b> and click <b>Verify login</b> to
              re-detect — Greenlight will save a new screenshot of the success
              page so you can confirm.
            </div>
          </div>
        </div>
      </div>
    );
  } else if (execution.error && (status === "failed" || status === "stopped")) {
    // 2) Top-level runner exception (browser crashed, plan invalid, etc.)
    const isMissingBrowser =
      /Executable doesn't exist|playwright install/i.test(execution.error);
    if (isMissingBrowser) {
      reasonBanner = <BrowserMissingBanner rawError={execution.error} />;
    } else {
      reasonBanner = (
        <div
          className="mt-4 border border-red-300 dark:border-red-800 bg-red-50 dark:bg-red-950/40 p-4"
          data-testid="exec-failure-banner-error"
        >
          <div className="flex items-start gap-3">
            <XCircle size={18} className="text-red-700 mt-0.5 shrink-0" />
            <div className="text-sm text-red-900 dark:text-red-200 min-w-0 flex-1">
              <div className="font-semibold">
                Execution crashed before completing
              </div>
              <div className="mt-1 font-mono text-[12px] bg-white dark:bg-gray-900 border border-red-200 dark:border-red-800 p-2 break-all whitespace-pre-wrap max-h-32 overflow-auto">
                {execution.error}
              </div>
              <div className="mt-2 text-[12px] text-red-800/90 dark:text-red-300/90">
                This is a runner-level error (not a single test case). Common
                culprits: the target URL is down, project URL is missing, the
                browser couldn't launch, or the test plan has zero executable
                cases. Check the project URL in <b>Project settings</b> and try
                <b> Re-run</b>.
              </div>
            </div>
          </div>
        </div>
      );
    }
  } else if (status === "stopped" && execution.abort_reason) {
    // 3) Force-stopped or graceful stop with a reason
    reasonBanner = (
      <div
        className="mt-4 border border-amber-300 dark:border-amber-800 bg-amber-50 dark:bg-amber-950/40 p-4"
        data-testid="exec-failure-banner-stopped"
      >
        <div className="flex items-start gap-3">
          <AlertTriangle size={18} className="text-amber-700 mt-0.5 shrink-0" />
          <div className="text-sm text-amber-900 dark:text-amber-200">
            <div className="font-semibold">Run was stopped</div>
            <div className="mt-1 text-[13px]">{execution.abort_reason}</div>
          </div>
        </div>
      </div>
    );
  } else if (status === "failed" && totalCount === 0 && cases.length === 0) {
    // 4) Status is failed, no cases at all → ran nothing
    reasonBanner = (
      <div
        className="mt-4 border border-red-300 dark:border-red-800 bg-red-50 dark:bg-red-950/40 p-4"
        data-testid="exec-failure-banner-empty"
      >
        <div className="flex items-start gap-3">
          <XCircle size={18} className="text-red-700 mt-0.5 shrink-0" />
          <div className="text-sm text-red-900 dark:text-red-200">
            <div className="font-semibold">No test cases ran</div>
            <div className="mt-1 text-[13px]">
              The execution finished without running any cases. The selected
              plan may be empty, or the case selection filter excluded
              everything. Open the project, generate or accept some test cases,
              then click <b>Run</b> again.
            </div>
          </div>
        </div>
      </div>
    );
  } else if (renderSummaryBanner && status === "failed" && failedCount > 0 && firstFailedStep) {
    // 5) Status is failed, cases exist but the user landed here cold — give
    //    them the first failed step's error inline so they don't have to click
    //    around to figure out "why did this fail?"
    reasonBanner = (
      <div
        className="mt-4 border border-red-200 bg-red-50/70 p-4"
        data-testid="exec-failure-banner-summary"
      >
        <div className="flex items-start gap-3">
          <XCircle size={18} className="text-red-700 mt-0.5 shrink-0" />
          <div className="text-sm text-red-900 dark:text-red-200 min-w-0 flex-1">
            <div className="font-semibold">
              {failedCount} of {totalCount} case{totalCount === 1 ? "" : "s"}{" "}
              failed
            </div>
            <div className="mt-1 text-[13px]">
              First failure in <b>{firstFailed.case_name}</b> on step{" "}
              <span className="font-mono">
                {(firstFailedStep.index ?? 0) + 1}
              </span>{" "}
              ({firstFailedStep.action || "?"}):
            </div>
            <div className="mt-1 font-mono text-[12px] bg-white dark:bg-gray-900 border border-red-200 dark:border-red-800 p-2 break-all whitespace-pre-wrap max-h-28 overflow-auto">
              {firstFailedStep.error || "(no error message captured)"}
            </div>
            <div className="mt-2 text-[12px] text-red-800/90 dark:text-red-300/90">
              Click the failed case in the sidebar for screenshots, network
              traces, and AI fix suggestions.
            </div>
          </div>
        </div>
      </div>
    );
  }

  return reasonBanner;
}

// ---- Shared test data card (Phase 1 cross-case linkage) ----------------
// Shows the plan-level shared_vars that were materialised at execution start +
// their captured values. Passwords/tokens masked by default — click to
// reveal. Empty state renders nothing so legacy plans stay visually
// unchanged.
function SharedTestDataCard({ execution }) {
  const [revealed, setRevealed] = useState({});
  const ui = execution?.shared_context_ui || {};
  const keys = Object.keys(ui);
  if (keys.length === 0) return null;

  const toggle = (k) => setRevealed((r) => ({ ...r, [k]: !r[k] }));

  return (
    <div
      className="border border-emerald-200 bg-emerald-50/50 p-4 mb-6"
      data-testid="shared-test-data-card"
    >
      <div className="flex items-center gap-2 mb-1">
        <span className="w-2 h-2 rounded-full bg-emerald-500" />
        <h3 className="font-heading text-sm font-bold text-emerald-900">
          Shared test data
        </h3>
        <span className="text-[10px] font-mono uppercase tracking-wider text-emerald-700/70 ml-auto">
          Materialised once · reused across {keys.length > 1 ? "every linked case" : "1 case"}
        </span>
      </div>
      <p className="text-[12px] text-emerald-900/70 mb-3">
        These values were generated at execution start and substituted into every
        step that referenced{" "}
        <code className="bg-white px-1 py-0.5 border border-emerald-200 text-[11px]">
          {`{{shared.<name>}}`}
        </code>
        . Sign-up created a fresh account; sign-in + post-login cases consume the
        same email/password so re-runs stay idempotent.
      </p>
      <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
        {keys.map((k) => {
          const { value, sensitive, preview } = ui[k];
          const shown = revealed[k] || !sensitive;
          return (
            <div
              key={k}
              className="flex items-center justify-between gap-3 bg-white border border-emerald-200 px-3 py-2"
              data-testid={`shared-var-${k}`}
            >
              <div className="min-w-0">
                <div className="text-[10px] font-mono uppercase tracking-wider text-emerald-700/80">
                  {k}
                </div>
                <div className="font-mono text-[12px] text-gray-900 truncate">
                  {shown ? value || "—" : preview}
                </div>
              </div>
              {sensitive && (
                <button
                  onClick={() => toggle(k)}
                  className="text-[11px] font-mono text-emerald-700 hover:text-emerald-900 shrink-0"
                  data-testid={`shared-var-reveal-${k}`}
                >
                  {shown ? "Hide" : "Reveal"}
                </button>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}

const Stat = ({ label, value, color }) => (
  <div className="border border-gray-200 dark:border-gray-700 p-4 bg-white dark:bg-gray-800">
    <div className="text-[10px] uppercase tracking-[0.25em] text-gray-500 dark:text-gray-400">
      {label}
    </div>
    <div
      className={`font-heading text-2xl font-black mt-1 tabular ${color || ""}`}
    >
      {value}
    </div>
  </div>
);

const LiveProgress = ({ execution, executionId }) => {
  const total = execution.total_cases || 0;
  const completed = execution.completed_cases || 0;
  const pct = total ? Math.round((completed / total) * 100) : 0;

  // ETA: avg duration of completed cases × remaining
  const eta = (() => {
    if (!execution.started_at || !completed || completed >= total) return null;
    const elapsed = Date.now() - new Date(execution.started_at).getTime();
    const perCase = elapsed / completed;
    const remaining = total - completed;
    const ms = perCase * remaining;
    if (ms < 1000) return null;
    if (ms < 60_000) return `${Math.round(ms / 1000)}s`;
    return `${Math.floor(ms / 60_000)}m ${Math.round((ms % 60_000) / 1000)}s`;
  })();

  const stepIdx = execution.current_step_index;
  const stepTotal = execution.current_step_total;
  const liveCase = execution.current_case_id;
  const screenshotUrl =
    liveCase && typeof stepIdx === "number" && stepIdx >= 0
      ? api.screenshotUrl(executionId, liveCase, `step_${stepIdx}.png`)
      : null;

  return (
    <div
      className="mt-4 border border-blue-200 bg-blue-50/40 p-4 sm:p-5"
      data-testid="live-progress"
    >
      <div className="flex items-start gap-4 flex-col sm:flex-row">
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 mb-1">
            <Activity
              size={14}
              className="text-emerald-600 animate-pulse"
            />
            <span className="text-[10px] font-mono uppercase tracking-[0.25em] text-blue-700">
              Running live
            </span>
            {eta && (
              <span className="text-[10px] font-mono text-blue-700/70 ml-auto sm:ml-3">
                ETA ~{eta}
              </span>
            )}
          </div>
          <div className="text-sm font-medium truncate">
            {execution.current_case_name || execution.current_step_description || "Starting execution..."}
          </div>
          {typeof stepIdx === "number" && stepIdx >= 0 && stepTotal > 0 && (
            <div className="text-xs font-mono text-blue-900/80 mt-1">
              Step {stepIdx + 1}/{stepTotal} · {execution.current_step_description}
            </div>
          )}
          <div className="mt-3 h-2 bg-white border border-blue-100 overflow-hidden">
            <div
              className="h-full bg-emerald-600 transition-all"
              style={{ width: `${pct}%` }}
            />
          </div>
          <div className="mt-1 text-[10px] font-mono text-blue-900/70 tabular">
            {completed}/{total} cases · {pct}%
          </div>
        </div>
        {screenshotUrl && (
          <div className="w-full sm:w-64 shrink-0">
            <div className="text-[10px] font-mono uppercase tracking-[0.25em] text-blue-700/70 mb-1">
              Live preview
            </div>
            <div className="aspect-video bg-white border border-blue-200 overflow-hidden">
              <img
                key={screenshotUrl + "?t=" + (execution.current_step_index || 0)}
                src={screenshotUrl + `?t=${stepIdx}`}
                alt="Live"
                className="w-full h-full object-contain"
              />
            </div>
          </div>
        )}
      </div>
    </div>
  );
};

const duration = (start, end) => {
  if (!start) return "—";
  const s = new Date(start);
  const e = end ? new Date(end) : new Date();
  const ms = Math.max(0, e - s);
  if (ms < 1000) return `${ms}ms`;
  if (ms < 60_000) return `${(ms / 1000).toFixed(1)}s`;
  return `${Math.floor(ms / 60000)}m ${Math.floor((ms % 60000) / 1000)}s`;
};
