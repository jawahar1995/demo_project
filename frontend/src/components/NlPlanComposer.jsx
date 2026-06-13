/**
 * NlPlanComposer — Phase 7.4.
 *
 * The "describe what you want to test" surface on the empty plan
 * canvas. Calls the two-mode route at
 * `/api/projects/{id}/nl-generate-plan`:
 *
 *   1. **empty**     prose textarea + "Generate plan" CTA.
 *   2. **generating** spinner with live elapsed-seconds counter +
 *                    "Cancel". Cancel aborts the in-flight fetch via
 *                    AbortController. (Honest: the server may already
 *                    be mid-LLM-call so the OpenRouter cost still
 *                    accrues — we just stop waiting for the response.)
 *   3. **preview**   collapsible module/group/case tree with a
 *                    checkbox per case to deselect. "Add to plan"
 *                    commits the selected subset. "Try a different
 *                    description" resets to empty.
 *   4. **error**     QueryErrorBoundary panel with a Retry button.
 */
import React, { useEffect, useMemo, useRef, useState } from "react";
import { Sparkles, X, Loader2, ChevronDown, ChevronRight, CheckCircle2 } from "lucide-react";
import { toast } from "sonner";
import { api } from "../lib/api";
import { formatApiErrorDetail } from "../lib/utils";
import QueryErrorBoundary from "./QueryErrorBoundary";

const MIN_DESC = 10;

// Filter the preview tree to retain only cases the user kept checked.
// Drop groups that end up empty, and drop modules that end up empty too —
// we don't commit cosmetic skeletons.
function pruneTree(tree, selectedCaseIds) {
  if (!tree || !Array.isArray(tree.modules)) return tree;
  const modules = tree.modules
    .map((m) => {
      const groups = (m.groups || [])
        .map((g) => {
          const cases = (g.cases || []).filter((c) => selectedCaseIds.has(c.id));
          return { ...g, cases };
        })
        .filter((g) => g.cases.length > 0);
      return { ...m, groups };
    })
    .filter((m) => m.groups.length > 0);
  return { ...tree, modules };
}

export default function NlPlanComposer({ projectId, onPlanCommitted }) {
  const [description, setDescription] = useState("");
  const [phase, setPhase] = useState("empty"); // empty | generating | preview | error
  const [preview, setPreview] = useState(null);
  const [selectedCaseIds, setSelectedCaseIds] = useState(new Set());
  const [expandedModules, setExpandedModules] = useState(new Set());
  const [error, setError] = useState(null);
  const [elapsed, setElapsed] = useState(0);
  const [committing, setCommitting] = useState(false);
  const abortRef = useRef(null);
  const elapsedRef = useRef(null);

  // Tick the elapsed counter only while generating.
  useEffect(() => {
    if (phase !== "generating") {
      if (elapsedRef.current) clearInterval(elapsedRef.current);
      elapsedRef.current = null;
      setElapsed(0);
      return undefined;
    }
    setElapsed(0);
    elapsedRef.current = setInterval(() => setElapsed((n) => n + 1), 1000);
    return () => {
      if (elapsedRef.current) clearInterval(elapsedRef.current);
    };
  }, [phase]);

  const stripped = description.trim();
  const canSubmit = stripped.length >= MIN_DESC && phase !== "generating";

  const submit = async () => {
    if (!canSubmit) return;
    const controller = new AbortController();
    abortRef.current = controller;
    setPhase("generating");
    setError(null);
    try {
      const tree = await api.nlGeneratePlan(
        projectId,
        { description: stripped },
        { signal: controller.signal },
      );
      // Default-select everything.
      const ids = new Set();
      (tree.modules || []).forEach((m) =>
        (m.groups || []).forEach((g) => (g.cases || []).forEach((c) => ids.add(c.id))),
      );
      setSelectedCaseIds(ids);
      // Auto-expand modules so the user sees the cases without clicking.
      setExpandedModules(new Set((tree.modules || []).map((m) => m.id)));
      setPreview(tree);
      setPhase("preview");
    } catch (e) {
      if (e?.name === "CanceledError" || e?.code === "ERR_CANCELED") {
        setPhase("empty");
        return;
      }
      // Chunk C2 — rate-limit (429). Pull the structured detail off
      // the response body and stash retry_after_seconds on the error
      // payload so the UI can render a precise countdown.
      const status = e?.response?.status ?? 500;
      const detail = e?.response?.data?.detail;
      let userMessage =
        (typeof detail === "string" && detail) ||
        e?.response?.data?.reason ||
        e?.message ||
        "Generation failed";
      let retryAfterSeconds = null;
      if (status === 429) {
        // detail is the structured object set on the backend; fall
        // back to the Retry-After header when present (proxy-friendly).
        const rOrigin =
          (detail && typeof detail === "object" && detail.retry_after_seconds) ||
          parseInt(e?.response?.headers?.["retry-after"] || "", 10) ||
          null;
        retryAfterSeconds = Number.isFinite(rOrigin) ? rOrigin : null;
        userMessage = retryAfterSeconds
          ? `You've hit the rate limit. Try again in ${retryAfterSeconds} second${retryAfterSeconds === 1 ? "" : "s"}.`
          : "You've hit the rate limit. Try again in a minute.";
      }
      setError({ status, message: userMessage, retryAfterSeconds });
      setPhase("error");
    } finally {
      abortRef.current = null;
    }
  };

  const cancel = () => {
    if (abortRef.current) abortRef.current.abort();
  };

  const reset = () => {
    setPreview(null);
    setSelectedCaseIds(new Set());
    setExpandedModules(new Set());
    setError(null);
    setPhase("empty");
  };

  const toggleCase = (caseId) => {
    const next = new Set(selectedCaseIds);
    if (next.has(caseId)) next.delete(caseId);
    else next.add(caseId);
    setSelectedCaseIds(next);
  };

  const toggleModule = (modId) => {
    const next = new Set(expandedModules);
    if (next.has(modId)) next.delete(modId);
    else next.add(modId);
    setExpandedModules(next);
  };

  const commit = async () => {
    if (!preview || selectedCaseIds.size === 0) return;
    setCommitting(true);
    try {
      const tree = pruneTree(preview, selectedCaseIds);
      const saved = await api.nlGeneratePlan(projectId, { commit: true, plan: tree });
      toast.success("Plan saved");
      onPlanCommitted?.(saved);
    } catch (e) {
      toast.error(formatApiErrorDetail(e?.response?.data?.detail) || "Commit failed");
    } finally {
      setCommitting(false);
    }
  };

  const stats = useMemo(() => {
    if (!preview) return { modules: 0, cases: 0, selected: 0 };
    let cases = 0;
    (preview.modules || []).forEach((m) =>
      (m.groups || []).forEach((g) => {
        cases += (g.cases || []).length;
      }),
    );
    return {
      modules: (preview.modules || []).length,
      cases,
      selected: selectedCaseIds.size,
    };
  }, [preview, selectedCaseIds]);

  if (phase === "error") {
    return (
      <div className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 p-6">
        {/* Chunk C2 — surface rate-limit messages explicitly. The
            generic <QueryErrorBoundary> truncates structured 429
            detail; we want the user to see the precise countdown. */}
        {error?.status === 429 ? (
          <div
            className="border border-amber-300 bg-amber-50 dark:bg-amber-900/20 dark:border-amber-700 p-4 text-sm text-amber-900 dark:text-amber-200"
            data-testid="nl-plan-rate-limited"
            role="alert"
          >
            <div className="font-semibold mb-1">Rate limit reached</div>
            <div data-testid="nl-plan-rate-limit-message">{error.message}</div>
            <button
              type="button"
              onClick={() => setPhase("empty")}
              className="mt-3 inline-flex items-center px-3 py-1.5 text-xs border border-amber-400 bg-white dark:bg-gray-800 hover:bg-amber-100"
              data-testid="nl-plan-rate-limit-dismiss"
            >
              OK
            </button>
          </div>
        ) : (
          <QueryErrorBoundary error={error} onRetry={() => setPhase("empty")} />
        )}
      </div>
    );
  }

  return (
    <div
      className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 p-6 sm:p-8 max-w-3xl mx-auto"
      data-testid="nl-plan-composer"
    >
      {phase !== "preview" && (
        <>
          <div className="flex items-center gap-2 mb-3">
            <Sparkles size={16} className="text-emerald-600" />
            <h2 className="font-heading text-lg font-bold">Describe what you want to test</h2>
          </div>
          <p className="text-sm text-gray-600 dark:text-gray-400 mb-4">
            Type a flow in plain English. Greenlight will draft a test plan you can review
            before saving.
          </p>
          <textarea
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            rows={4}
            readOnly={phase === "generating"}
            placeholder="e.g. Sign up for a new account, log in, add a credit card on the billing page, then place an order with that card"
            className="w-full border border-gray-300 dark:border-gray-700 bg-white dark:bg-gray-900 p-3 text-sm font-mono leading-relaxed focus:outline-none focus:border-emerald-500 disabled:opacity-50"
            data-testid="nl-plan-textarea"
          />
          <div className="mt-4 flex items-center justify-between gap-3 flex-wrap">
            {phase === "generating" ? (
              <button
                type="button"
                onClick={cancel}
                className="text-xs font-mono text-gray-600 dark:text-gray-300 hover:underline"
                data-testid="nl-plan-cancel"
              >
                Cancel
              </button>
            ) : (
              <span className="text-xs text-gray-500 dark:text-gray-400">
                Powered by your configured OpenRouter model — usually finishes in 10–20 s.
              </span>
            )}
            <button
              type="button"
              onClick={submit}
              disabled={!canSubmit}
              className="inline-flex items-center gap-2 bg-emerald-600 hover:bg-emerald-700 disabled:bg-gray-300 dark:disabled:bg-gray-700 disabled:cursor-not-allowed text-white text-sm font-semibold px-4 py-2 transition-colors"
              data-testid="nl-plan-submit"
            >
              {phase === "generating" ? (
                <>
                  <Loader2 size={14} className="animate-spin" />
                  Generating…
                  <span
                    className="font-mono text-[11px] opacity-80"
                    data-testid="nl-plan-elapsed"
                  >
                    {elapsed}s
                  </span>
                </>
              ) : (
                <>
                  <Sparkles size={14} />
                  Generate plan
                </>
              )}
            </button>
          </div>
          {stripped.length > 0 && stripped.length < MIN_DESC && (
            <div className="mt-2 text-xs text-amber-700 dark:text-amber-400" data-testid="nl-plan-validation-hint">
              Need at least a sentence ({MIN_DESC}+ chars) to generate a plan.
            </div>
          )}
        </>
      )}

      {phase === "preview" && preview && (
        <div data-testid="nl-plan-preview">
          <div className="flex items-center justify-between flex-wrap gap-2 mb-4">
            <div className="flex items-center gap-2">
              <CheckCircle2 size={16} className="text-emerald-600" />
              <h2 className="font-heading text-lg font-bold">Preview</h2>
              <span className="text-xs text-gray-500 dark:text-gray-400 font-mono">
                {stats.modules} module{stats.modules === 1 ? "" : "s"} · {stats.selected}/{stats.cases} cases selected
              </span>
            </div>
            <button
              type="button"
              onClick={reset}
              className="text-xs font-mono text-gray-600 dark:text-gray-300 hover:underline"
              data-testid="nl-plan-reset"
            >
              Try a different description
            </button>
          </div>
          <div className="space-y-2 max-h-96 overflow-y-auto pr-2">
            {(preview.modules || []).map((m) => {
              const isOpen = expandedModules.has(m.id);
              const moduleCases = (m.groups || []).flatMap((g) => g.cases || []);
              const selectedHere = moduleCases.filter((c) => selectedCaseIds.has(c.id)).length;
              return (
                <div key={m.id} className="border border-gray-200 dark:border-gray-700">
                  <button
                    type="button"
                    onClick={() => toggleModule(m.id)}
                    className="w-full px-3 py-2 flex items-center justify-between bg-gray-50 dark:bg-gray-900 hover:bg-gray-100 dark:hover:bg-gray-800 text-left"
                    data-testid={`nl-plan-module-${m.id}`}
                  >
                    <div className="flex items-center gap-2 min-w-0">
                      {isOpen ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
                      <span className="font-semibold text-sm truncate">{m.name}</span>
                    </div>
                    <span className="text-[11px] font-mono text-gray-500 dark:text-gray-400 shrink-0">
                      {selectedHere}/{moduleCases.length} cases
                    </span>
                  </button>
                  {isOpen && (
                    <div className="divide-y divide-gray-100 dark:divide-gray-800">
                      {(m.groups || []).flatMap((g) =>
                        (g.cases || []).map((c) => {
                          const stepCount = (c.steps || []).length;
                          const checked = selectedCaseIds.has(c.id);
                          return (
                            <label
                              key={c.id}
                              className="flex items-start gap-3 px-3 py-2 cursor-pointer hover:bg-gray-50 dark:hover:bg-gray-900"
                              data-testid={`nl-plan-preview-case-${c.id}`}
                            >
                              <input
                                type="checkbox"
                                checked={checked}
                                onChange={() => toggleCase(c.id)}
                                className="mt-1"
                                data-testid={`nl-plan-preview-case-checkbox-${c.id}`}
                              />
                              <div className="min-w-0 flex-1">
                                <div className="text-sm font-medium truncate">{c.name}</div>
                                <div className="text-[11px] font-mono text-gray-500 dark:text-gray-400 mt-0.5">
                                  {g.name} · {stepCount} step{stepCount === 1 ? "" : "s"}
                                  {c.priority ? ` · ${c.priority}` : ""}
                                </div>
                              </div>
                            </label>
                          );
                        }),
                      )}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
          <div className="mt-4 flex items-center justify-end gap-3 flex-wrap">
            <button
              type="button"
              onClick={commit}
              disabled={selectedCaseIds.size === 0 || committing}
              className="inline-flex items-center gap-2 bg-emerald-600 hover:bg-emerald-700 disabled:bg-gray-300 dark:disabled:bg-gray-700 disabled:cursor-not-allowed text-white text-sm font-semibold px-4 py-2 transition-colors"
              data-testid="nl-plan-commit"
            >
              {committing ? <Loader2 size={14} className="animate-spin" /> : <CheckCircle2 size={14} />}
              Add to plan ({selectedCaseIds.size})
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
