import React, { useEffect, useState, useCallback } from "react";
import { api } from "../lib/api";
import { formatApiErrorDetail } from "../lib/utils";
import { Button } from "./ui/button";
import { toast } from "sonner";
import {
  CheckCircle2,
  AlertTriangle,
  XCircle,
  Wand2,
  RefreshCw,
  ChevronDown,
  ChevronRight,
} from "lucide-react";

// Plan linkage health card — shows the lint report for a plan and offers
// a one-click auto-fix that rewrites hardcoded test emails/passwords to
// shared_vars references, declares missing vars, and wires depends_on
// edges for sign-in → sign-up + post-auth → sign-in.
//
// Phase D polish (v1.42): added `alwaysRender` so the parent (PlanCanvas
// header pill) can FORCE the card to render — including a healthy
// "no issues found" empty state — instead of returning null. This is
// what fixes the "click on Plan health pill does nothing" bug for
// projects whose plan is already clean.
export function PlanLinkageHealth({ planId, onFixed, alwaysRender = false }) {
  const [report, setReport] = useState(null);
  const [loading, setLoading] = useState(true);
  const [fixing, setFixing] = useState(false);
  const [expanded, setExpanded] = useState(false);

  const fetchReport = useCallback(async () => {
    if (!planId) return;
    setLoading(true);
    try {
      const r = await api.lintPlan(planId);
      setReport(r);
    } catch (e) {
      // noop — if the lint endpoint fails, we just don't render
    } finally {
      setLoading(false);
    }
  }, [planId]);

  useEffect(() => {
    fetchReport();
  }, [fetchReport]);

  const runAutoFix = async () => {
    setFixing(true);
    try {
      const res = await api.autoFixPlan(planId);
      const diff = res.diff || {};
      const parts = [];
      if (diff.rewrote_emails) parts.push(`${diff.rewrote_emails} email(s)`);
      if (diff.rewrote_passwords) parts.push(`${diff.rewrote_passwords} password(s)`);
      if ((diff.declared_shared_vars || []).length) {
        parts.push(`${diff.declared_shared_vars.length} shared var(s)`);
      }
      toast.success(
        parts.length
          ? `Fixed ${parts.join(" · ")}. Plan health: ${res.lint.score}/100.`
          : `Plan was already healthy. Score: ${res.lint.score}/100.`,
      );
      setReport(res.lint);
      onFixed?.();
    } catch (e) {
      toast.error(formatApiErrorDetail(e?.response?.data?.detail) || "Auto-fix failed.");
    } finally {
      setFixing(false);
    }
  };

  if (!planId || loading || !report) {
    if (alwaysRender) {
      return (
        <div
          className="border border-emerald-200 bg-emerald-50/50 p-4 text-sm text-emerald-800"
          data-testid="plan-linkage-health-loading"
        >
          {loading ? "Scanning plan…" : "No plan to lint yet."}
        </div>
      );
    }
    return null;
  }

  const { verdict, score } = report;
  // Zero-noise default: hide on healthy plans UNLESS the parent forced
  // us to render (e.g. user clicked the Plan-health pill explicitly).
  if (verdict === "healthy" && score >= 100 && !alwaysRender) return null;

  // Healthy + alwaysRender → show a happy empty state instead of null.
  if (verdict === "healthy" && score >= 100) {
    return (
      <div
        className="border border-emerald-200 bg-emerald-50 text-emerald-900 p-4"
        data-testid="plan-linkage-health-clean"
      >
        <div className="flex items-start gap-3">
          <CheckCircle2 size={18} className="text-emerald-700 mt-0.5 shrink-0" />
          <div className="flex-1 min-w-0">
            <div className="font-semibold">
              Plan linkage health: {score}/100 — no issues detected
            </div>
            <p className="text-[12px] mt-1 opacity-80">
              Every case references shared variables instead of hardcoded
              test data, and dependent cases are wired correctly. Re-run
              this scan after editing the plan.
            </p>
            <div className="mt-3">
              <Button
                size="sm"
                variant="outline"
                onClick={fetchReport}
                disabled={loading}
                data-testid="plan-lint-refresh-btn"
                className="gap-1"
              >
                <RefreshCw size={12} />
                Re-scan
              </Button>
            </div>
          </div>
        </div>
      </div>
    );
  }

  const issueCount =
    (report.hardcoded_emails?.length || 0)
    + (report.hardcoded_passwords?.length || 0)
    + (report.dangling_shared_refs?.length || 0)
    + (report.signin_without_signup_dep?.length || 0)
    + (report.post_auth_without_signin_dep?.length || 0)
    + (report.weak_assertion_cases?.length || 0)
    + (report.single_assertion_cases?.length || 0)
    + (report.unverified_shared_consumption?.length || 0);

  const tone =
    verdict === "broken"
      ? { bg: "bg-red-50", border: "border-red-300", text: "text-red-900", icon: XCircle, iconClass: "text-red-700" }
      : { bg: "bg-amber-50", border: "border-amber-300", text: "text-amber-900", icon: AlertTriangle, iconClass: "text-amber-700" };
  const Icon = tone.icon;

  return (
    <div
      className={`${tone.bg} ${tone.border} ${tone.text} border p-4 mb-4`}
      data-testid="plan-linkage-health"
    >
      <div className="flex items-start gap-3">
        <Icon size={18} className={`${tone.iconClass} mt-0.5 shrink-0`} />
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-3">
            <div className="font-semibold">
              Plan linkage health: {score}/100 · {issueCount} issue
              {issueCount === 1 ? "" : "s"} detected
            </div>
            <button
              onClick={() => setExpanded((v) => !v)}
              className="text-[12px] opacity-70 hover:opacity-100 flex items-center gap-1"
              data-testid="plan-linkage-expand"
            >
              {expanded ? <ChevronDown size={12} /> : <ChevronRight size={12} />}
              {expanded ? "Hide details" : "Show details"}
            </button>
          </div>
          <p className="text-[12px] mt-1 opacity-90">
            Your plan has cross-case linkage issues that will break re-run idempotency
            and auto-skip. Auto-fix rewrites hardcoded test emails/passwords to shared
            vars and wires depends_on so dashboard tests only run after sign-in succeeds.
          </p>

          {expanded && (
            <div className="mt-3 space-y-2 text-[12px]">
              {report.hardcoded_emails?.length > 0 && (
                <Detail
                  icon="✉"
                  label={`${report.hardcoded_emails.length} hardcoded email(s)`}
                  items={report.hardcoded_emails.map((h) => `${h.case_id}: '${h.value}' → ${h.suggestion}`)}
                />
              )}
              {report.hardcoded_passwords?.length > 0 && (
                <Detail
                  icon="🔒"
                  label={`${report.hardcoded_passwords.length} hardcoded password(s)`}
                  items={report.hardcoded_passwords.map((h) => `${h.case_id}: step ${h.step_index} → ${h.suggestion}`)}
                />
              )}
              {report.dangling_shared_refs?.length > 0 && (
                <Detail
                  icon="⚠"
                  label={`${report.dangling_shared_refs.length} dangling {{shared.*}} reference(s)`}
                  items={report.dangling_shared_refs.map((d) => `${d.case_id}: missing ${d.refs.join(", ")}`)}
                />
              )}
              {report.signin_without_signup_dep?.length > 0 && (
                <Detail
                  icon="→"
                  label="Sign-in case(s) without depends_on to sign-up"
                  items={report.signin_without_signup_dep}
                />
              )}
              {report.post_auth_without_signin_dep?.length > 0 && (
                <Detail
                  icon="→"
                  label="Post-auth case(s) without depends_on to sign-in"
                  items={report.post_auth_without_signin_dep}
                />
              )}
              {report.weak_assertion_cases?.length > 0 && (
                <Detail
                  icon="⚠"
                  label={`${report.weak_assertion_cases.length} case(s) with weak assertions (URL-only — no text verification)`}
                  items={report.weak_assertion_cases.map((c) => `${c.name}: ${c.issue}`)}
                />
              )}
              {report.single_assertion_cases?.length > 0 && (
                <Detail
                  icon="⚠"
                  label={`${report.single_assertion_cases.length} case(s) with too few assertions (${'>'}3 actions but ≤1 assertion)`}
                  items={report.single_assertion_cases.map((c) => `${c.name}: ${c.issue}`)}
                />
              )}
              {report.unverified_shared_consumption?.length > 0 && (
                <Detail
                  icon="❌"
                  label={`${report.unverified_shared_consumption.length} case(s) that consume shared vars but never assert them`}
                  items={report.unverified_shared_consumption.map((c) => `${c.name}: ${c.issue}`)}
                />
              )}
            </div>
          )}

          <div className="mt-3 flex items-center gap-2">
            <Button
              size="sm"
              onClick={runAutoFix}
              disabled={fixing}
              className={
                verdict === "broken"
                  ? "bg-red-700 hover:bg-red-800 text-white gap-1.5"
                  : "bg-amber-700 hover:bg-amber-800 text-white gap-1.5"
              }
              data-testid="plan-autofix-btn"
            >
              <Wand2 size={14} />
              {fixing ? "Auto-fixing…" : "Auto-fix linkage"}
            </Button>
            <Button
              size="sm"
              variant="outline"
              onClick={fetchReport}
              disabled={loading || fixing}
              data-testid="plan-lint-refresh-btn"
              className="gap-1"
            >
              <RefreshCw size={12} />
              Re-scan
            </Button>
            {verdict === "healthy" && score >= 90 && (
              <span className="inline-flex items-center gap-1 text-[11px] text-emerald-700">
                <CheckCircle2 size={12} /> Near-perfect
              </span>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

function Detail({ icon, label, items }) {
  return (
    <div>
      <div className="font-mono text-[11px] uppercase tracking-wider opacity-80">
        {icon} {label}
      </div>
      <ul className="list-disc pl-5 mt-0.5 font-mono text-[11px] opacity-90 space-y-0.5">
        {items.slice(0, 8).map((i, idx) => (
          <li key={idx}>{i}</li>
        ))}
        {items.length > 8 && <li className="opacity-60">+{items.length - 8} more…</li>}
      </ul>
    </div>
  );
}
