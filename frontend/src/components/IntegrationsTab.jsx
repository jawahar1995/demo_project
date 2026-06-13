import React, { useEffect, useState, useCallback } from "react";
import { api } from "../lib/api";
import { Input } from "./ui/input";
import { SecretInput } from "./ui/secret-input";
import { Label } from "./ui/label";
import { Button } from "./ui/button";
import { Switch } from "./ui/switch";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "./ui/select";
import { toast } from "sonner";
import { formatApiErrorDetail } from "../lib/utils";
import { CheckCircle2, AlertTriangle, ExternalLink, Loader2, Plug, MessageSquare, Send } from "lucide-react";

const PROVIDERS = [
  { id: "none", label: "None", desc: "Disable issue-tracker integration." },
  { id: "jira", label: "Jira Cloud", desc: "Atlassian Jira Cloud (REST API v3)." },
  { id: "linear", label: "Linear", desc: "Linear (GraphQL API)." },
];

const PRIORITY_KEYS = ["critical", "high", "medium", "low"];

const DEFAULT_PRIORITY_MAP = {
  critical: "Highest",
  high: "High",
  medium: "Medium",
  low: "Low",
};

/**
 * Phase D — Integrations sub-tab inside Project Settings.
 *
 * Acceptance:
 *  - Provider radio (None / Jira / Linear)
 *  - Token paste-input — password type, never re-shown after save (API
 *    masks server-side; we display "•••• connected to <workspace>").
 *  - Project key (Jira) or Team selector (Linear) — populated dynamically
 *    once the token verifies.
 *  - Test connection button → green check or red error.
 *  - Auto-create / Auto-close switches.
 *  - Priority mapping editor (Jira only — Linear has fixed numeric mapping).
 *  - Webhook secret + "Re-run on ticket close" switch.
 */
export const IntegrationsTab = ({ projectId }) => {
  const [config, setConfig] = useState(null);     // server-masked config
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState(null); // {ok, workspace, ...} | {error}
  const [tokenInput, setTokenInput] = useState("");   // paste-only buffer
  const [secretInput, setSecretInput] = useState(""); // webhook secret paste-only
  const [targets, setTargets] = useState(null);       // [{id, name}] | null

  const reload = useCallback(async () => {
    if (!projectId) return;
    try {
      const cfg = await api.getIssueTracker(projectId);
      setConfig(cfg);
      setTokenInput("");
      setSecretInput("");
      setTestResult(null);
    } catch (e) {
      toast.error("Failed to load integration config");
    } finally {
      setLoading(false);
    }
  }, [projectId]);

  useEffect(() => { reload(); }, [reload]);

  if (loading || !config) {
    return <div className="text-sm text-gray-500 py-6">Loading…</div>;
  }

  const provider = config.provider || "none";

  const setLocal = (patch) => setConfig({ ...config, ...patch });

  const handleProviderChange = async (newProvider) => {
    if (newProvider === provider) return;
    setSaving(true);
    try {
      const out = await api.updateIssueTracker(projectId, {
        provider: newProvider === "none" ? null : newProvider,
      });
      setConfig(out);
      setTargets(null);
      setTestResult(null);
      setTokenInput("");
      setSecretInput("");
      toast.success(newProvider === "none" ? "Integration disabled" : `Switched to ${newProvider}`);
    } catch (e) {
      toast.error(formatApiErrorDetail(e?.response?.data?.detail) || "Could not switch provider");
    } finally {
      setSaving(false);
    }
  };

  const handleTestConnection = async () => {
    setTesting(true);
    setTestResult(null);
    try {
      const payload = {
        provider,
        ...(provider === "jira"
          ? {
              base_url: config.base_url || "",
              email: config.email || "",
              project_key: config.project_key || "",
            }
          : { team_id: config.team_id || "" }),
        ...(tokenInput ? { token: tokenInput } : {}),
      };
      const out = await api.testIssueTracker(projectId, payload);
      setTestResult({ ok: true, ...out });
      // Try to populate the targets dropdown using the same payload
      try {
        const list = await api.listIssueTrackerTargets(projectId, payload);
        setTargets(list?.items || []);
      } catch {
        /* targets are nice-to-have */
      }
    } catch (e) {
      const msg = e?.response?.data?.detail || e?.message || "Connection failed";
      setTestResult({ ok: false, error: msg });
    } finally {
      setTesting(false);
    }
  };

  const handleSave = async () => {
    setSaving(true);
    try {
      const patch = {
        provider,
        ...(provider === "jira"
          ? {
              base_url: config.base_url || "",
              email: config.email || "",
              project_key: config.project_key || "",
              priority_map: config.priority_map || DEFAULT_PRIORITY_MAP,
            }
          : { team_id: config.team_id || "" }),
        auto_create_on: config.auto_create_on || ["failed"],
        auto_close_on_stable_run: !!config.auto_close_on_stable_run,
        rerun_on_ticket_close: !!config.rerun_on_ticket_close,
      };
      if (tokenInput) patch.token = tokenInput;
      if (secretInput) patch.webhook_secret = secretInput;
      const out = await api.updateIssueTracker(projectId, patch);
      setConfig(out);
      setTokenInput("");
      setSecretInput("");
      toast.success("Integration saved");
    } catch (e) {
      toast.error(formatApiErrorDetail(e?.response?.data?.detail) || "Save failed");
    } finally {
      setSaving(false);
    }
  };

  const tokenIsSet = !!config.token_set;
  const workspaceLabel = (testResult && testResult.ok && (testResult.workspace || testResult.display_name)) ||
                         (provider === "jira" && config.base_url) || "";

  return (
    <div className="space-y-6" data-testid="integrations-tab">
      {/* ------ Provider radio ------ */}
      <div>
        <div className="text-sm font-medium text-gray-900 mb-2 flex items-center gap-2">
          <Plug className="h-4 w-4 text-emerald-600" />
          Issue tracker
        </div>
        <div className="text-xs text-gray-500 mb-3">
          When a test case fails, Greenlight can automatically open a ticket in
          your tracker. When the same case passes again, the ticket auto-closes.
        </div>
        <div role="radiogroup" className="grid grid-cols-1 sm:grid-cols-3 gap-2">
          {PROVIDERS.map((p) => (
            <label
              key={p.id}
              data-testid={`integration-provider-${p.id}`}
              className={`cursor-pointer border rounded-md px-3 py-2 ${
                provider === p.id
                  ? "border-emerald-500 bg-emerald-50"
                  : "border-gray-200 dark:border-gray-700 bg-white hover:border-gray-300 dark:border-gray-600"
              }`}
            >
              <input
                type="radio"
                name="integration-provider"
                value={p.id}
                checked={provider === p.id}
                onChange={() => handleProviderChange(p.id)}
                className="sr-only"
              />
              <div className="text-sm font-medium text-gray-900">{p.label}</div>
              <div className="text-xs text-gray-500 mt-0.5">{p.desc}</div>
            </label>
          ))}
        </div>
      </div>

      {provider === "jira" && (
        <div className="space-y-3 border-t pt-4">
          <div>
            <Label>Atlassian site URL</Label>
            <Input
              data-testid="jira-base-url"
              placeholder="https://yourco.atlassian.net"
              value={config.base_url || ""}
              onChange={(e) => setLocal({ base_url: e.target.value })}
            />
          </div>
          <div>
            <Label>User email (Atlassian account)</Label>
            <Input
              data-testid="jira-email"
              placeholder="qa@yourco.com"
              value={config.email || ""}
              onChange={(e) => setLocal({ email: e.target.value })}
            />
          </div>
          <div>
            <Label>API token</Label>
            {tokenIsSet && !tokenInput ? (
              <div
                className="flex items-center justify-between rounded-md border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-800"
                data-testid="jira-token-set"
              >
                <span className="flex items-center gap-2">
                  <CheckCircle2 className="h-4 w-4" />
                  •••• connected{workspaceLabel ? ` to ${workspaceLabel}` : ""}
                </span>
                <button
                  type="button"
                  className="text-xs underline"
                  onClick={() => setTokenInput(" ")}
                  data-testid="jira-token-replace"
                >
                  Replace token
                </button>
              </div>
            ) : (
              <SecretInput
                data-testid="jira-token-input"
                placeholder="Atlassian API token (id.atlassian.com/manage-profile/security/api-tokens)"
                value={tokenInput.trim() === "" ? "" : tokenInput}
                onChange={(e) => setTokenInput(e.target.value)}
              />
            )}
            <div className="text-xs text-gray-500 mt-1">
              Token is Fernet-encrypted on save and never returned to the browser.
            </div>
          </div>
          <ProjectKeyPicker
            value={config.project_key || ""}
            targets={targets}
            onChange={(v) => setLocal({ project_key: v })}
          />
        </div>
      )}

      {provider === "linear" && (
        <div className="space-y-3 border-t pt-4">
          <div>
            <Label>Personal API token</Label>
            {tokenIsSet && !tokenInput ? (
              <div
                className="flex items-center justify-between rounded-md border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-800"
                data-testid="linear-token-set"
              >
                <span className="flex items-center gap-2">
                  <CheckCircle2 className="h-4 w-4" />
                  •••• connected{workspaceLabel ? ` as ${workspaceLabel}` : ""}
                </span>
                <button
                  type="button"
                  className="text-xs underline"
                  onClick={() => setTokenInput(" ")}
                  data-testid="linear-token-replace"
                >
                  Replace token
                </button>
              </div>
            ) : (
              <SecretInput
                data-testid="linear-token-input"
                placeholder="lin_api_xxx — linear.app/settings/api"
                value={tokenInput.trim() === "" ? "" : tokenInput}
                onChange={(e) => setTokenInput(e.target.value)}
              />
            )}
            <div className="text-xs text-gray-500 mt-1">
              Token is Fernet-encrypted on save and never returned to the browser.
            </div>
          </div>
          <TeamPicker
            value={config.team_id || ""}
            targets={targets}
            onChange={(v) => setLocal({ team_id: v })}
          />
        </div>
      )}

      {provider !== "none" && (
        <>
          {/* ------ Test connection ------ */}
          <div className="border-t pt-4">
            <div className="flex items-center gap-2">
              <Button
                variant="outline"
                size="sm"
                onClick={handleTestConnection}
                disabled={testing || saving}
                data-testid="test-connection-btn"
              >
                {testing ? (
                  <>
                    <Loader2 className="h-3.5 w-3.5 mr-1 animate-spin" />
                    Testing…
                  </>
                ) : (
                  "Test connection"
                )}
              </Button>
              {testResult && testResult.ok && (
                <span
                  className="inline-flex items-center gap-1 text-sm text-emerald-700"
                  data-testid="test-result-ok"
                >
                  <CheckCircle2 className="h-4 w-4" />
                  Connected
                  {testResult.workspace ? ` to ${testResult.workspace}` : ""}
                  {testResult.display_name ? ` · ${testResult.display_name}` : ""}
                </span>
              )}
              {testResult && testResult.ok === false && (
                <span
                  className="inline-flex items-center gap-1 text-sm text-rose-700"
                  data-testid="test-result-error"
                >
                  <AlertTriangle className="h-4 w-4" />
                  {String(testResult.error).slice(0, 160)}
                </span>
              )}
            </div>
          </div>

          {/* ------ Auto-create / auto-close ------ */}
          <div className="border-t pt-4 space-y-3">
            <div className="text-sm font-medium text-gray-900">Automation</div>
            <div className="flex items-center gap-3">
              <Switch
                checked={(config.auto_create_on || ["failed"]).includes("failed")}
                onCheckedChange={(v) =>
                  setLocal({ auto_create_on: v ? ["failed"] : [] })
                }
                data-testid="auto-create-switch"
              />
              <Label className="cursor-pointer">
                Auto-create a ticket when a case fails
              </Label>
            </div>
            <div className="flex items-center gap-3">
              <Switch
                checked={!!config.auto_close_on_stable_run}
                onCheckedChange={(v) =>
                  setLocal({ auto_close_on_stable_run: v })
                }
                data-testid="auto-close-switch"
              />
              <Label className="cursor-pointer">
                Auto-close the ticket after 2 consecutive passing runs
              </Label>
            </div>
            <div className="flex items-center gap-3">
              <Switch
                checked={!!config.rerun_on_ticket_close}
                onCheckedChange={(v) =>
                  setLocal({ rerun_on_ticket_close: v })
                }
                data-testid="rerun-switch"
              />
              <Label className="cursor-pointer">
                Re-run the failed case automatically when its ticket is closed
              </Label>
            </div>
          </div>

          {/* ------ Priority mapping (Jira only) ------ */}
          {provider === "jira" && (
            <div className="border-t pt-4 space-y-2">
              <div className="text-sm font-medium text-gray-900">Priority mapping</div>
              <div className="text-xs text-gray-500 dark:text-gray-400">
                Map Greenlight case priority → Jira priority name.
              </div>
              <div className="grid grid-cols-2 gap-2">
                {PRIORITY_KEYS.map((k) => {
                  const cur = (config.priority_map || DEFAULT_PRIORITY_MAP)[k] || "";
                  return (
                    <div key={k} className="flex items-center gap-2">
                      <span className="text-xs text-gray-500 w-16 capitalize">{k}</span>
                      <Input
                        value={cur}
                        onChange={(e) =>
                          setLocal({
                            priority_map: {
                              ...(config.priority_map || DEFAULT_PRIORITY_MAP),
                              [k]: e.target.value,
                            },
                          })
                        }
                        data-testid={`priority-map-${k}`}
                      />
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {/* ------ Webhook ------ */}
          <div className="border-t pt-4 space-y-2">
            <div className="text-sm font-medium text-gray-900">
              Inbound webhook (close ticket → mark stable)
            </div>
            <div className="text-xs text-gray-500 dark:text-gray-400">
              Configure your tracker to call:
              <br />
              <code className="text-[11px] text-gray-700 dark:text-gray-200">
                {provider === "jira"
                  ? "POST <Greenlight URL>/api/integrations/jira/webhook?secret=<your-secret>"
                  : "POST <Greenlight URL>/api/integrations/linear/webhook  (sign body with HMAC-SHA256, send as Linear-Signature header)"}
              </code>
            </div>
            <Label>Webhook secret</Label>
            {config.webhook_secret_set && !secretInput ? (
              <div
                className="flex items-center justify-between rounded-md border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-800"
                data-testid="webhook-secret-set"
              >
                <span className="flex items-center gap-2">
                  <CheckCircle2 className="h-4 w-4" />
                  •••• webhook secret saved
                </span>
                <button
                  type="button"
                  className="text-xs underline"
                  onClick={() => setSecretInput(" ")}
                >
                  Replace secret
                </button>
              </div>
            ) : (
              <SecretInput
                data-testid="webhook-secret-input"
                placeholder="Random shared secret you paste into your tracker too"
                value={secretInput.trim() === "" ? "" : secretInput}
                onChange={(e) => setSecretInput(e.target.value)}
              />
            )}
          </div>
        </>
      )}

      <div className="border-t pt-4 flex items-center gap-2">
        <Button
          onClick={handleSave}
          disabled={saving}
          className="bg-emerald-600 hover:bg-emerald-700"
          data-testid="save-integration-btn"
        >
          {saving ? "Saving…" : "Save integration"}
        </Button>
        {provider !== "none" && (
          <a
            className="ml-auto text-xs text-gray-500 hover:text-gray-700 inline-flex items-center gap-1"
            href={
              provider === "jira"
                ? "https://id.atlassian.com/manage-profile/security/api-tokens"
                : "https://linear.app/settings/api"
            }
            target="_blank"
            rel="noreferrer"
          >
            Get a {provider === "jira" ? "Jira" : "Linear"} API token
            <ExternalLink className="h-3 w-3" />
          </a>
        )}
      </div>

      <TeamsMonitorSection projectId={projectId} />
    </div>
  );
};

const ProjectKeyPicker = ({ value, targets, onChange }) => {
  const items = targets || [];
  return (
    <div>
      <Label>Jira project key</Label>
      {items.length > 0 ? (
        <Select value={value || ""} onValueChange={onChange}>
          <SelectTrigger data-testid="jira-project-key">
            <SelectValue placeholder="Pick a project…" />
          </SelectTrigger>
          <SelectContent>
            {items.map((p) => (
              <SelectItem key={p.id} value={p.id}>
                {p.id} · {p.name}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      ) : (
        <Input
          data-testid="jira-project-key"
          placeholder="PROJ"
          value={value || ""}
          onChange={(e) => onChange(e.target.value)}
        />
      )}
      <div className="text-xs text-gray-500 mt-1">
        {items.length === 0
          ? "Type the key directly, or hit Test connection to populate the dropdown."
          : `${items.length} project(s) loaded — change requires Test connection again.`}
      </div>
    </div>
  );
};

const TeamPicker = ({ value, targets, onChange }) => {
  const items = targets || [];
  return (
    <div>
      <Label>Linear team</Label>
      {items.length > 0 ? (
        <Select value={value || ""} onValueChange={onChange}>
          <SelectTrigger data-testid="linear-team-id">
            <SelectValue placeholder="Pick a team…" />
          </SelectTrigger>
          <SelectContent>
            {items.map((t) => (
              <SelectItem key={t.id} value={t.id}>
                {t.name}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      ) : (
        <Input
          data-testid="linear-team-id"
          placeholder="team UUID (e.g. 0c14d6b8-…)"
          value={value || ""}
          onChange={(e) => onChange(e.target.value)}
        />
      )}
      <div className="text-xs text-gray-500 mt-1">
        {items.length === 0
          ? "Paste the team UUID, or hit Test connection to populate the dropdown."
          : `${items.length} team(s) loaded.`}
      </div>
    </div>
  );
};


const TeamsMonitorSection = ({ projectId }) => {
  const [enabled, setEnabled] = useState(false);
  const [tenantId, setTenantId] = useState("");
  const [clientId, setClientId] = useState("");
  const [clientSecret, setClientSecret] = useState("");
  const [teamId, setTeamId] = useState("");
  const [channelId, setChannelId] = useState("");
  const [interval, setIntervalVal] = useState(60);
  const [secretSet, setSecretSet] = useState(false);
  
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState(null);
  
  const [mockContent, setMockContent] = useState("");
  const [triggeringMock, setTriggeringMock] = useState(false);
  
  const [runs, setRuns] = useState([]);
  
  const load = useCallback(async () => {
    try {
      const cfg = await api.getTeamsMonitor(projectId);
      setEnabled(!!cfg.enabled);
      setTenantId(cfg.tenant_id || "");
      setClientId(cfg.client_id || "");
      setTeamId(cfg.team_id || "");
      setChannelId(cfg.channel_id || "");
      setIntervalVal(cfg.interval_seconds || 60);
      setSecretSet(!!cfg.client_secret_set);
      setClientSecret("");
      
      const runsData = await api.listTeamsMonitorRuns(projectId);
      setRuns(runsData?.items || []);
    } catch (e) {
      // ignore
    } finally {
      setLoading(false);
    }
  }, [projectId]);

  useEffect(() => { load(); }, [load]);

  const handleSave = async () => {
    setSaving(true);
    try {
      const patch = {
        enabled,
        tenant_id: tenantId,
        client_id: clientId,
        team_id: teamId,
        channel_id: channelId,
        interval_seconds: Number(interval) || 60,
      };
      if (clientSecret) {
        patch.client_secret = clientSecret;
      }
      const out = await api.updateTeamsMonitor(projectId, patch);
      setSecretSet(!!out.client_secret_set);
      setClientSecret("");
      toast.success("Teams monitor settings saved");
      load();
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Save failed");
    } finally {
      setSaving(false);
    }
  };

  const handleTestConnection = async () => {
    setTesting(true);
    setTestResult(null);
    try {
      const payload = {
        enabled,
        tenant_id: tenantId,
        client_id: clientId,
        team_id: teamId,
        channel_id: channelId,
        interval_seconds: Number(interval) || 60,
      };
      if (clientSecret) payload.client_secret = clientSecret;
      const res = await api.testTeamsMonitor(projectId, payload);
      setTestResult({ ok: true, workspace: res.workspace, display_name: res.display_name });
    } catch (e) {
      setTestResult({ ok: false, error: e?.response?.data?.detail || "Connection failed" });
    } finally {
      setTesting(false);
    }
  };

  const handleTriggerMock = async () => {
    if (!mockContent.trim()) {
      toast.error("Please enter mock message content");
      return;
    }
    setTriggeringMock(true);
    try {
      await api.triggerMockTeamsMessage(projectId, { content: mockContent });
      toast.success("Mock Teams message sent and processed!");
      setMockContent("");
      load();
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Mock trigger failed");
    } finally {
      setTriggeringMock(false);
    }
  };

  if (loading) {
    return <div className="text-sm text-gray-500 py-4">Loading Teams integration...</div>;
  }

  return (
    <div className="border-t pt-6 space-y-6" data-testid="teams-monitor-section">
      <div className="flex items-center justify-between">
        <div>
          <div className="text-sm font-medium text-gray-900 flex items-center gap-2">
            <MessageSquare className="h-4 w-4 text-violet-600" />
            Microsoft Teams Conversation Integration
          </div>
          <div className="text-xs text-gray-500 mt-1">
            Continuously monitors a configured Teams channel to automatically generate and execute QA tests based on feature requests or bug reports.
          </div>
        </div>
        <Switch
          checked={enabled}
          onCheckedChange={setEnabled}
          data-testid="teams-monitor-enable-switch"
        />
      </div>

      {enabled && (
        <div className="space-y-4 bg-gray-50 dark:bg-gray-950 p-4 rounded-lg border border-gray-100 dark:border-gray-800">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div>
              <Label>Microsoft Tenant ID</Label>
              <Input
                placeholder="e.g. 3cf1e9... (Optional for Mock Mode)"
                value={tenantId}
                onChange={(e) => setTenantId(e.target.value)}
              />
            </div>
            <div>
              <Label>Microsoft Client ID (App ID)</Label>
              <Input
                placeholder="e.g. a88f11... (Optional for Mock Mode)"
                value={clientId}
                onChange={(e) => setClientId(e.target.value)}
              />
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div>
              <Label>Client Secret</Label>
              {secretSet && !clientSecret ? (
                <div className="flex items-center justify-between rounded-md border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-800">
                  <span className="flex items-center gap-2">
                    <CheckCircle2 className="h-4 w-4" />
                    •••• client secret saved
                  </span>
                  <button
                    type="button"
                    className="text-xs underline font-medium"
                    onClick={() => setClientSecret(" ")}
                  >
                    Replace secret
                  </button>
                </div>
              ) : (
                <SecretInput
                  placeholder="Enter Client Secret"
                  value={clientSecret.trim() === "" ? "" : clientSecret}
                  onChange={(e) => setClientSecret(e.target.value)}
                />
              )}
            </div>
            <div className="grid grid-cols-2 gap-2">
              <div>
                <Label>Team ID</Label>
                <Input
                  placeholder="e.g. team_123"
                  value={teamId}
                  onChange={(e) => setTeamId(e.target.value)}
                />
              </div>
              <div>
                <Label>Channel ID</Label>
                <Input
                  placeholder="e.g. chan_456"
                  value={channelId}
                  onChange={(e) => setChannelId(e.target.value)}
                />
              </div>
            </div>
          </div>

          <div>
            <Label>Sync Interval (seconds)</Label>
            <Input
              type="number"
              min={10}
              max={3600}
              value={interval}
              onChange={(e) => setIntervalVal(Number(e.target.value) || 60)}
            />
          </div>

          <div className="flex items-center gap-2 pt-2">
            <Button
              variant="outline"
              size="sm"
              onClick={handleTestConnection}
              disabled={testing || saving}
            >
              {testing ? (
                <>
                  <Loader2 className="h-3.5 w-3.5 mr-1 animate-spin" />
                  Testing...
                </>
              ) : (
                "Test Teams connection"
              )}
            </Button>
            {testResult && testResult.ok && (
              <span className="inline-flex items-center gap-1 text-xs text-emerald-700 bg-emerald-50 px-2.5 py-1 rounded-full font-medium">
                <CheckCircle2 className="h-3.5 w-3.5" />
                {testResult.workspace} · {testResult.display_name}
              </span>
            )}
            {testResult && !testResult.ok && (
              <span className="inline-flex items-center gap-1 text-xs text-rose-700 bg-rose-50 px-2.5 py-1 rounded-full font-medium">
                <AlertTriangle className="h-3.5 w-3.5" />
                {testResult.error}
              </span>
            )}
          </div>

          <div className="border-t pt-4 mt-4 space-y-3">
            <div className="text-xs font-semibold text-gray-700 dark:text-gray-300">
              Simulate Inbound Channel Message (Mock Mode)
            </div>
            <div className="flex gap-2">
              <Input
                placeholder="e.g., 'We need to add a CSV export button on the dashboard. It should support all files...'"
                value={mockContent}
                onChange={(e) => setMockContent(e.target.value)}
                className="flex-1"
              />
              <Button
                size="sm"
                onClick={handleTriggerMock}
                disabled={triggeringMock || !mockContent.trim()}
              >
                {triggeringMock ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <>
                    <Send className="h-3.5 w-3.5 mr-1.5" />
                    Simulate Inbound
                  </>
                )}
              </Button>
            </div>
          </div>

          <div className="border-t pt-4 mt-4">
            <div className="text-xs font-semibold text-gray-700 dark:text-gray-300 mb-2">
              Monitor Run Traceability History
            </div>
            {runs.length === 0 ? (
              <div className="text-xs text-gray-400 italic py-2">No conversation executions processed yet.</div>
            ) : (
              <div className="space-y-2 max-h-48 overflow-y-auto">
                {runs.map((r) => (
                  <div key={r.id} className="text-xs border border-gray-200 dark:border-gray-800 bg-white dark:bg-gray-900 p-2.5 rounded flex flex-col md:flex-row justify-between items-start md:items-center gap-2">
                    <div className="space-y-1">
                      <div className="font-semibold text-gray-800 dark:text-gray-200 truncate max-w-sm">
                        {r.extracted_requirements || "Extracting Requirements..."}
                      </div>
                      <div className="text-[10px] text-gray-500 italic truncate max-w-sm">
                        "{r.content}"
                      </div>
                    </div>
                    <div className="flex items-center gap-2 shrink-0">
                      <span className={`px-2 py-0.5 rounded-full text-[10px] font-semibold ${
                        r.status === "completed" ? "bg-emerald-50 text-emerald-700" :
                        r.status === "running" ? "bg-blue-50 text-blue-700 animate-pulse" :
                        "bg-amber-50 text-amber-700"
                      }`}>
                        {r.status.toUpperCase()}
                      </span>
                      {r.generated_execution_id && (
                        <a
                          href={`/projects/${projectId}/executions/${r.generated_execution_id}`}
                          className="text-[10px] text-violet-600 hover:text-violet-800 underline font-medium"
                        >
                          View Execution
                        </a>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="flex justify-end pt-2">
            <Button
              onClick={handleSave}
              disabled={saving}
              className="bg-emerald-600 hover:bg-emerald-700"
            >
              {saving ? "Saving..." : "Save Teams settings"}
            </Button>
          </div>
        </div>
      )}
    </div>
  );
};

export default IntegrationsTab;
