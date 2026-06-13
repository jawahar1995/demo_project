import React from "react";

// Greenlight wordmark + icon — a glowing green "GO" bulb with a check mark
// inside. Inherits currentColor so containers can recolor the bulb.
export const GreenlightLogo = ({ size = 20, className = "" }) => (
  <svg
    viewBox="0 0 24 24"
    width={size}
    height={size}
    className={className}
    fill="none"
    aria-label="Greenlight"
  >
    {/* Rounded bulb — fills nearly the full square so it reads well at small sizes */}
    <circle cx="12" cy="12" r="10" fill="currentColor" />
    {/* Check mark */}
    <path
      d="M7.5 12.5l3 3 6.5-7"
      stroke="#ffffff"
      strokeWidth="2.4"
      strokeLinecap="round"
      strokeLinejoin="round"
      fill="none"
    />
  </svg>
);

export const GreenlightWordmark = ({ subtitle = "AI QA PLATFORM", compact = false }) => {
  const boxSize = compact ? 38 : 42;
  const iconSize = compact ? 28 : 32;
  return (
    <div className="flex items-center gap-3">
      <div
        className="flex items-center justify-center bg-emerald-600 text-emerald-50 shadow-sm rounded-sm"
        style={{ width: boxSize, height: boxSize }}
      >
        <GreenlightLogo size={iconSize} />
      </div>
      <div>
        <div className="font-sans text-lg font-black tracking-tight leading-none">
          <span className="dark:hidden text-gray-950">
            GREEN<span className="text-emerald-600">LIGHT</span>
          </span>
          <span className="hidden dark:inline-flex items-baseline">
            <span className="text-slate-50">GREEN</span>
            <span className="text-emerald-500">LIGHT</span>
          </span>
        </div>
        {subtitle && (
          <div className="text-[10px] uppercase tracking-[0.25em] text-gray-500 dark:text-slate-300 mt-1">
            {subtitle}
          </div>
        )}
      </div>
    </div>
  );
};
