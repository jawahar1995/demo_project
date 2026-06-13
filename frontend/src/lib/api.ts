import axios from "axios";
import { toast } from "sonner";

// Resolve the backend URL at runtime so the same React bundle works on
// any host the operator configures — staging URL, production custom
// domain (greenlightyourapp.com), reverse-proxied subdomain, etc.
//
// • In the browser, prefer `window.location.origin` — the deployment's
//   reverse proxy / ingress routes /api/* to the FastAPI service on
//   whichever host the user is browsing from, so same-origin calls
//   work everywhere AND auth cookies (which the backend sets with
//   Domain=<request host>) stay scoped correctly.
// • Local CRA dev proxies `/api` (+ execution WebSockets) to the backend (craco.config.js),
//   so the browser should still call same-origin — session cookies work.
// • Final fallback: build-time env var (SSR / unit tests / no `window`).
function _resolveBackendUrl() {
  const envUrl = (process.env.REACT_APP_BACKEND_URL || "").trim();
  if (envUrl) return envUrl.replace(/\/+$/, "");
  if (typeof window !== "undefined" && window.location?.origin) {
    return window.location.origin;
  }
  return "";
}

const BACKEND_URL = _resolveBackendUrl();
export const API = `${BACKEND_URL}/api`;
export { BACKEND_URL };

// Lightweight anonymous user id — lives in localStorage and travels on
// every request so server-side settings (favourites, etc.) are stable
// within a browser profile.
const UID_KEY = "qassist.user_id";
export function getUserId() {
  let uid = localStorage.getItem(UID_KEY);
  if (!uid) {
    uid =
      "u_" +
      Math.random().toString(36).slice(2, 10) +
      Date.now().toString(36).slice(-4);
    localStorage.setItem(UID_KEY, uid);
  }
  return uid;
}

let _authToken = null;
let _csrfToken = null;
export function setAuthToken(t) {
  _authToken = t || null;
}
export function setCsrfToken(t) {
  _csrfToken = t || null;
  // Store in sessionStorage so a hard reload still has the CSRF token
  // (the JWT lives in the httpOnly cookie which the browser carries
  // automatically).
  try {
    if (t) sessionStorage.setItem("greenlight.csrf", t);
    else sessionStorage.removeItem("greenlight.csrf");
  } catch (e) {
    /* ignore */
  }
}
export function getCsrfToken() {
  if (_csrfToken) return _csrfToken;
  try {
    _csrfToken = sessionStorage.getItem("greenlight.csrf") || null;
  } catch (e) {
    _csrfToken = null;
  }
  return _csrfToken;
}

// Phase G-1 — withCredentials: true so the httpOnly session cookie
// is included on every API call. The CSRF token is auto-injected on
// mutating verbs.
const client = axios.create({ baseURL: API, withCredentials: true });
client.interceptors.request.use((config) => {
  config.headers["X-User-Id"] = getUserId();
  // Backwards-compat: some callers still pass a Bearer JWT explicitly
  // (e.g. extension token issuance). The session cookie is the
  // primary auth method; the Bearer is used only when explicitly set.
  const tok = _authToken;
  if (tok) config.headers["Authorization"] = `Bearer ${tok}`;
  // CSRF on mutating verbs (cookie-auth flow).
  const method = (config.method || "get").toLowerCase();
  if (!["get", "head", "options"].includes(method)) {
    const csrf = getCsrfToken();
    if (csrf) config.headers["X-CSRF-Token"] = csrf;
  }
  return config;
});

// Surface structured AI-unavailable errors so every feature that calls the
// LLM (plan generation, regenerate, discover, cluster-fix, etc.) gets the
// same clear toast instead of a generic "500" from the browser devtools.
client.interceptors.response.use(
  (r) => r,
  (err) => {
    const data = err?.response?.data;
    if (data && data.error === "ai_unavailable") {
      const parts = [];
      if (data.model) parts.push(`model: ${data.model}`);
      if (data.status_code) parts.push(`status: ${data.status_code}`);
      const reason = data.reason || "unknown";
      const reasonLow = (reason + " " + (data.hint || "")).toLowerCase();
      const isBudget =
        reasonLow.includes("budget") ||
        reasonLow.includes("credit") ||
        reasonLow.includes("quota") ||
        reasonLow.includes("balance") ||
        reasonLow.includes("insufficient");
      const headline = isBudget
        ? "AI is blocked — top up credits or add an OpenRouter key"
        : `AI model unavailable — ${reason}`;
      toast.error(headline, {
        description: `${data.hint || reason}${parts.length ? "\n" + parts.join(" · ") : ""}`,
        duration: 12000,
        action: {
          label: "Open Settings",
          onClick: () => {
            try {
              window.location.assign("/settings");
            } catch (e) {
              /* noop */
            }
          },
        },
      });
      // Attach a normalised flag so callers can branch without re-parsing.
      err.aiUnavailable = data;
    }
    return Promise.reject(err);
  },
);

export const api = {
  request: (method, path, body) =>
    client.request({ method, url: path, data: body }).then((r) => r.data),

  // Raw axios passthroughs returning the full response object.
  // Several callers (useExecutionStream, LiveBrowserViewer,
  // AgentSummaryCard) read `r?.data?.…` — without these they threw
  // `api.post is not a function` and live streams fell back/errored.
  get: (path, config) => client.get(path, config),
  post: (path, body, config) => client.post(path, body, config),

  // projects
  //
  // Phase 7.2 — cursor-pagination contract:
  // `GET /api/projects` returns a BARE ARRAY of project documents
  // (newest first; default page size 500). To paginate, derive the
  // next cursor from `response[response.length - 1].id` and pass it
  // back as `?cursor=<id>`. There is no envelope, no total_count, no
  // server-side cursor object — the caller is the source of truth on
  // "where I'm up to". Optional `?limit=N` caps page size (1–500).
  listProjects: (opts: { limit?: number; cursor?: string } = {}) => {
    const params: Record<string, any> = {};
    if (opts.limit) params.limit = opts.limit;
    if (opts.cursor) params.cursor = opts.cursor;
    return client.get("/projects", { params }).then((r) => r.data);
  },
  createProject: (body) => client.post("/projects", body).then((r) => r.data),
  getProject: (id) => client.get(`/projects/${id}`).then((r) => r.data),
  updateProject: (id, patch) =>
    client.patch(`/projects/${id}`, patch).then((r) => r.data),
  deleteProject: (id) => client.delete(`/projects/${id}`).then((r) => r.data),

  // user prefs (favorites etc.)
  getUserPrefs: () => client.get("/user/prefs").then((r) => r.data),
  updateUserPrefs: (patch) =>
    client.put("/user/prefs", patch).then((r) => r.data),

  // changelog
  getChangelog: () => client.get("/changelog").then((r) => r.data),

  // discovery / generation progress (polled by <DiscoveryProgress />)
  getDiscoveryStatus: (projectId) =>
    client.get(`/projects/${projectId}/discovery-status`).then((r) => r.data),

  // pause-for-review resume — sends edited areas back to the orchestrator
  // so the cases phase fires against the user's curated list.
  generatePlanContinue: (projectId, planId, areas) =>
    client
      .post(
        `/projects/${projectId}/generate-plan/continue`,
        { areas },
        { params: planId ? { plan_id: planId } : {} },
      )
      .then((r) => r.data),

  // project env vars (project-level constants like BASE_URL, ADMIN_EMAIL)
  listEnvVars: (projectId) =>
    client.get(`/projects/${projectId}/env-vars`).then((r) => r.data),
  saveEnvVars: (projectId, envVars) =>
    client
      .put(`/projects/${projectId}/env-vars`, { env_vars: envVars })
      .then((r) => r.data),
  acceptEnvVar: (projectId, key) =>
    client
      .post(`/projects/${projectId}/env-vars/${encodeURIComponent(key)}/accept`)
      .then((r) => r.data),
  rejectEnvVar: (projectId, key) =>
    client
      .post(`/projects/${projectId}/env-vars/${encodeURIComponent(key)}/reject`)
      .then((r) => r.data),
  deleteEnvVar: (projectId, key) =>
    client
      .delete(`/projects/${projectId}/env-vars/${encodeURIComponent(key)}`)
      .then((r) => r.data),

  // project dataset library (CSV/XLSX import + named libraries used via
  // case.dataset_refs)
  listDatasets: (projectId) =>
    client.get(`/projects/${projectId}/datasets`).then((r) => r.data),
  saveDatasets: (projectId, datasets) =>
    client
      .put(`/projects/${projectId}/datasets`, { datasets })
      .then((r) => r.data),
  upsertDataset: (projectId, name, body) =>
    client
      .put(`/projects/${projectId}/datasets/${encodeURIComponent(name)}`, body)
      .then((r) => r.data),
  deleteDataset: (projectId, name) =>
    client
      .delete(`/projects/${projectId}/datasets/${encodeURIComponent(name)}`)
      .then((r) => r.data),
  importDataset: (projectId, file, name, description) => {
    const fd = new FormData();
    fd.append("file", file);
    if (name) fd.append("name", name);
    if (description) fd.append("description", description);
    return client
      .post(`/projects/${projectId}/datasets/import`, fd, {
        headers: { "Content-Type": "multipart/form-data" },
      })
      .then((r) => r.data);
  },

  // llm usage
  getProjectLlmUsage: (id, days = 30) =>
    client.get(`/projects/${id}/llm-usage`, { params: { days } }).then((r) => r.data),
  getExecutionLlmUsage: (executionId) =>
    client.get(`/executions/${executionId}/llm-usage`).then((r) => r.data),
  getOrgLlmUsage: (orgId: string, days = 30) =>
    client.get(`/orgs/${orgId}/llm-usage`, { params: { days } }).then((r) => r.data),

  // plans
  listPlans: (projectId) =>
    client.get(`/projects/${projectId}/plans`).then((r) => r.data),
  createPlan: (projectId, body) =>
    client.post(`/projects/${projectId}/plans`, body).then((r) => r.data),
  getPlan: (id, planId) =>
    client
      .get(`/projects/${id}/plan`, { params: planId ? { plan_id: planId } : {} })
      .then((r) => r.data),
  generatePlan: (id, planId, opts: Record<string, any> = {}) =>
    client
      .post(`/projects/${id}/generate-plan`, null, {
        params: {
          ...(planId ? { plan_id: planId } : {}),
          ...(opts.mode ? { mode: opts.mode } : {}),
          ...(opts.instruction ? { instruction: opts.instruction } : {}),
          ...(opts.with_smoke === false ? { with_smoke: false } : {}),
        },
      })
      .then((r) => r.data),
  // Phase 7.4 — NL → Plan, two-mode route.
  //   nlGeneratePlan(id, { description })            → preview (LLM call)
  //   nlGeneratePlan(id, { plan, commit: true })     → persist supplied tree (no LLM)
  // The optional axios `signal` slot lets the caller pass an AbortController
  // signal to cancel the in-flight LLM request when the user clicks
  // "Cancel" on the composer. The server may still incur the OpenRouter
  // round-trip — we just stop waiting for it.
  nlGeneratePlan: (id, body, opts: { signal?: AbortSignal } = {}) =>
    client
      .post(`/projects/${id}/nl-generate-plan`, body, { signal: opts.signal })
      .then((r) => r.data),
  renamePlan: (planId, body) =>
    client.patch(`/plans/${planId}`, body).then((r) => r.data),
  activatePlan: (planId) =>
    client.post(`/plans/${planId}/activate`).then((r) => r.data),
  clonePlan: (planId, body) =>
    client.post(`/plans/${planId}/clone`, body).then((r) => r.data),
  deletePlan: (planId) =>
    client.delete(`/plans/${planId}`).then((r) => r.data),
  patchCase: (projectId, caseId, patch) =>
    client
      .patch(`/projects/${projectId}/test-cases/${caseId}`, patch)
      .then((r) => r.data),
  regenerateCase: (projectId, caseId, instruction, failureContext, dryRun) =>
    client
      .post(`/projects/${projectId}/test-cases/${caseId}/regenerate`, {
        instruction: instruction || "",
        failure_context: failureContext || null,
        dry_run: !!dryRun,
      })
      .then((r) => r.data),
  runSingleCase: (projectId, caseId) =>
    client
      .post(`/projects/${projectId}/test-cases/${caseId}/run`)
      .then((r) => r.data),
  deleteCase: (projectId, caseId) =>
    client
      .delete(`/projects/${projectId}/test-cases/${caseId}`)
      .then((r) => r.data),

  // Phase C (v1.41) — Inspector autosave + drag-and-drop endpoints
  patchModule: (projectId, moduleId, patch) =>
    client
      .patch(`/projects/${projectId}/modules/${moduleId}`, patch)
      .then((r) => r.data),
  patchGroup: (projectId, groupId, patch) =>
    client
      .patch(`/projects/${projectId}/groups/${groupId}`, patch)
      .then((r) => r.data),
  moveModule: (projectId, moduleId, order) =>
    client
      .post(`/projects/${projectId}/modules/${moduleId}/move`, { order })
      .then((r) => r.data),
  moveGroup: (projectId, groupId, targetModuleId, order) =>
    client
      .post(`/projects/${projectId}/groups/${groupId}/move`, {
        target_module_id: targetModuleId,
        order,
      })
      .then((r) => r.data),
  moveCase: (projectId, caseId, targetModuleId, targetGroupId, order) =>
    client
      .post(`/projects/${projectId}/test-cases/${caseId}/move`, {
        target_module_id: targetModuleId,
        target_group_id: targetGroupId,
        order,
      })
      .then((r) => r.data),

  // executions
  startExecution: (id, selection, planId, envId, parallelism, browserEngines, device, credentialRole = null) =>
    client
      .post(`/projects/${id}/execute`, {
        plan_id: planId || null,
        case_ids: (selection && selection.case_ids) || null,
        group_ids: (selection && selection.group_ids) || null,
        module_ids: (selection && selection.module_ids) || null,
        env_id: envId || null,
        credential_role: credentialRole || null,
        parallelism:
          typeof parallelism === "number" && parallelism >= 1
            ? parallelism
            : null,
        browser_engines:
          Array.isArray(browserEngines) && browserEngines.length > 0
            ? browserEngines
            : null,
        device: device || null,
      })
      .then((r) => r.data),

  joinWaitlist: (email, note = "") =>
    client.post("/waitlist", { email, note }).then((r) => r.data),

  // v1.1.0 — change-driven testing (manual trigger + history)
  triggerChangeTesting: (projectId, body = {}) =>
    client.post(`/projects/${projectId}/change-testing`, body).then((r) => r.data),
  listChangeAnalyses: (projectId, limit = 20) =>
    client.get(`/projects/${projectId}/change-analyses`, { params: { limit } }).then((r) => r.data),
  // v1.9.1 — list local git branches for the Watch-branch dropdown
  listGitBranches: (projectId, repo?: string, token?: string, previewUrlTemplate?: string) =>
    client.get(`/projects/${projectId}/git-branches`, { params: { repo, token, preview_url_template: previewUrlTemplate } }).then((r) => r.data),
  revealProjectSecrets: (projectId) =>
    client.get(`/projects/${projectId}/reveal-secrets`).then((r) => r.data),


  controlExecution: (executionId, action, opts: Record<string, any> = {}) =>
    client
      .post(`/executions/${executionId}/control`, null, {
        params: { action, ...(opts.force ? { force: true } : {}) },
      })
      .then((r) => r.data),
  listExecutions: (id, opts: Record<string, any> = {}) =>
    client
      .get(`/projects/${id}/executions`, { params: opts })
      .then((r) => r.data),
  getExecution: (id) => client.get(`/executions/${id}`).then((r) => r.data),
  executionControl: (id, action, force = false) =>
    client
      .post(`/executions/${id}/control`, null, { params: { action, force } })
      .then((r) => r.data),
  getCaseRun: (executionId, caseId) =>
    client
      .get(`/executions/${executionId}/cases/${caseId}`)
      .then((r) => r.data),
  screenshotUrl: (executionId, caseId, filename) =>
    `${API}/executions/${executionId}/cases/${caseId}/screenshot/${filename}`,
  pdfReportUrl: (executionId) =>
    `${API}/executions/${executionId}/report.pdf`,

  // discovery
  runDiscovery: (id, body) =>
    client.post(`/projects/${id}/discover`, body).then((r) => r.data),
  listDiscoveries: (id) =>
    client.get(`/projects/${id}/discoveries`).then((r) => r.data),
  acceptDiscovery: (discId) =>
    client.post(`/discoveries/${discId}/accept`).then((r) => r.data),
  rejectDiscovery: (discId) =>
    client.post(`/discoveries/${discId}/reject`).then((r) => r.data),

  // analytics
  projectAnalytics: (id, tags) =>
    client
      .get(`/projects/${id}/analytics`, {
        params: tags ? { tags } : {},
      })
      .then((r) => r.data),
  failureClusters: (id) =>
    client.get(`/projects/${id}/failure-clusters`).then((r) => r.data),
  selfHealStats: (id) =>
    client.get(`/projects/${id}/self-heal-stats`).then((r) => r.data),
  projectHealth: (id) =>
    client.get(`/projects/${id}/health`).then((r) => r.data),
  notifyTest: (id) =>
    client.post(`/projects/${id}/notify/test`).then((r) => r.data),
  fixCluster: (id, caseIds, instruction) =>
    client
      .post(`/projects/${id}/clusters/fix`, {
        case_ids: caseIds,
        instruction: instruction || "",
      })
      .then((r) => r.data),
  getClusterFixJob: (jobId) =>
    client.get(`/cluster-fix-jobs/${jobId}`).then((r) => r.data),
  applyCase: (projectId, caseId, body) =>
    client
      .post(`/projects/${projectId}/test-cases/${caseId}/apply`, body)
      .then((r) => r.data),
  dashboardSummary: (projectId) =>
    client
      .get(`/dashboard/summary`, {
        params: projectId ? { project_id: projectId } : {},
      })
      .then((r) => r.data),

  // settings
  getSettings: () => client.get("/settings").then((r) => r.data),
  saveSettings: (body) => client.put("/settings", body).then((r) => r.data),
  clearOpenRouterKey: () =>
    client.delete("/settings/openrouter-key").then((r) => r.data),
  clearResendKey: () =>
    client.delete("/settings/resend-key").then((r) => r.data),
  listModels: () => client.get("/settings/models").then((r) => r.data),
  testEmailSettings: (body) =>
    client.post("/settings/email/test", body).then((r) => r.data),

  // System / browser bootstrap status (top-nav pill + recovery banner)
  browserStatus: () => client.get("/system/browser-status").then((r) => r.data),
  browserVerify: () =>
    client.post("/system/browser-verify").then((r) => r.data),
  browserInstall: () =>
    client.post("/system/browser-install").then((r) => r.data),
  urlProbe: (url) =>
    client.post("/system/url-probe", { url }).then((r) => r.data),

  // AI credits / budget status (top-nav pill)
  // api.ts entries used by Phase 7.5 polish (Test connection probe).
  openrouterTest: () =>
    client.post("/system/openrouter/test").then((r) => r.data),
  creditsStatus: () => client.get("/system/credits-status").then((r) => r.data),

  // Phase 8 — onboarding wizard.
  onboardingStartFirstRun: (project_id) =>
    client.post("/onboarding/start-first-run", { project_id }).then((r) => r.data),
  onboardingSkip: () => client.post("/onboarding/skip").then((r) => r.data),
  onboardingReset: () => client.post("/onboarding/reset").then((r) => r.data),
  // Chunk C1 — wizard step persistence.
  getOnboardingState: () => client.get("/me/onboarding").then((r) => r.data),
  patchOnboardingState: (body: { step: number; status: string }) =>
    client.patch("/me/onboarding", body).then((r) => r.data),

  // Reconcile orphaned case_runs in a failed/stopped execution
  reconcileExecution: (id) =>
    client.post(`/executions/${id}/reconcile`).then((r) => r.data),

  // Plan linter / auto-fixer for cross-case linkage
  lintPlan: (planId) => client.get(`/plans/${planId}/lint`).then((r) => r.data),
  autoFixPlan: (planId) =>
    client.post(`/plans/${planId}/auto-fix-linkage`).then((r) => r.data),

  // digests
  digestPreview: (id, period) =>
    client
      .get(`/projects/${id}/digest/preview`, { params: { period: period || "weekly" } })
      .then((r) => r.data),
  digestTest: (id, period) =>
    client
      .post(`/projects/${id}/digest/test`, null, { params: { period: period || "weekly" } })
      .then((r) => r.data),
  digestGlobalTest: (period) =>
    client
      .post(`/digest/global/test`, null, { params: { period: period || "weekly" } })
      .then((r) => r.data),

  // auth
  authVerify: (id) =>
    client.post(`/projects/${id}/auth/verify`).then((r) => r.data),
  authDiscover: (id, planId) =>
    client
      .post(`/projects/${id}/auth-discover`, null, {
        params: planId ? { plan_id: planId } : {},
      })
      .then((r) => r.data),

  // environments
  listEnvs: (id) =>
    client.get(`/projects/${id}/environments`).then((r) => r.data),
  createEnv: (id, body) =>
    client.post(`/projects/${id}/environments`, body).then((r) => r.data),
  updateEnv: (envId, body) =>
    client.patch(`/environments/${envId}`, body).then((r) => r.data),
  deleteEnv: (envId) =>
    client.delete(`/environments/${envId}`).then((r) => r.data),
  activateEnv: (projectId, envId) =>
    client
      .post(`/projects/${projectId}/environments/${envId}/activate`)
      .then((r) => r.data),
  envVerify: (envId) =>
    client.post(`/environments/${envId}/auth/verify`).then((r) => r.data),

  // exports
  planExportUrl: (planId, fmt) =>
    `${API}/plans/${planId}/export?fmt=${fmt}`,
  executionExportUrl: (executionId, fmt) =>
    `${API}/executions/${executionId}/export?fmt=${fmt}`,

  bulkDeleteExecutions: (executionIds) =>
    client
      .post("/executions/bulk-delete", { execution_ids: executionIds })
      .then((r) => r.data),

  bulkArchiveExecutions: (executionIds, archived = true) =>
    client
      .post("/executions/bulk-archive", {
        execution_ids: executionIds,
        archived,
      })
      .then((r) => r.data),

  // auth
  authLogin: (email, password) =>
    client.post("/auth/login", { email, password }).then((r) => r.data),
  authRegister: (email, password, name) =>
    client
      .post("/auth/register", { email, password, name })
      .then((r) => r.data),
  authMe: () => client.get("/auth/me").then((r) => r.data),
  authLogout: () => client.post("/auth/logout").then((r) => r.data),
  authSsoProviders: () => client.get("/auth/sso/providers").then((r) => r.data),
  authResendVerification: (email) =>
    client.post("/auth/resend-verification", { email: email || null }).then((r) => r.data),
  authVerifyEmail: (token) =>
    client.post("/auth/verify-email", { token }).then((r) => r.data),
  authForgotPassword: (email) =>
    client.post("/auth/forgot-password", { email }).then((r) => r.data),
  authResetPassword: (token, password) =>
    client.post("/auth/reset-password", { token, password }).then((r) => r.data),

  // Phase G-1 — personal API tokens
  listApiTokens: () => client.get("/me/api-tokens").then((r) => r.data),
  createApiToken: (body) => client.post("/me/api-tokens", body).then((r) => r.data),
  revokeApiToken: (id) => client.delete(`/me/api-tokens/${id}`).then((r) => r.data),

  // customer service
  listFeedback: () => client.get("/feedback").then((r) => r.data),
  createFeedback: (body) =>
    client.post("/feedback", body).then((r) => r.data),
  listTickets: (status) =>
    client
      .get("/tickets", { params: status ? { status } : {} })
      .then((r) => r.data),
  getTicket: (id) => client.get(`/tickets/${id}`).then((r) => r.data),
  createTicket: (body) => client.post("/tickets", body).then((r) => r.data),
  updateTicket: (id, patch) =>
    client.patch(`/tickets/${id}`, patch).then((r) => r.data),
  addTicketComment: (id, body) =>
    client.post(`/tickets/${id}/comments`, { body }).then((r) => r.data),
  customerAnalytics: (limit = 20) =>
    client
      .get("/admin/customer-analytics", { params: { limit } })
      .then((r) => r.data),
  oldestOpenTickets: (limit = 5) =>
    client
      .get("/admin/oldest-open-tickets", { params: { limit } })
      .then((r) => r.data),
  suggestCaptures: (planId, useAi = true) =>
    client
      .post(`/plans/${planId}/suggest-captures`, null, { params: { use_ai: useAi } })
      .then((r) => r.data),
  applyCaptureSuggestions: (planId, suggestions) =>
    client
      .post(`/plans/${planId}/apply-capture-suggestions`, { suggestions })
      .then((r) => r.data),

  // ---- Phase D — issue tracker integrations (Jira / Linear) ----
  getIssueTracker: (projectId) =>
    client
      .get(`/projects/${projectId}/integrations/issue-tracker`)
      .then((r) => r.data),
  updateIssueTracker: (projectId, patch) =>
    client
      .patch(`/projects/${projectId}/integrations/issue-tracker`, patch)
      .then((r) => r.data),
  testIssueTracker: (projectId, payload) =>
    client
      .post(`/projects/${projectId}/integrations/issue-tracker/test`, payload || {})
      .then((r) => r.data),
  listIssueTrackerTargets: (projectId, payload) =>
    client
      .post(`/projects/${projectId}/integrations/issue-tracker/list`, payload || {})
      .then((r) => r.data),
  listIssueLinks: (projectId, status) =>
    client
      .get(`/projects/${projectId}/issue-links`, {
        params: status ? { status } : {},
      })
      .then((r) => r.data),
  listIntegrationErrors: (projectId, limit = 20) =>
    client
      .get(`/projects/${projectId}/integrations/errors`, { params: { limit } })
      .then((r) => r.data),
  getTeamsMonitor: (projectId) =>
    client
      .get(`/projects/${projectId}/integrations/teams-monitor`)
      .then((r) => r.data),
  updateTeamsMonitor: (projectId, patch) =>
    client
      .patch(`/projects/${projectId}/integrations/teams-monitor`, patch)
      .then((r) => r.data),
  testTeamsMonitor: (projectId, payload) =>
    client
      .post(`/projects/${projectId}/integrations/teams-monitor/test`, payload || {})
      .then((r) => r.data),
  triggerMockTeamsMessage: (projectId, payload) =>
    client
      .post(`/projects/${projectId}/integrations/teams-monitor/mock-message`, payload || {})
      .then((r) => r.data),
  listTeamsMonitorRuns: (projectId, limit = 50) =>
    client
      .get(`/projects/${projectId}/integrations/teams-monitor/runs`, { params: { limit } })
      .then((r) => r.data),
  // dashboard cross-project rollup (computed client-side from listProjects + listIssueLinks)
  countOpenIssuesAcrossProjects: async () => {
    const projects = await client.get("/projects").then((r) => r.data);
    const list = Array.isArray(projects) ? projects : (projects?.items || []);
    const counts = await Promise.all(
      list.map((p) =>
        client
          .get(`/projects/${p.id}/issue-links`, { params: { status: "open" } })
          .then((r) => ({ project_id: p.id, name: p.name, count: (r.data?.items || []).length }))
          .catch(() => ({ project_id: p.id, name: p.name, count: 0 })),
      ),
    );
    const total = counts.reduce((acc, c) => acc + c.count, 0);
    return { total, by_project: counts.filter((c) => c.count > 0) };
  },

  // device presets
  listDevices: () => client.get("/devices").then((r) => r.data),

  // ---- Phase 9.2 — Org / team / invite primitives ----
  listMyOrgs: () => client.get("/me/orgs").then((r) => r.data),
  setActiveOrg: (orgId) =>
    client.post(`/me/active-org/${orgId}`).then((r) => r.data),
  createOrg: (body: { name: string; slug?: string }) =>
    client.post(`/orgs`, body).then((r) => r.data),
  // Chunk C1 — pre-flight duplicate-name check for the Create Org modal.
  checkOrgName: (name: string, kind: string = "team") =>
    client
      .get(`/orgs/check-name`, { params: { name, kind } })
      .then((r) => r.data),
  deleteOrg: (orgId) => client.delete(`/orgs/${orgId}`).then((r) => r.data),
  leaveOrg: (orgId) => client.post(`/orgs/${orgId}/leave`).then((r) => r.data),
  listOrgMembers: (orgId) =>
    client.get(`/orgs/${orgId}/members`).then((r) => r.data),
  updateOrgMember: (orgId, userId, body: { role: string }) =>
    client.patch(`/orgs/${orgId}/members/${userId}`, body).then((r) => r.data),
  removeOrgMember: (orgId, userId) =>
    client.delete(`/orgs/${orgId}/members/${userId}`).then((r) => r.data),
  listOrgInvites: (orgId) =>
    client.get(`/orgs/${orgId}/invites`).then((r) => r.data),
  createOrgInvite: (orgId, body: { email: string; role: string }) =>
    client.post(`/orgs/${orgId}/invites`, body).then((r) => r.data),
  revokeOrgInvite: (orgId, inviteId) =>
    client.delete(`/orgs/${orgId}/invites/${inviteId}`).then((r) => r.data),
  getInviteCopyLink: (orgId, inviteId) =>
    client.get(`/orgs/${orgId}/invites/${inviteId}/copy-link`).then((r) => r.data),
  transferOrgOwnership: (orgId, newOwnerUserId) =>
    client
      .post(`/orgs/${orgId}/transfer-ownership/${newOwnerUserId}`)
      .then((r) => r.data),
  getOrgAudit: (orgId, limit = 50) =>
    client
      .get(`/orgs/${orgId}/audit`, { params: { limit } })
      .then((r) => r.data),
  // ---- Phase 10.1 — Timeline replay ----
  getExecutionTimeline: (executionId, { since = 0, limit = 5000 } = {}) =>
    client
      .get(`/executions/${executionId}/timeline`, { params: { since, limit } })
      .then((r) => ({
        ...r.data,
        _requestId:
          r.headers?.["x-request-id"] ||
          r.headers?.["X-Request-Id"] ||
          null,
      })),
  getInviteByToken: (token) =>
    client.get(`/orgs/invites/${token}`).then((r) => r.data),
  acceptInvite: (token) =>
    client.post(`/orgs/invites/${token}/accept`).then((r) => r.data),
  // Phase 9.2 — pending invites where the address matches the
  // authed user. Not a dedicated server endpoint yet — derived
  // by filtering listMyOrgs + listing invites the user-as-target
  // is allowed to see. Returns [] in the common case.
  getBillingConfig: () =>
    client.get("/billing/config").then((r) => r.data),
  getBillingSubscription: () =>
    client.get("/billing/subscription").then((r) => r.data),
  confirmBillingSession: (sessionId) =>
    client.post("/billing/confirm-session", { session_id: sessionId }).then((r) => r.data),
  syncBillingFromStripe: () =>
    client.post("/billing/sync", {}).then((r) => r.data),
  updateBillingQuantity: ({ seats, projects }) =>
    client.post("/billing/update-quantity", { seats, projects }).then((r) => r.data),
  createBillingPortalSession: () =>
    client.post("/billing/portal-session", {}).then((r) => r.data),
  createBillingCheckoutSession: (body = {}) =>
    client.post("/billing/checkout-session", body).then((r) => r.data),
  listBillingInvoices: (limit = 24) =>
    client.get(`/billing/invoices?limit=${limit}`).then((r) => r.data),

  // Teams chat agent (Phase D1)
  createTeamsBindingCode: () =>
    client.post("/agent/teams/binding-codes", {}).then((r) => r.data),
  listTeamsBindings: () =>
    client.get("/agent/teams/bindings").then((r) => r.data),
  revokeTeamsBinding: (bindingId) =>
    client.delete(`/agent/teams/bindings/${bindingId}`).then((r) => r.data),
  listAgentActions: (limit = 50) =>
    client.get("/agent/actions", { params: { limit } }).then((r) => r.data),

  listMyPendingInvites: async () => {
    try {
      const me = await client.get("/auth/me").then((r) => r.data);
      const myEmail = (me?.email || "").toLowerCase();
      // We don't yet have a global "invites-for-me" endpoint. Best
      // signal: stash invite tokens the user has visited via the
      // accept-invite landing page. Wired by AcceptInvite.jsx.
      const raw = sessionStorage.getItem("greenlight.pending_invites") || "[]";
      const stashed = JSON.parse(raw) as Array<{ token: string; email: string }>;
      return stashed.filter((s) => (s.email || "").toLowerCase() === myEmail);
    } catch {
      return [];
    }
  },

};

