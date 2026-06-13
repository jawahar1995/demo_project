import React, { useEffect, useMemo, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../lib/api";
import ApiTokensManager from "../components/ApiTokensManager";
import { Input } from "../components/ui/input";
import { Label } from "../components/ui/label";
import { Button } from "../components/ui/button";
import { Switch } from "../components/ui/switch";
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectLabel,
  SelectTrigger,
  SelectValue,
} from "../components/ui/select";
import { ProjectSettingsContent } from "../components/ProjectSettingsContent";
import OrgSettingsTab from "../components/settings/OrgSettingsTab";
import {
  Sparkles, Save, KeyRound, Trash, Mail, Send, AlertTriangle,
  ExternalLink, Zap, DollarSign, Database, CheckCircle2, XCircle,
  FolderOpen, Activity, CreditCard, MessageSquare,
} from "lucide-react";
import TeamsAgentSettings from "../components/settings/TeamsAgentSettings";
import SubscriptionPanel from "../components/SubscriptionPanel";
import { toast } from "sonner";
import { useAuth } from "../lib/AuthContext";
import { formatApiErrorDetail } from "../lib/utils";

const GLOBAL_NAV = [
  { id: "billing", label: "Plan & billing", icon: CreditCard, color: "text-emerald-500" },
  { id: "ai", label: "AI & Model", icon: Sparkles, color: "text-violet-500" },
  { id: "apikeys", label: "API keys & tokens", icon: KeyRound, color: "text-amber-500" },
  { id: "digests", label: "Email digests", icon: Mail, color: "text-blue-500" },
  { id: "teams-agent", label: "Teams agent", icon: MessageSquare, color: "text-indigo-500" },
  { id: "storage", label: "Object storage", icon: Database, color: "text-teal-500", adminOnly: true },
  { id: "workers", label: "Workers", icon: Activity, color: "text-orange-500", adminOnly: true },
];

export function visibleGlobalSettingsNav(isAdmin) {
  return GLOBAL_NAV.filter((item) => !item.adminOnly || isAdmin);
}

export default function Settings() {
  const { isAdmin } = useAuth();
  const [searchParams] = useSearchParams();
  const section = searchParams.get("section");
  const [tab, setTab] = useState("global");

  return (
    <div className="flex flex-col h-[calc(100vh-3.5rem)]">
      {/* Top-level tabs */}
      <div className="flex items-center gap-1 px-4 sm:px-6 lg:px-8 pt-4 pb-0 border-b border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 shrink-0">
        <button
          onClick={() => setTab("global")}
          className={`px-4 py-2 text-sm font-medium border-b-2 transition-colors ${tab === "global" ? "border-emerald-600 text-emerald-800 dark:text-emerald-300" : "border-transparent text-gray-500 dark:text-gray-400 hover:text-gray-700 dark:hover:text-gray-200"}`}
        >
          Global Settings
        </button>
        <button
          onClick={() => setTab("project")}
          className={`px-4 py-2 text-sm font-medium border-b-2 transition-colors ${tab === "project" ? "border-emerald-600 text-emerald-800" : "border-transparent text-gray-500 hover:text-gray-700 dark:text-gray-200"}`}
        >
          Project Settings
        </button>
        <button
          onClick={() => setTab("org")}
          className={`px-4 py-2 text-sm font-medium border-b-2 transition-colors ${tab === "org" ? "border-emerald-600 text-emerald-800 dark:text-emerald-300" : "border-transparent text-gray-500 dark:text-gray-400 hover:text-gray-700 dark:hover:text-gray-200"}`}
          data-testid="settings-org-tab-trigger"
        >
          Organization
        </button>
      </div>

      <div className="flex-1 overflow-auto">
        {tab === "global"
          ? <GlobalSettings isAdmin={isAdmin} initialSection={section} />
          : tab === "project"
            ? <ProjectSettingsPanel />
            : <OrgSettingsTab />}
      </div>
    </div>
  );
}

/* ==================== Global Settings ==================== */
function GlobalSettings({ isAdmin, initialSection }) {
  const visibleNav = useMemo(
    () => visibleGlobalSettingsNav(isAdmin),
    [isAdmin],
  );
  const [nav, setNav] = useState(
    initialSection && GLOBAL_NAV.some((item) => item.id === initialSection && (!item.adminOnly || isAdmin))
      ? initialSection
      : "billing"
  );

  useEffect(() => {
    if (!visibleNav.some((item) => item.id === nav)) {
      setNav("billing");
    }
  }, [nav, visibleNav]);

  return (
    <div className="flex h-full overflow-hidden">
      <nav className="w-48 shrink-0 border-r border-gray-100 dark:border-gray-800 py-3 overflow-y-auto bg-gray-50/50 dark:bg-gray-900/50">
        {visibleNav.map((item) => {
          const Icon = item.icon;
          const active = nav === item.id;
          return (
            <button
              key={item.id}
              onClick={() => setNav(item.id)}
              className={`w-full flex items-center gap-2.5 px-4 py-2 text-sm text-left transition-colors ${active ? "bg-white dark:bg-gray-800 border-r-2 border-emerald-600 text-emerald-800 dark:text-emerald-300 font-medium" : "text-gray-600 dark:text-gray-400 hover:text-gray-900 dark:hover:text-gray-200 hover:bg-white dark:hover:bg-gray-700/80"}`}
            >
              <Icon size={15} className={active ? "text-emerald-600" : item.color} />
              <span>{item.label}</span>
            </button>
          );
        })}
      </nav>

      <div className="flex-1 overflow-y-auto p-6">
        {nav === "billing" && <SubscriptionPanel />}
        {nav === "ai" && <GlobalAIRoot />}
        {nav === "apikeys" && <ApiTokensManager />}
        {nav === "digests" && <GlobalDigests />}
        {nav === "teams-agent" && <TeamsAgentSettings />}
        {nav === "storage" && isAdmin && <SectionErrorBoundary name="storage" label="Object storage"><ObjectStorageSection isAdmin={isAdmin} /></SectionErrorBoundary>}
        {nav === "workers" && isAdmin && <SectionErrorBoundary name="workers" label="Workers"><ExecutionWorkersSection /></SectionErrorBoundary>}
      </div>
    </div>
  );
}

/* ===== Global AI tab (OpenRouter + model) ===== */
function GlobalAIRoot() {
  const navigate = useNavigate();
  const [s, setS] = useState(null);
  const [models, setModels] = useState([]);
  const [keyInput, setKeyInput] = useState("");
  const [saving, setSaving] = useState(false);
  // Phase 7.5 — "Test connection" probe state.
  const [probing, setProbing] = useState(false);
  const [probeResult, setProbeResult] = useState(null); // { ok, verdict, message, balance?, model? } | null
  // Phase 7.5 — credits-pill mirror on the Settings page.
  const [credits, setCredits] = useState(null);
  const [creditsLoading, setCreditsLoading] = useState(false);
  const visionModels = useMemo(() => models.filter((m) => m.vision), [models]);
  const selectedVisionModel = useMemo(
    () => visionModels.find((m) => m.id === s?.vision_model) || null,
    [s?.vision_model, visionModels],
  );

  const load = async () => {
    const data = await api.getSettings();
    setS(data);
    const m = await api.listModels();
    setModels(m.models || []);
  };
  const loadCredits = async () => {
    setCreditsLoading(true);
    try {
      const c = await api.creditsStatus();
      setCredits(c);
    } catch (e) {
      // keep previous state
    } finally {
      setCreditsLoading(false);
    }
  };
  useEffect(() => { load(); loadCredits(); }, []);

  const testConnection = async () => {
    setProbing(true);
    setProbeResult(null);
    try {
      const r = await api.openrouterTest();
      setProbeResult(r);
      // Side-effect: refresh the pill so balance changes after a
      // top-up are reflected without a manual click.
      loadCredits();
    } catch (e) {
      setProbeResult({
        ok: false,
        verdict: "error",
        message: formatApiErrorDetail(e?.response?.data?.detail) || e?.message || "Probe failed",
      });
    } finally {
      setProbing(false);
    }
  };

  const save = async () => {
    if (!s) return;
    setSaving(true);
    try {
      const visionModel = s.vision_model && visionModels.some((m) => m.id === s.vision_model)
        ? s.vision_model
        : "";
      const body = { model: s.model, vision_model: visionModel };
      if (keyInput.trim()) body.openrouter_api_key = keyInput.trim();
      await api.saveSettings(body);
      toast.success("Settings saved");
      setKeyInput("");
      load();
    } catch (e) {
      toast.error(formatApiErrorDetail(e.response?.data?.detail) || "Save failed");
    } finally { setSaving(false); }
  };

  const clearKey = async () => {
    try {
      await api.clearOpenRouterKey(); toast.success("Key cleared"); load();
    } catch (e) { toast.error(formatApiErrorDetail(e.response?.data?.detail) || "Failed"); }
  };

  if (!s) return <div className="text-sm text-gray-400 dark:text-gray-500 dark:text-gray-400">Loading...</div>;

  const selectedModel = models.find((m) => m.id === s.model) || null;
  const keySource = s.openrouter_key_source || (s.openrouter_api_key_set ? "personal" : "none");
  const noLlm = keySource === "none";
  const isPlatform = keySource === "platform";

  return (
    <div className="space-y-6 max-w-2xl">
      {noLlm && (
        <div className="border border-red-300 bg-red-50 text-red-900 p-4 flex gap-3" data-testid="ai-blocked-banner">
          <AlertTriangle size={18} className="mt-0.5 shrink-0" />
          <div className="text-sm">
            <div className="font-semibold">AI is blocked on this workspace.</div>
            <div className="mt-1 text-[13px]">
              Discovery, plan generation, and self-heal will fail without an OpenRouter key.
              Get one at <a href="https://openrouter.ai/keys" target="_blank" rel="noreferrer" className="underline">openrouter.ai/keys</a>.
            </div>
          </div>
        </div>
      )}

      <section className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 p-6">
        <div className="flex items-center justify-between gap-2 mb-4 flex-wrap">
          <div className="flex items-center gap-2">
            <KeyRound size={16} className="text-emerald-600" />
            <h2 className="font-heading text-lg font-bold dark:text-gray-100">OpenRouter API key</h2>
          </div>
          <div className="flex items-center gap-2">
            {/* Phase 7.5 — credits pill mirror. Same data as the
                top-nav pill, but anchored on the Settings page so
                users diagnosing a 503 don't have to scroll up. */}
            {credits && (
              <button
                type="button"
                onClick={loadCredits}
                disabled={creditsLoading}
                className={`inline-flex items-center gap-1.5 px-2 py-1 text-[11px] font-mono uppercase tracking-wider border transition-colors ${credits.status === "exhausted" || credits.status === "no_provider"
                  ? "bg-red-50 border-red-200 text-red-700 hover:bg-red-100"
                  : credits.status === "low"
                    ? "bg-amber-50 border-amber-200 text-amber-800 hover:bg-amber-100"
                    : "bg-emerald-50 border-emerald-200 text-emerald-800 hover:bg-emerald-100"
                  } disabled:opacity-60`}
                data-testid="openrouter-credits-pill"
                title="Click to refresh"
              >
                <DollarSign size={11} />
                {creditsLoading
                  ? "Refreshing…"
                  : credits.balance !== null && credits.balance !== undefined
                    ? `$${credits.balance.toFixed(2)} · ${credits.total_credits ? Math.round(((credits.total_credits - credits.total_usage) / credits.total_credits) * 100) : 100}%`
                    : credits.status === "no_provider"
                      ? "No key"
                      : "—"}
              </button>
            )}
            <KeySourceBadge source={keySource} />
          </div>
        </div>
        <p className="text-sm text-gray-600 dark:text-gray-300 mb-4">
          Get your key at <a href="https://openrouter.ai/keys" target="_blank" rel="noreferrer" className="text-emerald-600 dark:text-emerald-400 underline">openrouter.ai/keys</a>.
        </p>
        {isPlatform && (
          <div className="text-xs text-sky-800 bg-sky-50 border border-sky-200 p-3 mb-4" data-testid="platform-key-notice">
            <span className="font-semibold">Using platform-provided OpenRouter key.</span> Add your own below for unlimited usage.
          </div>
        )}
        {s.openrouter_api_key_set ? (
          <div className="flex items-center justify-between p-3 bg-gray-50 dark:bg-gray-900 border border-gray-200 dark:border-gray-700 mb-4">
            <div className="font-mono text-sm" data-testid="current-or-key">{s.openrouter_api_key_masked}</div>
            {keySource === "personal" && (
              <Button size="sm" variant="outline" onClick={clearKey} data-testid="clear-or-key-btn"><Trash size={14} className="mr-1" />Clear</Button>
            )}
          </div>
        ) : (
          <div className="text-xs text-amber-700 bg-amber-50 border border-amber-200 p-3 mb-4">No OpenRouter key configured.</div>
        )}
        <Label>{isPlatform ? "Your own key" : "New key"}</Label>
        <Input type="password" placeholder="sk-or-..." value={keyInput} onChange={(e) => setKeyInput(e.target.value)} data-testid="or-key-input" />

        {/* Phase 7.5 — Test connection probe. Hits
            /api/system/openrouter/test (a thin wrapper around the
            existing fetch_openrouter_credits()) and shows an inline
            ✅ / ❌ verdict so users can self-diagnose key issues
            before clicking Save. */}
        <div className="mt-3 flex items-center gap-3 flex-wrap">
          <Button
            type="button"
            size="sm"
            variant="outline"
            onClick={testConnection}
            disabled={probing || (noLlm && !keyInput.trim())}
            data-testid="openrouter-test-connection"
          >
            <Zap size={14} className="mr-1.5" />
            {probing ? "Testing…" : "Test connection"}
          </Button>
          {probeResult && (
            <div
              className={`text-xs font-mono flex items-center gap-1.5 ${probeResult.ok ? "text-emerald-700 dark:text-emerald-400" : "text-red-700 dark:text-red-400"
                }`}
              data-testid="openrouter-test-result"
              data-verdict={probeResult.verdict}
            >
              {probeResult.ok ? <CheckCircle2 size={13} /> : <XCircle size={13} />}
              <span>
                {probeResult.ok
                  ? `Valid · $${(probeResult.balance ?? 0).toFixed(2)} remaining${probeResult.model ? ` · ${probeResult.model}` : ""}`
                  : `${probeResult.verdict === "no_key" ? "No key" : probeResult.verdict === "invalid" ? "Invalid" : "Error"}: ${probeResult.message}`}
              </span>
            </div>
          )}
        </div>

        {/* Phase 8 — replay onboarding link. Clears
            `user_prefs.onboarded_at` so the next /login lands on
            /onboarding. Does NOT reset `onboarding_runs_used` —
            the free-run is permanently spent. */}
        <div className="mt-6 pt-4 border-t border-gray-200 dark:border-gray-700">
          <button
            type="button"
            onClick={async () => {
              try {
                await api.onboardingReset();
                toast.success("Restarting onboarding…");
                navigate("/onboarding");
              } catch (e) {
                toast.error("Couldn't reset onboarding");
              }
            }}
            className="text-xs font-mono text-gray-600 dark:text-gray-300 hover:underline"
            data-testid="onboarding-replay-link"
          >
            ↻ Replay onboarding tour
          </button>
        </div>
      </section>

      <ModelPickerSection models={models} selectedId={s.model} selected={selectedModel} onChange={(v) => setS({ ...s, model: v })} />

      {/* v1.1.0 — vision model for image-bearing calls (failure-screenshot
          heal, change analysis). Vision-capable models are listed first
          by the backend; "Auto" uses the main model if it can see,
          otherwise the platform default vision model. */}
      <section className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 p-6" data-testid="vision-model-section">
        <div className="flex items-center gap-2 mb-1">
          <Sparkles size={16} className="text-violet-500" />
          <h2 className="font-heading text-lg font-bold dark:text-gray-100">Vision model</h2>
        </div>
        <p className="text-sm text-gray-600 dark:text-gray-300 mb-3">
          Used when Greenlight sends a failure screenshot to the AI — self-heal and
          Fix-with-AI ground their rewrites in what the page actually looked like.
          {s.effective_vision_model && (
            <> Currently resolving to <code className="text-xs font-mono text-violet-600 dark:text-violet-400">{s.effective_vision_model}</code>.</>
          )}
        </p>
        <Select
          value={s.vision_model || "auto"}
          onValueChange={(v) => setS({ ...s, vision_model: v === "auto" ? "" : v })}
        >
          <SelectTrigger className="w-full" data-testid="vision-model-select">
            <SelectValue placeholder="Auto (recommended)" />
          </SelectTrigger>
          <SelectContent>
            <SelectGroup>
              <SelectLabel>Vision model</SelectLabel>
              <SelectItem value="auto">
                Auto — main model if vision-capable, else platform default
              </SelectItem>
              {visionModels.slice(0, 40).map((m) => (
                <SelectItem key={m.id} value={m.id}>
                  <div className="flex flex-col gap-0.5 py-0.5">
                    <span className="font-medium">{m.name}</span>
                    <span className="text-[11px] text-gray-500 font-mono">
                      in {priceLabel(m.input_price)}/1M · out {priceLabel(m.output_price)}/1M
                    </span>
                  </div>
                </SelectItem>
              ))}
            </SelectGroup>
          </SelectContent>
        </Select>
        {selectedVisionModel && (
          <div className="mt-3 flex flex-wrap items-center gap-3 text-[11px] text-gray-600 dark:text-gray-300">
            <span className="flex items-center gap-1 font-mono">
              <DollarSign size={11} />input {priceLabel(selectedVisionModel.input_price)}/1M
            </span>
            <span className="flex items-center gap-1 font-mono">
              <DollarSign size={11} />output {priceLabel(selectedVisionModel.output_price)}/1M
            </span>
            {selectedVisionModel.context ? (
              <span className="flex items-center gap-1 font-mono">
                <Zap size={11} />{(selectedVisionModel.context / 1000).toFixed(0)}K ctx
              </span>
            ) : null}
            <a
              href={`https://openrouter.ai/models/${selectedVisionModel.id}`}
              target="_blank"
              rel="noreferrer"
              className="flex items-center gap-1 text-violet-700 hover:underline"
            >
              <ExternalLink size={11} />Pricing &amp; docs
            </a>
          </div>
        )}
        {visionModels.length === 0 && (
          <p className="text-xs text-amber-700 dark:text-amber-400 mt-2">
            No vision-capable models were returned by OpenRouter. Auto will use the platform fallback.
          </p>
        )}
        {!s.model_supports_vision && !s.vision_model && (
          <p className="text-xs text-amber-700 dark:text-amber-400 mt-2">
            Your main model can't read images — screenshot-based healing will use{" "}
            <code className="font-mono">{s.effective_vision_model}</code>.
          </p>
        )}
      </section>

      <Button onClick={save} disabled={saving} className="bg-emerald-600 hover:bg-emerald-700" data-testid="save-settings-btn">
        <Save size={14} className="mr-2" />{saving ? "Saving..." : "Save AI settings"}
      </Button>
    </div>
  );
}

/* ===== Global Digests tab ===== */
function GlobalDigests() {
  const [s, setS] = useState(null);
  const [testRecipient, setTestRecipient] = useState("");
  const [testingEmail, setTestingEmail] = useState(false);
  const [testingGlobal, setTestingGlobal] = useState(false);
  const [saving, setSaving] = useState(false);

  useEffect(() => { api.getSettings().then(setS); }, []);

  const save = async () => {
    if (!s) return;
    setSaving(true);
    try {
      const body = {
        digest_global_enabled: !!s.digest_global_enabled,
        digest_global_frequency: s.digest_global_frequency || "weekly",
        digest_global_recipients: s.digest_global_recipients || "",
      };
      await api.saveSettings(body);
      toast.success("Digest settings saved");
      api.getSettings().then(setS);
    } catch (e) {
      toast.error(formatApiErrorDetail(e.response?.data?.detail) || "Save failed");
    } finally { setSaving(false); }
  };

  const sendGlobalDigestNow = async () => {
    setTestingGlobal(true);
    try {
      const body = {
        digest_global_enabled: !!s.digest_global_enabled,
        digest_global_frequency: s.digest_global_frequency || "weekly",
        digest_global_recipients: s.digest_global_recipients || "",
      };
      await api.saveSettings(body);
      const res = await api.digestGlobalTest(s.digest_global_frequency || "weekly");
      if (res.ok) toast.success(`Rollup sent for ${res.projects_count || 0} projects`);
      else toast.error(res.message || "Send failed");
    } catch (e) {
      toast.error(formatApiErrorDetail(e.response?.data?.detail) || "Send failed");
    } finally { setTestingGlobal(false); }
  };

  const sendVerificationEmailTest = async () => {
    if (!s || !testRecipient.trim()) return;
    setTestingEmail(true);
    try {
      const res = await api.testEmailSettings({
        recipient: testRecipient.trim(),
        kind: "verification",
      });
      if (res.sent) toast.success(`Verification test sent from ${res.from || "configured sender"}`);
      else toast.error(res.message || "Email test failed");
      api.getSettings().then(setS);
    } catch (e) {
      toast.error(formatApiErrorDetail(e.response?.data?.detail) || "Email test failed");
    } finally { setTestingEmail(false); }
  };

  if (!s) return <div className="text-sm text-gray-400">Loading...</div>;
  const systemFrom = s.digest_from_email || "Greenlight <noreply@greenlightyourapp.com>";

  return (
    <div className="space-y-6 max-w-2xl">
      <section className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 p-6">
        <div className="flex items-center gap-2 mb-4"><Mail size={16} className="text-emerald-600" /><h2 className="font-heading text-lg font-bold dark:text-gray-100">Email delivery</h2></div>

        <div className="mb-4 rounded-md border border-emerald-200 bg-emerald-50 p-3 dark:border-emerald-900/50 dark:bg-emerald-950/30">
          <Label>System sender</Label>
          <div className="mt-1 break-all font-mono text-xs text-emerald-900 dark:text-emerald-100" data-testid="digest-system-from">{systemFrom}</div>
          <p className="mt-1 text-xs text-emerald-800/80 dark:text-emerald-200/80">Email provider credentials are managed by deployment configuration.</p>
        </div>

        <div className="border-t border-gray-200 pt-4 mb-4">
          <div className="text-sm font-semibold">Verification email test</div>
          <p className="text-xs text-gray-500 dark:text-gray-400 mt-0.5">Sends through the system email channel used by signup confirmation and password reset.</p>
          <div className="grid grid-cols-1 sm:grid-cols-[1fr_auto] gap-2 mt-3">
            <Input
              type="email"
              placeholder="you@company.com"
              value={testRecipient}
              onChange={(e) => setTestRecipient(e.target.value)}
              data-testid="email-test-recipient-input"
            />
            <Button type="button" variant="outline" onClick={sendVerificationEmailTest} disabled={testingEmail || !testRecipient.includes("@")} className="gap-2" data-testid="email-verification-test-btn">
              <Send size={12} />{testingEmail ? "Sending..." : "Send test"}
            </Button>
          </div>
        </div>

        <div className="border-t border-gray-200 pt-4">
          <div className="flex items-center justify-between mb-2">
            <div>
              <div className="text-sm font-semibold">Global rollup digest</div>
              <p className="text-xs text-gray-500 dark:text-gray-400 mt-0.5">One email covering all projects.</p>
            </div>
            <Switch checked={!!s.digest_global_enabled} onCheckedChange={(v) => setS({ ...s, digest_global_enabled: v })} data-testid="digest-global-enabled-toggle" />
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-[160px_1fr] gap-3 mt-3">
            <div>
              <Label>Frequency</Label>
              <Select value={s.digest_global_frequency || "weekly"} onValueChange={(v) => setS({ ...s, digest_global_frequency: v })}>
                <SelectTrigger data-testid="digest-global-frequency-select"><SelectValue /></SelectTrigger>
                <SelectContent><SelectItem value="daily">Daily</SelectItem><SelectItem value="weekly">Weekly</SelectItem></SelectContent>
              </Select>
            </div>
            <div><Label>Recipients</Label><Input placeholder="leadership@team.com" value={s.digest_global_recipients || ""} onChange={(e) => setS({ ...s, digest_global_recipients: e.target.value })} data-testid="digest-global-recipients-input" /></div>
          </div>
          <Button type="button" variant="outline" onClick={sendGlobalDigestNow} disabled={testingGlobal || !(s.digest_global_recipients || "").includes("@")} className="gap-2 mt-3" data-testid="digest-global-test-btn">
            <Send size={12} />{testingGlobal ? "Sending..." : "Send rollup now"}
          </Button>
        </div>
      </section>
      <Button onClick={save} disabled={saving} className="bg-emerald-600 hover:bg-emerald-700">
        <Save size={14} className="mr-2" />{saving ? "Saving..." : "Save digest settings"}
      </Button>
    </div>
  );
}

/* ===================== Project Settings Panel ===================== */
function ProjectSettingsPanel() {
  const [project, setProject] = useState(null);
  const [projects, setProjects] = useState([]);
  const [projectId, setProjectId] = useState("");
  const [projectsLoading, setProjectsLoading] = useState(true);
  const [projectsError, setProjectsError] = useState("");
  const [projectLoading, setProjectLoading] = useState(false);

  useEffect(() => {
    setProjectsLoading(true);
    setProjectsError("");
    api.listProjects()
      .then((items) => setProjects(Array.isArray(items) ? items : items?.items || []))
      .catch(() => {
        setProjects([]);
        setProjectsError("Failed to load projects.");
      })
      .finally(() => setProjectsLoading(false));
  }, []);

  useEffect(() => {
    if (!projectId) { setProject(null); return; }
    setProjectLoading(true);
    api.getProject(projectId)
      .then(setProject)
      .catch(() => { toast.error("Failed to load project"); setProject(null); })
      .finally(() => setProjectLoading(false));
  }, [projectId]);

  if (!projectId) {
    return (
      <div className="flex-1 flex items-center justify-center">
        <div className="text-center space-y-4">
          <FolderOpen size={40} className="text-gray-300 mx-auto" />
          <p className="text-sm text-gray-500 dark:text-gray-400">
            {projectsLoading ? "Loading projects..." : projectsError || "Select a project to configure its settings"}
          </p>
          <Select value="" onValueChange={setProjectId}>
            <SelectTrigger className="w-64 mx-auto" disabled={projectsLoading || projects.length === 0}><SelectValue placeholder={projects.length ? "Choose a project..." : "No projects available"} /></SelectTrigger>
            <SelectContent>
              {projects.map((p) => <SelectItem key={p.id} value={p.id}>{p.name}</SelectItem>)}
            </SelectContent>
          </Select>
        </div>
      </div>
    );
  }

  return (
    <div className="flex flex-col h-full overflow-hidden">
      {/* Project selector bar */}
      <div className="flex items-center gap-3 px-6 py-2 border-b border-gray-100 dark:border-gray-700 bg-white dark:bg-gray-800 shrink-0">
        <span className="text-xs font-mono uppercase tracking-wider text-gray-400 dark:text-gray-500">Project</span>
        <Select value={projectId} onValueChange={setProjectId}>
          <SelectTrigger className="w-56 h-8 text-xs"><SelectValue /></SelectTrigger>
          <SelectContent>
            {projects.map((p) => <SelectItem key={p.id} value={p.id}>{p.name}</SelectItem>)}
          </SelectContent>
        </Select>
      </div>
      {/* Shared project settings content */}
      {projectLoading ? (
        <div className="p-6 text-sm text-gray-400">Loading selected project...</div>
      ) : (
        <ProjectSettingsContent project={project} variant="inline" />
      )}
    </div>
  );
}

/* ====== Reused helpers from original Settings ====== */

function ModelPickerSection({ models, selectedId, selected, onChange }) {
  const grouped = useMemo(() => {
    const by = {};
    for (const m of models) {
      const p = m.provider || (m.id || "").split("/")[0] || "other";
      if (!by[p]) by[p] = [];
      by[p].push(m);
    }
    for (const k of Object.keys(by)) { by[k].sort((a, b) => (a.input_price || 0) + (a.output_price || 0) - (b.input_price || 0) - (b.output_price || 0)); }
    const preferred = ["anthropic", "openai", "google", "meta-llama", "deepseek", "x-ai"];
    return Object.entries(by).sort(([a], [b]) => {
      const ai = preferred.indexOf(a), bi = preferred.indexOf(b);
      if (ai !== -1 && bi !== -1) return ai - bi;
      if (ai !== -1) return -1; if (bi !== -1) return 1;
      return a.localeCompare(b);
    });
  }, [models]);

  const selBadge = selected ? tierBadge(selected) : null;

  return (
    <section className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 p-6">
      <div className="flex items-center gap-2 mb-1"><Sparkles size={16} className="text-emerald-600" /><h2 className="font-heading text-lg font-bold dark:text-gray-100">Model</h2></div>
      <p className="text-sm text-gray-600 dark:text-gray-300 mb-4">Pick the LLM for discovery, plan gen, self-heal. Prices per <b>1M tokens</b>.</p>
      <Label>Default model (OpenRouter)</Label>
      <Select value={selectedId} onValueChange={onChange}>
        <SelectTrigger data-testid="model-select" className="h-auto py-2"><SelectValue>{selected ? <div className="flex items-center gap-2 text-left"><span className="font-medium">{selected.name}</span><span className="text-[10px] font-mono text-gray-500 hidden sm:inline">{selected.id}</span>{selBadge && <span className={`text-[10px] px-1.5 py-0.5 ${selBadge.className}`}>{selBadge.label}</span>}</div> : <span className="text-gray-500 dark:text-gray-400">Select a model…</span>}</SelectValue></SelectTrigger>
        <SelectContent className="max-h-[420px]">
          {grouped.map(([providerKey, list]) => {
            const info = PROVIDER_META[providerKey] || { label: providerKey || "Other", blurb: "" };
            return (<SelectGroup key={providerKey}><SelectLabel className="flex items-baseline gap-2 text-[11px] uppercase tracking-wider text-gray-500 dark:text-gray-400"><span className="font-bold text-gray-700 dark:text-gray-200">{info.label}</span></SelectLabel>
              {list.map((m) => { const badge = tierBadge(m); return (<SelectItem key={m.id} value={m.id} data-testid={`model-opt-${m.id}`}><div className="flex flex-col gap-0.5 py-0.5"><div className="flex items-center gap-2"><span className="font-medium">{m.name}</span>{badge && <span className={`text-[10px] px-1.5 py-0.5 ${badge.className}`}>{badge.label}</span>}</div><div className="flex items-center gap-3 text-[11px] text-gray-500 font-mono"><span className="flex items-center gap-1"><DollarSign size={10} />in {priceLabel(m.input_price)}</span><span className="flex items-center gap-1"><DollarSign size={10} />out {priceLabel(m.output_price)}</span>{m.context ? <span className="flex items-center gap-1"><Zap size={10} />{(m.context / 1000).toFixed(0)}K ctx</span> : null}</div></div></SelectItem>); })}
            </SelectGroup>);
          })}
        </SelectContent>
      </Select>
      {selected && (<div className="mt-3 flex flex-wrap items-center gap-3 text-[11px] text-gray-600 dark:text-gray-300">
        <span className="flex items-center gap-1 font-mono"><DollarSign size={11} />input {priceLabel(selected.input_price)}/1M</span>
        <span className="flex items-center gap-1 font-mono"><DollarSign size={11} />output {priceLabel(selected.output_price)}/1M</span>
        {selected.context ? <span className="flex items-center gap-1 font-mono"><Zap size={11} />{(selected.context / 1000).toFixed(0)}K ctx</span> : null}
        <a href={`https://openrouter.ai/models/${selected.id}`} target="_blank" rel="noreferrer" className="flex items-center gap-1 text-emerald-700 hover:underline"><ExternalLink size={11} />Pricing &amp; docs</a>
      </div>)}
    </section>
  );
}

function ObjectStorageSection({ isAdmin }) {
  const [info, setInfo] = useState(null); const [probe, setProbe] = useState(null); const [probing, setProbing] = useState(false);
  useEffect(() => { api.request("GET", "/storage/info").then(setInfo).catch(() => setInfo({ backend: "unknown" })); }, []);
  const testWrite = async () => { setProbing(true); try { setProbe(await api.request("POST", "/storage/test-write")); } catch (e) { setProbe({ ok: false, error: formatApiErrorDetail(e?.response?.data?.detail) || "Test failed" }); } finally { setProbing(false); } };
  return (
    <section className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 p-6" data-testid="object-storage-section">
      <div className="flex items-center gap-2 mb-4"><Database size={16} className="text-emerald-600" /><h2 className="font-heading text-lg font-bold dark:text-gray-100">Object storage</h2></div>
      <p className="text-sm text-gray-600 dark:text-gray-300 mb-4">Screenshots, videos, trace.zip files.</p>
      {info ? (<div className="space-y-2 text-sm font-mono">
        <div className="flex items-center gap-2"><span className="text-gray-500 w-32">Backend</span><span className="font-semibold">{info.backend === "s3" ? "S3" : info.backend === "local" ? "Local disk" : info.backend}</span></div>
        {info.backend === "s3" && <><div className="flex items-center gap-2"><span className="text-gray-500 w-32">Bucket</span><span>{info.bucket}</span></div><div className="flex items-center gap-2"><span className="text-gray-500 w-32">Region</span><span>{info.region}</span></div></>}
        {isAdmin && <div className="pt-3"><Button onClick={testWrite} disabled={probing} variant="outline" size="sm">{probing ? "Probing…" : "Test write"}</Button>{probe && <div className={`mt-2 inline-flex items-center gap-2 px-2 py-1 text-xs ${probe.ok ? "text-emerald-700 bg-emerald-50 border border-emerald-200" : "text-rose-700 bg-rose-50 border border-rose-200"}`}>{probe.ok ? <CheckCircle2 size={12} /> : <XCircle size={12} />}{probe.ok ? "Round-trip OK" : `Failed: ${probe.error || "unknown"}`}</div>}</div>}
      </div>) : <div className="text-sm text-gray-400 font-mono">Loading…</div>}
    </section>
  );
}

function ExecutionWorkersSection() {
  const [snap, setSnap] = useState(null); const [err, setErr] = useState(null);
  useEffect(() => { let c = false; const tick = async () => { try { const r = await api.request("GET", "/admin/workers"); if (!c) { setSnap(r); setErr(null); } } catch (e) { if (!c) setErr(formatApiErrorDetail(e?.response?.data?.detail) || "Failed"); } }; tick(); const id = setInterval(tick, 10000); return () => { c = true; clearInterval(id); }; }, []);
  const fmtRel = (iso) => { if (!iso) return "—"; const t = new Date(iso).getTime(); if (!Number.isFinite(t)) return "—"; const dt = Math.max(0, Math.round((Date.now() - t) / 1000)); if (dt < 5) return "just now"; if (dt < 60) return `${dt}s ago`; if (dt < 3600) return `${Math.round(dt / 60)}m ago`; if (dt < 86400) return `${Math.round(dt / 86400)}d ago`; return `${Math.round(dt / 86400)}d ago`; };
  const isStale = (iso) => { if (!iso) return true; return (Date.now() - new Date(iso).getTime()) / 1000 > 90; };
  return (
    <section className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 p-6" data-testid="execution-workers-section">
      <div className="flex items-center justify-between gap-2 mb-4"><div className="flex items-center gap-2"><Zap size={16} className="text-emerald-600" /><h2 className="font-heading text-lg font-bold dark:text-gray-100">Execution workers</h2></div><span className="text-[10px] uppercase tracking-[0.25em] text-gray-400 dark:text-gray-500 font-mono">refresh 10s</span></div>
      {snap && (<>
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 mb-4"><Kpi label="Alive" value={snap.alive_worker_count} /><Kpi label="Parallelism" value={snap.total_parallelism} /><Kpi label="Queue" value={snap.queue_depth} /><Kpi label="Oldest" value={snap.oldest_queued_at ? fmtRel(snap.oldest_queued_at) : "—"} /></div>
        <div className="overflow-x-auto border border-gray-200 dark:border-gray-700"><table className="w-full text-xs font-mono"><thead className="bg-gray-50 text-gray-500 uppercase tracking-wider text-[10px]"><tr><th className="text-left px-2 py-1.5">Worker</th><th className="text-left px-2 py-1.5">Host</th><th className="text-right px-2 py-1.5">PID</th><th className="text-right px-2 py-1.5">Par.</th><th className="text-left px-2 py-1.5">Capabilities</th><th className="text-left px-2 py-1.5">Mode</th><th className="text-left px-2 py-1.5">Heartbeat</th><th className="text-left px-2 py-1.5">Status</th></tr></thead><tbody>{(snap.workers || []).map((w) => { const stale = isStale(w.last_heartbeat); return (<tr key={w.id} className="border-t border-gray-100 dark:border-gray-800"><td className="px-2 py-1.5 truncate max-w-[160px]">{w.id.replace(/^wrk_/, "").slice(0, 22)}…</td><td className="px-2 py-1.5">{w.hostname}</td><td className="px-2 py-1.5 text-right">{w.pid}</td><td className="px-2 py-1.5 text-right">{w.parallelism}</td><td className="px-2 py-1.5">{(w.capabilities || []).map((c) => <span key={c} className="inline-block mr-1 px-1 py-0 text-[10px] bg-gray-100 border border-gray-200 dark:border-gray-700">{c}</span>)}</td><td className="px-2 py-1.5">{w.embedded ? "embedded" : "standalone"}</td><td className="px-2 py-1.5">{fmtRel(w.last_heartbeat)}</td><td className="px-2 py-1.5"><span className={`inline-flex items-center gap-1 px-1.5 py-0 text-[10px] border ${stale ? "text-amber-700 bg-amber-50 border-amber-200" : "text-emerald-700 bg-emerald-50 border-emerald-200"}`}>{stale ? "stale" : "alive"}</span></td></tr>); })}</tbody></table></div>
      </>)}
    </section>
  );
}

function Kpi({ label, value }) { return <div className="border border-gray-200 bg-white px-3 py-2"><div className="text-[10px] uppercase tracking-[0.25em] text-gray-500 dark:text-gray-400 font-mono">{label}</div><div className="text-xl font-bold font-mono">{value}</div></div>; }

function KeySourceBadge({ source }) {
  if (source === "personal") return <span className="inline-flex items-center gap-1.5 text-[10px] font-mono uppercase tracking-wider px-2 py-0.5 border border-emerald-200 bg-emerald-50 text-emerald-700" data-testid="key-source-badge-personal"><span className="inline-block w-1.5 h-1.5 rounded-full bg-emerald-500" />Your key</span>;
  if (source === "platform") return <span className="inline-flex items-center gap-1.5 text-[10px] font-mono uppercase tracking-wider px-2 py-0.5 border border-sky-200 bg-sky-50 text-sky-700" data-testid="key-source-badge-platform"><span className="inline-block w-1.5 h-1.5 rounded-full bg-sky-500" />Platform key</span>;
  return <span className="inline-flex items-center gap-1.5 text-[10px] font-mono uppercase tracking-wider px-2 py-0.5 border border-amber-200 bg-amber-50 text-amber-700" data-testid="key-source-badge-none"><span className="inline-block w-1.5 h-1.5 rounded-full bg-amber-500" />Not configured</span>;
}

const PROVIDER_META = {
  anthropic: { label: "Anthropic", blurb: "Claude" }, openai: { label: "OpenAI", blurb: "GPT" },
  google: { label: "Google", blurb: "Gemini" }, "meta-llama": { label: "Meta", blurb: "Llama" },
  deepseek: { label: "DeepSeek", blurb: "Cheap" }, "x-ai": { label: "xAI", blurb: "Grok" },
  mistralai: { label: "Mistral", blurb: "European" }, cohere: { label: "Cohere", blurb: "Enterprise" },
};

function priceLabel(p) { if (!p && p !== 0) return "—"; if (p === 0) return "free"; if (p < 1) return `$${p.toFixed(3)}`; return `$${p.toFixed(2)}`; }
function tierBadge(m) { const avg = ((m.input_price || 0) + (m.output_price || 0)) / 2; if (avg === 0) return null; if (avg < 0.5) return { label: "Cheap", className: "bg-emerald-100 text-emerald-800" }; if (avg < 3) return { label: "Balanced", className: "bg-sky-100 text-sky-800" }; return { label: "Premium", className: "bg-amber-100 text-amber-800" }; }

class SectionErrorBoundary extends React.Component {
  constructor(props) { super(props); this.state = { hasError: false, msg: "" }; }
  static getDerivedStateFromError(err) { return { hasError: true, msg: String(err?.message || err) }; }
  render() { if (this.state.hasError) return <section className="border border-amber-200 bg-amber-50 p-4 text-xs font-mono text-amber-800">{this.props.label || "Section"} failed to load.</section>; return this.props.children; }
}