import React, { useMemo, useRef, useState } from "react";
import { useChartColors } from "../lib/chart-theme";
import {
  ChevronDown,
  ChevronRight,
  AlertTriangle,
  ArrowRight,
  Layers,
  Columns,
  ZoomIn,
  ZoomOut,
  Maximize2,
} from "lucide-react";

// ---------------------------------------------------------------------------
// Graph building — mirror of backend shared_vars_runtime.py primitives.
// Kept client-side so the preview is instant (no network round-trip) and
// updates as the user edits the plan.
// ---------------------------------------------------------------------------

function flattenCases(plan) {
  const out = [];
  for (const mod of plan?.modules || []) {
    for (const grp of mod.groups || []) {
      for (const c of grp.cases || []) {
        out.push({
          id: c.id,
          name: c.name,
          module_name: mod.name,
          group_name: grp.name,
          semantic_role: c.semantic_role,
          produces: Array.from(c.produces || []),
          consumes: Array.from(c.consumes || []),
          depends_on: Array.from(c.depends_on || []),
        });
      }
    }
  }
  return out;
}

function buildEffectiveDeps(cases) {
  const byId = Object.fromEntries(cases.map((c) => [c.id, c]));
  const producerOf = {};
  for (const c of cases) {
    for (const v of c.produces) {
      (producerOf[v] = producerOf[v] || []).push(c.id);
    }
  }
  const deps = {};       // case_id → [ {to, kind} ... ]
  const missing = {};    // case_id → [var, ...]
  const hasExplicitEdge = {}; // `${from}|${to}` → true
  for (const c of cases) {
    const edges = [];
    for (const d of c.depends_on) {
      if (byId[d] && d !== c.id) {
        edges.push({ to: d, kind: "explicit" });
        hasExplicitEdge[`${c.id}|${d}`] = true;
      }
    }
    const miss = [];
    for (const v of c.consumes) {
      const producers = (producerOf[v] || []).filter((p) => p !== c.id);
      if (producers.length === 0) miss.push(v);
      for (const p of producers) {
        if (!hasExplicitEdge[`${c.id}|${p}`]) {
          edges.push({ to: p, kind: "inferred", via: v });
        }
      }
    }
    deps[c.id] = edges;
    if (miss.length) missing[c.id] = miss;
  }
  return { deps, missing };
}

function topoLevels(cases, deps) {
  // Kahn's with levels (nodes with no unsatisfied deps = level 0, etc.)
  const indeg = {};
  const rev = {};
  for (const c of cases) indeg[c.id] = 0;
  for (const [cid, edges] of Object.entries(deps)) {
    for (const e of edges) {
      if (indeg[e.to] === undefined) continue;
      indeg[cid] = (indeg[cid] || 0) + 1;
      (rev[e.to] = rev[e.to] || []).push(cid);
    }
  }
  const indexOf = Object.fromEntries(cases.map((c, i) => [c.id, i]));
  const levels = [];
  let frontier = cases
    .filter((c) => indeg[c.id] === 0)
    .map((c) => c.id)
    .sort((a, b) => indexOf[a] - indexOf[b]);
  const seen = new Set();
  while (frontier.length) {
    levels.push(frontier);
    frontier.forEach((id) => seen.add(id));
    const next = [];
    for (const id of frontier) {
      for (const child of (rev[id] || []).sort((a, b) => indexOf[a] - indexOf[b])) {
        indeg[child] -= 1;
        if (indeg[child] === 0) next.push(child);
      }
    }
    frontier = next;
  }
  const cycles = cases.map((c) => c.id).filter((id) => !seen.has(id));
  return { levels, cycles };
}

const ROLE_COLORS = {
  "auth.signup":          { bg: "#ecfdf5", border: "#10b981", text: "#065f46" },
  "auth.signin":          { bg: "#eff6ff", border: "#3b82f6", text: "#1e40af" },
  "auth.signout":         { bg: "#f3f4f6", border: "#6b7280", text: "#374151" },
  "auth.forgot_password": { bg: "#fef3c7", border: "#f59e0b", text: "#92400e" },
  "feature":              { bg: "#ffffff", border: "#d1d5db", text: "#111827" },
  "navigation":           { bg: "#fdf4ff", border: "#a855f7", text: "#6b21a8" },
};

function roleStyle(role) {
  return ROLE_COLORS[role] || ROLE_COLORS.feature;
}

// ---------------------------------------------------------------------------
// SVG renderer
// ---------------------------------------------------------------------------

const NODE_W = 200;
const NODE_H = 64;
const COL_GAP = 90;
const ROW_GAP = 24;
const PADDING = 32;

function computeLayout(cases, levels, cycles) {
  const positions = {}; // case_id → {x, y}
  let maxRows = 0;
  levels.forEach((col, colIdx) => {
    maxRows = Math.max(maxRows, col.length);
    col.forEach((id, rowIdx) => {
      positions[id] = {
        x: PADDING + colIdx * (NODE_W + COL_GAP),
        y: PADDING + rowIdx * (NODE_H + ROW_GAP),
      };
    });
  });
  // Cycle nodes get appended to a trailing column so they're still visible.
  if (cycles.length) {
    const colIdx = levels.length;
    maxRows = Math.max(maxRows, cycles.length);
    cycles.forEach((id, rowIdx) => {
      positions[id] = {
        x: PADDING + colIdx * (NODE_W + COL_GAP),
        y: PADDING + rowIdx * (NODE_H + ROW_GAP),
      };
    });
  }
  const totalCols = levels.length + (cycles.length ? 1 : 0);
  const width = Math.max(
    NODE_W + PADDING * 2,
    PADDING * 2 + totalCols * (NODE_W + COL_GAP) - COL_GAP,
  );
  const height = Math.max(
    NODE_H + PADDING * 2,
    PADDING * 2 + maxRows * (NODE_H + ROW_GAP) - ROW_GAP,
  );
  return { positions, width, height, swimLanes: null };
}

// Swim-lane layout: one horizontal lane per module, cases within each lane
// ordered by topological level (x-axis). Clearer for QA engineers who
// think in terms of modules; more compact when there are many modules
// with few cases each.
const LANE_HEADER_H = 28;
const LANE_PADDING = 18;

function computeSwimLaneLayout(cases, levels) {
  const levelOf = {};
  levels.forEach((col, i) => col.forEach((id) => { levelOf[id] = i; }));

  // Group cases by module (preserving authoring order of modules)
  const moduleOrder = [];
  const byModule = {};
  for (const c of cases) {
    const mod = c.module_name || "(no module)";
    if (!byModule[mod]) {
      byModule[mod] = [];
      moduleOrder.push(mod);
    }
    byModule[mod].push(c);
  }

  // Within each lane, pack cases into sub-rows to avoid horizontal overlap.
  // If two cases share the same level within a module, stack them vertically.
  const positions = {};
  const lanes = [];
  let yCursor = PADDING;
  const maxLevel = levels.length - 1;

  for (const mod of moduleOrder) {
    const members = byModule[mod];
    // Group members by level for vertical packing
    const levelBuckets = {};
    for (const c of members) {
      const lvl = levelOf[c.id] ?? 0;
      (levelBuckets[lvl] = levelBuckets[lvl] || []).push(c);
    }
    const laneRows = Math.max(1, ...Object.values(levelBuckets).map((b) => b.length));
    const laneHeight = LANE_HEADER_H + laneRows * (NODE_H + ROW_GAP / 2) + LANE_PADDING;
    const laneY = yCursor;
    lanes.push({
      name: mod,
      y: laneY,
      height: laneHeight,
      count: members.length,
    });
    for (const [lvlStr, bucket] of Object.entries(levelBuckets)) {
      const lvl = Number(lvlStr);
      bucket.forEach((c, subIdx) => {
        positions[c.id] = {
          x: PADDING + lvl * (NODE_W + COL_GAP),
          y: laneY + LANE_HEADER_H + subIdx * (NODE_H + ROW_GAP / 2),
        };
      });
    }
    yCursor += laneHeight;
  }

  const totalCols = maxLevel + 1;
  const width = Math.max(
    NODE_W + PADDING * 2,
    PADDING * 2 + totalCols * (NODE_W + COL_GAP) - COL_GAP,
  );
  const height = Math.max(NODE_H + PADDING * 2, yCursor + PADDING);
  return { positions, width, height, swimLanes: lanes };
}

function curvedEdge(from, to) {
  // Bezier from right-edge of FROM to left-edge of TO. When FROM is to the
  // right of TO (inferred edge pointing "backwards" from consumer → producer),
  // we draw left→left with a loop above.
  const x1 = from.x + NODE_W;
  const y1 = from.y + NODE_H / 2;
  const x2 = to.x;
  const y2 = to.y + NODE_H / 2;
  const dx = Math.max(40, Math.abs(x2 - x1) / 2);
  return `M ${x1} ${y1} C ${x1 + dx} ${y1}, ${x2 - dx} ${y2}, ${x2} ${y2}`;
}

// ---------------------------------------------------------------------------
// Component
// ---------------------------------------------------------------------------

export function DependencyGraph({ plan }) {
  const chartColors = useChartColors();
  const [expanded, setExpanded] = useState(true);
  const [hovered, setHovered] = useState(null);
  const [layoutMode, setLayoutMode] = useState("columns"); // "columns" | "swimlanes"
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const [dragging, setDragging] = useState(null);
  const svgRef = useRef(null);

  const { cases, depsMap, missing, levels, cycles, layout } = useMemo(() => {
    const cases = flattenCases(plan);
    const { deps, missing } = buildEffectiveDeps(cases);
    const { levels, cycles } = topoLevels(cases, deps);
    const layout =
      layoutMode === "swimlanes"
        ? computeSwimLaneLayout(cases, levels)
        : computeLayout(cases, levels, cycles);
    return { cases, depsMap: deps, missing, levels, cycles, layout };
  }, [plan, layoutMode]);

  if (!cases.length) return null;

  const hasAnyLink =
    cases.some((c) => (c.depends_on || []).length || (c.consumes || []).length || (c.produces || []).length) ||
    cycles.length > 0;

  if (!hasAnyLink && !expanded) return null;

  const nodeById = Object.fromEntries(cases.map((c) => [c.id, c]));

  return (
    <div
      className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 mb-4"
      data-testid="dep-graph-card"
    >
      <button
        onClick={() => setExpanded((v) => !v)}
        className="w-full flex items-center gap-2 px-4 py-3 border-b border-gray-200 text-left hover:bg-gray-50 dark:hover:bg-gray-800"
        data-testid="dep-graph-toggle"
      >
        {expanded ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
        <div className="font-heading text-sm font-bold">Dependency graph</div>
        <span className="text-[11px] font-mono text-gray-500 dark:text-gray-400">
          {cases.length} case{cases.length === 1 ? "" : "s"} · {levels.length} level
          {levels.length === 1 ? "" : "s"}
        </span>
        {cycles.length > 0 && (
          <span className="ml-auto inline-flex items-center gap-1 text-[11px] font-mono text-red-700 bg-red-50 border border-red-200 px-2 py-0.5">
            <AlertTriangle size={11} /> Cycle detected
          </span>
        )}
        {!cycles.length && Object.keys(missing).length > 0 && (
          <span className="ml-auto inline-flex items-center gap-1 text-[11px] font-mono text-amber-700 bg-amber-50 border border-amber-200 px-2 py-0.5">
            <AlertTriangle size={11} /> {Object.keys(missing).length} missing producer
            {Object.keys(missing).length === 1 ? "" : "s"}
          </span>
        )}
        {!cycles.length && !Object.keys(missing).length && !hasAnyLink && (
          <span className="ml-auto text-[11px] font-mono text-gray-400">
            No linkage — cases run in authoring order
          </span>
        )}
      </button>

      {expanded && (
        <div className="p-4">
          {!hasAnyLink && (
            <p className="text-[12px] text-gray-500 mb-3">
              None of your cases declare <code>depends_on</code>, <code>produces</code>, or{" "}
              <code>consumes</code> yet. Add those in the test plan (or let AI regenerate) to
              unlock auto-skip of dashboard tests when login fails.
            </p>
          )}

          {/* Graph controls: layout toggle + zoom */}
          {hasAnyLink && (
            <div className="flex items-center gap-2 mb-3 text-[11px]">
              <div className="inline-flex border border-gray-300 dark:border-gray-600 bg-white dark:bg-gray-800">
                <button
                  onClick={() => setLayoutMode("columns")}
                  className={`px-2 py-1 flex items-center gap-1 ${layoutMode === "columns" ? "bg-gray-100 dark:bg-gray-700 font-semibold" : "hover:bg-gray-50 dark:hover:bg-gray-800"}`}
                  data-testid="graph-layout-columns"
                  aria-pressed={layoutMode === "columns"}
                  title="Topological columns"
                >
                  <Columns size={11} /> Columns
                </button>
                <button
                  onClick={() => setLayoutMode("swimlanes")}
                  className={`px-2 py-1 flex items-center gap-1 border-l border-gray-300 ${layoutMode === "swimlanes" ? "bg-gray-100 dark:bg-gray-700 font-semibold" : "hover:bg-gray-50 dark:hover:bg-gray-800"}`}
                  data-testid="graph-layout-swimlanes"
                  aria-pressed={layoutMode === "swimlanes"}
                  title="Group by module"
                >
                  <Layers size={11} /> Swim lanes
                </button>
              </div>
              <div className="inline-flex border border-gray-300 dark:border-gray-600 bg-white dark:bg-gray-800 ml-auto">
                <button
                  onClick={() => setZoom((z) => Math.max(0.4, z - 0.2))}
                  className="px-1.5 py-1 hover:bg-gray-50 dark:hover:bg-gray-800"
                  data-testid="graph-zoom-out"
                  title="Zoom out"
                >
                  <ZoomOut size={11} />
                </button>
                <div className="px-2 py-1 font-mono border-l border-r border-gray-300 text-[10px] text-gray-600 dark:text-gray-300 min-w-[3.5rem] text-center">
                  {Math.round(zoom * 100)}%
                </div>
                <button
                  onClick={() => setZoom((z) => Math.min(2, z + 0.2))}
                  className="px-1.5 py-1 hover:bg-gray-50 dark:hover:bg-gray-800"
                  data-testid="graph-zoom-in"
                  title="Zoom in"
                >
                  <ZoomIn size={11} />
                </button>
                <button
                  onClick={() => {
                    setZoom(1);
                    setPan({ x: 0, y: 0 });
                  }}
                  className="px-1.5 py-1 hover:bg-gray-50 border-l border-gray-300 dark:border-gray-600"
                  data-testid="graph-zoom-reset"
                  title="Reset view"
                >
                  <Maximize2 size={11} />
                </button>
              </div>
            </div>
          )}

          <div
            className="overflow-auto border border-gray-100 dark:border-gray-800 bg-gray-50 dark:bg-gray-900"
            style={{ maxHeight: "70vh" }}
          >
            <svg
              ref={svgRef}
              width="100%"
              height={layout.height + 20}
              viewBox={`${-pan.x / zoom} ${-pan.y / zoom} ${layout.width / zoom} ${layout.height / zoom}`}
              role="img"
              aria-label="Test case dependency graph"
              style={{ cursor: dragging ? "grabbing" : "grab", userSelect: "none" }}
              onMouseDown={(e) => {
                setDragging({ startX: e.clientX, startY: e.clientY, panX: pan.x, panY: pan.y });
              }}
              onMouseMove={(e) => {
                if (!dragging) return;
                setPan({
                  x: dragging.panX + (e.clientX - dragging.startX),
                  y: dragging.panY + (e.clientY - dragging.startY),
                });
              }}
              onMouseUp={() => setDragging(null)}
              onMouseLeave={() => setDragging(null)}
              onWheel={(e) => {
                if (!e.ctrlKey && !e.metaKey) return;
                e.preventDefault();
                const delta = e.deltaY > 0 ? -0.1 : 0.1;
                setZoom((z) => Math.max(0.4, Math.min(2, z + delta)));
              }}
            >
              <defs>
                <marker
                  id="arrow-solid"
                  viewBox="0 0 10 10"
                  refX="9"
                  refY="5"
                  markerWidth="6"
                  markerHeight="6"
                  orient="auto-start-reverse"
                >
                  <path d="M 0 0 L 10 5 L 0 10 z" fill={chartColors.edgeStroke.replace("#", "%23") ? undefined : "#6b7280"} />
                </marker>
                <marker
                  id="arrow-dashed"
                  viewBox="0 0 10 10"
                  refX="9"
                  refY="5"
                  markerWidth="6"
                  markerHeight="6"
                  orient="auto-start-reverse"
                >
                  <path d="M 0 0 L 10 5 L 0 10 z" fill="#10b981" />
                </marker>
              </defs>

              {/* Swim-lane backgrounds (only in swimlanes mode) */}
              {layout.swimLanes?.map((lane, i) => (
                <g key={`lane-${i}`}>
                  <rect
                    x={0}
                    y={lane.y}
                    width={layout.width}
                    height={lane.height}
                    fill={i % 2 === 0 ? chartColors.swimLaneEven : chartColors.swimLaneOdd}
                    stroke={chartColors.swimLaneStroke}
                  />
                  <text
                    x={PADDING - 4}
                    y={lane.y + 18}
                    style={{
                      fontFamily: "ui-sans-serif, system-ui",
                      fontSize: 11,
                      fontWeight: 600,
                      letterSpacing: "0.08em",
                      textTransform: "uppercase",
                    }}
                    fill={chartColors.swimLaneText}
                  >
                    {lane.name}
                  </text>
                  <text
                    x={layout.width - PADDING}
                    y={lane.y + 18}
                    textAnchor="end"
                    style={{ fontFamily: "ui-monospace", fontSize: 10 }}
                    fill={chartColors.swimLaneText}
                  >
                    {lane.count} case{lane.count === 1 ? "" : "s"}
                  </text>
                </g>
              ))}

              {/* Edges */}
              {cases.flatMap((c) =>
                (depsMap[c.id] || []).map((e, i) => {
                  const from = layout.positions[e.to];   // producer (left)
                  const to = layout.positions[c.id];     // consumer (right)
                  if (!from || !to) return null;
                  const isInferred = e.kind === "inferred";
                  const isHot =
                    hovered && (hovered === c.id || hovered === e.to);
                  return (
                    <g key={`${c.id}-${e.to}-${i}`}>
                      <path
                        d={curvedEdge(from, to)}
                        fill="none"
                        stroke={isInferred ? "#10b981" : chartColors.edgeStroke}
                        strokeWidth={isHot ? 2.5 : 1.5}
                        strokeDasharray={isInferred ? "4 3" : "0"}
                        markerEnd={`url(#${isInferred ? "arrow-dashed" : "arrow-solid"})`}
                        opacity={isHot ? 1 : 0.75}
                      />
                      {isInferred && e.via && isHot && (
                        <text
                          x={(from.x + NODE_W + to.x) / 2}
                          y={(from.y + to.y) / 2 + NODE_H / 2 - 6}
                          textAnchor="middle"
                          className="text-[9px] fill-emerald-700 font-mono"
                        >
                          via {e.via}
                        </text>
                      )}
                    </g>
                  );
                }),
              )}

              {/* Nodes */}
              {cases.map((c) => {
                const pos = layout.positions[c.id];
                if (!pos) return null;
                const role = roleStyle(c.semantic_role);
                const isCycle = cycles.includes(c.id);
                const isMiss = !!missing[c.id];
                const isHot = hovered === c.id;
                return (
                  <g
                    key={c.id}
                    transform={`translate(${pos.x}, ${pos.y})`}
                    onMouseEnter={() => setHovered(c.id)}
                    onMouseLeave={() => setHovered(null)}
                    style={{ cursor: "pointer" }}
                    data-testid={`dep-graph-node-${c.id}`}
                  >
                    <rect
                      width={NODE_W}
                      height={NODE_H}
                      rx={4}
                      ry={4}
                      fill={isCycle ? "#fef2f2" : role.bg}
                      stroke={isCycle ? "#ef4444" : role.border}
                      strokeWidth={isHot ? 2 : 1}
                    />
                    {isMiss && (
                      <rect
                        width={NODE_W}
                        height={2}
                        fill="#f59e0b"
                      />
                    )}
                    <text
                      x={10}
                      y={22}
                      style={{ fontFamily: "ui-sans-serif, system-ui", fontSize: 12, fontWeight: 600 }}
                      fill={isCycle ? "#7f1d1d" : role.text}
                    >
                      {(c.name || c.id).slice(0, 28)}
                      {(c.name || c.id).length > 28 ? "…" : ""}
                    </text>
                    <text
                      x={10}
                      y={40}
                      style={{ fontFamily: "ui-monospace, monospace", fontSize: 10 }}
                      fill={chartColors.tick}
                    >
                      {c.semantic_role || "feature"}
                    </text>
                    <text
                      x={10}
                      y={55}
                      style={{ fontFamily: "ui-monospace, monospace", fontSize: 9 }}
                      fill={chartColors.swimLaneText}
                    >
                      {(c.module_name || "").slice(0, 24)}
                    </text>
                  </g>
                );
              })}
            </svg>
          </div>

          {/* Legend + hovered case detail */}
          <div className="mt-3 flex flex-wrap items-center gap-4 text-[11px] font-mono text-gray-500 dark:text-gray-400">
            <div className="flex items-center gap-1.5">
              <span className="inline-block w-4 border-t border-gray-500 dark:border-gray-400" />
              explicit depends_on
            </div>
            <div className="flex items-center gap-1.5">
              <span className="inline-block w-4 border-t border-dashed border-emerald-500" />
              inferred via consumes/produces
            </div>
            <div className="flex items-center gap-1.5">
              <span className="inline-block w-3 h-3 bg-emerald-50 border border-emerald-500" />
              auth.signup
            </div>
            <div className="flex items-center gap-1.5">
              <span className="inline-block w-3 h-3 bg-blue-50 border border-blue-500" />
              auth.signin
            </div>
            <div className="flex items-center gap-1.5">
              <span className="inline-block w-3 h-3 bg-white border border-gray-300 dark:border-gray-600" />
              feature
            </div>
          </div>

          {hovered && nodeById[hovered] && (
            <HoveredCaseCard c={nodeById[hovered]} missing={missing[hovered]} />
          )}

          {Object.keys(missing).length > 0 && (
            <details className="mt-3 text-[12px]">
              <summary className="cursor-pointer text-amber-800 hover:text-amber-900">
                {Object.keys(missing).length} case(s) consume vars with no declared producer
              </summary>
              <ul className="list-disc pl-6 mt-1 text-gray-700 dark:text-gray-200">
                {Object.entries(missing).map(([cid, vars]) => (
                  <li key={cid}>
                    <b>{nodeById[cid]?.name || cid}</b>: {vars.join(", ")}
                  </li>
                ))}
              </ul>
            </details>
          )}
        </div>
      )}
    </div>
  );
}

function HoveredCaseCard({ c, missing }) {
  return (
    <div
      className="mt-3 border border-gray-200 bg-gray-50 p-3 text-[12px]"
      data-testid="dep-graph-hover-detail"
    >
      <div className="flex items-center gap-2 font-semibold">
        <span>{c.name}</span>
        <span className="text-[10px] font-mono text-gray-500 dark:text-gray-400">{c.id}</span>
      </div>
      <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1 font-mono text-[11px] text-gray-700 dark:text-gray-200">
        {c.produces?.length > 0 && (
          <div>
            <span className="text-emerald-700">produces:</span>{" "}
            {c.produces.join(", ")}
          </div>
        )}
        {c.consumes?.length > 0 && (
          <div>
            <span className="text-blue-700">consumes:</span>{" "}
            {c.consumes.map((v, i) => (
              <span key={v}>
                {v}
                {missing?.includes(v) && (
                  <span className="text-amber-700"> (no producer)</span>
                )}
                {i < c.consumes.length - 1 ? ", " : ""}
              </span>
            ))}
          </div>
        )}
        {c.depends_on?.length > 0 && (
          <div>
            <span className="text-gray-700 dark:text-gray-200">depends_on:</span>{" "}
            {c.depends_on.join(", ")}
          </div>
        )}
        {!c.produces?.length && !c.consumes?.length && !c.depends_on?.length && (
          <div className="text-gray-400 italic">
            No linkage — runs standalone
          </div>
        )}
      </div>
    </div>
  );
}

// Forward icon in case the caller wants it for labels — intentionally unused
// re-export pattern kept minimal.
export const _ArrowIcon = ArrowRight;
