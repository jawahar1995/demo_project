// Tiny GA4 integration. No-ops when REACT_APP_GA4_ID is not set (default),
// so we never hit `gtag is not defined` in dev or on preview deploys.
//
// Usage:
//   import { initAnalytics, track } from "../lib/analytics";
//   initAnalytics();
//   track("cta_click", { location: "hero", variant: "primary" });
//
// Set a real GA4 measurement id in `frontend/.env`:
//   REACT_APP_GA4_ID=G-XXXXXXXXXX

const GA_ID = process.env.REACT_APP_GA4_ID || "";
let loaded = false;

export function hasAnalytics() {
  return !!GA_ID;
}

export function initAnalytics() {
  if (!GA_ID || loaded || typeof window === "undefined") return;
  loaded = true;

  // dataLayer bootstrap
  window.dataLayer = window.dataLayer || [];
  window.gtag = function () {
    window.dataLayer.push(arguments);
  };
  window.gtag("js", new Date());
  window.gtag("config", GA_ID, { send_page_view: true });

  // inject gtag.js script tag
  const s = document.createElement("script");
  s.async = true;
  s.src = `https://www.googletagmanager.com/gtag/js?id=${GA_ID}`;
  document.head.appendChild(s);
}

export function track(event, params = {}) {
  if (typeof window === "undefined") return;
  if (window.gtag) window.gtag("event", event, params);
  else if (process.env.NODE_ENV !== "production") {
    // Safe console noise in dev — helps during local QA of event names.
    // eslint-disable-next-line no-console
    console.debug("[analytics:pending]", event, params);
  }
}

// Phase 8 — registered onboarding event names. These are the only
// growth-loop instrumentation we get from the wizard; treat as the
// primary funnel data source.
//
//   onboarding_started        { variant: "standard" | "demo" }
//   onboarding_step_advanced  { from_step: number, to_step: number, kind?: string }
//   onboarding_skipped        { at_step: number, reason: string }
//   onboarding_completed      { project_id, execution_id }
//   onboarding_aborted        { at_step: number, reason: string }
export const ONBOARDING_EVENT_NAMES = [
  "onboarding_started",
  "onboarding_step_advanced",
  "onboarding_skipped",
  "onboarding_completed",
  "onboarding_aborted",
];


// Emit a virtual page_view on every route change. Call from a wrapper
// that has access to react-router's `useLocation`.
export function trackPageView(path, title) {
  if (!GA_ID || typeof window === "undefined" || !window.gtag) return;
  window.gtag("event", "page_view", {
    page_path: path,
    page_title: title,
    page_location: window.location.href,
  });
}
