import React, { useState } from "react";
import { Button } from "./ui/button";
import { Checkbox } from "./ui/checkbox";
import { toast } from "sonner";
import { formatApiErrorDetail } from "../lib/utils";
import {
  Sparkles,
  Wand2,
  ChevronRight,
  ChevronDown,
  ArrowRight,
  Loader2,
} from "lucide-react";
import { api } from "../lib/api";

const CONF_PILL = {
  high: "bg-emerald-100 text-emerald-800 border-emerald-300",
  medium: "bg-amber-100 text-amber-800 border-amber-300",
  low: "bg-gray-100 text-gray-700 dark:text-gray-200 border-gray-300 dark:border-gray-600",
};

const VIA_LABEL = {
  heuristic: "Heuristic",
  ai: "AI",
  "ai+heuristic": "AI + Heuristic",
};

// Plan-tab affordance: a click runs the AI-assisted capture-suggestor
// which proposes places where one case can `capture` a runtime value
// (id, token, code) for a downstream case via {{shared.<name>}}. Each
// suggestion can be applied individually or in bulk.
export function CaptureSuggestor({ planId, onApplied }) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [applying, setApplying] = useState(false);
  const [data, setData] = useState(null);
  const [picks, setPicks] = useState({}); // id -> bool
  const [expanded, setExpanded] = useState({}); // id -> bool

  const run = async () => {
    setBusy(true);
    try {
      const d = await api.suggestCaptures(planId, true);
      setData(d);
      // Default-pick high-confidence suggestions.
      const init = {};
      (d.suggestions || []).forEach((s) => {
        init[s.id] = (s.confidence || "low") === "high";
      });
      setPicks(init);
      if ((d.suggestions || []).length === 0) {
        toast.success("No capture opportunities found — your plan is well-linked!");
        setOpen(false);
      } else {
        setOpen(true);
      }
    } catch (e) {
      toast.error(formatApiErrorDetail(e?.response?.data?.detail) || "Could not analyse plan");
    } finally {
      setBusy(false);
    }
  };

  const apply = async () => {
    if (!data?.suggestions) return;
    const chosen = data.suggestions.filter((s) => picks[s.id]);
    if (chosen.length === 0) {
      toast.info("Pick at least one suggestion to apply.");
      return;
    }
    setApplying(true);
    try {
      const res = await api.applyCaptureSuggestions(planId, chosen);
      toast.success(`Applied ${res.applied} capture suggestion(s).`);
      setOpen(false);
      setData(null);
      onApplied?.();
    } catch (e) {
      toast.error(formatApiErrorDetail(e?.response?.data?.detail) || "Apply failed");
    } finally {
      setApplying(false);
    }
  };

  if (!planId) return null;

  return (
    <div className="mb-4" data-testid="capture-suggestor">
      <Button
        size="sm"
        variant="outline"
        onClick={run}
        disabled={busy}
        className="gap-1.5 border-emerald-300 text-emerald-800 hover:bg-emerald-50"
        data-testid="capture-suggest-btn"
      >
        {busy ? (
          <Loader2 size={13} className="animate-spin" />
        ) : (
          <Sparkles size={13} />
        )}
        {busy ? "Analysing plan…" : "Suggest captures (AI)"}
      </Button>
      {data && open && (
        <div
          className="mt-3 border border-emerald-300 bg-emerald-50/40 p-4"
          data-testid="capture-suggestor-results"
        >
          <div className="flex items-start justify-between gap-3 mb-3">
            <div>
              <div className="flex items-center gap-2">
                <Sparkles size={14} className="text-emerald-700" />
                <h3 className="font-heading text-sm font-bold text-emerald-900">
                  Capture opportunities · {data.count}
                </h3>
                <span className="text-[10px] font-mono uppercase tracking-wider text-emerald-700/70">
                  via {VIA_LABEL[data.via] || data.via}
                </span>
              </div>
              <p className="text-[12px] text-emerald-900/80 mt-1">
                Each suggestion proposes a `capture` step on the producer case
                and rewrites a hardcoded value on the consumer to{" "}
                <code className="bg-white border border-emerald-200 px-1 py-0.5 text-[11px]">
                  {`{{shared.<name>}}`}
                </code>
                . Pick the ones you want and click Apply — your plan gets
                edited in place, no manual JSON wrangling.
              </p>
            </div>
            <button
              onClick={() => setOpen(false)}
              className="text-[11px] font-mono text-emerald-700 hover:text-emerald-900 shrink-0"
              data-testid="capture-suggestor-close"
            >
              ✕ Close
            </button>
          </div>
          <div className="space-y-2">
            {(data.suggestions || []).map((s) => {
              const isOpen = !!expanded[s.id];
              return (
                <div
                  key={s.id}
                  className="bg-white border border-emerald-200"
                  data-testid={`capture-suggestion-${s.id}`}
                >
                  <div className="flex items-start gap-2 px-3 py-2">
                    <Checkbox
                      checked={!!picks[s.id]}
                      onCheckedChange={(v) =>
                        setPicks((p) => ({ ...p, [s.id]: !!v }))
                      }
                      className="mt-1"
                      data-testid={`capture-suggestion-pick-${s.id}`}
                    />
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2 flex-wrap">
                        <span className="text-[11px] font-mono text-gray-700 truncate">
                          {s.producer_case_name || s.producer_case_id}
                        </span>
                        <ArrowRight size={11} className="text-gray-400 shrink-0" />
                        <span className="text-[11px] font-mono text-gray-700 truncate">
                          {s.consumer_case_name || s.consumer_case_id}
                        </span>
                        <span
                          className={`px-1.5 py-0.5 text-[10px] font-mono uppercase border ${
                            CONF_PILL[s.confidence] || CONF_PILL.low
                          }`}
                        >
                          {s.confidence || "low"}
                        </span>
                        <span className="px-1.5 py-0.5 text-[10px] font-mono uppercase border bg-gray-50 border-gray-300 text-gray-700 dark:text-gray-200">
                          {s.source}
                        </span>
                        {s.via && (
                          <span className="text-[10px] font-mono text-emerald-700/80">
                            {VIA_LABEL[s.via] || s.via}
                          </span>
                        )}
                      </div>
                      <div className="mt-1 flex items-center gap-1 text-[12px]">
                        <span className="text-gray-500 font-mono">capture</span>
                        <code className="bg-gray-100 px-1 py-0.5 text-[11px] font-mono text-emerald-800">
                          shared.{s.var_name}
                        </code>
                      </div>
                      <p className="text-[11px] text-gray-600 dark:text-gray-300 mt-1 leading-snug">
                        {s.rationale}
                      </p>
                      <button
                        onClick={() =>
                          setExpanded((e) => ({ ...e, [s.id]: !isOpen }))
                        }
                        className="mt-1.5 text-[11px] font-mono text-emerald-700 hover:text-emerald-900 inline-flex items-center gap-1"
                        data-testid={`capture-suggestion-toggle-${s.id}`}
                      >
                        {isOpen ? <ChevronDown size={11} /> : <ChevronRight size={11} />}
                        {isOpen ? "Hide diff" : "Preview rewrite"}
                      </button>
                      {isOpen && s.consumer_replacement && (
                        <div className="mt-2 border border-gray-200 dark:border-gray-700 bg-gray-50 p-2 space-y-1">
                          <div className="text-[10px] font-mono uppercase tracking-wider text-gray-500 dark:text-gray-400">
                            Consumer step #{(s.consumer_replacement.step_index ?? 0) + 1} ·{" "}
                            {s.consumer_replacement.field}
                          </div>
                          <div className="font-mono text-[11px] text-red-700 break-all">
                            − {s.consumer_replacement.from}
                          </div>
                          <div className="font-mono text-[11px] text-emerald-700 break-all">
                            + {s.consumer_replacement.to}
                          </div>
                        </div>
                      )}
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
          <div className="mt-3 flex items-center justify-between">
            <div className="text-[11px] font-mono text-gray-600 dark:text-gray-300">
              {Object.values(picks).filter(Boolean).length} of {(data.suggestions || []).length} selected
            </div>
            <div className="flex items-center gap-2">
              <Button
                size="sm"
                variant="ghost"
                onClick={() => {
                  const all = {};
                  (data.suggestions || []).forEach((s) => (all[s.id] = true));
                  setPicks(all);
                }}
                className="text-[12px]"
                data-testid="capture-suggest-select-all"
              >
                Select all
              </Button>
              <Button
                size="sm"
                onClick={apply}
                disabled={applying}
                className="bg-emerald-700 hover:bg-emerald-800 text-white gap-1.5"
                data-testid="capture-suggest-apply-btn"
              >
                <Wand2 size={13} />
                {applying ? "Applying…" : "Apply selected"}
              </Button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
