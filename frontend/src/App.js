import React, { Suspense, lazy, useEffect } from "react";
import "@/App.css";
import { BrowserRouter, Routes, Route, Navigate, useLocation } from "react-router-dom";
import { Toaster } from "sonner";
import { AuthProvider } from "@/lib/AuthContext";
import { OrgProvider } from "@/lib/OrgContext";
import { ProtectedRoute } from "@/lib/ProtectedRoute";
import { initAnalytics, trackPageView } from "@/lib/analytics";

/* W2-4 — route-level code splitting. Every page (and the two shells)
   loads as its own chunk on demand, so a visitor landing on / or /login
   doesn't download recharts, the project workspace, or the support
   console. Entry bundle target: <250 KB gzipped. */

// A failed chunk fetch usually means a deploy replaced the hashed
// files under this session's feet. One automatic reload fixes it;
// the sessionStorage guard stops a reload loop if it doesn't.
const lazyRetry = (loader) =>
  lazy(() =>
    loader()
      .then((mod) => {
        // Audit B5: a successful chunk load means any earlier deploy
        // mismatch is resolved — re-arm the one-shot reload guard so the
        // NEXT deploy during this tab session also auto-reloads instead
        // of throwing the chunk error at the user.
        sessionStorage.removeItem("gl-chunk-reload");
        return mod;
      })
      .catch((err) => {
        const key = "gl-chunk-reload";
        if (!sessionStorage.getItem(key)) {
          sessionStorage.setItem(key, "1");
          window.location.reload();
          return new Promise(() => {}); // reload is in flight — never resolves
        }
        throw err;
      })
  );
const lazyNamed = (loader, name) =>
  lazyRetry(() => loader().then((m) => ({ default: m[name] })));

const AppLayout = lazyRetry(() => import("@/components/AppLayout"));
const DocsShell = lazyRetry(() => import("@/components/DocsShell"));
const Dashboard = lazyRetry(() => import("@/pages/Dashboard"));
const Projects = lazyRetry(() => import("@/pages/Projects"));
const ProjectDetail = lazyRetry(() => import("@/pages/ProjectDetail"));
const ExecutionDetail = lazyRetry(() => import("@/pages/ExecutionDetail"));
const Settings = lazyRetry(() => import("@/pages/Settings"));
const CicdApi = lazyRetry(() => import("@/pages/CicdApi"));
const Changelog = lazyRetry(() => import("@/pages/Changelog"));
const Architecture = lazyRetry(() => import("@/pages/Architecture"));
const Login = lazyRetry(() => import("@/pages/Login"));
const Landing = lazyRetry(() => import("@/pages/Landing"));
const Pricing = lazyRetry(() => import("@/pages/Pricing"));
const Billing = lazyRetry(() => import("@/pages/Billing"));
const Demo = lazyRetry(() => import("@/pages/Demo"));
const ExtensionAuth = lazyRetry(() => import("@/pages/ExtensionAuth"));
const Privacy = lazyRetry(() => import("@/pages/Privacy"));
const OnboardingWizard = lazyRetry(() => import("@/pages/OnboardingWizard"));
const AcceptInvite = lazyRetry(() => import("@/pages/AcceptInvite"));
const VerifyEmail = lazyRetry(() => import("@/pages/VerifyEmail"));
const ForgotPassword = lazyNamed(() => import("@/pages/ForgotPassword"), "ForgotPassword");
const ResetPassword = lazyNamed(() => import("@/pages/ForgotPassword"), "ResetPassword");

function ApiHealthProbe() {
  const [body, setBody] = React.useState({ status: "loading" });

  useEffect(() => {
    let cancelled = false;
    const backend =
      (process.env.REACT_APP_BACKEND_URL || "").replace(/\/+$/, "") ||
      window.location.origin;
    fetch(`${backend}/api/health`, { credentials: "include" })
      .then((r) => r.json())
      .then((data) => {
        if (!cancelled) setBody(data);
      })
      .catch((e) => {
        if (!cancelled) {
          setBody({ status: "error", error: e?.message || "health check failed" });
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <pre
      style={{
        margin: 0,
        padding: 16,
        minHeight: "100vh",
        background: "#fff",
        color: "#111827",
        fontFamily: "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace",
        fontSize: 14,
        whiteSpace: "pre-wrap",
      }}
    >
      {JSON.stringify(body, null, 2)}
    </pre>
  );
}

function resolveBackendUrl() {
  return (
    (process.env.REACT_APP_BACKEND_URL || "").replace(/\/+$/, "") ||
    window.location.origin
  );
}

function ApiDocsProxy() {
  const location = useLocation();
  const backend = resolveBackendUrl();
  const [error, setError] = React.useState("");

  useEffect(() => {
    let cancelled = false;
    const cssHref = "https://cdn.jsdelivr.net/npm/swagger-ui-dist@5/swagger-ui.css";
    const scriptSrc = "https://cdn.jsdelivr.net/npm/swagger-ui-dist@5/swagger-ui-bundle.js";

    if (!document.querySelector(`link[href="${cssHref}"]`)) {
      const link = document.createElement("link");
      link.rel = "stylesheet";
      link.href = cssHref;
      document.head.appendChild(link);
    }

    function loadSwaggerScript() {
      if (window.SwaggerUIBundle) return Promise.resolve();
      const existing = document.querySelector(`script[src="${scriptSrc}"]`);
      if (existing) {
        return new Promise((resolve, reject) => {
          existing.addEventListener("load", resolve, { once: true });
          existing.addEventListener("error", reject, { once: true });
        });
      }
      return new Promise((resolve, reject) => {
        const script = document.createElement("script");
        script.src = scriptSrc;
        script.async = true;
        script.onload = resolve;
        script.onerror = reject;
        document.body.appendChild(script);
      });
    }

    setError("");
    loadSwaggerScript()
      .then(() => {
        if (cancelled) return;
        if (!window.SwaggerUIBundle) {
          throw new Error("Swagger UI failed to initialize");
        }
        const root = document.getElementById("swagger-ui");
        if (root) root.innerHTML = "";
        window.SwaggerUIBundle({
          url: `${backend}/api/openapi.json`,
          dom_id: "#swagger-ui",
          deepLinking: true,
          persistAuthorization: true,
          presets: [window.SwaggerUIBundle.presets.apis],
        });
      })
      .catch((e) => {
        if (!cancelled) setError(e?.message || "Could not load Swagger UI");
      });

    return () => {
      cancelled = true;
    };
  }, [backend, location.hash]);

  return (
    <div style={{ minHeight: "100vh", background: "#fafafa" }}>
      {error && (
        <div
          style={{
            padding: 16,
            borderBottom: "1px solid #fecaca",
            background: "#fef2f2",
            color: "#991b1b",
            fontFamily: "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace",
            fontSize: 13,
          }}
        >
          {error}
        </div>
      )}
      <div id="swagger-ui" />
    </div>
  );
}

function ApiOpenApiProxy() {
  const [body, setBody] = React.useState({ status: "loading" });

  useEffect(() => {
    let cancelled = false;
    fetch(`${resolveBackendUrl()}/api/openapi.json`, { credentials: "include" })
      .then((r) => r.json())
      .then((data) => {
        if (!cancelled) setBody(data);
      })
      .catch((e) => {
        if (!cancelled) {
          setBody({ status: "error", error: e?.message || "openapi fetch failed" });
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <pre
      style={{
        margin: 0,
        padding: 16,
        minHeight: "100vh",
        background: "#fff",
        color: "#111827",
        fontFamily: "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace",
        fontSize: 12,
        whiteSpace: "pre-wrap",
      }}
    >
      {JSON.stringify(body, null, 2)}
    </pre>
  );
}

// CustomerService exports its pages by name; all seven share one chunk
// (they're one workspace — splitting further would just add requests).
const _cs = () => import("@/pages/CustomerService");
const CustomerServiceLayout = lazyNamed(_cs, "CustomerServiceLayout");
const FeedbackPage = lazyNamed(_cs, "FeedbackPage");
const TicketsPage = lazyNamed(_cs, "TicketsPage");
const TicketDetailPage = lazyNamed(_cs, "TicketDetailPage");
const ConversationsPage = lazyNamed(_cs, "ConversationsPage");
const HelpPage = lazyNamed(_cs, "HelpPage");
const CustomerServiceNotificationsPage = lazyNamed(_cs, "CustomerServiceNotificationsPage");
const CustomerAnalyticsPage = lazyNamed(_cs, "CustomerAnalyticsPage");

// Fires a virtual GA4 page_view on every route change. No-op when no
// measurement id is configured.
function RoutePageViews() {
  const location = useLocation();
  useEffect(() => {
    trackPageView(location.pathname + location.search, document.title);
  }, [location.pathname, location.search]);
  return null;
}

// SPA scroll management: route changes scroll to top (browsers only do
// this for full page loads), and hash links (/#features) scroll to
// their section — retrying briefly because the target route is a lazy
// chunk that may not have rendered yet. Keyed on pathname+hash only,
// so search-param updates (tabs, filters) don't yank the page around.
function ScrollManager() {
  const location = useLocation();
  useEffect(() => {
    if (location.hash) {
      const id = location.hash.slice(1);
      let tries = 0;
      const attempt = () => {
        const el = document.getElementById(id);
        if (el) el.scrollIntoView({ behavior: "smooth", block: "start" });
        else if (tries++ < 10) setTimeout(attempt, 100);
      };
      attempt();
    } else {
      window.scrollTo(0, 0);
    }
  }, [location.pathname, location.hash]);
  return null;
}

// Minimal, dependency-free fallback shown while a route chunk downloads.
function RouteFallback() {
  return (
    <div className="min-h-screen flex items-center justify-center bg-white dark:bg-gray-950">
      <div
        className="w-8 h-8 rounded-full border-2 border-emerald-500 border-t-transparent animate-spin"
        role="status"
        aria-label="Loading"
      />
    </div>
  );
}

export default function App() {
  useEffect(() => {
    initAnalytics();
  }, []);

  return (
    <div className="App">
      <BrowserRouter>
        <AuthProvider>
          <OrgProvider>
          <RoutePageViews />
          <ScrollManager />
          <Toaster position="top-right" richColors closeButton />
          <Suspense fallback={<RouteFallback />}>
          <Routes>
            {/* Public marketing + auth pages */}
            <Route path="/api/health" element={<ApiHealthProbe />} />
            <Route path="/api/docs" element={<ApiDocsProxy />} />
            <Route path="/api/openapi.json" element={<ApiOpenApiProxy />} />
            <Route path="/" element={<Landing />} />
            <Route path="/pricing" element={<Pricing />} />
            <Route path="/demo" element={<Demo />} />
            <Route path="/login" element={<Login />} />
            <Route path="/verify-email" element={<VerifyEmail />} />
            <Route path="/forgot-password" element={<ForgotPassword />} />
            <Route path="/reset-password" element={<ResetPassword />} />
            {/* /register is the URL people (and QA tools) guess — it was
                a 404-ish blank until v1.3.2, which broke any auth config
                pointing at it. Canonical form is /login?mode=register. */}
            <Route path="/register" element={<Navigate to="/login?mode=register" replace />} />
            <Route path="/accept-invite" element={<AcceptInvite />} />

            {/* Public docs — accessible without auth, but use the app shell
                when signed in so logged-in users keep their sidebar. */}
            <Route
              path="/cicd"
              element={
                <DocsShell activeHash="cicd">
                  <CicdApi />
                </DocsShell>
              }
            />
            <Route
              path="/changelog"
              element={
                <DocsShell activeHash="changelog">
                  <Changelog />
                </DocsShell>
              }
            />
            <Route
              path="/architecture"
              element={
                <DocsShell activeHash="architecture">
                  <Architecture />
                </DocsShell>
              }
            />
            <Route
              path="/privacy"
              element={
                <DocsShell activeHash="privacy">
                  <Privacy />
                </DocsShell>
              }
            />

            {/* Authed app shell — mounted under /app so marketing stays at "/" */}
            <Route
              path="/onboarding"
              element={
                <ProtectedRoute>
                  <OnboardingWizard />
                </ProtectedRoute>
              }
            />
            <Route
              element={
                <ProtectedRoute>
                  <AppLayout />
                </ProtectedRoute>
              }
            >
              <Route path="/dashboard" element={<Dashboard />} />
              <Route path="/billing" element={<Billing />} />
              <Route path="/projects" element={<Projects />} />
              <Route path="/projects/:projectId" element={<ProjectDetail />} />
              <Route
                path="/projects/:projectId/executions/:executionId"
                element={<ExecutionDetail />}
              />
              <Route path="/settings" element={<Settings />} />
              <Route path="/extension-auth" element={<ExtensionAuth />} />

              {/* Customer Service */}
              <Route path="/support" element={<CustomerServiceLayout />}>
                <Route
                  index
                  element={<Navigate to="/support/tickets" replace />}
                />
                <Route path="feedback" element={<FeedbackPage />} />
                <Route path="tickets" element={<TicketsPage />} />
                <Route
                  path="tickets/:ticketId"
                  element={<TicketDetailPage />}
                />
                <Route
                  path="conversations"
                  element={<ConversationsPage />}
                />
                <Route path="help" element={<HelpPage />} />
                <Route
                  path="notifications"
                  element={
                    <ProtectedRoute adminOnly>
                      <CustomerServiceNotificationsPage />
                    </ProtectedRoute>
                  }
                />
                <Route
                  path="analytics"
                  element={
                    <ProtectedRoute adminOnly>
                      <CustomerAnalyticsPage />
                    </ProtectedRoute>
                  }
                />
              </Route>

              <Route path="*" element={<Navigate to="/dashboard" replace />} />
            </Route>
          </Routes>
          </Suspense>
          </OrgProvider>
        </AuthProvider>
      </BrowserRouter>
    </div>
  );
}
