import React from "react";
import { AlertTriangle, CheckCircle2 } from "lucide-react";

const IMPACT_ORDER = { critical: 0, serious: 1, moderate: 2, minor: 3 };

function wcagRef(v) {
  if (v.wcag) return v.wcag;
  const help = (v.help || "").toLowerCase();
  if (help.includes("accessible name")) return "WCAG 2.4.6 / 4.1.2";
  if (help.includes("heading")) return "WCAG 1.3.1 / 2.4.6";
  if (help.includes("contrast")) return "WCAG 1.4.3 (heuristic)";
  return "WCAG 2.1 (best practice)";
}

/**
 * Accessibility audit results from assert_accessibility steps.
 */
export default function AccessibilityAuditPanel({ audit, compact = false }) {
  if (!audit) return null;
  const violations = [...(audit.violations || [])].sort(
    (a, b) =>
      (IMPACT_ORDER[a.impact] ?? 9) - (IMPACT_ORDER[b.impact] ?? 9),
  );
  const failed = audit.ok === false;

  return (
    <div
      className={
        "mt-2 border px-3 py-3 text-[12px] " +
        (failed
          ? "border-violet-300 bg-violet-50 text-violet-950 dark:border-violet-700 dark:bg-violet-950/40"
          : "border-emerald-200 bg-emerald-50 text-emerald-900")
      }
      data-testid="accessibility-audit-panel"
    >
      <div className="flex items-center gap-1.5 font-mono text-[10px] uppercase tracking-wider opacity-80 mb-1">
        {failed ? <AlertTriangle size={12} /> : <CheckCircle2 size={12} />}
        Accessibility audit
        {audit.violation_count != null && (
          <span className="normal-case">
            ({audit.violation_count} violation
            {audit.violation_count === 1 ? "" : "s"})
          </span>
        )}
      </div>
      <p className="mb-2">{audit.message}</p>
      {violations.length > 0 && (
        <ul
          className={
            compact
              ? "space-y-1.5 max-h-36 overflow-auto"
              : "space-y-2 max-h-64 overflow-auto"
          }
        >
          {violations.slice(0, compact ? 5 : 25).map((v, i) => (
            <li
              key={i}
              className="border border-violet-200/80 dark:border-violet-800 bg-white/60 dark:bg-gray-900/40 px-2 py-1.5 rounded-sm"
            >
              <div className="flex flex-wrap items-center gap-2 text-[10px] uppercase tracking-wider">
                <span className="font-semibold text-violet-800 dark:text-violet-200">
                  {v.impact || "minor"}
                </span>
                <span className="opacity-70 normal-case">{wcagRef(v)}</span>
              </div>
              <div className="mt-0.5">{v.help || "Violation"}</div>
              {(v.selector || v.element) && (
                <code className="block mt-1 text-[10px] font-mono opacity-80 truncate">
                  {v.selector || v.element}
                  {v.text ? ` · "${String(v.text).slice(0, 60)}"` : ""}
                </code>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}