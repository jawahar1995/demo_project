import React, { useEffect, useRef, useState, useCallback } from "react";
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "./ui/popover";
import { Button } from "./ui/button";
import { api } from "../lib/api";
import { useNavigate } from "react-router-dom";
import {
  DollarSign,
  AlertTriangle,
  XCircle,
  CheckCircle2,
  ExternalLink,
  Loader2,
} from "lucide-react";

// Top-nav AI-credit health indicator. Mirrors the BrowserStatusPill
// pattern: poll /api/system/credits-status every 5 minutes (cheap — the
// backend caches OpenRouter calls for 60 s anyway), flip colour the
// moment headroom drops below ~$1 or hits zero, and provide a 1-click
// path to recover (top up OpenRouter, switch to fallback, or open
// Settings).
//
// Status mapping:
//   ok                       → 🟢 green pill with $balance
//   low (< $1 remaining)     → 🟡 amber, "Low credits"
//   exhausted (≤ $0)         → 🔴 red, "AI blocked"
//   no_provider              → 🔴 red, "No LLM"
//   unknown (probe failed)   → ⚪ gray
const POLL_MS = 5 * 60 * 1000;

function formatUsd(n) {
  if (n === null || n === undefined) return "—";
  if (Math.abs(n) >= 100) return `$${n.toFixed(0)}`;
  if (Math.abs(n) >= 10) return `$${n.toFixed(1)}`;
  return `$${n.toFixed(2)}`;
}

export function CreditsStatusPill() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const navigate = useNavigate();
  const pollRef = useRef(null);

  const refresh = useCallback(async () => {
    setLoading(true);
    try {
      const r = await api.creditsStatus();
      setData(r);
    } catch (e) {
      // backend down — keep previous state
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refresh();
    pollRef.current = setInterval(refresh, POLL_MS);
    return () => {
      if (pollRef.current) clearInterval(pollRef.current);
    };
  }, [refresh]);

  if (!data) return null;

  const status = data.status;
  const provider = data.provider;
  const hasKey = !!data.has_key;
  const keySource = data.key_source || (hasKey ? "personal" : "none");
  const isPlatformKey = keySource === "platform";
  const balance = data.balance;
  const effective = data.effective ?? balance;
  const lastBudgetErr = data.last_budget_error;

  // -------- Pill chrome ----------------------------------------------
  let cls =
    "hidden md:inline-flex items-center gap-1.5 px-2 py-1 text-[11px] font-mono transition-colors";
  let testid = "credits-pill";
  let icon = <DollarSign size={12} />;
  let label = data.label || "AI";

  if (status === "exhausted" || status === "no_provider") {
    cls +=
      " text-red-700 bg-red-50 border border-red-200 hover:bg-red-100 cursor-pointer";
    icon = <XCircle size={12} />;
    label = status === "no_provider" ? "No LLM" : "AI blocked";
    testid = "credits-pill-blocked";
  } else if (status === "low") {
    cls +=
      " text-amber-700 bg-amber-50 border border-amber-200 hover:bg-amber-100 cursor-pointer";
    icon = <AlertTriangle size={12} />;
    label = `Low · ${formatUsd(effective)}`;
    testid = "credits-pill-low";
  } else if (status === "ok" && isPlatformKey) {
    cls +=
      " text-sky-700 bg-sky-50 border border-sky-200 hover:bg-sky-100 cursor-pointer";
    icon = <CheckCircle2 size={12} />;
    label = `LLM ready · platform`;
    testid = "credits-pill-platform";
  } else if (status === "ok") {
    cls += " text-emerald-700 hover:bg-emerald-50 cursor-pointer";
    icon = <CheckCircle2 size={12} />;
    label = formatUsd(effective);
    testid = "credits-pill-ok";
  } else {
    cls += " text-gray-500 cursor-default";
    icon = loading ? (
      <Loader2 size={12} className="animate-spin" />
    ) : (
      <DollarSign size={12} />
    );
    label = "AI: checking";
    testid = "credits-pill-unknown";
  }

  const trigger = (
    <button className={cls} data-testid={testid} aria-label={`AI credits: ${label}`}>
      {icon}
      <span>{label}</span>
    </button>
  );

  return (
    <Popover>
      <PopoverTrigger asChild>{trigger}</PopoverTrigger>
      <PopoverContent align="end" className="w-80">
        <div className="text-sm">
          <div className="flex items-center gap-2 mb-1">
            <DollarSign size={14} className="text-emerald-600" />
            <div className="font-semibold">AI credits</div>
            <span className="ml-auto text-[10px] font-mono uppercase tracking-wider text-gray-400">
              {provider}
            </span>
          </div>

          {provider === "openrouter" && (
            <div className="mt-2 space-y-1.5 text-[12px]">
              {isPlatformKey && (
                <div
                  className="text-[11px] bg-sky-50 border border-sky-200 text-sky-800 p-2"
                  data-testid="credits-pill-platform-notice"
                >
                  Using the platform-provided OpenRouter key. Add your own key
                  in Settings → OpenRouter for unlimited usage.
                </div>
              )}
              <Row
                label="Balance"
                value={formatUsd(balance)}
                accent={
                  effective !== null && effective <= 0
                    ? "text-red-700"
                    : effective !== null && effective < 1
                      ? "text-amber-700"
                      : "text-emerald-700"
                }
              />
              {data.total_credits !== null && data.total_credits !== undefined && (
                <Row
                  label="Lifetime credits"
                  value={formatUsd(data.total_credits)}
                  muted
                />
              )}
              {data.total_usage !== null && data.total_usage !== undefined && (
                <Row
                  label="Lifetime usage"
                  value={formatUsd(data.total_usage)}
                  muted
                />
              )}
              {data.limit_remaining !== null &&
                data.limit_remaining !== undefined && (
                  <Row
                    label="Key limit remaining"
                    value={formatUsd(data.limit_remaining)}
                    muted
                  />
                )}
              {data.error && (
                <div className="font-mono text-[10px] bg-red-50 border border-red-200 p-2 mt-2">
                  {data.error}
                </div>
              )}
              <p className="text-[11px] text-gray-500 mt-2">
                When this runs out, AI features stop until you top up at
                openrouter.ai/credits.
              </p>
            </div>
          )}

          {provider === "none" && (
            <div className="mt-2 text-[12px] text-red-800">
              No LLM is configured. AI discovery, plan generation, and
              self-heal will all fail until you add an OpenRouter API key in
              Settings.
            </div>
          )}

          <div className="mt-3 flex items-center gap-2 flex-wrap">
            <Button
              size="sm"
              variant="outline"
              onClick={() => navigate("/settings?section=ai")}
              data-testid="credits-pill-settings-btn"
            >
              Open Settings
            </Button>
            {provider === "openrouter" && (
              <Button
                size="sm"
                variant="outline"
                onClick={() =>
                  window.open("https://openrouter.ai/credits", "_blank", "noreferrer")
                }
                className="gap-1"
                data-testid="credits-pill-topup-btn"
              >
                Top up <ExternalLink size={11} />
              </Button>
            )}
            <Button
              size="sm"
              variant="ghost"
              onClick={refresh}
              disabled={loading}
              data-testid="credits-pill-refresh-btn"
            >
              {loading ? "Refreshing…" : "Refresh"}
            </Button>
          </div>
        </div>
      </PopoverContent>
    </Popover>
  );
}

function Row({ label, value, accent, muted }) {
  return (
    <div className="flex items-baseline justify-between gap-3">
      <span
        className={`text-[11px] uppercase tracking-wider ${
          muted ? "text-gray-400" : "text-gray-500 dark:text-gray-400"
        }`}
      >
        {label}
      </span>
      <span
        className={`font-mono ${accent || (muted ? "text-gray-600 dark:text-gray-300" : "text-gray-900")}`}
      >
        {value}
      </span>
    </div>
  );
}
