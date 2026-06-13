import React, { useEffect, useState } from "react";
import { api } from "../lib/api";
import EnvVarsManager from "./EnvVarsManager";
import DatasetsManager from "./DatasetsManager";
import { Input } from "./ui/input";
import { SecretInput } from "./ui/secret-input";
import { Textarea } from "./ui/textarea";
import { Label } from "./ui/label";
import { Button } from "./ui/button";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "./ui/select";
import { Switch } from "./ui/switch";
import { Separator } from "./ui/separator";
import { toast } from "sonner";
import { formatApiErrorDetail } from "../lib/utils";
import {
  Github, Calendar, Bell, Send, Mail, Lock, ShieldCheck,
  Compass, Plug, Settings, Database, Globe, Activity,
  ChevronRight, Link2, GitBranch, X as XIcon, Sparkles, KeyRound,
} from "lucide-react";
import { EnvironmentsManager } from "./EnvironmentsManager";
import { IntegrationsTab } from "./IntegrationsTab";

const SCHEDULE_LABELS = {
  off: "Off", hourly: "Every hour", every6h: "Every 6 hours",
  daily: "Daily", weekly: "Weekly",
};

const NAV_CATEGORIES = [
  { heading: "Project", items: [
    { id: "general", label: "General", icon: Settings, color: "text-gray-500 dark:text-gray-400" },
  ]},
  { heading: "Environment", items: [
    { id: "environments", label: "Environments & Auth", icon: Globe, color: "text-emerald-500" },
    { id: "datasets",   label: "Test datasets",        icon: Database,  color: "text-teal-500" },
  ]},
  { heading: "Automation", items: [
    { id: "github",        label: "GitHub",           icon: Github,   color: "text-slate-600" },
    { id: "notify",        label: "Notifications",    icon: Bell,     color: "text-rose-500" },
    { id: "integrations",  label: "Integrations",     icon: Plug,     color: "text-indigo-500" },
  ]},
  { heading: "Runtime", items: [
    { id: "ai",        label: "AI model",   icon: Sparkles, color: "text-violet-500" },
    { id: "schedule",  label: "Schedule",   icon: Calendar, color: "text-blue-500" },
    { id: "advanced",  label: "Advanced",   icon: Activity, color: "text-orange-500" },
  ]},
];

/**
 * Shared project-settings content (sidebar + tab panels).
 *
 * Props:
 *   project       – full project document (from api.getProject)
 *   onSaved       – called after a successful save
 *   onDismiss     – called when "Close" / "Done" is clicked (optional, for sheet variant)
 *   variant       – "sheet" | "inline"  (controls whether "Close" appears in footer)
 *   footerExtra   – optional extra element rendered before the Save button in footer
 */
export const ProjectSettingsContent = ({ project, onSaved, onDismiss, variant, footerExtra }) => {
  const [form, setForm] = useState(null);
  const [webhookInfo, setWebhookInfo] = useState(null);
  const [secretInput, setSecretInput] = useState("");
  const [tokenInput, setTokenInput] = useState("");
  const [saving, setSaving] = useState(false);
  const [tab, setTab] = useState("general");
  const [plans, setPlans] = useState([]);
  const [envs, setEnvs] = useState([]);
  const [models, setModels] = useState([]);
  const [projectAiKeyInput, setProjectAiKeyInput] = useState("");
  const [testingNotify, setTestingNotify] = useState(false);
  const [testingDigest, setTestingDigest] = useState(false);
  const [verifyingAuth, setVerifyingAuth] = useState(false);
  const [authVerifyResult, setAuthVerifyResult] = useState(null);
  const [discovering, setDiscovering] = useState(false);
  const [discoveryResult, setDiscoveryResult] = useState(null);

  useEffect(() => {
    if (!project) { setForm(null); return; }
    setForm({
      name: project.name || "", url: project.url || "",
      description: project.description || "", tech_stack: project.tech_stack || "",
      notes: project.notes || "", test_data_hints: project.test_data_hints || "",
      github_repo: project.github_repo || "", preview_url_template: project.preview_url_template || "",
      pr_plan_id: project.pr_plan_id || "", schedule: project.schedule || "off",
      self_heal_enabled: project.self_heal_enabled !== false, self_heal_retry_budget: project.self_heal_retry_budget || 1,
      model: project.model || "", vision_model: project.vision_model || "",
      notify_enabled: !!project.notify_enabled, notify_webhook_url: project.notify_webhook_url || "",
      notify_threshold: project.notify_threshold || 5, notify_routes: project.notify_routes || [],
      digest_frequency: project.digest_frequency || "off", digest_recipients: project.digest_recipients || "",
      auth_type: project.auth_type || "none", auth_login_url: project.auth_login_url || "",
      auth_username: project.auth_username || "", auth_password: "",
      auth_username_selector: project.auth_username_selector || "",
      auth_password_selector: project.auth_password_selector || "",
      auth_submit_selector: project.auth_submit_selector || "",
      auth_success_indicator: project.auth_success_indicator || "",
      auth_bearer_token: "", auth_bearer_header: project.auth_bearer_header || "Authorization",
      branch_rules: project.branch_rules || [],
      commit_testing_enabled: !!project.commit_testing_enabled,
      commit_testing_update_plan: project.commit_testing_update_plan !== false,
      watch_branch: project.watch_branch || "",
      auto_discovery_signup: !!project.auto_discovery_signup,
      dev_signup_bypass_url: project.dev_signup_bypass_url || "",
      pause_for_review_before_cases: !!project.pause_for_review_before_cases,
      browser_engine: project.browser_engine || "chromium",
      parallelism: typeof project.parallelism === "number" ? project.parallelism : 4,
    });
    setAuthVerifyResult(null); setDiscoveryResult(null);
    setSecretInput(project.webhook_secret_set ? "••••••••" : "");
    setTokenInput(project.github_token_set ? "••••••••" : "");
    api.request("get", `/projects/${project.id}/webhook-info`).then(setWebhookInfo).catch(() => setWebhookInfo(null));
    api.listPlans(project.id).then((res) => setPlans(Array.isArray(res) ? res : res?.plans || [])).catch(() => setPlans([]));
    api.listEnvs(project.id).then(setEnvs).catch(() => setEnvs([]));
    api.listModels().then((res) => setModels(res?.models || [])).catch(() => setModels([]));
    setProjectAiKeyInput("");
  }, [project]);

  if (!form || !project) {
    return <div className="p-6 text-sm text-gray-400">Loading project settings…</div>;
  }

  const update = (patch) => setForm((f) => ({ ...f, ...patch }));

  const save = async () => {
    setSaving(true);
    try {
      const patch = { ...form };
      const hasSecret = secretInput.trim() && secretInput !== "••••••••";
      const hasToken = tokenInput.trim() && tokenInput !== "••••••••";
      if (hasSecret) patch.webhook_secret = secretInput.trim();
      if (hasToken) patch.github_token = tokenInput.trim();
      if (projectAiKeyInput.trim()) patch.openrouter_api_key = projectAiKeyInput.trim();
      await api.updateProject(project.id, patch);
      toast.success("Project saved");
      setSecretInput(secretInput.trim() ? "••••••••" : "");
      setTokenInput(tokenInput.trim() ? "••••••••" : "");
      setProjectAiKeyInput("");
      onSaved?.();
      if (onDismiss) onDismiss();
    } catch (e) { toast.error(formatApiErrorDetail(e.response?.data?.detail) || "Save failed");
    } finally { setSaving(false); }
  };

  const detectProvider = (u) => {
    try {
      const h = new URL(u).hostname.toLowerCase();
      if (h === "hooks.slack.com") return "Slack";
      if (h.endsWith("discord.com") || h.endsWith("discordapp.com")) return "Discord";
      if (h.endsWith(".logic.azure.com")) return "MS Teams (Workflow)";
      return "Generic webhook";
    } catch { return ""; }
  };

  const sendTestNotification = async () => {
    setTestingNotify(true);
    try {
      await api.updateProject(project.id, { notify_webhook_url: form.notify_webhook_url || "", notify_threshold: form.notify_threshold || 5, notify_enabled: !!form.notify_enabled });
      const res = await api.notifyTest(project.id);
      if (res.ok) toast.success(`Test alert sent to ${res.provider || "webhook"}`);
      else toast.error("Webhook responded with non-2xx");
    } catch (e) { toast.error(formatApiErrorDetail(e.response?.data?.detail) || "Failed");
    } finally { setTestingNotify(false); }
  };

  const sendTestDigest = async () => {
    setTestingDigest(true);
    try {
      await api.updateProject(project.id, { digest_frequency: form.digest_frequency || "off", digest_recipients: form.digest_recipients || "" });
      const period = form.digest_frequency === "daily" ? "daily" : "weekly";
      const res = await api.digestTest(project.id, period);
      if (res.ok) toast.success(`Digest sent`);
      else toast.error(res.message || "Failed");
    } catch (e) { toast.error(formatApiErrorDetail(e.response?.data?.detail) || "Failed");
    } finally { setTestingDigest(false); }
  };

  const persistAuthFields = async () => {
    const patch = {
      auth_type: form.auth_type, auth_login_url: form.auth_login_url || "",
      auth_username: form.auth_username || "", auth_username_selector: form.auth_username_selector || "",
      auth_password_selector: form.auth_password_selector || "", auth_submit_selector: form.auth_submit_selector || "",
      auth_success_indicator: form.auth_success_indicator || "", auth_bearer_header: form.auth_bearer_header || "Authorization",
    };
    if ((form.auth_password || "").trim()) patch.auth_password = form.auth_password.trim();
    if ((form.auth_bearer_token || "").trim()) patch.auth_bearer_token = form.auth_bearer_token.trim();
    await api.updateProject(project.id, patch);
  };

  const verifyAuth = async () => {
    setVerifyingAuth(true); setAuthVerifyResult(null);
    try { await persistAuthFields(); const res = await api.authVerify(project.id); setAuthVerifyResult(res);
      if (res.ok) toast.success("Login verified"); else toast.error(res.message || "Login failed");
      setForm((f) => ({ ...f, auth_password: "", auth_bearer_token: "" }));
      onSaved?.();
    } catch (e) { toast.error(formatApiErrorDetail(e.response?.data?.detail) || "Verify failed");
    } finally { setVerifyingAuth(false); }
  };

  const runAuthDiscover = async () => {
    setDiscovering(true); setDiscoveryResult(null);
    try { await persistAuthFields(); const res = await api.authDiscover(project.id); setDiscoveryResult(res);
      if (res.modules_added > 0) toast.success(`Discovered ${res.modules_added} modules (${res.cases_added} cases)`);
      else toast.info(`Crawled ${res.pages_crawled} pages — no new modules`);
      onSaved?.();
    } catch (e) { toast.error(formatApiErrorDetail(e.response?.data?.detail) || "Discovery failed");
    } finally { setDiscovering(false); }
  };

  return (
    <div className="flex-1 flex flex-col overflow-hidden">
      <div className="flex-1 flex overflow-hidden">
        {/* ---- Sidebar ---- */}
        <nav className="w-52 shrink-0 border-r border-gray-100 dark:border-gray-800 py-3 overflow-y-auto bg-gray-50/50 dark:bg-gray-900/50" data-testid="settings-sidebar-nav">
          {NAV_CATEGORIES.map((cat) => (
            <div key={cat.heading} className="mb-2">
              <div className="px-4 py-1.5 text-[10px] font-mono uppercase tracking-[0.15em] text-gray-400">{cat.heading}</div>
              {cat.items.map((item) => {
                const Icon = item.icon;
                const isActive = tab === item.id;
                return (
                  <button key={item.id} onClick={() => setTab(item.id)} data-testid={`settings-nav-${item.id}`} className={`w-full flex items-center gap-2.5 px-4 py-2 text-sm text-left transition-colors ${isActive ? "bg-white dark:bg-gray-800 border-r-2 border-emerald-600 text-emerald-800 dark:text-emerald-300 font-medium" : "text-gray-600 dark:text-gray-400 hover:text-gray-900 dark:hover:text-gray-200 hover:bg-white/80 dark:hover:bg-gray-800/80"}`}>
                    <Icon size={15} className={isActive ? "text-emerald-600" : item.color} />
                    <span className="truncate">{item.label}</span>
                  </button>
                );
              })}
            </div>
          ))}
        </nav>

        {/* ---- Content ---- */}
        <div className="flex-1 overflow-y-auto p-6">
          <TabContent tab={tab} form={form} setForm={setForm} project={project} plans={plans} envs={envs}
            models={models} projectAiKeyInput={projectAiKeyInput} setProjectAiKeyInput={setProjectAiKeyInput}
            webhookInfo={webhookInfo} secretInput={secretInput} setSecretInput={setSecretInput}
            tokenInput={tokenInput} setTokenInput={setTokenInput}
            detectProvider={detectProvider} sendTestNotification={sendTestNotification}
            testingNotify={testingNotify} sendTestDigest={sendTestDigest} testingDigest={testingDigest}
            verifyAuth={verifyAuth} verifyingAuth={verifyingAuth} authVerifyResult={authVerifyResult}
            runAuthDiscover={runAuthDiscover} discovering={discovering} discoveryResult={discoveryResult}
          />
        </div>
      </div>

      {/* ---- Footer ---- */}
      <div className="shrink-0 border-t border-gray-200 dark:border-gray-700 px-6 py-4 flex items-center gap-3 bg-white dark:bg-gray-800">
        {variant === "sheet" && onDismiss && (<Button variant="outline" onClick={onDismiss}>Close</Button>)}
        <Button onClick={save} disabled={saving} className="bg-emerald-600 hover:bg-emerald-700 ml-auto" data-testid="settings-save-btn">
          {saving ? "Saving..." : "Save changes"}
        </Button>
      </div>
    </div>
  );
};

/* ======= Tab content router ======= */
const TabContent = (props) => {
  const { tab, form, setForm, project, plans, envs, models, projectAiKeyInput, setProjectAiKeyInput, webhookInfo,
    secretInput, setSecretInput, tokenInput, setTokenInput,
    detectProvider, sendTestNotification, testingNotify, sendTestDigest, testingDigest,
    verifyAuth, verifyingAuth, authVerifyResult, runAuthDiscover, discovering, discoveryResult } = props;
  const update = (patch) => setForm((f) => ({ ...f, ...patch }));

  switch (tab) {
    case "general":      return <GeneralTab form={form} update={update} />;
    case "environments": return <EnvironmentsWithAuthTab form={form} update={update} project={project} envs={envs}
      verifyAuth={verifyAuth} verifyingAuth={verifyingAuth} authVerifyResult={authVerifyResult}
      runAuthDiscover={runAuthDiscover} discovering={discovering} discoveryResult={discoveryResult} />;
    case "datasets":     return <DatasetsManager projectId={project.id} />;
    case "github":       return <GithubTab form={form} update={update} plans={plans} project={project}
      webhookInfo={webhookInfo} secretInput={secretInput} setSecretInput={setSecretInput}
      tokenInput={tokenInput} setTokenInput={setTokenInput} />;
    case "schedule":     return <ScheduleTab form={form} update={update} />;
    case "notify":       return <NotifyTab form={form} update={update} detectProvider={detectProvider}
      sendTestNotification={sendTestNotification} testingNotify={testingNotify}
      sendTestDigest={sendTestDigest} testingDigest={testingDigest} />;
    case "integrations": return <IntegrationsTab projectId={project.id} />;
    case "ai":           return <ProjectAITab form={form} update={update} project={project} models={models}
      projectAiKeyInput={projectAiKeyInput} setProjectAiKeyInput={setProjectAiKeyInput} />;
    case "advanced":     return <AdvancedTab form={form} update={update} />;
    default: return null;
  }
};

/* ======= Tab panels ======= */

const GeneralTab = ({ form, update }) => (
  <div className="space-y-4 max-w-xl">
    <div><Label>Name</Label><Input value={form.name} onChange={(e) => update({ name: e.target.value })} /></div>
    <div><Label>URL</Label><Input value={form.url} onChange={(e) => update({ url: e.target.value })} /></div>
    <div><Label>Description</Label><Textarea value={form.description} onChange={(e) => update({ description: e.target.value })} rows={3} /></div>
    <div className="grid grid-cols-2 gap-4">
      <div><Label>Tech stack</Label><Input value={form.tech_stack} onChange={(e) => update({ tech_stack: e.target.value })} /></div>
      <div><Label>Notes</Label><Textarea value={form.notes} onChange={(e) => update({ notes: e.target.value })} rows={2} placeholder="Private notes..." /></div>
    </div>
    <div><Label>Test data hints</Label><Textarea value={form.test_data_hints} onChange={(e) => update({ test_data_hints: e.target.value })} rows={2} placeholder="e.g. 'use email from domain @example.com'" /></div>
  </div>
);

const ProjectAITab = ({ form, update, project, models, projectAiKeyInput, setProjectAiKeyInput }) => {
  const visionModels = (models || []).filter((m) => m.vision);
  const selectedModel = (models || []).find((m) => m.id === form.model);
  const selectedVision = visionModels.find((m) => m.id === form.vision_model);
  const clearProjectKey = async () => {
    try {
      await api.updateProject(project.id, { openrouter_api_key: "" });
      setProjectAiKeyInput("");
      toast.success("Project AI key cleared");
    } catch (e) {
      toast.error(formatApiErrorDetail(e.response?.data?.detail) || "Failed to clear project key");
    }
  };

  return (
    <div className="space-y-5 max-w-2xl">
      <div className="flex items-center gap-2">
        <Sparkles size={16} className="text-violet-500" />
        <h3 className="font-semibold text-sm">Project AI configuration</h3>
      </div>

      <section className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 p-4 space-y-4">
        <div className="flex items-center gap-2">
          <KeyRound size={15} className="text-emerald-600" />
          <div>
            <div className="text-sm font-medium">Project OpenRouter key</div>
            <div className="text-xs text-gray-500">Overrides your user key only for this project.</div>
          </div>
        </div>
        {project.openrouter_api_key_set ? (
          <div className="flex items-center justify-between gap-3 border border-gray-200 dark:border-gray-700 bg-gray-50 dark:bg-gray-900 p-3">
            <span className="font-mono text-sm">{project.openrouter_api_key_masked}</span>
            <Button type="button" size="sm" variant="outline" onClick={clearProjectKey}>Clear</Button>
          </div>
        ) : (
          <div className="text-xs text-gray-500 border border-dashed border-gray-200 dark:border-gray-700 p-3">
            No project key set. This project will use your user key or the platform key.
          </div>
        )}
        <div>
          <Label>New project key</Label>
          <Input type="password" placeholder="sk-or-..." value={projectAiKeyInput} onChange={(e) => setProjectAiKeyInput(e.target.value)} />
        </div>
      </section>

      <section className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 p-4 space-y-4">
        <div>
          <Label>Default model</Label>
          <Select value={form.model || "inherit"} onValueChange={(v) => update({ model: v === "inherit" ? "" : v })}>
            <SelectTrigger className="w-full"><SelectValue placeholder="Inherit user/global setting" /></SelectTrigger>
            <SelectContent>
              <SelectItem value="inherit">Inherit user/global setting</SelectItem>
              {(models || []).slice(0, 80).map((m) => (
                <SelectItem key={m.id} value={m.id}>{m.name || m.id}</SelectItem>
              ))}
            </SelectContent>
          </Select>
          {selectedModel && <p className="text-xs text-gray-500 mt-1 font-mono">{selectedModel.id}</p>}
        </div>

        <div>
          <Label>Vision model</Label>
          <Select value={form.vision_model || "inherit"} onValueChange={(v) => update({ vision_model: v === "inherit" ? "" : v })}>
            <SelectTrigger className="w-full"><SelectValue placeholder="Auto / inherit" /></SelectTrigger>
            <SelectContent>
              <SelectItem value="inherit">Auto / inherit</SelectItem>
              {visionModels.slice(0, 60).map((m) => (
                <SelectItem key={m.id} value={m.id}>{m.name || m.id}</SelectItem>
              ))}
            </SelectContent>
          </Select>
          {selectedVision && <p className="text-xs text-gray-500 mt-1 font-mono">{selectedVision.id}</p>}
        </div>
      </section>
    </div>
  );
};

/* Environments + Auth merged into one tab */
const EnvironmentsWithAuthTab = ({ form, update, project, envs, verifyAuth, verifyingAuth, authVerifyResult, runAuthDiscover, discovering, discoveryResult }) => (
  <div className="space-y-6 max-w-2xl">
    {/* Environments */}
    <EnvironmentsManager project={project} />

    <Separator />

    {/* Project-level variables */}
    <div>
      <div className="flex items-center gap-2 mb-3">
        <ShieldCheck size={16} className="text-violet-600" />
        <h3 className="font-semibold text-sm">Project Variables</h3>
      </div>
      <p className="text-xs text-gray-500 mb-3">Shared variables accessible in test steps via <code className="bg-gray-100 dark:bg-gray-800 px-1 rounded text-xs">{"{{env.KEY}}"}</code>. Per-environment variables are managed inside each environment row above.</p>
      <EnvVarsManager projectId={project.id} />
    </div>

    <Separator />

    {/* Auth */}
    <div>
      <div className="flex items-center gap-2 mb-3">
        <Lock size={16} className="text-amber-600" />
        <h3 className="font-semibold text-sm">Project Authentication</h3>
        <span className="text-xs text-amber-700 bg-amber-50 px-2 py-0.5 rounded font-mono">{form.auth_type === "none" ? "None" : form.auth_type === "form" ? "Form login" : "Bearer"}</span>
      </div>
      <p className="text-xs text-gray-500 mb-3">Used for login before test execution and auto-discovery crawls.</p>
      <div className="space-y-4">
        <div><Label>Auth type</Label>
          <Select value={form.auth_type} onValueChange={(v) => update({ auth_type: v })}>
            <SelectTrigger className="w-full"><SelectValue /></SelectTrigger>
            <SelectContent><SelectItem value="none">None</SelectItem><SelectItem value="form">Form login</SelectItem><SelectItem value="bearer">Bearer token</SelectItem></SelectContent>
          </Select>
        </div>
        {form.auth_type === "form" && (<>
          <div><Label>Login URL</Label><Input value={form.auth_login_url} onChange={(e) => update({ auth_login_url: e.target.value })} placeholder="https://app.example.com/login" /></div>
          <div className="grid grid-cols-2 gap-4">
            <div><Label>Email / Username</Label><Input value={form.auth_username} onChange={(e) => update({ auth_username: e.target.value })} /></div>
            <div><Label>Password</Label><SecretInput value={form.auth_password} onChange={(e) => update({ auth_password: e.target.value })} /></div>
          </div>
          <div className="text-xs font-mono uppercase tracking-wider text-gray-500 dark:text-gray-400">Custom selectors (optional)</div>
          <div className="grid grid-cols-2 gap-4">
            <div><Label>Username selector</Label><Input value={form.auth_username_selector} onChange={(e) => update({ auth_username_selector: e.target.value })} placeholder="input[type='email']" /></div>
            <div><Label>Password selector</Label><Input value={form.auth_password_selector} onChange={(e) => update({ auth_password_selector: e.target.value })} placeholder="input[type='password']" /></div>
          </div>
          <div className="grid grid-cols-2 gap-4">
            <div><Label>Submit selector</Label><Input value={form.auth_submit_selector} onChange={(e) => update({ auth_submit_selector: e.target.value })} placeholder="button[type='submit']" /></div>
            <div><Label>Success indicator</Label><Input value={form.auth_success_indicator} onChange={(e) => update({ auth_success_indicator: e.target.value })} placeholder="url:/dashboard or text:Welcome" /></div>
          </div>
        </>)}
        {form.auth_type === "bearer" && (<div className="space-y-4">
          <div><Label>Token</Label><SecretInput value={form.auth_bearer_token} onChange={(e) => update({ auth_bearer_token: e.target.value })} /></div>
          <div><Label>Header name</Label><Input value={form.auth_bearer_header} onChange={(e) => update({ auth_bearer_header: e.target.value })} placeholder="Authorization" /></div>
        </div>)}
        {form.auth_type !== "none" && (<div className="flex items-center gap-3 pt-2">
          <Button size="sm" onClick={verifyAuth} disabled={verifyingAuth} className="bg-emerald-600 hover:bg-emerald-700">{verifyingAuth ? "Verifying..." : "Verify login"}</Button>
          <Button size="sm" variant="outline" onClick={runAuthDiscover} disabled={discovering}><Compass size={14} className="mr-1.5" />{discovering ? "Discovering..." : "Discover auth"}</Button>
        </div>)}
        {authVerifyResult && (<div className={`p-3 border text-sm ${authVerifyResult.ok ? "border-emerald-200 bg-emerald-50 text-emerald-800" : "border-red-200 bg-red-50 text-red-800"}`}>{authVerifyResult.message}</div>)}
        {discoveryResult && (<div className="p-3 border border-blue-200 bg-blue-50 text-blue-800 text-sm">Crawled {discoveryResult.pages_crawled} pages. {discoveryResult.modules_added > 0 ? `Added ${discoveryResult.modules_added} modules.` : "No new modules."}</div>)}
      </div>
    </div>
  </div>
);


const GithubTab = ({ form, update, plans, project, webhookInfo, secretInput, setSecretInput, tokenInput, setTokenInput }) => (
  <div className="space-y-5 max-w-xl">
    <div className="flex items-center gap-2"><Github size={16} className="text-slate-600" /><h3 className="font-semibold text-sm">GitHub integration</h3></div>
    <div><Label>Repository (owner/repo)</Label><Input value={form.github_repo} onChange={(e) => update({ github_repo: e.target.value })} placeholder="org/repo" /></div>
    <div><Label>PR preview URL template</Label><Input value={form.preview_url_template} onChange={(e) => update({ preview_url_template: e.target.value })} placeholder="https://pr-{{number}}.preview.example.com" /></div>
    <div><Label>Plan to run on PR</Label>
      <Select value={form.pr_plan_id || "_none"} onValueChange={(v) => update({ pr_plan_id: v === "_none" ? null : v })}>
        <SelectTrigger className="w-full"><SelectValue placeholder="(none)" /></SelectTrigger>
        <SelectContent><SelectItem value="_none">(none)</SelectItem>{plans.map((p) => <SelectItem key={p.id} value={p.id}>{p.name}</SelectItem>)}</SelectContent>
      </Select>
    </div>
    <div><Label>GitHub token</Label>
      <SecretInput
        value={tokenInput}
        onChange={(e) => setTokenInput(e.target.value)}
        onFocus={(e) => { if (e.target.value === "••••••••") e.target.select(); }}
        onReveal={async () => {
          if (tokenInput === "••••••••") {
            try {
              const res = await api.revealProjectSecrets(project.id);
              if (res.github_token) {
                setTokenInput(res.github_token);
              }
            } catch (err) {
              toast.error("Failed to reveal GitHub Token");
            }
          }
        }}
      />
    </div>
    <div><Label>Webhook secret</Label>
      <div className="flex items-center gap-2">
        <SecretInput
          value={secretInput}
          onChange={(e) => setSecretInput(e.target.value)}
          onFocus={(e) => { if (e.target.value === "••••••••") e.target.select(); }}
          onReveal={async () => {
            if (secretInput === "••••••••") {
              try {
                const res = await api.revealProjectSecrets(project.id);
                if (res.webhook_secret) {
                  setSecretInput(res.webhook_secret);
                }
              } catch (err) {
                toast.error("Failed to reveal Webhook Secret");
              }
            }
          }}
        />
        <Button size="sm" variant="outline" onClick={() => { navigator.clipboard.writeText(`/api/github/webhook/${project?.id}`); toast.success("URL copied"); }}><Link2 size={12} className="mr-1" />Copy URL</Button>
      </div>
    </div>
    {webhookInfo?.webhook_url && (<div className="p-3 border border-gray-200 bg-gray-50 text-sm"><div className="font-mono text-xs">Webhook: <span className="text-emerald-700">{webhookInfo.webhook_url}</span></div><div className="font-mono text-xs">Events: {(webhookInfo.events || []).join(", ")}</div></div>)}

    {/* v1.1.0 — change-driven testing on push */}
    <Separator />
    <div className="flex items-center gap-2"><Github size={16} className="text-emerald-600" /><h3 className="font-semibold text-sm">Commit testing</h3></div>
    <div className="flex items-center justify-between py-1.5">
      <div>
        <Label className="cursor-pointer">Test every pushed commit</Label>
        <p className="text-xs text-gray-500 mt-0.5">
          On each push, analyze the commit's diff with AI and run the plan on the
          branch-matched environment. Add a <code className="font-mono">push</code> event to your webhook.
        </p>
      </div>
      <Switch checked={form.commit_testing_enabled} onCheckedChange={(v) => update({ commit_testing_enabled: v })} data-testid="commit-testing-toggle" />
    </div>
    {form.commit_testing_enabled && (
      <div className="space-y-4">
        {/* Add targeted cases toggle */}
        <div className="flex items-center justify-between py-1.5">
          <div>
            <Label className="cursor-pointer">Add targeted cases for changes</Label>
            <p className="text-xs text-gray-500 mt-0.5">
              Let the AI append cases covering exactly what changed (you can edit them like any plan).
            </p>
          </div>
          <Switch checked={form.commit_testing_update_plan} onCheckedChange={(v) => update({ commit_testing_update_plan: v })} data-testid="commit-testing-update-plan-toggle" />
        </div>

        {/* Branch selector (v1.9.1) — dynamic dropdown, reads from GitHub API */}
        <BranchSelector
          projectId={project.id}
          githubRepo={form.github_repo}
          githubToken={tokenInput}
          previewUrlTemplate={form.preview_url_template}
          value={form.watch_branch}
          onChange={(v) => update({ watch_branch: v })}
        />
      </div>
    )}
    <TestRecentCommitsButton project={project} />
  </div>
);

/**
 * BranchSelector (v1.9.1)
 *
 * Fetches all local + remote-tracking branches from the server's git repo
 * via GET /projects/:id/git-branches, then renders:
 *   • A styled Select dropdown when branches are available.
 *     - "All branches" sentinel is first (clears watch_branch).
 *     - The current HEAD branch is labelled "(current)" and sorted first.
 *   • A plain text Input fallback when the server is not a git repo or the
 *     call fails — so the user can still type a branch name manually.
 * The user can also click "Type manually" to switch to free-text mode even
 * when the dropdown is available.
 */
const BranchSelector = ({ projectId, githubRepo, githubToken, previewUrlTemplate, value, onChange }) => {
  const [branches, setBranches] = React.useState(null); // null = loading
  const [currentBranch, setCurrentBranch] = React.useState(null);
  const [source, setSource] = React.useState(null); // "github" | "local" | null
  const [error, setError] = React.useState(false);
  const [customMode, setCustomMode] = React.useState(false);

  React.useEffect(() => {
    let cancelled = false;
    setBranches(null);
    setError(false);
    setSource(null);

    const tokenToPass = (githubToken && githubToken !== "••••••••") ? githubToken : "";

    const timer = setTimeout(() => {
      api.listGitBranches(projectId, githubRepo, tokenToPass, previewUrlTemplate)
        .then((res) => {
          if (cancelled) return;
          const list = Array.isArray(res?.branches) ? res.branches : [];
          setBranches(list);
          setCurrentBranch(res?.current || null);
          setSource(res?.source || null);
          // If saved value isn't in the list, open free-text mode automatically.
          if (value && list.length > 0 && !list.includes(value)) {
            setCustomMode(true);
          }
        })
        .catch(() => { if (!cancelled) setError(true); });
    }, 500); // 500ms debounce

    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId, githubRepo, githubToken, previewUrlTemplate]); // re-fetch when config changes

  const loading = branches === null && !error;
  const hasBranches = !error && Array.isArray(branches) && branches.length > 0;

  // Current branch first, then alphabetical.
  const sorted = hasBranches
    ? [
        ...(currentBranch && branches.includes(currentBranch) ? [currentBranch] : []),
        ...branches.filter((b) => b !== currentBranch),
      ]
    : [];

  return (
    <div className="rounded-lg border border-gray-200 dark:border-gray-700 bg-gray-50/60 dark:bg-gray-800/40 p-4 space-y-3">
      {/* Header row */}
      <div className="flex items-center gap-2">
        <GitBranch size={14} className="text-violet-500" />
        <span className="text-sm font-medium">Watch branch</span>
        {/* Source badge — shows where branches came from */}
        {source === "github" && (
          <span className="text-[10px] font-mono bg-slate-100 dark:bg-slate-800 text-slate-500 dark:text-slate-400 px-1.5 py-0.5 rounded flex items-center gap-1">
            <Github size={9} /> GitHub
          </span>
        )}
        {source === "local" && (
          <span className="text-[10px] font-mono bg-slate-100 dark:bg-slate-800 text-slate-500 dark:text-slate-400 px-1.5 py-0.5 rounded">local git</span>
        )}
        {value && (
          <span className="ml-1 text-[10px] font-mono bg-violet-100 dark:bg-violet-900/40 text-violet-700 dark:text-violet-300 px-2 py-0.5 rounded-full">
            {value}
          </span>
        )}
        {hasBranches && (
          <button
            type="button"
            onClick={() => setCustomMode((m) => !m)}
            className="ml-auto text-[11px] text-gray-400 hover:text-violet-600 dark:hover:text-violet-400 underline underline-offset-2 transition-colors"
            data-testid="watch-branch-mode-toggle"
          >
            {customMode ? "Use dropdown" : "Type manually"}
          </button>
        )}
      </div>

      <p className="text-xs text-gray-500 dark:text-gray-400">
        Restrict commit testing to a specific branch. Leave blank to trigger on <strong>all</strong> branches.
      </p>

      {/* ── Dropdown mode ── */}
      {!customMode && hasBranches && (
        <Select
          value={value || "_all"}
          onValueChange={(v) => onChange(v === "_all" ? "" : v)}
        >
          <SelectTrigger className="w-full font-mono text-sm" data-testid="watch-branch-select">
            <GitBranch size={13} className="mr-2 text-gray-400 shrink-0" />
            <SelectValue placeholder="All branches (no filter)" />
          </SelectTrigger>
          <SelectContent className="max-h-64 overflow-y-auto">
            <SelectItem value="_all">
              <span className="flex items-center gap-2">
                <GitBranch size={12} className="text-amber-500" />
                <span className="text-gray-600 dark:text-gray-300">All branches</span>
                <span className="text-[10px] text-gray-400 italic ml-1">(no filter)</span>
              </span>
            </SelectItem>
            <div className="my-1 border-t border-gray-100 dark:border-gray-700" />
            {sorted.map((b) => (
              <SelectItem key={b} value={b}>
                <span className="flex items-center gap-2 font-mono">
                  <GitBranch size={12} className={b === currentBranch ? "text-emerald-500" : "text-gray-400"} />
                  <span>{b}</span>
                  {b === currentBranch && (
                    <span className="text-[10px] bg-emerald-100 dark:bg-emerald-900/40 text-emerald-700 dark:text-emerald-300 px-1.5 py-0.5 rounded-full font-sans">
                      current
                    </span>
                  )}
                </span>
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      )}

      {/* ── Loading skeleton ── */}
      {loading && (
        <div className="flex items-center gap-2 text-xs text-gray-400 animate-pulse" data-testid="watch-branch-loading">
          <GitBranch size={13} />
          <span>Loading branches…</span>
        </div>
      )}

      {/* ── Free-text / custom / error fallback ── */}
      {(customMode || (!hasBranches && !loading)) && (
        <div className="relative" data-testid="watch-branch-input-wrapper">
          <GitBranch size={13} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-gray-400 pointer-events-none" />
          <Input
            value={value}
            onChange={(e) => onChange(e.target.value.trim())}
            placeholder="e.g. main, develop, release/v2"
            className="pl-8 pr-8 font-mono text-sm"
            data-testid="watch-branch-input"
          />
          {value && (
            <button
              type="button"
              onClick={() => onChange("")}
              className="absolute right-2 top-1/2 -translate-y-1/2 text-gray-400 hover:text-gray-600 dark:hover:text-gray-200 transition-colors"
              aria-label="Clear branch filter"
              data-testid="watch-branch-clear"
            >
              <XIcon size={13} />
            </button>
          )}
        </div>
      )}

      {/* Error / no-branches notice */}
      {error && (
        <p className="text-[11px] text-red-600 dark:text-red-400 flex items-center gap-1">
          <GitBranch size={11} />
          Could not load branches — type a branch name above, or check the GitHub token &amp; repository name.
        </p>
      )}
      {!error && !loading && !hasBranches && !customMode && githubRepo && (
        <p className="text-[11px] text-amber-600 dark:text-amber-400 flex items-center gap-1">
          <GitBranch size={11} />
          No branches returned from <strong>{githubRepo}</strong>. Check that the GitHub token has repo access.
        </p>
      )}

      {/* "Watching all" hint when no value is set */}
      {!value && !loading && (
        <p className="text-[11px] text-amber-600 dark:text-amber-400 flex items-center gap-1">
          <GitBranch size={11} />
          Watching <strong>all branches</strong> — select or type a branch to filter.
        </p>
      )}
    </div>
  );
};

/* v1.1.0 — manual change-testing trigger (a batch of recent commits). */
const TestRecentCommitsButton = ({ project }) => {
  const [busy, setBusy] = React.useState(false);
  const [count, setCount] = React.useState(3);
  const run = async () => {
    setBusy(true);
    try {
      const r = await api.triggerChangeTesting(project.id, { recent: count });
      toast.success(`Analyzing ${r.shas?.length || count} commit(s) — watch the Executions tab`);
    } catch (e) {
      toast.error(formatApiErrorDetail(e.response?.data?.detail) || "Couldn't fetch commits — check repo + token");
    } finally { setBusy(false); }
  };
  return (
    <div className="flex items-center gap-2 pt-1">
      <Button size="sm" variant="outline" onClick={run} disabled={busy} data-testid="test-recent-commits-btn">
        <Send size={12} className="mr-1.5" />{busy ? "Analyzing…" : "Test recent commits now"}
      </Button>
      <Input
        type="number" min={1} max={10} value={count}
        onChange={(e) => setCount(Math.max(1, Math.min(10, Number(e.target.value) || 1)))}
        className="w-16 h-8"
        aria-label="Number of recent commits"
      />
      <span className="text-xs text-gray-500">commit(s)</span>
    </div>
  );
};

const ScheduleTab = ({ form, update }) => (
  <div className="space-y-5 max-w-xl">
    <div className="flex items-center gap-2"><Calendar size={16} className="text-blue-500" /><h3 className="font-semibold text-sm">Test schedule</h3></div>
    <div><Label>Run frequency</Label>
      <Select value={form.schedule} onValueChange={(v) => update({ schedule: v })}>
        <SelectTrigger className="w-full"><SelectValue /></SelectTrigger>
        <SelectContent>{Object.entries(SCHEDULE_LABELS).map(([k, v]) => <SelectItem key={k} value={k}>{v}</SelectItem>)}</SelectContent>
      </Select>
    </div>
    <div className="flex items-center justify-between py-1.5"><Label className="cursor-pointer">Self-heal enabled</Label><Switch checked={form.self_heal_enabled} onCheckedChange={(v) => update({ self_heal_enabled: v })} /></div>
    {form.self_heal_enabled && <div><Label>Retry budget per case</Label><Input type="number" min={1} max={5} value={form.self_heal_retry_budget} onChange={(e) => update({ self_heal_retry_budget: Number(e.target.value) })} /></div>}
  </div>
);

const NotifyTab = ({ form, update, detectProvider, sendTestNotification, testingNotify, sendTestDigest, testingDigest }) => (
  <div className="space-y-5 max-w-xl">
    <div className="flex items-center gap-2"><Bell size={16} className="text-rose-500" /><h3 className="font-semibold text-sm">Notifications</h3></div>
    <div className="flex items-center justify-between py-1.5"><Label className="cursor-pointer">Enable alerts</Label><Switch checked={form.notify_enabled} onCheckedChange={(v) => update({ notify_enabled: v })} /></div>
    {form.notify_enabled && (<>
      <div><Label>Webhook URL</Label><Input value={form.notify_webhook_url} onChange={(e) => update({ notify_webhook_url: e.target.value })} placeholder="https://hooks.slack.com/..." />{form.notify_webhook_url && <div className="mt-1 text-xs font-mono text-gray-500 dark:text-gray-400">{detectProvider(form.notify_webhook_url)}</div>}</div>
      <div><Label>Stuck-case threshold</Label><Input type="number" min={1} max={100} value={form.notify_threshold} onChange={(e) => update({ notify_threshold: Number(e.target.value) })} /></div>
      <Button size="sm" onClick={sendTestNotification} disabled={testingNotify} className="bg-emerald-600 hover:bg-emerald-700"><Send size={12} className="mr-1.5" />{testingNotify ? "Sending..." : "Test alert"}</Button>
    </>)}
    <Separator />
    <div className="flex items-center gap-2"><Mail size={16} className="text-gray-500 dark:text-gray-400" /><h3 className="font-semibold text-sm">Email digests</h3></div>
    <div><Label>Frequency</Label><Select value={form.digest_frequency} onValueChange={(v) => update({ digest_frequency: v })}><SelectTrigger className="w-full"><SelectValue /></SelectTrigger><SelectContent><SelectItem value="off">Off</SelectItem><SelectItem value="daily">Daily</SelectItem><SelectItem value="weekly">Weekly</SelectItem></SelectContent></Select></div>
    {form.digest_frequency !== "off" && (<><div><Label>Recipients</Label><Input value={form.digest_recipients} onChange={(e) => update({ digest_recipients: e.target.value })} placeholder="qa@example.com" /></div><Button size="sm" onClick={sendTestDigest} disabled={testingDigest} className="bg-emerald-600 hover:bg-emerald-700"><Send size={12} className="mr-1.5" />{testingDigest ? "Sending..." : "Test digest"}</Button></>)}
  </div>
);

const AdvancedTab = ({ form, update }) => (
  <div className="space-y-5 max-w-xl">
    <div className="flex items-center gap-2"><Activity size={16} className="text-orange-500" /><h3 className="font-semibold text-sm">Execution settings</h3></div>
    <div className="flex items-center justify-between py-1.5 pt-2"><Label className="cursor-pointer">Auto-discovery signup</Label><Switch checked={form.auto_discovery_signup} onCheckedChange={(v) => update({ auto_discovery_signup: v })} /></div>
    <div><Label>Browser engine</Label><Select value={form.browser_engine} onValueChange={(v) => update({ browser_engine: v })}><SelectTrigger className="w-full"><SelectValue /></SelectTrigger><SelectContent><SelectItem value="chromium">Chromium</SelectItem><SelectItem value="firefox">Firefox</SelectItem><SelectItem value="webkit">WebKit</SelectItem></SelectContent></Select></div>
    <div><Label>Parallelism (1-16)</Label><Input type="number" min={1} max={16} value={form.parallelism} onChange={(e) => update({ parallelism: Number(e.target.value) })} /></div>
    <Separator />
    <div><Label>Dev signup bypass URL</Label><Input value={form.dev_signup_bypass_url} onChange={(e) => update({ dev_signup_bypass_url: e.target.value })} placeholder="https://api.example.com/test/seed-user" /><p className="text-xs text-gray-500 mt-1">POST endpoint to seed a test user without captcha.</p></div>
    <div className="flex items-center justify-between py-1.5"><div><Label className="cursor-pointer">Pause for review before cases</Label><p className="text-xs text-gray-500 mt-0.5">Review discovered areas before LLM generates cases</p></div><Switch checked={form.pause_for_review_before_cases} onCheckedChange={(v) => update({ pause_for_review_before_cases: v })} /></div>
  </div>
);
