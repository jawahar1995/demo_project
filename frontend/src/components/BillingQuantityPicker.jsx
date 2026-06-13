import React from "react";

/**
 * Seats × projects → billable units for Greenlight PRO checkout / updates.
 */
export default function BillingQuantityPicker({
  seats,
  projects,
  onSeatsChange,
  onProjectsChange,
  maxSeats = 50,
  maxProjects = 50,
  unitPriceLabel = "A$399 / seat / project / month",
  disabled = false,
  idPrefix = "billing",
}) {
  const units = Math.max(1, (Number(seats) || 1) * (Number(projects) || 1));

  return (
    <div
      className="border border-emerald-200 dark:border-emerald-800 bg-white/80 dark:bg-gray-900/50 p-4 space-y-4"
      data-testid="billing-quantity-picker"
    >
      <div className="text-[10px] font-mono uppercase tracking-[0.2em] text-gray-500 dark:text-gray-400">
        Subscription size
      </div>
      <div className="grid sm:grid-cols-2 gap-4">
        <label className="block">
          <span className="text-xs font-medium text-gray-700 dark:text-gray-300">Seats</span>
          <p className="text-[11px] text-gray-500 dark:text-gray-400 mb-1.5">
            People with login access to your Greenlight org
          </p>
          <input
            type="number"
            min={1}
            max={maxSeats}
            disabled={disabled}
            value={seats}
            onChange={(e) => onSeatsChange(Math.max(1, parseInt(e.target.value, 10) || 1))}
            className="w-full border border-gray-300 dark:border-gray-600 bg-white dark:bg-gray-800 px-3 py-2 text-sm font-mono tabular-nums"
            data-testid={`${idPrefix}-seats-input`}
          />
        </label>
        <label className="block">
          <span className="text-xs font-medium text-gray-700 dark:text-gray-300">Projects</span>
          <p className="text-[11px] text-gray-500 dark:text-gray-400 mb-1.5">
            Active commercial projects under test
          </p>
          <input
            type="number"
            min={1}
            max={maxProjects}
            disabled={disabled}
            value={projects}
            onChange={(e) => onProjectsChange(Math.max(1, parseInt(e.target.value, 10) || 1))}
            className="w-full border border-gray-300 dark:border-gray-600 bg-white dark:bg-gray-800 px-3 py-2 text-sm font-mono tabular-nums"
            data-testid={`${idPrefix}-projects-input`}
          />
        </label>
      </div>
      <div className="flex flex-wrap items-baseline justify-between gap-2 pt-2 border-t border-emerald-100 dark:border-emerald-900">
        <div className="text-sm">
          <span className="text-gray-600 dark:text-gray-400">Billable units </span>
          <span className="font-mono font-semibold text-emerald-800 dark:text-emerald-300" data-testid={`${idPrefix}-units`}>
            {seats} × {projects} = {units}
          </span>
        </div>
        <div className="text-xs font-mono text-gray-500 dark:text-gray-400">{unitPriceLabel}</div>
      </div>
    </div>
  );
}