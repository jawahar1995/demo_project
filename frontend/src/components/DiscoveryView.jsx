import React, { useCallback, useEffect, useState } from "react";
import { api } from "../lib/api";
import { Button } from "./ui/button";
import { Textarea } from "./ui/textarea";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "./ui/select";
import { Label } from "./ui/label";
import { toast } from "sonner";
import { formatApiErrorDetail } from "../lib/utils";
import DiscoveryProgress from "./DiscoveryProgress";
import {
  Sparkles, Check, X, Loader2, Compass, ChevronDown, ChevronRight, Globe,
} from "lucide-react";

export const DiscoveryView = ({ projectId, planId, planName, onAccepted }) => {
  const [items, setItems] = useState([]);
  const [extra, setExtra] = useState("");
  const [running, setRunning] = useState(false);
  const [runId, setRunId] = useState(0);
  const [collapsedGroups, setCollapsedGroups] = useState({});
  const [envs, setEnvs] = useState([]);
  const [envId, setEnvId] = useState("");

  useEffect(() => {
    api.listEnvs(projectId).then(setEnvs).catch(() => setEnvs([]));
  }, [projectId]);

  const toggleGroup = (name) =>
    setCollapsedGroups((m) => ({ ...m, [name]: !m[name] }));
  const setAllGroups = (collapsed) => {
    const next = {};
    for (const [k] of groupedPending || []) next[k] = collapsed;
    setCollapsedGroups(next);
  };

  const load = useCallback(
    () => api.listDiscoveries(projectId).then(setItems),
    [projectId],
  );
  useEffect(() => {
    load();
  }, [load]);

  const run = async () => {
    setRunId((n) => n + 1);
    setRunning(true);
    try {
      const body = { extra_context: extra };
      if (planId) body.plan_id = planId;
      if (envId) body.env_id = envId;
      await api.runDiscovery(projectId, body);
      toast.success("New suggestions discovered");
      setExtra("");
      load();
    } catch (e) {
      toast.error(formatApiErrorDetail(e.response?.data?.detail) || "Discovery failed");
      setRunning(false);
    }
  };

  const accept = async (d) => {
    await api.acceptDiscovery(d.id);
    toast.success(`Added "${d.name}" to plan`);
    load();
    onAccepted?.();
  };

  const reject = async (d) => {
    await api.rejectDiscovery(d.id);
    load();
  };

  const pending = items.filter((d) => d.status === "pending");
  const past = items.filter((d) => d.status !== "pending");

  // Group pending suggestions by module_name (fallback "General")
  const groupedPending = React.useMemo(() => {
    const map = new Map();
    for (const d of pending) {
      const key = d.module_name || "General";
      if (!map.has(key)) map.set(key, []);
      map.get(key).push(d);
    }
    const entries = Array.from(map.entries()).sort((a, b) => {
      if (a[0] === "General") return 1;
      if (b[0] === "General") return -1;
      return a[0].localeCompare(b[0]);
    });
    return entries;
  }, [pending]);

  return (
    <div className="space-y-6">
      <div className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 p-6 ai-glow">
        <div className="flex items-center gap-2 mb-2">
          <Compass size={16} className="text-emerald-600" />
          <h2 className="font-heading text-lg font-bold dark:text-gray-100">Discovery</h2>
          {planName && (
            <span className="text-[10px] font-mono uppercase tracking-wider text-emerald-600 dark:text-emerald-400 bg-blue-50 dark:bg-blue-950 border border-blue-200 dark:border-blue-800 px-1.5 py-0.5">
              plan: {planName}
            </span>
          )}
        </div>
        <p className="text-sm text-gray-600 dark:text-gray-300 dark:text-gray-300 mb-4">
          AI explores your URL and the {planName ? `"${planName}"` : "active"} plan to suggest new test
          modules, groups & cases. Optionally pick an environment to scope discovery.
        </p>

        {/* Environment picker */}
        {envs.length > 1 && (
          <div className="mb-3">
            <Label>Target environment</Label>
            <Select value={envId || "_none"} onValueChange={(v) => setEnvId(v === "_none" ? "" : v)}>
              <SelectTrigger className="w-full">
                <SelectValue placeholder="Default (project URL/auth)" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="_none">Default (project URL/auth)</SelectItem>
                {envs.map((env) => (
                  <SelectItem key={env.id} value={env.id}>{env.name}</SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
        )}

        <Textarea
          rows={3}
          value={extra}
          onChange={(e) => setExtra(e.target.value)}
          placeholder="Optional: paste new feature spec, PRD excerpts, recent changes..."
          data-testid="discovery-context-input"
        />
        <div className="mt-3 flex justify-end">
          <Button
            onClick={run}
            disabled={running}
            className="bg-emerald-600 hover:bg-emerald-700"
            data-testid="run-discovery-btn"
          >
            {running ? (
              <Loader2 size={14} className="mr-2 animate-spin" />
            ) : (
              <Sparkles size={14} className="mr-2" />
            )}
            {running ? "Discovering..." : "Run discovery"}
          </Button>
        </div>
      </div>

      <DiscoveryProgress
        key={runId}
        projectId={projectId}
        active={running}
        onRetry={run}
        onFinished={() => {
          load();
          setTimeout(() => setRunning(false), 3000);
        }}
      />

      <div>
        <div className="flex items-center gap-3 mb-2">
          <div className="text-[10px] uppercase tracking-[0.25em] text-gray-500 dark:text-gray-400">
            Pending suggestions ({pending.length})
          </div>
          {groupedPending.length > 1 && (
            <>
              <span className="text-gray-300 dark:text-gray-600 dark:text-gray-300 dark:text-gray-600 dark:text-gray-300">·</span>
              <button
                onClick={() => setAllGroups(false)}
                className="text-[10px] uppercase tracking-wider text-emerald-600 hover:underline"
                data-testid="discovery-expand-all"
              >
                Expand all
              </button>
              <button
                onClick={() => setAllGroups(true)}
                className="text-[10px] uppercase tracking-wider text-emerald-600 hover:underline"
                data-testid="discovery-collapse-all"
              >
                Collapse all
              </button>
            </>
          )}
        </div>
        {pending.length === 0 && (
          <div className="border border-dashed border-gray-300 dark:border-gray-700 p-8 text-center text-sm text-gray-400 dark:text-gray-500 font-mono">
            No pending suggestions. Run discovery to explore.
          </div>
        )}
        {groupedPending.map(([group, rows]) => {
          const collapsed = collapsedGroups[group];
          return (
            <div
              key={group}
              className="mb-4"
              data-testid={`discovery-group-${group}`}
            >
              <button
                onClick={() => toggleGroup(group)}
                className="w-full flex items-center gap-2 mb-2 border-b border-gray-200 dark:border-gray-700 pb-1 hover:bg-gray-50 dark:hover:bg-gray-800 dark:hover:bg-gray-800 transition-colors text-left"
                data-testid={`discovery-group-toggle-${group}`}
              >
                {collapsed ? (
                  <ChevronRight size={14} className="text-gray-500 dark:text-gray-400" />
                ) : (
                  <ChevronDown size={14} className="text-gray-500 dark:text-gray-400" />
                )}
                <span className="font-heading text-sm font-bold">{group}</span>
                <span className="text-[10px] font-mono uppercase tracking-wider text-gray-500 dark:text-gray-400">
                  {rows.length} suggestion{rows.length === 1 ? "" : "s"}
                </span>
              </button>
              {!collapsed && (
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  {rows.map((d) => (
                    <div
                      key={d.id}
                      className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 p-4 ai-glow"
                      data-testid={`discovery-${d.id}`}
                    >
                      <div className="flex items-start justify-between gap-2 mb-2">
                        <div className="text-[10px] font-mono uppercase tracking-wider text-emerald-600">
                          {d.type} · {d.priority}
                        </div>
                        <div className="flex gap-1">
                          <button
                            onClick={() => accept(d)}
                            className="p-1 hover:bg-emerald-50 text-emerald-600 border border-emerald-200"
                            data-testid={`accept-discovery-${d.id}`}
                            aria-label="Accept"
                          >
                            <Check size={14} />
                          </button>
                          <button
                            onClick={() => reject(d)}
                            className="p-1 hover:bg-red-50 text-red-600 border border-red-200"
                            data-testid={`reject-discovery-${d.id}`}
                            aria-label="Reject"
                          >
                            <X size={14} />
                          </button>
                        </div>
                      </div>
                      <div className="font-heading font-bold text-base">
                        {d.name}
                      </div>
                      {d.group_name && (
                        <div className="text-[10px] font-mono text-gray-500 uppercase tracking-wider">
                          {d.group_name}
                        </div>
                      )}
                      <p className="text-xs text-gray-600 dark:text-gray-300 mt-2">
                        {d.rationale}
                      </p>
                      {(d.steps || []).length > 0 && (
                        <div className="mt-2 pt-2 border-t border-gray-100 dark:border-gray-800">
                          <div className="text-[10px] font-mono uppercase text-gray-400">
                            Steps preview
                          </div>
                          <ol className="mt-1 list-decimal list-inside space-y-0.5">
                            {(d.steps || []).slice(0, 4).map((s, i) => (
                              <li
                                key={i}
                                className="text-[11px] font-mono text-gray-600 dark:text-gray-300 dark:text-gray-600 dark:text-gray-300"
                              >
                                <span className="text-emerald-600">
                                  {s.action}
                                </span>{" "}
                                {s.description ||
                                  s.url ||
                                  s.selector ||
                                  s.text ||
                                  ""}
                              </li>
                            ))}
                          </ol>
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          );
        })}
      </div>

      {past.length > 0 && (
        <div>
          <div className="text-[10px] uppercase tracking-[0.25em] text-gray-500 mb-2">
            History
          </div>
          <div className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 grid-borders">
            {past.map((d) => (
              <div
                key={d.id}
                className="px-4 py-2 flex items-center justify-between text-sm"
              >
                <div className="truncate">
                  <span className="text-xs font-mono text-gray-400 mr-2">
                    {d.type}
                  </span>
                  {d.name}
                </div>
                <span
                  className={`text-[10px] font-mono uppercase ${
                    d.status === "accepted"
                      ? "text-emerald-600"
                      : "text-red-500"
                  }`}
                >
                  {d.status}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
};
