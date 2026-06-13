import React, { useCallback, useEffect, useState } from "react";
import { api } from "../lib/api";
import { Button } from "./ui/button";
import { Input } from "./ui/input";
import { SecretInput } from "./ui/secret-input";
import { Label } from "./ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "./ui/select";
import { toast } from "sonner";
import { formatApiErrorDetail } from "../lib/utils";
import {
  Server, Plus, Trash, ShieldCheck, CheckCircle2, XCircle,
  KeyRound, ChevronDown, ChevronRight, MinusCircle,
} from "lucide-react";

const blankEnv = {
  name: "", url: "", auth_type: "form", auth_login_url: "",
  auth_username: "", auth_password: "", auth_username_selector: "",
  auth_password_selector: "", auth_submit_selector: "",
  auth_success_indicator: "", auth_bearer_token: "", auth_bearer_header: "Authorization",
};

const blankVar = { key: "", value: "", secret: false };

export const EnvironmentsManager = ({ project, onChanged }) => {
  const [envs, setEnvs] = useState([]);
  const [draft, setDraft] = useState(null);
  const [editing, setEditing] = useState({});
  const [verifyResult, setVerifyResult] = useState({});
  const [busy, setBusy] = useState(false);
  // per-environment vars editing state: { [envId]: { vars: [...], expanded: bool } }
  const [envVarsState, setEnvVarsState] = useState({});

  const load = useCallback(async () => {
    const data = await api.listEnvs(project.id);
    setEnvs(data || []);
  }, [project.id]);

  useEffect(() => { load(); }, [load]);

  const isActive = (envId) =>
    project.active_env_id === envId || (envId === "default" && !project.active_env_id);

  const activate = async (envId) => {
    try {
      await api.activateEnv(project.id, envId);
      toast.success(envId === "default" ? "Default environment active" : "Environment activated");
      onChanged?.();
    } catch (e) { toast.error(formatApiErrorDetail(e.response?.data?.detail) || "Activate failed"); }
  };

  const saveDraft = async () => {
    if (!draft.name?.trim() || !draft.url?.trim()) { toast.error("Name and URL are required"); return; }
    setBusy(true);
    try {
      await api.createEnv(project.id, draft);
      toast.success(`Environment "${draft.name}" created`);
      setDraft(null); load(); onChanged?.();
    } catch (e) { toast.error(formatApiErrorDetail(e.response?.data?.detail) || "Create failed");
    } finally { setBusy(false); }
  };

  const saveEnv = async (envId) => {
    const patch = editing[envId] || {};
    const vState = envVarsState[envId];
    if (vState?.dirty && vState.vars) patch.env_vars = vState.vars;
    if (Object.keys(patch).length === 0) return;
    setBusy(true);
    try {
      await api.updateEnv(envId, patch);
      toast.success("Saved");
      setEditing((s) => ({ ...s, [envId]: undefined }));
      if (vState?.dirty) { setEnvVarsState((s) => ({ ...s, [envId]: { ...s[envId], dirty: false } })); }
      load();
    } catch (e) { toast.error(formatApiErrorDetail(e.response?.data?.detail) || "Save failed");
    } finally { setBusy(false); }
  };

  const removeEnv = async (envId) => {
    setBusy(true);
    try { await api.deleteEnv(envId); toast.success("Environment removed"); load(); onChanged?.();
    } catch (e) { toast.error(formatApiErrorDetail(e.response?.data?.detail) || "Delete failed");
    } finally { setBusy(false); }
  };

  const verifyEnv = async (envId) => {
    setBusy(true);
    try {
      if (editing[envId] && Object.keys(editing[envId]).length) {
        await api.updateEnv(envId, editing[envId]);
        setEditing((s) => ({ ...s, [envId]: undefined })); load();
      }
      const res = await api.envVerify(envId);
      setVerifyResult((s) => ({ ...s, [envId]: res }));
      if (res.ok) toast.success("Login verified");
      else toast.error(res.message || "Login failed");
    } catch (e) { toast.error(formatApiErrorDetail(e.response?.data?.detail) || "Verify failed");
    } finally { setBusy(false); }
  };

  // Per-environment vars controls
  const expandVars = (envId, e) => {
    const current = envVarsState[envId];
    if (!current || !current.expanded) {
      const vars = (e.env_vars || []).map((v) => ({ ...v }));
      setEnvVarsState((s) => ({ ...s, [envId]: { vars, expanded: true, dirty: false } }));
    } else {
      setEnvVarsState((s) => ({ ...s, [envId]: { ...s[envId], expanded: false } }));
    }
  };

  const updateVarInState = (envId, idx, patch) => {
    setEnvVarsState((s) => {
      const cur = s[envId] || { vars: [], expanded: false, dirty: false };
      const vars = [...cur.vars];
      vars[idx] = { ...vars[idx], ...patch };
      return { ...s, [envId]: { ...cur, vars, dirty: true } };
    });
  };

  const addVarToState = (envId) => {
    setEnvVarsState((s) => {
      const cur = s[envId] || { vars: [], expanded: false, dirty: false };
      return { ...s, [envId]: { ...cur, vars: [...cur.vars, { ...blankVar }], dirty: true } };
    });
  };

  const removeVarFromState = (envId, idx) => {
    setEnvVarsState((s) => {
      const cur = s[envId] || { vars: [], expanded: false, dirty: false };
      const vars = cur.vars.filter((_, i) => i !== idx);
      return { ...s, [envId]: { ...cur, vars, dirty: true } };
    });
  };

  return (
    <div className="space-y-4" data-testid="environments-manager">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <Server size={14} className="text-gray-700 dark:text-gray-200" />
          <span className="text-sm font-semibold">Environments</span>
        </div>
        <Button type="button" size="sm" variant="outline" onClick={() => setDraft({ ...blankEnv })} disabled={!!draft} data-testid="env-add-btn" className="gap-1">
          <Plus size={12} />Add environment
        </Button>
      </div>
      <p className="text-xs text-gray-600 dark:text-gray-300">
        The project's main URL and auth fields are the <b>Default</b> environment.
        Add additional environments (Dev, QA, UAT, Demo...) — each with its own URL,
        credentials, and variables. Select which environment to run from the dashboard
        or per-execution.
      </p>

      {/* Default row */}
      <div className={`border ${isActive("default") ? "border-blue-500 bg-blue-50/30" : "border-gray-200 dark:border-gray-700"} p-3 flex items-start gap-3`} data-testid="env-row-default">
        <div className="flex-1">
          <div className="flex items-center gap-2"><span className="font-semibold">Default</span><span className="text-[10px] font-mono uppercase tracking-wider text-gray-500 dark:text-gray-400">project URL + auth</span></div>
          <div className="text-[11px] font-mono text-gray-600 truncate">{project.url}</div>
          <p className="text-[10px] text-gray-400 mt-1">Uses project-level Variables tab</p>
        </div>
        {isActive("default") ? (
          <span className="text-[10px] font-mono uppercase tracking-wider px-2 py-0.5 bg-blue-100 text-blue-700 border border-blue-200" data-testid="env-active-badge-default">✓ Active</span>
        ) : (
          <Button type="button" size="sm" variant="outline" onClick={() => activate("default")} disabled={busy} data-testid="env-activate-btn-default">Make active</Button>
        )}
      </div>

      {/* Environment rows */}
      {envs.map((e) => {
        const patch = editing[e.id] || {};
        const v = verifyResult[e.id];
        const active = isActive(e.id);
        const vState = envVarsState[e.id];
        const expanded = vState?.expanded;
        return (
          <div key={e.id} className={`border ${active ? "border-blue-500 bg-blue-50/30" : "border-gray-200 dark:border-gray-700"} p-3 space-y-2`} data-testid={`env-row-${e.id}`}>
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Input value={patch.name ?? e.name} onChange={(ev) => setEditing((s) => ({ ...s, [e.id]: { ...(s[e.id] || {}), name: ev.target.value } }))} data-testid={`env-name-${e.id}`} className="h-7 text-sm font-semibold w-40" />
                {active && <span className="text-[10px] font-mono uppercase tracking-wider px-2 py-0.5 bg-blue-100 text-blue-700 border border-blue-200">✓ Active</span>}
              </div>
              <div className="flex items-center gap-1">
                {!active && <Button type="button" size="sm" variant="outline" onClick={() => activate(e.id)} disabled={busy} data-testid={`env-activate-${e.id}`}>Make active</Button>}
                <Button type="button" size="sm" variant="ghost" onClick={() => removeEnv(e.id)} disabled={busy} data-testid={`env-delete-${e.id}`}><Trash size={14} className="text-red-500" /></Button>
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
              <div><Label className="text-[10px]">URL</Label><Input placeholder="https://qa.app.example.com" value={patch.url ?? e.url} onChange={(ev) => setEditing((s) => ({ ...s, [e.id]: { ...(s[e.id] || {}), url: ev.target.value } }))} data-testid={`env-url-${e.id}`} className="font-mono text-xs h-8" /></div>
              <div><Label className="text-[10px]">Login URL</Label><Input placeholder="optional — defaults to URL" value={patch.auth_login_url ?? e.auth_login_url} onChange={(ev) => setEditing((s) => ({ ...s, [e.id]: { ...(s[e.id] || {}), auth_login_url: ev.target.value } }))} data-testid={`env-login-url-${e.id}`} className="font-mono text-xs h-8" /></div>
              <div><Label className="text-[10px]">Username / email</Label><Input value={patch.auth_username ?? e.auth_username} onChange={(ev) => setEditing((s) => ({ ...s, [e.id]: { ...(s[e.id] || {}), auth_username: ev.target.value } }))} data-testid={`env-username-${e.id}`} className="text-xs h-8" /></div>
              <div><Label className="text-[10px]">Password {e.auth_password_set && <span className="text-emerald-700 font-mono">(saved)</span>}</Label><Input type="password" placeholder={e.auth_password_set ? "••••••••" : "secret"} value={patch.auth_password ?? ""} onChange={(ev) => setEditing((s) => ({ ...s, [e.id]: { ...(s[e.id] || {}), auth_password: ev.target.value } }))} data-testid={`env-password-${e.id}`} className="text-xs h-8" /></div>
              <div className="sm:col-span-2"><Label className="text-[10px]">Success indicator</Label><Input placeholder="url:/dashboard or text:Welcome" value={patch.auth_success_indicator ?? e.auth_success_indicator} onChange={(ev) => setEditing((s) => ({ ...s, [e.id]: { ...(s[e.id] || {}), auth_success_indicator: ev.target.value } }))} data-testid={`env-success-indicator-${e.id}`} className="font-mono text-xs h-8" /></div>
            </div>

            {/* --- Per-environment Variables --- */}
            <div className="pt-1 border-t border-gray-100 dark:border-gray-800">
              <button
                type="button"
                onClick={() => expandVars(e.id, e)}
                className="flex items-center gap-1 text-xs text-gray-600 hover:text-gray-900"
              >
                {expanded ? <ChevronDown size={12} /> : <ChevronRight size={12} />}
                <KeyRound size={12} className="text-violet-500" />
                <span>Environment variables ({((vState?.vars || e.env_vars || [])).length})</span>
                {vState?.dirty && <span className="text-amber-600 text-[10px] font-mono">• unsaved</span>}
              </button>
              {expanded && (
                <div className="mt-2 space-y-2">
                  {(vState?.vars || e.env_vars || []).map((va, idx) => (
                    <div key={idx} className="flex items-start gap-2">
                      <Input
                        placeholder="KEY"
                        value={va.key || ""}
                        onChange={(ev) => updateVarInState(e.id, idx, { key: ev.target.value })}
                        className="h-7 text-xs font-mono uppercase w-40 shrink-0"
                      />
                      <Input
                        placeholder="value"
                        value={va.value || ""}
                        onChange={(ev) => updateVarInState(e.id, idx, { value: ev.target.value })}
                        className="h-7 text-xs font-mono flex-1"
                      />
                      <label className="flex items-center gap-1 text-[10px] text-gray-500 shrink-0">
                        <input type="checkbox" checked={!!va.secret} onChange={(ev) => updateVarInState(e.id, idx, { secret: ev.target.checked })} />secret
                      </label>
                      <button type="button" onClick={() => removeVarFromState(e.id, idx)} className="text-red-400 hover:text-red-600 shrink-0 pt-0.5">
                        <MinusCircle size={14} />
                      </button>
                    </div>
                  ))}
                  <button type="button" onClick={() => addVarToState(e.id)} className="text-xs text-emerald-600 hover:underline flex items-center gap-1">
                    <Plus size={10} />Add variable
                  </button>
                </div>
              )}
            </div>

            <div className="flex items-center gap-2 pt-1">
              {(Object.keys(patch).length > 0 || vState?.dirty) && (
                <Button type="button" size="sm" onClick={() => saveEnv(e.id)} disabled={busy} data-testid={`env-save-${e.id}`}>Save</Button>
              )}
              <Button type="button" size="sm" variant="outline" onClick={() => verifyEnv(e.id)} disabled={busy} data-testid={`env-verify-${e.id}`} className="gap-1"><ShieldCheck size={12} />Verify login</Button>
              {v && (
                <span className={`text-[11px] font-mono flex items-center gap-1 ${v.ok ? "text-emerald-700" : "text-red-600"}`} data-testid={`env-verify-result-${e.id}`}>
                  {v.ok ? <CheckCircle2 size={12} /> : <XCircle size={12} />}{v.ok ? "Login OK" : v.message?.slice(0, 80)}
                </span>
              )}
            </div>
            {v?.screenshot_url && <a href={v.screenshot_url} target="_blank" rel="noreferrer" className="block"><img src={v.screenshot_url} alt="Post-login" className="w-full max-h-40 object-cover border border-gray-200 dark:border-gray-700" /></a>}
          </div>
        );
      })}

      {/* New env draft */}
      {draft && (
        <div className="border border-blue-300 bg-blue-50/30 p-3 space-y-2" data-testid="env-draft">
          <div className="text-sm font-semibold mb-1">Add environment</div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
            <div><Label className="text-[10px]">Name</Label><Input value={draft.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })} placeholder="QA" data-testid="env-draft-name" className="h-8" /></div>
            <div><Label className="text-[10px]">URL</Label><Input value={draft.url} onChange={(e) => setDraft({ ...draft, url: e.target.value })} placeholder="https://qa.app.example.com" data-testid="env-draft-url" className="font-mono text-xs h-8" /></div>
            <div><Label className="text-[10px]">Auth method</Label><Select value={draft.auth_type} onValueChange={(v) => setDraft({ ...draft, auth_type: v })}><SelectTrigger data-testid="env-draft-auth-type" className="h-8 text-xs"><SelectValue /></SelectTrigger><SelectContent><SelectItem value="none">None</SelectItem><SelectItem value="form">Form login</SelectItem><SelectItem value="bearer">Bearer token</SelectItem></SelectContent></Select></div>
            <div><Label className="text-[10px]">Login URL (optional)</Label><Input value={draft.auth_login_url} onChange={(e) => setDraft({ ...draft, auth_login_url: e.target.value })} data-testid="env-draft-login-url" className="font-mono text-xs h-8" /></div>
            {draft.auth_type === "form" && (<>
              <div><Label className="text-[10px]">Username</Label><Input value={draft.auth_username} onChange={(e) => setDraft({ ...draft, auth_username: e.target.value })} data-testid="env-draft-username" className="h-8" /></div>
              <div><Label className="text-[10px]">Password</Label><SecretInput value={draft.auth_password} onChange={(e) => setDraft({ ...draft, auth_password: e.target.value })} data-testid="env-draft-password" testIdPrefix="env-draft-password" className="h-8" /></div>
              <div className="sm:col-span-2"><Label className="text-[10px]">Success indicator</Label><Input value={draft.auth_success_indicator} onChange={(e) => setDraft({ ...draft, auth_success_indicator: e.target.value })} placeholder="url:/dashboard or text:Welcome" data-testid="env-draft-success-indicator" className="font-mono text-xs h-8" /></div>
            </>)}
            {draft.auth_type === "bearer" && (
              <div className="sm:col-span-2"><Label className="text-[10px]">Bearer token</Label><SecretInput value={draft.auth_bearer_token} onChange={(e) => setDraft({ ...draft, auth_bearer_token: e.target.value })} data-testid="env-draft-bearer-token" testIdPrefix="env-draft-bearer-token" className="h-8" /></div>
            )}
          </div>
          <div className="flex gap-2">
            <Button size="sm" onClick={saveDraft} disabled={busy} data-testid="env-draft-save">Create</Button>
            <Button size="sm" variant="ghost" onClick={() => setDraft(null)} data-testid="env-draft-cancel">Cancel</Button>
          </div>
        </div>
      )}
    </div>
  );
};
