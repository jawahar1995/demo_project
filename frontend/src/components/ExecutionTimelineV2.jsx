/**
 * Phase 10.2–10.4 — ExecutionTimelineV2 — Mabl-parity vertical timeline.
 *
 * Time flows top → bottom. Each persisted SSE event becomes one card;
 * the chronological backbone is the server-assigned `seq`.
 *
 * Data flow:
 *   1. Initial paint: `api.getExecutionTimeline(id)` (REST, up to 5000
 *      events). Captures the x-request-id header for the chip.
 *   2. Live: `useExecutionStream(id)` appends events as they happen via
 *      SSE. Dedup by `seq`.
 *
 * Phase 10.3–10.4 features:
 *   - Filter chips toolbar (URL-backed multi-select)
 *   - Sticky toolbar with jump-to-first-failure + jump-to-live + request-id
 *   - IntersectionObserver-based lazy screenshot loading (≤600 px margin)
 *   - In-app TraceViewerModal button on each case ribbon
 *
 * Accessibility: semantic `<ol>` of `<li>`, per-card `aria-label`,
 * filter chips as `role="checkbox"` with `aria-pressed`.
 */
import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
// v1.9.0 BUG-1903 — screenshots/trace/video built URLs off
// `api.BACKEND_URL`, which doesn't exist on the `api` object (it's a
// separate named export), so every artifact link was relative and broke
// on split frontend/backend deployments. Import the real constant.
import { api, BACKEND_URL } from "../lib/api";
import { useExecutionStream } from "../hooks/useExecutionStream";
import TraceViewerModal from "./TraceViewerModal";
import VisualDiffPanel from "./VisualDiffPanel";
import AccessibilityAuditPanel from "./AccessibilityAuditPanel";
import {
  CheckCircle2,
  XCircle,
  SkipForward,
  Activity,
  FileDown,
  MessageCircle,
  Filter,
  ChevronDown,
  Copy,
  Check,
  Image as ImageIcon,
  Wand2,
} from "lucide-react";

// ---- helpers --------------------------------------------------------

const STATUS_DOT = {
  passed: "bg-emerald-500",
  failed: "bg-rose-500",
  healed: "bg-sky-500",
  skipped: "bg-slate-400",
  aborted: "bg-amber-500",
  running: "bg-emerald-400 animate-pulse",
};

// Map event.type → filter-chip key. Cards belonging to multiple chips
// (e.g. step_finished with screenshot belongs to BOTH "steps" and
// "screenshots") are decided per-card in the render path.
const FILTER_CHIPS = [
  { key: "steps", label: "Steps", icon: Activity },
  { key: "screenshots", label: "Screenshots", icon: ImageIcon },
  { key: "narration", label: "Narration", icon: MessageCircle },
  { key: "network", label: "Network", icon: FileDown },
  { key: "visual", label: "Visual", icon: ImageIcon },
  { key: "a11y", label: "A11y", icon: Activity },
  { key: "heal", label: "Heal", icon: Wand2 },
];
const ALL_FILTER_KEYS = FILTER_CHIPS.map((c) => c.key);

function fmtTime(ts) {
  if (!ts) return "—";
  try {
    const d = new Date(ts);
    return d.toLocaleTimeString([], {
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
    });
  } catch {
    return String(ts).slice(11, 19);
  }
}

function dedupeAndSort(events) {
  const seen = new Map();
  for (const e of events) {
    if (!e || typeof e.seq !== "number") continue;
    if (!seen.has(e.seq)) seen.set(e.seq, e);
  }
  return Array.from(seen.values()).sort((a, b) => a.seq - b.seq);
}

/**
 * Map an event onto the set of filter-chip keys it belongs to. An
 * event passes the filter if its chip set has any overlap with the
 * active chips.
 */
function eventChipKeys(ev) {
  const t = ev.type;
  const p = ev.payload || {};
  const keys = new Set();
  if (t === "step_started" || t === "step_finished") {
    keys.add("steps");
    if (p.screenshot_url) keys.add("screenshots");
    if (p.network && (Array.isArray(p.network) ? p.network.length : 0)) keys.add("network");
    if (p.visual && typeof p.visual === "object") keys.add("visual");
    if (p.visual_diff && typeof p.visual_diff === "object") keys.add("visual");
    if (p.accessibility_audit && typeof p.accessibility_audit === "object") {
      keys.add("a11y");
    }
  }
  if (t === "narration") keys.add("narration");
  if (t === "heal_attempt") keys.add("heal");
  // case_started / case_finished / execution_finished are structural
  // ribbons — always visible regardless of filter state.
  return keys;
}

/** Always-visible structural events that ignore filter state. */
const STRUCTURAL_TYPES = new Set([
  "execution_started",
  "execution_progress",
  "case_started",
  "case_finished",
  "execution_finished",
]);

const TERMINAL_CASE_STATUSES = new Set(["passed", "failed", "skipped", "aborted"]);

function emptyOutcomeSummary() {
  return { passed: 0, failed: 0, skipped: 0, aborted: 0, completed: 0 };
}

function countStatuses(rows, getStatus) {
  const out = emptyOutcomeSummary();
  for (const row of rows || []) {
    const status = getStatus(row);
    if (status === "passed") out.passed += 1;
    else if (status === "failed") out.failed += 1;
    else if (status === "skipped") out.skipped += 1;
    else if (status === "aborted") out.aborted += 1;
    if (TERMINAL_CASE_STATUSES.has(status)) out.completed += 1;
  }
  return out;
}

function maxOutcomeSummary(...summaries) {
  return summaries.reduce(
    (acc, summary) => ({
      passed: Math.max(acc.passed, summary?.passed || 0),
      failed: Math.max(acc.failed, summary?.failed || 0),
      skipped: Math.max(acc.skipped, summary?.skipped || 0),
      aborted: Math.max(acc.aborted, summary?.aborted || 0),
      completed: Math.max(acc.completed, summary?.completed || 0),
    }),
    emptyOutcomeSummary(),
  );
}

function deriveExecutionOutcomeSummary(execution, events = []) {
  const caseRunSummary = countStatuses(
    execution?.case_runs || [],
    (r) => r?.status,
  );
  const caseFinishedSummary = countStatuses(
    events.filter((ev) => ev?.type === "case_finished"),
    (ev) => ev?.payload?.status,
  );
  const aggregateSummary = {
    passed: execution?.passed || 0,
    failed: execution?.failed || 0,
    skipped: execution?.skipped || 0,
    aborted: execution?.aborted || 0,
    completed: execution?.completed_cases || 0,
  };
  return maxOutcomeSummary(caseRunSummary, caseFinishedSummary, aggregateSummary);
}

// ---- IntersectionObserver-backed lazy image ------------------------

function useLazyImage(ref, rootMargin = "600px") {
  const [visible, setVisible] = useState(false);
  useEffect(() => {
    const node = ref.current;
    if (!node) return undefined;
    if (typeof IntersectionObserver === "undefined") {
      setVisible(true); // jsdom / SSR fallback
      return undefined;
    }
    const obs = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (entry.isIntersecting) {
            setVisible(true);
            obs.disconnect();
            break;
          }
        }
      },
      { rootMargin },
    );
    obs.observe(node);
    return () => obs.disconnect();
  }, [ref, rootMargin]);
  return visible;
}

function LazyScreenshot({ src, alt, testId }) {
  const ref = useRef(null);
  const visible = useLazyImage(ref);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    setFailed(false);
  }, [src]);
  return (
    <div
      ref={ref}
      className="mt-2 max-w-[420px]"
      data-lazy-visible={visible ? "1" : "0"}
    >
      {visible && failed ? (
        <div
          className="w-[420px] max-w-full aspect-[420/180] border border-dashed border-amber-300 dark:border-amber-700 bg-amber-50 dark:bg-amber-950/20 flex flex-col items-center justify-center gap-2 px-3 text-center"
          data-testid={`${testId}-unavailable`}
          role="note"
        >
          <ImageIcon size={18} className="text-amber-600 dark:text-amber-300" />
          <div className="text-[11px] font-mono text-amber-800 dark:text-amber-200">
            Screenshot unavailable
          </div>
          <a
            href={src}
            target="_blank"
            rel="noreferrer"
            className="text-[11px] text-amber-700 dark:text-amber-200 underline break-all"
          >
            Open artifact URL
          </a>
        </div>
      ) : visible ? (
        <a href={src} target="_blank" rel="noreferrer">
          <img
            src={src}
            alt={alt}
            loading="lazy"
            onError={() => setFailed(true)}
            className="max-w-full sm:max-w-[420px] max-h-[260px] object-contain border border-gray-200 dark:border-gray-700 bg-gray-50"
            data-testid={testId}
          />
        </a>
      ) : (
        <div
          className="w-[420px] max-w-full aspect-[420/260] border border-dashed border-gray-200 dark:border-gray-700 bg-gray-50 dark:bg-gray-900/50 flex items-center justify-center text-[10px] font-mono text-gray-400"
          data-testid={`${testId}-skeleton`}
          aria-label="Screenshot loading"
        >
          <ImageIcon size={16} className="opacity-40" />
        </div>
      )}
    </div>
  );
}

// ---- sub-cards ------------------------------------------------------

function TimeRail({ ts, dotClass = "bg-gray-300", index = null }) {
  return (
    <div
      aria-hidden="true"
      className="w-[80px] sm:w-[80px] lg:w-[80px] shrink-0 flex flex-col items-end pr-3 pt-1 relative max-sm:w-[56px]"
    >
      <div className="text-[10px] font-mono text-gray-500 dark:text-gray-400 tabular-nums leading-tight">
        {fmtTime(ts)}
      </div>
      {index != null && (
        <div className="text-[9px] font-mono uppercase tracking-wider text-gray-400 dark:text-gray-500 mt-0.5">
          #{index}
        </div>
      )}
      <span
        className={`absolute right-[-5px] top-[8px] w-[10px] h-[10px] rounded-full border-2 border-white dark:border-gray-900 ${dotClass}`}
      />
    </div>
  );
}

function CaseChip({ caseName, engine }) {
  if (!caseName) return null;
  return (
    <div className="w-[96px] shrink-0 pl-3 pt-1 max-lg:hidden">
      <div
        className="text-[10px] font-mono text-gray-500 dark:text-gray-400 truncate"
        title={caseName}
      >
        {caseName}
      </div>
      {engine && (
        <div className="text-[9px] font-mono uppercase tracking-wider text-gray-400 dark:text-gray-500 mt-0.5">
          {engine}
        </div>
      )}
    </div>
  );
}

function CaseStartedBanner({ ev, caseName, collapsed, onToggle, hiddenCount }) {
  return (
    <div
      className="flex-1 min-w-0 border-l-2 border-emerald-500 bg-emerald-50 dark:bg-emerald-900/20 px-3 py-1.5 text-[12px] flex items-center gap-1.5 flex-wrap"
      data-testid={`timeline-card-case-started-${ev.payload?.case_run_id}`}
    >
      {/* v1.9.0 BUG-1905 — cases are now collapsible groups */}
      {onToggle && (
        <button
          type="button"
          onClick={onToggle}
          aria-expanded={!collapsed}
          aria-label={collapsed ? "Expand case events" : "Collapse case events"}
          className="shrink-0 inline-flex items-center justify-center w-5 h-5 border border-emerald-300 dark:border-emerald-700 text-emerald-700 dark:text-emerald-300 hover:bg-emerald-100 dark:hover:bg-emerald-900/40"
          data-testid={`timeline-case-toggle-${ev.payload?.case_run_id}`}
        >
          <ChevronDown
            size={12}
            className={`transition-transform ${collapsed ? "-rotate-90" : ""}`}
          />
        </button>
      )}
      <span className="font-mono text-[10px] text-emerald-700 dark:text-emerald-300 uppercase tracking-wider">
        ▶ Case started
      </span>
      <span className="font-semibold text-emerald-900 dark:text-emerald-200 truncate min-w-0">
        {caseName || ev.payload?.name}
      </span>
      {ev.payload?.engine && (
        <span className="text-[10px] font-mono text-emerald-700/70 shrink-0">
          · engine: {ev.payload.engine}
        </span>
      )}
      {collapsed && hiddenCount > 0 && (
        <span className="text-[10px] font-mono text-emerald-700/70 shrink-0">
          · {hiddenCount} event{hiddenCount === 1 ? "" : "s"} hidden
        </span>
      )}
    </div>
  );
}

function StepStartedCard({ ev }) {
  const p = ev.payload || {};
  return (
    <div
      className="flex-1 min-w-0 break-words border border-dashed border-gray-300 dark:border-gray-700 bg-gray-50 dark:bg-gray-900/40 px-3 py-1.5 text-[12px]"
      data-testid={`timeline-card-step-started-${p.case_run_id}-${p.step_index}`}
    >
      <span className="font-mono text-[10px] text-gray-500 dark:text-gray-400 uppercase tracking-wider mr-1.5">
        step {p.step_index} · {p.action || "?"}
      </span>
      <span className="text-gray-700 dark:text-gray-300">
        {p.description || "in flight…"}
      </span>
    </div>
  );
}

function StepFinishedCard({ ev, executionId, projectId }) {
  const p = ev.payload || {};
  const status = p.status || "passed";
  const isFail = status === "failed";
  return (
    <div
      className={`flex-1 min-w-0 border bg-white dark:bg-gray-900 px-3 py-2 ${
        isFail
          ? "border-rose-300 dark:border-rose-700"
          : "border-gray-200 dark:border-gray-700"
      }`}
      data-testid={`timeline-card-step-finished-${p.case_run_id}-${p.step_index}`}
    >
      <div className="flex items-start justify-between gap-2">
        <div className="flex items-center gap-2 min-w-0">
          {status === "passed" ? (
            <CheckCircle2 size={14} className="text-emerald-600 shrink-0" />
          ) : status === "failed" ? (
            <XCircle size={14} className="text-rose-600 shrink-0" />
          ) : status === "skipped" ? (
            <SkipForward size={14} className="text-slate-500 shrink-0" />
          ) : (
            <Activity size={14} className="text-emerald-500 shrink-0" />
          )}
          <span className="text-[12px] font-mono text-gray-500 dark:text-gray-400 shrink-0">
            step {p.step_index}
          </span>
          <span
            className={`text-[10px] font-mono uppercase tracking-wider px-1.5 py-0.5 ${
              status === "passed"
                ? "bg-emerald-100 text-emerald-700 dark:bg-emerald-900/40 dark:text-emerald-300"
                : status === "failed"
                ? "bg-rose-100 text-rose-700 dark:bg-rose-900/40 dark:text-rose-300"
                : "bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300"
            }`}
          >
            {status}
          </span>
        </div>
        {typeof p.duration_ms === "number" && (
          <span className="text-[10px] font-mono text-gray-500 dark:text-gray-400 tabular-nums shrink-0">
            {p.duration_ms < 1000 ? `${p.duration_ms}ms` : `${(p.duration_ms / 1000).toFixed(1)}s`}
          </span>
        )}
      </div>
      {p.screenshot_url && (
        <LazyScreenshot
          src={p.screenshot_url.startsWith("http") ? p.screenshot_url : `${BACKEND_URL || ""}${p.screenshot_url}`}
          alt={`Step ${p.step_index} screenshot`}
          testId={`timeline-screenshot-${p.case_run_id}-${p.step_index}`}
        />
      )}
      {p.error && (
        <pre className="mt-2 text-[11px] font-mono text-rose-700 dark:text-rose-300 bg-rose-50 dark:bg-rose-950/30 border border-rose-200 dark:border-rose-800 p-2 whitespace-pre-wrap break-words max-h-32 overflow-auto">
          {p.error}
        </pre>
      )}
      {p.visual_diff && (
        <VisualDiffPanel
          projectId={projectId || p.visual_diff?.project_id}
          visualDiff={p.visual_diff}
          executionId={executionId}
          caseId={p.case_run_id}
        />
      )}
      {p.accessibility_audit && (
        <AccessibilityAuditPanel audit={p.accessibility_audit} compact />
      )}
    </div>
  );
}

function ExecutionProgressCard({ ev }) {
  const p = ev.payload || {};
  return (
    <div
      className="flex-1 min-w-0 break-words border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-900 px-3 py-1.5 text-[12px]"
      data-testid={`timeline-card-${ev.type}`}
    >
      <span className="font-mono text-[10px] text-emerald-700 dark:text-emerald-300 uppercase tracking-wider mr-1.5">
        {ev.type === "execution_started" ? "Execution started" : p.phase || "Progress"}
      </span>
      <span className="text-gray-700 dark:text-gray-300 break-words min-w-0">
        {p.message || "Working..."}
      </span>
      {p.engine && (
        <span className="ml-2 text-[10px] font-mono text-gray-500 dark:text-gray-400">
          engine: {p.engine}
        </span>
      )}
    </div>
  );
}

function HealAttemptCard({ ev }) {
  const p = ev.payload || {};
  return (
    <div
      className={`flex-1 min-w-0 break-words border ${
        p.success
          ? "border-sky-300 dark:border-sky-700 bg-sky-50 dark:bg-sky-950/30"
          : "border-amber-300 dark:border-amber-700 bg-amber-50 dark:bg-amber-950/30"
      } px-3 py-1.5 text-[12px]`}
      data-testid={`timeline-card-heal-attempt-${p.case_run_id}`}
    >
      <span className="font-mono text-[10px] text-sky-700 dark:text-sky-300 uppercase tracking-wider mr-1.5">
        {p.success ? "✓ healed" : "✗ heal failed"}
      </span>
      <code className="text-[11px] text-gray-600 dark:text-gray-400 line-through break-all">
        {p.original_selector}
      </code>
      <span className="mx-1 text-gray-400">→</span>
      <code className="text-[11px] text-sky-800 dark:text-sky-200 break-all">
        {p.new_selector}
      </code>
    </div>
  );
}

function NarrationCard({ ev }) {
  const p = ev.payload || {};
  const level = p.level || "info";
  const tone =
    level === "warn"
      ? "border-amber-300 bg-amber-50 dark:bg-amber-950/30 text-amber-900 dark:text-amber-200"
      : level === "success"
      ? "border-sky-300 bg-sky-50 dark:bg-sky-950/30 text-sky-900 dark:text-sky-200"
      : "border-gray-200 dark:border-gray-800 bg-white dark:bg-gray-900 text-gray-700 dark:text-gray-300";
  return (
    <div
      className={`flex-1 border-l-2 ${tone} pl-3 pr-3 py-1.5 text-[12px] italic break-words min-w-0`}
      data-testid="timeline-card-narration"
    >
      <MessageCircle size={11} className="inline mr-1.5 align-[-1px] opacity-70" />
      {p.text}
    </div>
  );
}

function CaseRibbonCard({ ev, caseName, executionId, projectId }) {
  const p = ev.payload || {};
  const status = p.status || "passed";
  const tone =
    status === "passed"
      ? "border-emerald-400 bg-emerald-50 dark:bg-emerald-950/30 text-emerald-800 dark:text-emerald-200"
      : status === "failed"
      ? "border-rose-400 bg-rose-50 dark:bg-rose-950/30 text-rose-800 dark:text-rose-200"
      : "border-slate-300 bg-slate-50 dark:bg-slate-900/40 text-slate-700 dark:text-slate-300";
  const caseId = p.case_id;
  return (
    <div
      className={`flex-1 border-2 ${tone} px-3 py-2 flex flex-col sm:flex-row sm:items-center justify-between gap-2 min-w-0`}
      data-testid={`timeline-card-case-finished-${p.case_run_id}`}
    >
      <div className="flex items-center gap-2 min-w-0">
        {status === "passed" ? (
          <CheckCircle2 size={14} className="shrink-0" />
        ) : (
          <XCircle size={14} className="shrink-0" />
        )}
        <span className="font-semibold text-[12px] truncate min-w-0">
          Case {status}: {caseName || p.case_id}
        </span>
        {typeof p.duration_ms === "number" && (
          <span className="text-[10px] font-mono opacity-70 shrink-0">
            · {(p.duration_ms / 1000).toFixed(1)}s
          </span>
        )}
      </div>
      {caseId && (
        <div className="flex items-center gap-2 text-[10px] font-mono shrink-0 flex-wrap">
          <TraceViewerModal runId={p.case_run_id} />
          <a
            href={`${BACKEND_URL || ""}/api/executions/${executionId}/cases/${caseId}/trace`}
            download
            className="inline-flex items-center gap-1 px-2 py-0.5 border border-current hover:bg-white/40 dark:hover:bg-black/20"
            title="Download Playwright trace.zip"
            data-testid={`timeline-trace-${p.case_run_id}`}
          >
            <FileDown size={10} /> trace
          </a>
          <a
            href={`${BACKEND_URL || ""}/api/executions/${executionId}/cases/${caseId}/video`}
            download
            className="inline-flex items-center gap-1 px-2 py-0.5 border border-current hover:bg-white/40 dark:hover:bg-black/20"
            title="Download video.webm"
            data-testid={`timeline-video-${p.case_run_id}`}
          >
            <FileDown size={10} /> video
          </a>
        </div>
      )}
    </div>
  );
}

function ExecutionFinishedRibbon({ ev, summary }) {
  const p = ev.payload || {};
  const counts = maxOutcomeSummary(summary, {
    passed: p.passed || 0,
    failed: p.failed || 0,
    skipped: p.skipped || 0,
    aborted: p.aborted || 0,
    completed: p.completed || p.completed_cases || 0,
  });
  return (
    <div
      className="flex-1 min-w-0 border-2 border-gray-900 dark:border-gray-100 bg-gray-900 dark:bg-gray-100 text-white dark:text-gray-900 px-3 py-2 font-bold text-[13px] flex items-center justify-between flex-wrap gap-1"
      data-testid="timeline-card-execution-finished"
    >
      <span>
        Execution finished —{" "}
        <span className="text-emerald-400 dark:text-emerald-700">
          {counts.passed} passed
        </span>{" "}
        /{" "}
        <span className="text-rose-400 dark:text-rose-700">
          {counts.failed} failed
        </span>{" "}
        /{" "}
        <span className="text-amber-400 dark:text-amber-700">
          {counts.skipped} skipped
        </span>
      </span>
      {p.duration_ms && (
        <span className="font-mono text-[11px] opacity-80">
          {(p.duration_ms / 1000).toFixed(1)}s
        </span>
      )}
    </div>
  );
}

// ---- main component -------------------------------------------------

/**
 * @param {{ executionId: string, execution: object, projectId: string }} props
 */
export default function ExecutionTimelineV2({
  executionId,
  execution,
  projectId,
  liveEvents: externalLiveEvents = null,
}) {
  const [initial, setInitial] = useState(null); // null = loading
  const [initialErr, setInitialErr] = useState(null);
  // v1.9.0 BUG-1905 — per-case collapse state for grouped rendering.
  const [collapsedCases, setCollapsedCases] = useState(() => new Set());
  const toggleCase = useCallback((caseRunId) => {
    setCollapsedCases((prev) => {
      const next = new Set(prev);
      if (next.has(caseRunId)) next.delete(caseRunId);
      else next.add(caseRunId);
      return next;
    });
  }, []);
  const [requestId, setRequestId] = useState(null);
  const [reqIdCopied, setReqIdCopied] = useState(false);
  const containerRef = useRef(null);
  const failureScrolledRef = useRef(false);
  const location = useLocation();
  const navigate = useNavigate();

  // ---- Filter chips: URL-backed multi-select (default = all on) ----
  const activeFilters = useMemo(() => {
    const raw = new URLSearchParams(location.search).get("filters");
    if (raw == null) return new Set(ALL_FILTER_KEYS);
    const parts = raw
      .split(",")
      .map((s) => s.trim().toLowerCase())
      .filter((s) => ALL_FILTER_KEYS.includes(s));
    return new Set(parts.length ? parts : ALL_FILTER_KEYS);
  }, [location.search]);

  const toggleFilter = useCallback(
    (key) => {
      const next = new Set(activeFilters);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      const params = new URLSearchParams(location.search);
      // Don't write all-on to the URL — keeps share URLs clean.
      if (next.size === 0 || next.size === ALL_FILTER_KEYS.length) {
        params.delete("filters");
      } else {
        params.set(
          "filters",
          ALL_FILTER_KEYS.filter((k) => next.has(k)).join(","),
        );
      }
      const qs = params.toString();
      navigate(`${location.pathname}${qs ? `?${qs}` : ""}`, { replace: true });
    },
    [activeFilters, location.pathname, location.search, navigate],
  );

  const isLive =
    execution?.status === "running" || execution?.status === "queued";

  // ---- Live SSE (initial REST drives the first paint) -------------
  useEffect(() => {
    let cancelled = false;
    async function load() {
      try {
        const r = await api.getExecutionTimeline(executionId, { limit: 5000 });
        if (cancelled) return;
        setInitial(r.events || []);
        if (r._requestId) setRequestId(r._requestId);
      } catch (e) {
        if (!cancelled) setInitialErr(e);
      }
    }
    load();
    return () => {
      cancelled = true;
    };
  }, [executionId]);

  const ownsLiveStream = externalLiveEvents == null;
  const { events: ownedLiveEvents } = useExecutionStream(
    ownsLiveStream && isLive ? executionId : null,
    { paused: !ownsLiveStream || !isLive },
  );
  const liveEvents = ownsLiveStream ? ownedLiveEvents : externalLiveEvents;

  const allEvents = useMemo(() => {
    const merged = [...(initial || []), ...(liveEvents || [])];
    return dedupeAndSort(merged);
  }, [initial, liveEvents]);

  const outcomeSummary = useMemo(
    () => deriveExecutionOutcomeSummary(execution, allEvents),
    [execution, allEvents],
  );

  // ---- Filtered subset for render ---------------------------------
  const visibleEvents = useMemo(() => {
    if (activeFilters.size === ALL_FILTER_KEYS.length) return allEvents;
    return allEvents.filter((ev) => {
      if (STRUCTURAL_TYPES.has(ev.type)) return true;
      const keys = eventChipKeys(ev);
      if (keys.size === 0) return true; // unknown event types stay visible
      for (const k of keys) if (activeFilters.has(k)) return true;
      return false;
    });
  }, [allEvents, activeFilters]);

  // v1.9.0 BUG-1905 — how many indented events each case banner hides
  // when collapsed (shown as "· N events hidden").
  const innerCountByCase = useMemo(() => {
    const m = new Map();
    for (const ev of visibleEvents) {
      const rid = ev.payload?.case_run_id;
      if (!rid || ev.type === "case_started" || ev.type === "case_finished") continue;
      m.set(rid, (m.get(rid) || 0) + 1);
    }
    return m;
  }, [visibleEvents]);

  const hasFailure = useMemo(
    () =>
      allEvents.some(
        (e) => e.type === "step_finished" && e.payload?.status === "failed",
      ),
    [allEvents],
  );

  const caseNameByRunId = useMemo(() => {
    const m = new Map();
    for (const r of execution?.case_runs || []) {
      m.set(r.id, r.case_name || r.case_id);
    }
    return m;
  }, [execution?.case_runs]);

  // ---- Jump-to-failure on mount (one-shot) ------------------------
  useEffect(() => {
    if (failureScrolledRef.current) return;
    if (!initial || execution?.status !== "failed") return;
    const firstFail = allEvents.find(
      (e) => e.type === "step_finished" && e.payload?.status === "failed",
    );
    if (!firstFail) return;
    const node = document.querySelector(
      `[data-testid="timeline-card-step-finished-${firstFail.payload.case_run_id}-${firstFail.payload.step_index}"]`,
    );
    if (node && node.scrollIntoView) {
      node.scrollIntoView({ behavior: "smooth", block: "center" });
      failureScrolledRef.current = true;
    }
  }, [initial, allEvents, execution?.status]);

  const scrollToFirstFailure = useCallback(() => {
    const firstFail = allEvents.find(
      (e) => e.type === "step_finished" && e.payload?.status === "failed",
    );
    if (!firstFail) return;
    const node = document.querySelector(
      `[data-testid="timeline-card-step-finished-${firstFail.payload.case_run_id}-${firstFail.payload.step_index}"]`,
    );
    if (node && node.scrollIntoView) {
      node.scrollIntoView({ behavior: "smooth", block: "center" });
    }
  }, [allEvents]);

  // ---- Jump-to-live behaviour -------------------------------------
  // Pin to bottom while in flight unless the user has scrolled up.
  const [pinnedLive, setPinnedLive] = useState(true);
  const liveSentinelRef = useRef(null);

  useEffect(() => {
    if (!isLive) return undefined;
    function onScroll() {
      if (!liveSentinelRef.current) return;
      const r = liveSentinelRef.current.getBoundingClientRect();
      // If the sentinel (bottom-of-list anchor) is inside the viewport,
      // we're still pinned. Outside → user scrolled up → unpin.
      const inView = r.top < window.innerHeight + 120 && r.bottom > 0;
      setPinnedLive(inView);
    }
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, [isLive]);

  useEffect(() => {
    if (!isLive || !pinnedLive) return;
    if (!liveSentinelRef.current) return;
    liveSentinelRef.current.scrollIntoView({ block: "end" });
  }, [isLive, pinnedLive, visibleEvents.length]);

  const jumpToLive = useCallback(() => {
    if (liveSentinelRef.current) {
      liveSentinelRef.current.scrollIntoView({ behavior: "smooth", block: "end" });
    }
    setPinnedLive(true);
  }, []);

  // ---- Request-id copy --------------------------------------------
  const copyRequestId = useCallback(async () => {
    if (!requestId) return;
    try {
      await navigator.clipboard.writeText(requestId);
      setReqIdCopied(true);
      setTimeout(() => setReqIdCopied(false), 1500);
    } catch {
      /* ignore — older browsers */
    }
  }, [requestId]);

  if (initial === null && !initialErr) {
    return (
      <div
        className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-900 p-6 text-center text-sm font-mono text-gray-500"
        data-testid="timeline-loading"
      >
        Loading timeline…
      </div>
    );
  }
  if (initialErr) {
    return (
      <div
        className="border border-rose-300 bg-rose-50 dark:bg-rose-950/30 p-4 text-sm font-mono text-rose-700 dark:text-rose-300"
        data-testid="timeline-error"
      >
        Could not load timeline. {String(initialErr?.message || initialErr)}
      </div>
    );
  }
  if (allEvents.length === 0) {
    return (
      <div
        className="border border-dashed border-gray-300 dark:border-gray-700 p-8 text-center text-sm font-mono text-gray-400"
        data-testid="timeline-empty"
      >
        {isLive
          ? (execution?.current_step_description || "Booting browser...")
          : "No timeline events recorded for this execution."}
      </div>
    );
  }

  return (
    <div className="relative">
      {/* Sticky toolbar — filter chips + jump pills + request-id chip */}
      <div
        className="sticky top-0 z-20 -mx-1 px-1 py-2 mb-2 bg-white/95 dark:bg-gray-950/90 backdrop-blur-sm border-b border-gray-200 dark:border-gray-800 flex flex-wrap items-center gap-2"
        data-testid="timeline-sticky-toolbar"
      >
        <Filter size={12} className="text-gray-400 shrink-0" aria-hidden="true" />
        {FILTER_CHIPS.map((chip) => {
          const Icon = chip.icon;
          const active = activeFilters.has(chip.key);
          return (
            <button
              key={chip.key}
              type="button"
              role="checkbox"
              aria-pressed={active}
              aria-label={`Filter ${chip.label}`}
              onClick={() => toggleFilter(chip.key)}
              className={`inline-flex items-center gap-1 px-2 py-0.5 text-[10px] font-mono uppercase tracking-wider border transition-colors ${
                active
                  ? "timeline-filter-active bg-emerald-50 border-emerald-300 text-emerald-800 dark:bg-emerald-900/40 dark:border-emerald-700 dark:text-emerald-200"
                  : "bg-gray-50 border-gray-200 text-gray-400 dark:bg-gray-900 dark:border-gray-800 dark:text-gray-500 line-through"
              }`}
              data-testid={`timeline-filter-chip-${chip.key}`}
            >
              <Icon size={10} />
              {chip.label}
            </button>
          );
        })}
        <div className="flex-1" />
        {hasFailure && (
          <button
            type="button"
            onClick={scrollToFirstFailure}
            className="inline-flex items-center gap-1 px-2 py-0.5 text-[10px] font-mono uppercase tracking-wider border border-rose-300 dark:border-rose-700 bg-rose-50 dark:bg-rose-950/40 text-rose-700 dark:text-rose-300 hover:bg-rose-100"
            data-testid="jump-to-first-failure"
            title="Scroll to the first failed step"
          >
            <ChevronDown size={10} /> First failure
          </button>
        )}
        {isLive && !pinnedLive && (
          <button
            type="button"
            onClick={jumpToLive}
            className="inline-flex items-center gap-1 px-2 py-0.5 text-[10px] font-mono uppercase tracking-wider border border-emerald-300 dark:border-emerald-700 bg-emerald-50 dark:bg-emerald-950/40 text-emerald-700 dark:text-emerald-300 hover:bg-emerald-100"
            data-testid="jump-to-live"
            title="Re-pin to the live tail"
          >
            <ChevronDown size={10} /> Live
          </button>
        )}
        {requestId && (
          <button
            type="button"
            onClick={copyRequestId}
            className="inline-flex items-center gap-1 px-2 py-0.5 text-[10px] font-mono border border-gray-300 dark:border-gray-700 bg-gray-50 dark:bg-gray-900 text-gray-600 dark:text-gray-300 hover:bg-gray-100 max-w-[18ch] truncate"
            data-testid="request-id-chip"
            title={`request-id ${requestId} (click to copy)`}
          >
            {reqIdCopied ? <Check size={10} /> : <Copy size={10} />}
            <span className="truncate font-mono">
              {requestId.length > 12 ? `${requestId.slice(0, 8)}…` : requestId}
            </span>
          </button>
        )}
      </div>

      <ol
        ref={containerRef}
        className="relative overflow-hidden"
        data-testid="execution-timeline-v2"
        aria-label="Execution timeline"
      >
        {/* Continuous vertical rail line on the left */}
        <div
          aria-hidden="true"
          className="absolute top-0 bottom-0 left-[75px] max-sm:left-[51px] w-px bg-gray-200 dark:bg-gray-800"
        />
        {visibleEvents.map((ev) => {
          const p = ev.payload || {};
          const caseName = caseNameByRunId.get(p.case_run_id) || p.name || null;
          // v1.9.0 BUG-1905 — events that belong to a case render
          // indented under their case banner, and collapse with it.
          const isInner =
            !!p.case_run_id &&
            ev.type !== "case_started" &&
            ev.type !== "case_finished";
          if (isInner && collapsedCases.has(p.case_run_id)) return null;
          let Card = null;
          let dotClass = "bg-gray-300";
          let stepIndex = null;
          switch (ev.type) {
            case "execution_started":
            case "execution_progress":
              Card = <ExecutionProgressCard ev={ev} />;
              dotClass = "bg-emerald-400";
              break;
            case "case_started":
              Card = (
                <CaseStartedBanner
                  ev={ev}
                  caseName={caseName}
                  collapsed={collapsedCases.has(p.case_run_id)}
                  onToggle={p.case_run_id ? () => toggleCase(p.case_run_id) : null}
                  hiddenCount={innerCountByCase.get(p.case_run_id) || 0}
                />
              );
              dotClass = "bg-emerald-400";
              break;
            case "step_started":
              Card = <StepStartedCard ev={ev} />;
              dotClass = "bg-gray-300";
              stepIndex = p.step_index;
              break;
            case "step_finished":
              Card = (
                <StepFinishedCard
                  ev={ev}
                  executionId={executionId}
                  projectId={projectId}
                />
              );
              dotClass = STATUS_DOT[p.status] || "bg-gray-400";
              stepIndex = p.step_index;
              break;
            case "heal_attempt":
              Card = <HealAttemptCard ev={ev} />;
              dotClass = p.success ? "bg-sky-500" : "bg-amber-500";
              break;
            case "narration":
              Card = <NarrationCard ev={ev} />;
              dotClass = "bg-gray-400";
              break;
            case "case_finished":
              Card = (
                <CaseRibbonCard
                  ev={ev}
                  caseName={caseName}
                  executionId={executionId}
                  projectId={projectId}
                />
              );
              dotClass = STATUS_DOT[p.status] || "bg-emerald-500";
              break;
            case "execution_finished":
              Card = <ExecutionFinishedRibbon ev={ev} summary={outcomeSummary} />;
              dotClass = "bg-gray-900 dark:bg-gray-100";
              break;
            default:
              Card = null;
          }
          if (!Card) return null;
          const aria = `${ev.type.replace(/_/g, " ")}${
            caseName ? ` · ${caseName}` : ""
          }${p.status ? ` · ${p.status}` : ""}`;
          return (
            <li
              key={ev.seq}
              aria-label={aria}
              className="flex items-stretch py-2 min-w-0"
              data-seq={ev.seq}
              data-type={ev.type}
              data-indent={isInner ? "1" : "0"}
            >
              <TimeRail ts={ev.ts} dotClass={dotClass} index={stepIndex} />
              <div
                className={`flex flex-1 min-w-0 ${
                  isInner
                    ? "pl-4 sm:pl-7 border-l-2 border-gray-100 dark:border-gray-800/80"
                    : ""
                }`}
              >
                {Card}
              </div>
              <CaseChip caseName={caseName} engine={p.engine} />
            </li>
          );
        })}
        {/* Sentinel for the jump-to-live behaviour */}
        <li
          ref={liveSentinelRef}
          aria-hidden="true"
          data-testid="timeline-live-sentinel"
          className="h-1"
        />
      </ol>
    </div>
  );
}

export { ExecutionTimelineV2, dedupeAndSort };
