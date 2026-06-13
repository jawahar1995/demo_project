/** Canonical URLs and copy for the static demo stub (Wave 1.7). */

export const DEMO_STUB_CREDENTIALS = {
  username: "demo",
  password: "demo-secret",
};

export const DEMO_STUB_DEFAULT_DESCRIPTION =
  "Sign in with demo / demo-secret, open Settings, click Create invoice, and confirm the status message updates.";

export function getDemoStubLoginUrl() {
  if (typeof window !== "undefined" && window.location?.origin) {
    return `${window.location.origin}/demo-stub/login.html`;
  }
  return "/demo-stub/login.html";
}

export function getDemoStubAppUrl() {
  if (typeof window !== "undefined" && window.location?.origin) {
    return `${window.location.origin}/demo-stub/app.html`;
  }
  return "/demo-stub/app.html";
}

/** Wizard entry with demo URL prefilled and project bootstrap. */
export function getDemoWizardPath() {
  return "/onboarding?demo=1";
}

export function isDemoStubUrl(url) {
  if (!url || typeof url !== "string") return false;
  try {
    const base =
      typeof window !== "undefined" && window.location?.origin
        ? window.location.origin
        : "http://localhost";
    const u = new URL(url.trim(), base);
    return u.pathname.includes("/demo-stub");
  } catch {
    return url.includes("/demo-stub");
  }
}