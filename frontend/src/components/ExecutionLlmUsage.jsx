import React, { useEffect, useState } from "react";
import { api } from "../lib/api";
import { Coins, Cpu, ChevronDown, ChevronRight, Loader2 } from "lucide-react";

const fmt = (n) =>
  n >= 1e6
    ? (n / 1e6).toFixed(2) + "M"
    : n >= 1e3
    ? (n / 1e3).toFixed(1) + "k"
    : String(n);
const usd = (n) => "$" + (n || 0).toFixed(n >= 1 ? 2 : n >= 0.1 ? 3 : 4);

// Groups the per-case rows under their group/module so users can see how
// AI spend distributed across the test plan hierarchy.
function nestCases(byCase, byGroup, byModule) {
  const modules = new Map();
  for (const m of byModule || [])
    modules.set(m.module_id || "__unknown__", {
      ...m,
      groups: new Map(),
    });
  for (const g of byGroup || []) {
    const mod =
      modules.get(g.module_id || "__unknown__") ||
      modules
        .set(g.module_id || "__unknown__", {
          module_id: g.module_id,
          module_name: g.module_name || "(unknown module)",
          groups: new Map(),
        })
        .get(g.module_id || "__unknown__");
    mod.groups.set(g.group_id || "__unknown__", { ...g, cases: [] });
  }
  const orphanGroupId = "__orphan_group__";
  for (const c of byCase || []) {
    const modKey = c.module_id || "__unknown__";
    const grpKey = c.group_id || orphanGroupId;
    let mod = modules.get(modKey);
    if (!mod) {
      mod = {
        module_id: c.module_id,
        module_name: c.module_name || "(unknown module)",
        groups: new Map(),
      };
      modules.set(modKey, mod);
    }
    let grp = mod.groups.get(grpKey);
    if (!grp) {
      grp = {
        group_id: grpKey,
        group_name: c.group_name || "(ungrouped)",
        cases: [],
      };
      mod.groups.set(grpKey, grp);
    }
    grp.cases.push(c);
  }
  return Array.from(modules.values()).map((m) => ({
    ...m,
    groups: Array.from(m.groups.values()),
  }));
}

export const ExecutionLlmUsage = ({ executionId }) => {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [openMods, setOpenMods] = useState({});
  const [openGroups, setOpenGroups] = useState({});

  useEffect(() => {
    if (!executionId) return;
    setLoading(true);
    api
      .getExecutionLlmUsage(executionId)
      .then((d) => {
        setData(d);
        setOpenMods({});
        setOpenGroups({});
      })
      .catch(() => setData(null))
      .finally(() => setLoading(false));
  }, [executionId]);

  if (loading)
    return (
      <div
        className="px-6 py-6 text-center"
        data-testid="exec-llm-usage-loading"
      >
        <Loader2 size={16} className="animate-spin inline text-gray-400" />
      </div>
    );
  if (!data || !data.totals || data.totals.calls === 0) {
    return (
      <div
        className="px-4 sm:px-6 py-4"
        data-testid="exec-llm-usage-empty"
      >
        <div className="flex items-center justify-between flex-wrap gap-2">
          <h2 className="font-heading text-base font-bold flex items-center gap-2">
            <Coins size={16} className="text-amber-600" />
            AI usage for this execution
          </h2>
          <div className="text-[11px] text-gray-500 font-mono">
            No AI calls were made (no self-heal / regenerate triggered).
          </div>
        </div>
      </div>
    );
  }

  const t = data.totals;
  const nested = nestCases(data.by_case, data.by_group, data.by_module);

  return (
    <div
      className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800"
      data-testid="exec-llm-usage-card"
    >
      <div className="px-4 sm:px-6 py-3 border-b border-gray-200 flex items-center justify-between flex-wrap gap-2">
        <h2 className="font-heading text-base font-bold flex items-center gap-2">
          <Coins size={16} className="text-amber-600" />
          AI usage for this execution
        </h2>
        <div className="flex items-center gap-2 flex-wrap">
          {(data.models || []).map((m) => (
            <span
              key={m.model}
              className="inline-flex items-center gap-1 px-2 py-0.5 text-[11px] font-mono bg-gray-900 text-gray-100"
              title={`${m.calls} call${m.calls === 1 ? "" : "s"} · ${usd(m.cost_usd)}`}
              data-testid={`exec-llm-model-${m.model}`}
            >
              <Cpu size={11} /> {m.model}
            </span>
          ))}
        </div>
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-4 border-b border-gray-200 dark:border-gray-700">
        <Stat
          label="Total cost"
          value={usd(t.cost_usd)}
          sub={`${t.calls} call${t.calls === 1 ? "" : "s"}`}
          color="text-amber-700"
          testid="exec-llm-total-cost"
        />
        <Stat
          label="Input tokens"
          value={fmt(t.prompt)}
          sub="prompt"
          testid="exec-llm-prompt"
        />
        <Stat
          label="Output tokens"
          value={fmt(t.completion)}
          sub="completion"
          testid="exec-llm-completion"
        />
        <Stat
          label="Total tokens"
          value={fmt(t.total)}
          sub="prompt + completion"
          testid="exec-llm-total"
        />
      </div>

      <div className="divide-y divide-gray-100" data-testid="exec-llm-tree">
        {nested.map((mod) => {
          const mKey = mod.module_id || "__unknown__";
          const modOpen = !!openMods[mKey];
          const modTotals = mod.groups.reduce(
            (acc, g) => ({
              cost: acc.cost + (g.cost_usd || 0),
              prompt: acc.prompt + (g.prompt || 0),
              completion: acc.completion + (g.completion || 0),
            }),
            { cost: 0, prompt: 0, completion: 0 },
          );
          return (
            <div key={mKey}>
              <button
                onClick={() =>
                  setOpenMods((s) => ({ ...s, [mKey]: !modOpen }))
                }
                className="w-full px-4 sm:px-6 py-2 flex items-center justify-between text-left hover:bg-gray-50 dark:hover:bg-gray-800"
                data-testid={`exec-llm-mod-${mKey}`}
              >
                <span className="flex items-center gap-2">
                  {modOpen ? (
                    <ChevronDown size={14} className="text-gray-400" />
                  ) : (
                    <ChevronRight size={14} className="text-gray-400" />
                  )}
                  <span className="font-mono text-sm font-semibold text-gray-800 dark:text-gray-100">
                    {mod.module_name || "(unknown module)"}
                  </span>
                  <span className="text-[11px] font-mono text-gray-500 dark:text-gray-400">
                    {mod.groups.length} group
                    {mod.groups.length === 1 ? "" : "s"}
                  </span>
                </span>
                <span className="text-xs tabular font-mono">
                  <span className="text-amber-700">{usd(modTotals.cost)}</span>
                  <span className="text-gray-400">
                    {" "}
                    · {fmt(modTotals.prompt)} in · {fmt(modTotals.completion)}{" "}
                    out
                  </span>
                </span>
              </button>
              {modOpen &&
                mod.groups.map((g) => {
                  const gKey = g.group_id || "__unknown__";
                  const gOpen = !!openGroups[gKey];
                  return (
                    <div key={gKey} className="bg-gray-50/40">
                      <button
                        onClick={() =>
                          setOpenGroups((s) => ({ ...s, [gKey]: !gOpen }))
                        }
                        className="w-full pl-10 pr-4 sm:pr-6 py-1.5 flex items-center justify-between text-left hover:bg-white"
                        data-testid={`exec-llm-grp-${gKey}`}
                      >
                        <span className="flex items-center gap-2">
                          {gOpen ? (
                            <ChevronDown size={12} className="text-gray-400" />
                          ) : (
                            <ChevronRight size={12} className="text-gray-400" />
                          )}
                          <span className="font-mono text-xs text-gray-700 dark:text-gray-200">
                            {g.group_name || "(ungrouped)"}
                          </span>
                          <span className="text-[10px] font-mono text-gray-400">
                            {g.cases?.length || 0} case
                            {(g.cases?.length || 0) === 1 ? "" : "s"}
                          </span>
                        </span>
                        <span className="text-[11px] tabular font-mono">
                          <span className="text-amber-700">
                            {usd(g.cost_usd || 0)}
                          </span>
                          <span className="text-gray-400">
                            {" "}
                            · {fmt(g.prompt || 0)} in · {fmt(g.completion || 0)}{" "}
                            out
                          </span>
                        </span>
                      </button>
                      {gOpen && (
                        <div className="pl-14 pr-4 sm:pr-6 pb-2 space-y-0.5">
                          {(g.cases || []).length === 0 && (
                            <div className="text-[11px] text-gray-400 font-mono py-1">
                              No AI calls in this group.
                            </div>
                          )}
                          {(g.cases || []).map((c) => (
                            <div
                              key={c.case_id}
                              className="flex items-center justify-between text-[11px] font-mono py-0.5"
                              data-testid={`exec-llm-case-${c.case_id}`}
                            >
                              <span className="truncate text-gray-700 max-w-[60%]">
                                {c.case_name}
                              </span>
                              <span className="tabular text-gray-500 dark:text-gray-400">
                                <span className="text-amber-700">
                                  {usd(c.cost_usd || 0)}
                                </span>
                                <span>
                                  {"  "}
                                  {fmt(c.prompt || 0)} in · {fmt(c.completion || 0)}{" "}
                                  out · ×{c.calls}
                                </span>
                              </span>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  );
                })}
            </div>
          );
        })}
      </div>

      <div className="px-4 sm:px-6 py-2 border-t border-gray-200 text-[10px] font-mono text-gray-500 dark:text-gray-400">
        Plan: {data.plan_name || "(none)"} · Cost is a best-effort estimate
        using public per-model prices reported by OpenRouter.
      </div>
    </div>
  );
};

const Stat = ({ label, value, sub, color, testid }) => (
  <div
    className="px-4 sm:px-6 py-3 border-r border-gray-200 last:border-r-0"
    data-testid={testid}
  >
    <div className="text-[10px] font-mono uppercase tracking-wider text-gray-500 dark:text-gray-400">
      {label}
    </div>
    <div className={`mt-1 font-heading text-xl font-black tabular ${color || ""}`}>
      {value}
    </div>
    <div className="text-[10px] text-gray-500 font-mono mt-0.5">{sub}</div>
  </div>
);
