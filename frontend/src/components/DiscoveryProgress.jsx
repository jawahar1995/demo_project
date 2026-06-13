import React, { useEffect, useRef, useState } from "react";
import {
  CheckCircle2,
  Loader2,
  AlertTriangle,
  Sparkles,
  XCircle,
  RotateCw,
} from "lucide-react";
import { Button } from "./ui/button";
import { api } from "../lib/api";

// Friendlier labels for the area "kind" tag — replaces engineering
// shorthand with words a non-developer would use.
const KIND_LABEL = {
  happy_path: "smooth flow",
  validation: "catches mistakes",
  edge_case: "unusual path",
  navigation: "moving around",
  feature: "feature",
};

// Compact stat chip used inside the "What I noticed on this page"
// panel — renders e.g. "3 forms" with the number bolded. Hidden when
// count = 0 so the chip row stays tight on simple pages.
function InvChip({ n, label }) {
  if (!n) return null;
  return (
    <span
      className="text-[10px] font-mono px-2 py-0.5 bg-gray-50 text-gray-700 dark:text-gray-200 border border-gray-200 dark:border-gray-700"
      data-testid={`inv-${label}`}
    >
      <b className="text-gray-900">{n}</b> {label}
    </span>
  );
}

// Same palette as TestPlanView so journey chips look consistent across
// the app whether you see them in the plan or live during discovery.
const JOURNEY_TONE = {
  signin: "bg-indigo-50 text-indigo-700 border-indigo-200",
  signup: "bg-indigo-50 text-indigo-700 border-indigo-200",
  signout: "bg-indigo-50 text-indigo-700 border-indigo-200",
  checkout: "bg-amber-50 text-amber-700 border-amber-200",
  search: "bg-sky-50 text-sky-700 border-sky-200",
  browse: "bg-sky-50 text-sky-700 border-sky-200",
  detail: "bg-sky-50 text-sky-700 border-sky-200",
  dashboard: "bg-emerald-50 text-emerald-700 border-emerald-200",
  settings: "bg-violet-50 text-violet-700 border-violet-200",
  create: "bg-emerald-50 text-emerald-700 border-emerald-200",
  edit: "bg-emerald-50 text-emerald-700 border-emerald-200",
  feature: "bg-gray-50 text-gray-700 border-gray-200 dark:border-gray-700",
};

/**
 * Live progress strip for discovery / generate / auth-crawl jobs.
 *
 * Lifecycle:
 *   - Parent flips `active` to true on click.
 *   - We poll /discovery-status every 600ms and update local state.
 *   - Once we observe phase=done|failed, we fire `onFinished(status)` and
 *     the component is responsible for displaying the terminal state.
 *   - The parent should ONLY flip `active` to false inside `onFinished`
 *     (NOT when the API request returns). That guarantees we always
 *     capture the final 'Done' / 'Failed' state regardless of whether
 *     the network response or the polled status arrives first.
 *
 * Props:
 *   projectId  — required
 *   active     — true while the parent has a generate/discover request open.
 *   onFinished — fired exactly once when phase becomes done|failed.
 */
export default function DiscoveryProgress({
  projectId,
  active,
  onFinished,
  onRetry,
  onSteer,
  onContinue,    // fires when user clicks "Continue" in pause-for-review
}) {
  const [status, setStatus] = useState(null);
  const [errorPolling, setErrorPolling] = useState(null);
  const [steerText, setSteerText] = useState("");
  // Editable copy of the AI's areas during pause-for-review. Seeded
  // from status.areas the first time we hit the awaiting_review phase.
  const [editedAreas, setEditedAreas] = useState(null);
  const [continuing, setContinuing] = useState(false);
  const [slowStart, setSlowStart] = useState(false);
  const finishedAt = useRef(null);
  const onFinishedRef = useRef(onFinished);
  onFinishedRef.current = onFinished;

  useEffect(() => {
    if (!projectId || !active) return;
    // New job — wipe any prior terminal state so we don't render a
    // stale 'Done' card while the new run is starting.
    finishedAt.current = null;
    setStatus(null);
    setErrorPolling(null);
    setSlowStart(false);

    let cancelled = false;
    let timer = null;
    const slowTimer = setTimeout(() => {
      if (!cancelled) setSlowStart(true);
    }, 10000);

    const tick = async () => {
      try {
        const s = await api.getDiscoveryStatus(projectId);
        if (cancelled) return;
        setStatus(s);
        setErrorPolling(null);
        if (s.phase === "done" || s.phase === "failed") {
          if (!finishedAt.current) {
            finishedAt.current = Date.now();
            if (onFinishedRef.current) onFinishedRef.current(s);
          }
          // Stop polling once terminal — but keep showing the card.
          // The parent decides when to unmount us via `active`.
          return;
        }
      } catch (e) {
        if (cancelled) return;
        setErrorPolling(e?.message || "Failed to read progress");
      }
      timer = setTimeout(tick, 600);
    };

    tick();
    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
      clearTimeout(slowTimer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId, active]);

  // Seed the editable area list the first time we enter
  // awaiting_review. Subsequent polls won't clobber user edits.
  useEffect(() => {
    if (
      status?.phase === "awaiting_review" &&
      editedAreas === null &&
      Array.isArray(status.areas)
    ) {
      setEditedAreas(
        status.areas.map((a) => ({
          name: a.name || "",
          rationale: a.rationale || "",
          kind: a.kind || "feature",
          surfaces: a.surfaces || [],
          requires_role: a.requires_role || null,
          estimated_cases: a.estimated_cases || 2,
          status: "pending",
        })),
      );
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [status?.phase]);

  if (!active && !status) return null;
  if (!status || status.phase === "idle") {
    // Active but no status yet: show a single-line starting hint.
    return (
      <div
        className="border border-emerald-200 bg-emerald-50 text-emerald-900 p-3 mb-4 flex items-center gap-2"
        data-testid="discovery-progress"
      >
        <Loader2 size={14} className="animate-spin" />
        <span className="text-sm font-mono">
          {slowStart
            ? "Still waiting for progress. If this stays here, refresh or try again."
            : "Starting..."}
        </span>
      </div>
    );
  }

  const phases = status.phases || [];
  const phaseIndex = Number.isFinite(status.phase_index)
    ? status.phase_index
    : 0;
  const isDone = status.phase === "done";
  const isFailed = status.phase === "failed";
  const isAwaitingReview = status.phase === "awaiting_review";

  return (
    <div
      className={
        "border p-4 mb-4 " +
        (isFailed
          ? "border-red-300 bg-red-50"
          : isDone
            ? "border-emerald-300 bg-emerald-50"
            : "border-emerald-200 bg-emerald-50/40")
      }
      data-testid="discovery-progress"
    >
      {/* Header */}
      <div className="flex items-center gap-2">
        {isFailed ? (
          <AlertTriangle size={16} className="text-red-600" />
        ) : isDone ? (
          <CheckCircle2 size={16} className="text-emerald-600" />
        ) : (
          <Sparkles size={16} className="text-emerald-600 animate-pulse" />
        )}
        <div className="font-heading font-bold text-sm">
          {status.kind === "auth_crawl"
            ? "Auth-aware discovery"
            : status.kind === "generate"
              ? "Generating test plan"
              : status.kind === "discover"
                ? "Discovering test ideas"
                : "AI working"}
        </div>
        <div className="text-[10px] uppercase tracking-wider text-gray-500 font-mono ml-auto">
          {isFailed
            ? "FAILED"
            : isDone
              ? "DONE"
              : `STEP ${Math.max(1, phaseIndex + 1)} / ${
                  status.phase_total || phases.length || "?"
                }`}
        </div>
      </div>

      {/* Phase strip */}
      {phases.length > 0 && (
        <div
          className="mt-3 grid gap-1"
          style={{ gridTemplateColumns: `repeat(${phases.length}, 1fr)` }}
          data-testid="discovery-phases"
        >
          {phases.map((p, i) => {
            const reached = i < phaseIndex || isDone;
            const current = i === phaseIndex && !isDone && !isFailed;
            return (
              <div
                key={p.id}
                className={
                  "text-[10px] font-mono px-2 py-1 border-t-2 " +
                  (reached
                    ? "border-emerald-500 text-emerald-800"
                    : current
                      ? "border-emerald-500 text-emerald-900 bg-white"
                      : "border-gray-200 text-gray-400")
                }
                title={p.id}
              >
                <span className="block truncate">
                  {p.label || p.id}
                </span>
              </div>
            );
          })}
        </div>
      )}

      {/* Current message */}
      <div className="mt-3 flex items-center gap-2">
        {!isDone && !isFailed && (
          <Loader2 size={12} className="animate-spin text-emerald-700" />
        )}
        <div className="font-mono text-[12px] text-gray-700 truncate">
          {status.message || (isDone ? "All done." : "Working…")}
        </div>
      </div>

      {/* Live counters */}
      {(status.modules_added > 0 || status.cases_added > 0) && (
        <div
          className="mt-2 flex items-center gap-3 text-[11px] font-mono text-gray-700 dark:text-gray-200"
          data-testid="discovery-counters"
        >
          <span>
            <b className="text-emerald-700">{status.modules_added}</b>{" "}
            modules
          </span>
          <span className="text-gray-400">·</span>
          <span>
            <b className="text-emerald-700">{status.cases_added}</b> cases
          </span>
        </div>
      )}

      {/* Surface screenshot strip — visual confirmation of visited pages */}
      {status.surface_screenshots && status.surface_screenshots.length > 0 && (
        <div className="mt-3" data-testid="discovery-surface-strip">
          <div className="text-[10px] uppercase tracking-wider text-gray-500 font-mono mb-2">
            Surfaces visited ({status.surface_screenshots.length})
          </div>
          <div className="flex gap-2 overflow-x-auto pb-1">
            {status.surface_screenshots.map((s, i) => (
              <div
                key={i}
                className="shrink-0 border border-gray-200 bg-white cursor-pointer hover:border-blue-400 hover:shadow-md transition-all"
                title={`${s.role}: ${s.url} — click to expand`}
                style={{ width: 160 }}
                onClick={() => {
                  if (s.screenshot_b64) {
                    const win = window.open("", "_blank");
                    if (win) {
                      win.document.write(
                        `<html><head><title>${s.role} — ${s.url}</title><style>body{margin:0;background:#f3f4f6;display:flex;align-items:center;justify-content:center;min-height:100vh}img{max-width:100%;max-height:100vh;box-shadow:0 4px 12px rgba(0,0,0,.15)}</style></head><body><img src="data:image/jpeg;base64,${s.screenshot_b64}"/></body></html>`
                      );
                    }
                  }
                }}
              >
                {s.screenshot_b64 ? (
                  <img
                    src={`data:image/jpeg;base64,${s.screenshot_b64}`}
                    alt={s.role}
                    className="w-full h-24 object-cover"
                  />
                ) : (
                  <div className="w-full h-24 bg-gray-100 flex items-center justify-center text-gray-400 text-xs">
                    No screenshot
                  </div>
                )}
                <div className="px-2 py-1.5">
                  <span
                    className={`text-[9px] font-mono uppercase tracking-wider px-1.5 py-0.5 border ${
                      JOURNEY_TONE[s.role] || JOURNEY_TONE.feature
                    }`}
                  >
                    {s.role}
                  </span>
                  <div className="text-[9px] text-gray-500 mt-1 truncate">
                    {s.url}
                  </div>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Page inventory — appears once phase ≥ 'inventory' */}
      {status.inventory && (
        <div
          className="mt-3 border border-gray-200 bg-white p-3"
          data-testid="discovery-inventory"
        >
          <div className="text-[10px] uppercase tracking-wider text-gray-500 font-mono mb-1.5">
            What I noticed on this page
          </div>

          {/* Highlights — human-readable observations (preferred) */}
          {Array.isArray(status.inventory.highlights) &&
            status.inventory.highlights.length > 0 && (
              <ul className="text-sm text-gray-800 space-y-1 mb-2">
                {status.inventory.highlights.map((h, i) => (
                  <li key={i} className="flex gap-2">
                    <span className="text-emerald-600 mt-0.5 shrink-0">·</span>
                    <span>{h}</span>
                  </li>
                ))}
              </ul>
            )}

          {/* Compact chip row — kept as a quieter summary line */}
          <div className="flex flex-wrap gap-1.5 mt-1">
            <InvChip n={status.inventory.forms} label="forms" />
            <InvChip n={status.inventory.inputs} label="inputs" />
            <InvChip n={status.inventory.buttons} label="buttons" />
            <InvChip n={status.inventory.links} label="links" />
            <InvChip n={status.inventory.headings} label="headings" />
            {status.inventory.journey_hint && (
              <span
                className={
                  "text-[10px] font-mono uppercase tracking-wider px-2 py-0.5 border " +
                  (JOURNEY_TONE[status.inventory.journey_hint] ||
                    JOURNEY_TONE.feature)
                }
                title="Likely user journey based on URL + page structure"
              >
                Looks like a {status.inventory.journey_hint} page
              </span>
            )}
          </div>
          {status.inventory.title && (
            <div className="mt-2 text-[11px] text-gray-500 truncate">
              Page title: <span className="text-gray-700 dark:text-gray-200">{status.inventory.title}</span>
            </div>
          )}
        </div>
      )}

      {/* Journey surfaces — appears once the multi-page crawler finishes */}
      {Array.isArray(status.surfaces) && status.surfaces.length > 0 && (
        <div
          className="mt-3 border border-emerald-200 bg-white p-3"
          data-testid="discovery-surfaces"
        >
          <div className="text-[10px] uppercase tracking-wider text-emerald-700 font-mono mb-2">
            Surfaces I walked
          </div>
          <ul className="space-y-1.5">
            {status.surfaces.map((s, i) => (
              <li
                key={i}
                className="flex items-start gap-2 text-[12px]"
                data-testid={`discovery-surface-${i}`}
              >
                <span
                  className={
                    "text-[10px] font-mono uppercase tracking-wider px-1.5 py-0.5 border shrink-0 " +
                    (JOURNEY_TONE[s.role] || JOURNEY_TONE.feature)
                  }
                >
                  {s.role}
                </span>
                <div className="min-w-0 flex-1">
                  <div className="text-gray-800 truncate">
                    {s.title || s.url}
                  </div>
                  {(s.highlights || []).length > 0 && (
                    <div className="text-[11px] text-gray-500 mt-0.5">
                      {(s.highlights || []).slice(0, 2).join(" · ")}
                    </div>
                  )}
                </div>
              </li>
            ))}
          </ul>
        </div>
      )}

      {/* Page understanding — streams in character by character */}
      {status.understanding && status.understanding.length > 0 && (
        <div
          className="mt-3 border border-emerald-200 bg-white p-3"
          data-testid="discovery-understanding"
        >
          <div className="text-[10px] uppercase tracking-wider text-emerald-700 font-mono mb-1.5">
            What I think this page does
          </div>
          <div className="text-sm text-gray-800 leading-relaxed">
            {status.understanding}
            {!isDone && !isFailed && (
              <span className="ml-1 inline-block w-2 h-4 align-middle bg-emerald-500 animate-pulse" />
            )}
          </div>
        </div>
      )}

      {/* Test areas — cards animate in once identification completes */}
      {Array.isArray(status.areas) && status.areas.length > 0 && (
        <div
          className="mt-3 grid gap-2"
          style={{
            gridTemplateColumns:
              "repeat(auto-fill, minmax(220px, 1fr))",
          }}
          data-testid="discovery-areas"
        >
          {status.areas.map((a, i) => {
            // Look cases up by the sanitised `name_key` the backend
            // writes alongside the area entry; fall back to the raw
            // name for plans generated before the atomic-write fix.
            const lookupKey = a.name_key || a.name;
            const cases =
              (status.cases_by_area || {})[lookupKey] ||
              (status.cases_by_area || {})[a.name] ||
              [];
            const areaDone = a.status === "done";
            const areaFailed = a.status === "failed";
            // Stopped = the run failed mid-flight before this area
            // got its turn. Show a different icon and tone so the
            // user can tell it from a still-pending one.
            const areaStopped = a.status === "stopped" || (
              isFailed && !areaDone && !areaFailed
            );
            return (
              <div
                key={i}
                className={
                  "border p-3 " +
                  (areaDone
                    ? "border-emerald-300 bg-emerald-50/50"
                    : areaFailed
                      ? "border-red-300 bg-red-50"
                      : areaStopped
                        ? "border-gray-300 dark:border-gray-600 bg-gray-50 opacity-70"
                        : "border-gray-200 bg-white")
                }
                data-testid={`discovery-area-${i}`}
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="font-heading font-bold text-[13px] truncate">
                      {a.name}
                    </div>
                    {a.kind && (
                      <div className="text-[9px] uppercase tracking-wider text-gray-500 font-mono mt-0.5">
                        {KIND_LABEL[a.kind] || a.kind.replace("_", " ")}
                      </div>
                    )}
                  </div>
                  <div className="shrink-0">
                    {areaDone ? (
                      <CheckCircle2
                        size={12}
                        className="text-emerald-600"
                      />
                    ) : areaFailed ? (
                      <XCircle
                        size={12}
                        className="text-red-600"
                      />
                    ) : areaStopped ? (
                      <XCircle
                        size={12}
                        className="text-gray-500 dark:text-gray-400"
                      />
                    ) : (
                      <Loader2
                        size={12}
                        className="animate-spin text-emerald-700"
                      />
                    )}
                  </div>
                </div>
                {areaFailed && a.error && (
                  <div className="mt-1.5 text-[11px] font-mono text-red-700 bg-white border border-red-200 p-1.5 whitespace-pre-wrap">
                    {a.error}
                  </div>
                )}
                {a.rationale && (
                  <div className="text-[11px] text-gray-600 dark:text-gray-300 mt-1.5">
                    {a.rationale}
                  </div>
                )}
                {cases.length > 0 && (
                  <ul className="mt-2 space-y-0.5">
                    {cases.map((c, j) => (
                      <li
                        key={j}
                        className="text-[11px] font-mono text-gray-700 truncate"
                      >
                        <span className="text-emerald-600">✓</span>{" "}
                        {c.name}
                      </li>
                    ))}
                  </ul>
                )}
                {!areaDone && !areaStopped && !areaFailed && cases.length === 0 && (
                  <div className="mt-2 text-[10px] font-mono text-gray-500 italic">
                    {a.progress_message || "drafting cases…"}
                  </div>
                )}
                {areaStopped && cases.length === 0 && (
                  <div className="mt-2 text-[10px] font-mono text-gray-500 italic">
                    didn't get this far — try again to retry this area
                  </div>
                )}
                {areaFailed && cases.length === 0 && !a.error && (
                  <div className="mt-2 text-[10px] font-mono text-red-600 italic">
                    couldn't draft cases for this area — see backend log
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}

      {/* Journey identification chips */}
      {Array.isArray(status.journeys) && status.journeys.length > 0 && (
        <div
          className="mt-3 flex flex-wrap gap-1.5"
          data-testid="discovery-journeys"
        >
          {status.journeys.map((j, i) => (
            <span
              key={i}
              className={
                "text-[10px] font-mono uppercase tracking-wider px-2 py-0.5 border " +
                (JOURNEY_TONE[j.journey] || JOURNEY_TONE.feature)
              }
              title={`/${j.prefix}/* — score ${j.score}`}
            >
              {j.journey}
              <span className="ml-1 text-gray-500 normal-case">
                /{j.prefix}
              </span>
            </span>
          ))}
        </div>
      )}

      {/* Pause-for-review: editable area list + Continue button. Only
          shows when the orchestrator paused after the areas phase. */}
      {isAwaitingReview && Array.isArray(editedAreas) && onContinue && (
        <div
          className="mt-4 border-t border-emerald-300 pt-3"
          data-testid="discovery-review"
        >
          <div className="flex items-center justify-between gap-2 mb-2">
            <div>
              <div className="font-heading font-bold text-sm">
                Review &amp; refine before drafting cases
              </div>
              <div className="text-[12px] text-gray-600 dark:text-gray-300">
                Drop, rename, or add areas. Click Continue when you're
                happy and the case-generation phase will pick up from
                your edits.
              </div>
            </div>
            <button
              type="button"
              onClick={() =>
                setEditedAreas([
                  ...editedAreas,
                  {
                    name: "",
                    rationale: "",
                    kind: "feature",
                    surfaces: [],
                    estimated_cases: 2,
                    status: "pending",
                  },
                ])
              }
              className="text-xs px-2 py-1 border border-gray-300 hover:bg-gray-50 dark:hover:bg-gray-800"
              data-testid="discovery-add-area-btn"
            >
              + Add area
            </button>
          </div>

          <div className="space-y-2">
            {editedAreas.map((a, i) => (
              <div
                key={i}
                className="border border-gray-200 bg-white p-2 grid gap-2"
                style={{ gridTemplateColumns: "1fr auto" }}
                data-testid={`review-area-${i}`}
              >
                <div className="space-y-1">
                  <input
                    type="text"
                    value={a.name}
                    onChange={(e) => {
                      const next = [...editedAreas];
                      next[i] = { ...next[i], name: e.target.value };
                      setEditedAreas(next);
                    }}
                    className="w-full text-sm font-medium border-0 border-b border-transparent hover:border-gray-200 focus:border-emerald-500 focus:outline-none"
                    placeholder="Area name (e.g. 'Sign in successfully')"
                  />
                  <input
                    type="text"
                    value={a.rationale}
                    onChange={(e) => {
                      const next = [...editedAreas];
                      next[i] = { ...next[i], rationale: e.target.value };
                      setEditedAreas(next);
                    }}
                    className="w-full text-[12px] text-gray-600 border-0 focus:outline-none"
                    placeholder="One-line rationale"
                  />
                  <div className="flex items-center gap-2 text-[10px] uppercase tracking-wider font-mono text-gray-500 dark:text-gray-400">
                    <select
                      value={a.kind}
                      onChange={(e) => {
                        const next = [...editedAreas];
                        next[i] = { ...next[i], kind: e.target.value };
                        setEditedAreas(next);
                      }}
                      className="border border-gray-200 px-1 py-0.5"
                    >
                      <option value="happy_path">smooth flow</option>
                      <option value="validation">catches mistakes</option>
                      <option value="edge_case">unusual path</option>
                      <option value="navigation">moving around</option>
                      <option value="feature">feature</option>
                    </select>
                    <span>·</span>
                    <span>{(a.surfaces || []).join(", ") || "(no surfaces)"}</span>
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => {
                    setEditedAreas(editedAreas.filter((_, j) => j !== i));
                  }}
                  className="text-gray-400 hover:text-red-600 self-start text-xs"
                  title="Drop this area"
                  data-testid={`review-drop-${i}`}
                >
                  ✕
                </button>
              </div>
            ))}
          </div>

          <div className="mt-3 flex justify-end gap-2">
            <button
              type="button"
              disabled={
                continuing ||
                editedAreas.length === 0 ||
                editedAreas.every((a) => !a.name.trim())
              }
              onClick={async () => {
                setContinuing(true);
                try {
                  await onContinue(editedAreas);
                } finally {
                  setContinuing(false);
                }
              }}
              className="text-sm px-3 py-1.5 bg-emerald-600 hover:bg-emerald-700 text-white font-medium disabled:opacity-50 disabled:cursor-not-allowed"
              data-testid="discovery-continue-btn"
            >
              {continuing ? "Continuing…" : "Continue → draft cases"}
            </button>
          </div>
        </div>
      )}

      {/* Steer-the-AI control — visible once phase is done|failed so the
          user can refine in plain English and re-run. */}
      {(isDone || isFailed) && onSteer && (
        <div
          className="mt-4 border-t border-gray-200 pt-3"
          data-testid="discovery-steer"
        >
          <label className="block text-[11px] uppercase tracking-wider text-gray-500 font-mono mb-1">
            Want to refine? Tell the AI in plain English
          </label>
          <textarea
            value={steerText}
            onChange={(e) => setSteerText(e.target.value)}
            placeholder={
              isFailed
                ? "What did you want it to focus on this time?"
                : "e.g. focus on the sign-up flow + payment failure paths; skip pricing"
            }
            rows={2}
            className="w-full text-sm px-2 py-1.5 border border-gray-300 focus:border-emerald-500 focus:outline-none font-mono"
            data-testid="discovery-steer-input"
          />
          <div className="mt-2 flex justify-end gap-2">
            <button
              type="button"
              disabled={!steerText.trim()}
              onClick={() => {
                onSteer(steerText.trim());
                setSteerText("");
              }}
              className="text-sm px-3 py-1.5 bg-emerald-600 hover:bg-emerald-700 text-white font-medium disabled:opacity-50 disabled:cursor-not-allowed"
              data-testid="discovery-steer-btn"
            >
              Re-run with this guidance
            </button>
          </div>
        </div>
      )}

      {/* Error + retry */}
      {(status.error || errorPolling) && (
        <div className="mt-3 flex items-start gap-2">
          <div className="flex-1 font-mono text-[11px] text-red-700 bg-red-50 border border-red-200 p-2 whitespace-pre-wrap">
            {status.error || errorPolling}
          </div>
          {onRetry && isFailed && (
            <Button
              size="sm"
              onClick={() => onRetry()}
              className="gap-1 shrink-0"
              data-testid="discovery-retry-btn"
            >
              <RotateCw size={12} />
              Try again
            </Button>
          )}
        </div>
      )}

      {/* Helper text on first run */}
      {!isDone && !isFailed && status.kind === "auth_crawl" && (
        <p className="mt-3 text-[11px] text-gray-500 dark:text-gray-400">
          Each chip above is a URL cluster Greenlight identified as a user
          journey from page structure (URL, title, form fields). The AI then
          writes cases per journey instead of per raw URL.
        </p>
      )}
    </div>
  );
}
