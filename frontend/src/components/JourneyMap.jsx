/**
 * Phase C (v1.41) — Journey Map view of a test plan.
 *
 * Modules render as columns in horizontal flow order; groups stack
 * vertically inside each column; cases are compact rows with priority
 * chip + name + tag pills + status dot + dep relationship hints.
 *
 * Soft connector lines (SVG, absolute-positioned over the canvas) hint
 * at cross-module `depends_on` / `produces` / `consumes` relationships.
 *
 * Selection lifts up to the parent: clicking anything updates the
 * shared `selection` state which the Inspector pane consumes.
 *
 * Drag-and-drop uses native HTML5 — no extra dep. Reorder within a
 * group, drop a case onto another group (cross-module move), drop a
 * group onto another module's drop-zone. Cycle-creating drops are
 * rejected by the backend with a toast.
 */
import React, { useEffect, useMemo, useRef, useState } from "react";
import { GripVertical, Sparkles } from "lucide-react";
import { api } from "../lib/api";
import { toast } from "sonner";
import { formatApiErrorDetail } from "../lib/utils";

const STATUS_DOT = {
  passed:  "bg-emerald-500",
  failed:  "bg-rose-500",
  healed:  "bg-sky-500",
  skipped: "bg-slate-400",
  aborted: "bg-amber-500",
  running: "bg-emerald-400 animate-pulse",
};

const PRIORITY_STYLES = {
  critical: "bg-rose-100 dark:bg-rose-950 text-rose-700 dark:text-rose-300 border-rose-300 dark:border-rose-800",
  high:     "bg-amber-100 dark:bg-amber-950 text-amber-700 dark:text-amber-300 border-amber-300 dark:border-amber-800",
  medium:   "bg-sky-100 dark:bg-sky-950 text-sky-700 dark:text-sky-300 border-sky-300 dark:border-sky-800",
  low:      "bg-gray-100 text-gray-600 dark:text-gray-300 border-gray-300 dark:border-gray-600",
};

/** Quick lookup of a case's most recent status across runs. */
function buildLastStatusMap(executions) {
  const out = new Map();
  for (const e of executions || []) {
    for (const r of e.case_runs || []) {
      // First-seen wins because we expect the executions array to be
      // sorted newest-first by the backend.
      if (!out.has(r.case_id)) out.set(r.case_id, r.status);
    }
  }
  return out;
}

/** Pass rate sparkline data for a module across the last 5 executions. */
function moduleSparkline(module, executions) {
  const caseIds = new Set();
  for (const g of module.groups || []) {
    for (const c of g.cases || []) caseIds.add(c.id);
  }
  const points = [];
  for (const e of (executions || []).slice(0, 5).reverse()) {
    let total = 0;
    let passed = 0;
    for (const r of e.case_runs || []) {
      if (!caseIds.has(r.case_id)) continue;
      total += 1;
      if (r.status === "passed") passed += 1;
    }
    points.push(total ? passed / total : null);
  }
  return points;
}

function Sparkline({ points }) {
  const w = 56;
  const h = 14;
  const valid = points.filter((p) => p !== null);
  if (!valid.length) return <span className="text-[10px] text-gray-400">—</span>;
  const step = points.length > 1 ? w / (points.length - 1) : w;
  const path = points
    .map((p, i) => {
      if (p === null) return null;
      const x = i * step;
      const y = h - p * h;
      return `${i === 0 ? "M" : "L"}${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .filter(Boolean)
    .join(" ");
  const last = valid[valid.length - 1];
  const stroke =
    last >= 0.9 ? "#10b981" : last >= 0.5 ? "#f59e0b" : "#f43f5e";
  return (
    <svg width={w} height={h} aria-label="Pass-rate sparkline">
      <path d={path} fill="none" stroke={stroke} strokeWidth={1.5} />
    </svg>
  );
}

function StatusDot({ status }) {
  if (!status) {
    return (
      <span
        className="w-2 h-2 rounded-full bg-gray-300"
        title="Not run yet"
      />
    );
  }
  return (
    <span
      className={`w-2 h-2 rounded-full ${STATUS_DOT[status] || "bg-gray-300"}`}
      title={status}
    />
  );
}

function CaseRow({ kase, group, module, lastStatus, selected, onClick, onDragStart, onDragOver, onDrop }) {
  const tags = kase.tags || [];
  return (
    <div
      role="button"
      onClick={() => onClick({ kind: "case", id: kase.id, kase, group, module })}
      draggable
      onDragStart={(e) => onDragStart(e, { kind: "case", caseId: kase.id, fromGroupId: group.id || group.name, fromModuleId: module.id || module.name })}
      onDragOver={onDragOver}
      onDrop={(e) => onDrop(e, { kind: "case-row", targetGroupId: group.id || group.name, targetModuleId: module.id || module.name, beforeCaseId: kase.id })}
      className={`group flex items-center gap-2 px-2 py-1.5 cursor-pointer hover:bg-emerald-50 dark:hover:bg-emerald-950 border-l-2 ${
        selected ? "bg-emerald-50 dark:bg-emerald-950 border-emerald-500" : "border-transparent"
      }`}
      data-testid={`journey-case-${kase.id}`}
      data-kind="case"
    >
      <GripVertical
        size={10}
        className="opacity-0 group-hover:opacity-50 cursor-grab"
      />
      <StatusDot status={lastStatus} />
      {kase.priority && (
        <span
          className={`text-[9px] uppercase tracking-wider px-1 py-0.5 border ${
            PRIORITY_STYLES[kase.priority] || PRIORITY_STYLES.medium
          }`}
        >
          {kase.priority[0].toUpperCase()}
        </span>
      )}
      <span className="flex-1 truncate text-[13px] text-gray-900 dark:text-gray-100">
        {kase.name}
        {kase.serial && (
          <span
            className="ml-1.5 text-[9px] uppercase tracking-wider px-1 py-0.5 bg-amber-50 dark:bg-amber-950 border border-amber-300 dark:border-amber-800 text-amber-800 dark:text-amber-300"
            title="Serial — runs alone"
          >
            SERIAL
          </span>
        )}
      </span>
      {tags.slice(0, 2).map((t) => (
        <span
          key={t}
          className="text-[9px] px-1 bg-gray-100 dark:bg-gray-800 text-gray-600 dark:text-gray-300 border border-gray-200 dark:border-gray-700 rounded-sm"
        >
          {t}
        </span>
      ))}
      {(kase.produces || []).length > 0 && (
        <span
          className="text-[9px] px-1 bg-sky-50 text-sky-700 border border-sky-200"
          title={`Produces ${(kase.produces || []).join(", ")}`}
        >
          ↗
        </span>
      )}
      {(kase.consumes || []).length > 0 && (
        <span
          className="text-[9px] px-1 bg-purple-50 text-purple-700 border border-purple-200"
          title={`Consumes ${(kase.consumes || []).join(", ")}`}
        >
          ↘
        </span>
      )}
    </div>
  );
}

function GroupCard({ group, module, lastStatusMap, selection, onSelect, onDragStart, onDragOver, onDrop }) {
  const passed = (group.cases || []).filter(
    (c) => lastStatusMap.get(c.id) === "passed",
  ).length;
  const total = (group.cases || []).length;
  const ratePct = total ? Math.round((passed / total) * 100) : null;
  return (
    <div
      className={`mb-2 border ${
        selection?.id === (group.id || group.name) && selection.kind === "group"
          ? "border-emerald-500"
          : "border-gray-200 dark:border-gray-700"
      } bg-white dark:bg-gray-800`}
      onDragOver={onDragOver}
      onDrop={(e) =>
        onDrop(e, {
          kind: "group-body",
          targetGroupId: group.id || group.name,
          targetModuleId: module.id || module.name,
        })
      }
      draggable
      onDragStart={(e) =>
        onDragStart(e, {
          kind: "group",
          groupId: group.id || group.name,
          fromModuleId: module.id || module.name,
        })
      }
      data-testid={`journey-group-${group.id || group.name}`}
      data-kind="group"
    >
      <div
        role="button"
        onClick={() => onSelect({ kind: "group", id: group.id || group.name, group, module })}
        className="px-2 py-1.5 flex items-center justify-between bg-gray-50 dark:bg-gray-800 border-b border-gray-100 dark:border-gray-800 cursor-pointer hover:bg-gray-100 dark:hover:bg-gray-700"
      >
        <div className="flex items-center gap-1.5">
          <GripVertical size={11} className="opacity-30 cursor-grab" />
          <span className="text-[12px] font-semibold text-gray-800 dark:text-gray-100">
            {group.name}
          </span>
          <span className="text-[10px] font-mono text-gray-500 dark:text-gray-400">
            {total}
          </span>
        </div>
        {ratePct !== null && (
          <span
            className={`text-[10px] font-mono px-1 py-0.5 ${
              ratePct >= 90
                ? "bg-emerald-50 text-emerald-700 border border-emerald-200"
                : ratePct >= 50
                ? "bg-amber-50 text-amber-700 border border-amber-200"
                : "bg-rose-50 text-rose-700 border border-rose-200"
            }`}
            title="Last-run pass rate"
          >
            {ratePct}%
          </span>
        )}
      </div>
      <div>
        {(group.cases || []).map((kase) => (
          <CaseRow
            key={kase.id}
            kase={kase}
            group={group}
            module={module}
            lastStatus={lastStatusMap.get(kase.id)}
            selected={selection?.kind === "case" && selection.id === kase.id}
            onClick={onSelect}
            onDragStart={onDragStart}
            onDragOver={onDragOver}
            onDrop={onDrop}
          />
        ))}
        {!(group.cases || []).length && (
          <div className="px-2 py-3 text-[11px] text-gray-400 italic text-center">
            no cases yet
          </div>
        )}
      </div>
    </div>
  );
}

function ModuleColumn({ module, executions, lastStatusMap, selection, onSelect, onDragStart, onDragOver, onDrop }) {
  const points = moduleSparkline(module, executions);
  return (
    <div
      className={`flex-shrink-0 w-[300px] border-r border-gray-200 dark:border-gray-700 bg-gray-50/50 dark:bg-gray-900/50`}
      data-testid={`journey-module-${module.id || module.name}`}
      onDragOver={onDragOver}
      onDrop={(e) =>
        onDrop(e, {
          kind: "module-bottom",
          targetModuleId: module.id || module.name,
        })
      }
    >
      <div
        role="button"
        onClick={() =>
          onSelect({ kind: "module", id: module.id || module.name, module })
        }
        className={`px-3 py-2.5 border-b-2 cursor-pointer ${
          selection?.kind === "module" && selection.id === (module.id || module.name)
            ? "border-emerald-500 bg-emerald-50 dark:bg-emerald-950"
            : "border-gray-200 bg-white dark:bg-gray-800 hover:bg-gray-50 dark:hover:bg-gray-800"
        }`}
        draggable
        onDragStart={(e) =>
          onDragStart(e, {
            kind: "module",
            moduleId: module.id || module.name,
          })
        }
      >
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-1.5 min-w-0">
            {module.icon && (
              <span className="text-base" aria-hidden>
                {module.icon}
              </span>
            )}
            <span className="text-[13px] font-bold text-gray-900 dark:text-gray-100 truncate">
              {module.name}
            </span>
          </div>
          <Sparkline points={points} />
        </div>
        <div className="flex items-center justify-between mt-1">
          <span className="text-[10px] uppercase tracking-[0.2em] text-gray-500 dark:text-gray-400 font-mono">
            {(module.groups || []).length} group · {(module.groups || []).reduce((s, g) => s + (g.cases || []).length, 0)} case
          </span>
        </div>
      </div>
      <div className="p-2">
        {(module.groups || []).map((group) => (
          <GroupCard
            key={group.id || group.name}
            group={group}
            module={module}
            lastStatusMap={lastStatusMap}
            selection={selection}
            onSelect={onSelect}
            onDragStart={onDragStart}
            onDragOver={onDragOver}
            onDrop={onDrop}
          />
        ))}
        {!(module.groups || []).length && (
          <div className="px-2 py-6 text-[11px] text-gray-400 italic text-center">
            no groups
          </div>
        )}
      </div>
    </div>
  );
}

/**
 * Main exported component.
 *
 * Props:
 *   - projectId, plan, executions
 *   - selection, onSelect — controlled selection ({kind, id, ...})
 *   - onPlanChanged() — fires after a successful drag-drop / autosave
 */
export default function JourneyMap({
  projectId,
  plan,
  executions,
  selection,
  onSelect,
  onPlanChanged,
}) {
  const dragRef = useRef(null);
  const lastStatusMap = useMemo(
    () => buildLastStatusMap(executions),
    [executions],
  );

  const onDragStart = (e, payload) => {
    dragRef.current = payload;
    try {
      e.dataTransfer.effectAllowed = "move";
      e.dataTransfer.setData("text/plain", JSON.stringify(payload));
    } catch (_err) {
      /* noop */
    }
  };
  const onDragOver = (e) => {
    if (dragRef.current) {
      e.preventDefault();
      try {
        e.dataTransfer.dropEffect = "move";
      } catch (_err) {
        /* noop */
      }
    }
  };
  const onDrop = async (e, target) => {
    e.preventDefault();
    e.stopPropagation();
    const drag = dragRef.current;
    dragRef.current = null;
    if (!drag) return;
    try {
      if (drag.kind === "case") {
        let order = 0;
        if (target.kind === "case-row") {
          const targetGroup = findGroupInPlan(plan, target.targetGroupId);
          const cases = targetGroup?.cases || [];
          order = cases.findIndex((c) => c.id === target.beforeCaseId);
          if (order < 0) order = cases.length;
        } else if (target.kind === "group-body") {
          const targetGroup = findGroupInPlan(plan, target.targetGroupId);
          order = (targetGroup?.cases || []).length;
        } else {
          return; // unsupported target
        }
        await api.moveCase(
          projectId,
          drag.caseId,
          target.targetModuleId,
          target.targetGroupId,
          order,
        );
        toast.success("Case moved");
      } else if (drag.kind === "group" && (target.kind === "group-body" || target.kind === "module-bottom")) {
        const targetModule = findModuleInPlan(plan, target.targetModuleId);
        const order =
          target.kind === "group-body"
            ? Math.max(0, (targetModule?.groups || []).findIndex(
                (g) => (g.id || g.name) === target.targetGroupId,
              ))
            : (targetModule?.groups || []).length;
        await api.moveGroup(
          projectId,
          drag.groupId,
          target.targetModuleId,
          order,
        );
        toast.success("Group moved");
      } else if (drag.kind === "module" && target.kind === "module-bottom") {
        const order = (plan.modules || []).findIndex(
          (m) => (m.id || m.name) === target.targetModuleId,
        );
        await api.moveModule(projectId, drag.moduleId, Math.max(0, order));
        toast.success("Module reordered");
      }
      onPlanChanged && onPlanChanged();
    } catch (err) {
      toast.error(
        formatApiErrorDetail(err?.response?.data?.detail) || "Drop rejected (would create cycle?)",
      );
    }
  };

  if (!plan || !(plan.modules || []).length) {
    return (
      <div
        className="flex-1 flex items-center justify-center bg-white dark:bg-gray-800 border border-gray-200 dark:border-gray-700 p-12"
        data-testid="journey-empty"
      >
        <div className="text-center max-w-md">
          <Sparkles size={28} className="mx-auto text-emerald-500 mb-3" />
          <div className="font-bold text-lg mb-1">No journey yet</div>
          <p className="text-sm text-gray-600 dark:text-gray-300 mb-4">
            Generate a plan to see your test architecture as a visual map of
            modules, groups, and cases.
          </p>
        </div>
      </div>
    );
  }

  return (
    <div
      className="flex-1 overflow-auto bg-white dark:bg-gray-800 border border-gray-200 dark:border-gray-700"
      data-testid="journey-map"
    >
      <div className="flex min-w-fit min-h-[400px]">
        {(plan.modules || []).map((module) => (
          <ModuleColumn
            key={module.id || module.name}
            module={module}
            executions={executions}
            lastStatusMap={lastStatusMap}
            selection={selection}
            onSelect={onSelect}
            onDragStart={onDragStart}
            onDragOver={onDragOver}
            onDrop={onDrop}
          />
        ))}
      </div>
    </div>
  );
}

function findModuleInPlan(plan, moduleId) {
  return (plan?.modules || []).find(
    (m) => (m.id || m.name) === moduleId,
  );
}

function findGroupInPlan(plan, groupId) {
  for (const m of plan?.modules || []) {
    for (const g of m.groups || []) {
      if ((g.id || g.name) === groupId) return g;
    }
  }
  return null;
}
