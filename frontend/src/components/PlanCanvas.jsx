/**
 * Phase C (v1.41) — Plan tab orchestrator.
 *
 * Replaces the dense vertical stack on the Plan tab with a 2-pane
 * layout (Journey + Inspector) and a view-mode toggle (Journey ↔
 * Graph ↔ List). Linter, capture suggestor, and dataset manager are
 * collapsed into header chips so they don't dominate the canvas.
 *
 * URL state:
 *   ?view=journey&select=case:<id>
 *   ?view=graph
 *   ?view=list (legacy dense tree)
 */
import React, { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { GitBranch, Layers, ListTree, AlertTriangle, Sparkles } from "lucide-react";
import { TestPlanView } from "./TestPlanView";
import { DependencyGraph } from "./DependencyGraph";
import JourneyMap from "./JourneyMap";
import Inspector from "./Inspector";
import { CaptureSuggestor } from "./CaptureSuggestor";
import { PlanLinkageHealth } from "./PlanLinkageHealth";
import NlPlanComposer from "./NlPlanComposer";

const VIEW_MODES = [
  { id: "journey", label: "Journey", Icon: Layers },
  { id: "graph",   label: "Graph",   Icon: GitBranch },
  { id: "list",    label: "List",    Icon: ListTree },
];

export default function PlanCanvas({
  projectId,
  plan,
  executions,
  onPlanChanged,
  generating,
  onGenerate,
  selectedCases,
  onSelectionChange,
}) {
  const [searchParams, setSearchParams] = useSearchParams();
  const view = searchParams.get("view") || "journey";
  const selectStr = searchParams.get("select"); // "case:<id>" / "module:<id>" / "group:<id>"

  // Selection (read from URL, propagated up via setSearchParams)
  const selection = useMemo(() => {
    if (!selectStr || !selectStr.includes(":")) return { kind: "plan" };
    const [kind, id] = selectStr.split(":");
    return { kind, id };
  }, [selectStr]);

  const setSelection = (sel) => {
    const params = new URLSearchParams(searchParams);
    params.set("view", "journey");
    if (sel?.kind && sel.kind !== "plan" && sel.id) {
      params.set("select", `${sel.kind}:${sel.id}`);
    } else {
      params.delete("select");
    }
    setSearchParams(params, { replace: true });
  };

  const setView = (id) => {
    const params = new URLSearchParams(searchParams);
    params.set("view", id);
    setSearchParams(params, { replace: true });
  };

  const [linterOpen, setLinterOpen] = useState(false);
  const [captureOpen, setCaptureOpen] = useState(false);

  // Phase 7.4 — when the plan is empty, surface the NL composer as
  // the canonical onboarding affordance across all three view modes.
  // JourneyMap retains its own empty state as the manual-authoring
  // fallback that activates when the user chooses "Start from scratch".
  const planIsEmpty = !plan || !(plan.modules || []).length;
  const [skipNl, setSkipNl] = useState(false);
  if (planIsEmpty && !skipNl) {
    return (
      <div className="space-y-3" data-testid="plan-empty-nl-state">
        <NlPlanComposer
          projectId={projectId}
          onPlanCommitted={(saved) => onPlanChanged?.(saved)}
        />
        <div className="text-center">
          <button
            type="button"
            onClick={() => setSkipNl(true)}
            className="text-xs font-mono text-gray-500 dark:text-gray-400 hover:underline"
            data-testid="nl-plan-skip"
          >
            Or start from scratch
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-3">
      {/* Header: view toggle + decongested chips */}
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <div className="flex items-center bg-white dark:bg-gray-800 border border-gray-200 dark:border-gray-700">
          {VIEW_MODES.map(({ id, label, Icon }) => (
            <button
              key={id}
              type="button"
              onClick={() => setView(id)}
              className={`px-3 py-1.5 text-[12px] inline-flex items-center gap-1.5 border-r border-gray-200 dark:border-gray-700 last:border-0 ${
                view === id
                  ? "bg-gray-900 dark:bg-gray-700 text-white"
                  : "bg-white dark:bg-gray-800 text-gray-700 dark:text-gray-200 hover:bg-gray-50 dark:hover:bg-gray-700"
              }`}
              data-testid={`plan-view-${id}`}
            >
              <Icon size={12} /> {label}
            </button>
          ))}
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setLinterOpen((v) => !v)}
            className={`text-[11px] px-2 py-1 border inline-flex items-center gap-1.5 ${
              linterOpen
                ? "bg-amber-100 border-amber-400 text-amber-900"
                : "bg-amber-50 border-amber-200 text-amber-700 hover:bg-amber-100"
            }`}
            data-testid="plan-linter-toggle"
          >
            <AlertTriangle size={12} /> Plan health
          </button>
          {selection.kind === "case" && (
            <button
              type="button"
              onClick={() => setCaptureOpen((v) => !v)}
              className={`text-[11px] px-2 py-1 border inline-flex items-center gap-1.5 ${
                captureOpen
                  ? "bg-emerald-100 border-emerald-400 text-emerald-900"
                  : "bg-emerald-50 border-emerald-200 text-emerald-700 hover:bg-emerald-100"
              }`}
              data-testid="plan-capture-toggle"
            >
              <Sparkles size={12} /> Suggest captures
            </button>
          )}
        </div>
      </div>

      {/* Linter slide-down — opens above the canvas, doesn't displace it.
          Phase D fix: pass alwaysRender so a click on the "Plan health"
          pill always expands into something visible (even on healthy
          plans — they get a green "no issues" confirmation card). */}
      {linterOpen && (
        <div className="border border-amber-200 bg-amber-50/50">
          <PlanLinkageHealth
            planId={plan?.id}
            onFixed={onPlanChanged}
            alwaysRender
          />
        </div>
      )}

      {/* Capture suggestor — only when a case is selected */}
      {captureOpen && selection.kind === "case" && plan?.id && (
        <div className="border border-emerald-200 bg-emerald-50/50">
          <CaptureSuggestor planId={plan.id} onApplied={onPlanChanged} />
        </div>
      )}

      {/* Main 2-pane layout */}
      {view === "journey" && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-3 min-h-[480px]">
          <div className="lg:col-span-8">
            <JourneyMap
              projectId={projectId}
              plan={plan}
              executions={executions}
              selection={selection}
              onSelect={setSelection}
              onPlanChanged={onPlanChanged}
            />
          </div>
          <div className="lg:col-span-4">
            <Inspector
              projectId={projectId}
              plan={plan}
              selection={selection}
              onPlanChanged={onPlanChanged}
              onLegacyEditCase={(_id) => setView("list")}
              onRegenerateCase={(_id) =>
                /* hookup is in TestPlanView's existing AI dialog */ null
              }
              onAddCasesToGroup={(_id) => setView("list")}
            />
          </div>
        </div>
      )}

      {view === "graph" && (
        <div>
          <DependencyGraph plan={plan} />
        </div>
      )}

      {view === "list" && (
        <div>
          <TestPlanView
            projectId={projectId}
            plan={plan}
            onGenerate={onGenerate}
            generating={generating}
            onChange={onPlanChanged}
            selectedCases={selectedCases}
            onSelectionChange={onSelectionChange}
          />
        </div>
      )}
    </div>
  );
}
