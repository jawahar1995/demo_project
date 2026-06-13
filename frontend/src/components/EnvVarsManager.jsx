import React, { useEffect, useState } from "react";
import { Plus, Trash2, Sparkles, Check, X, Eye, EyeOff } from "lucide-react";
import { toast } from "sonner";
import { formatApiErrorDetail } from "../lib/utils";
import { api } from "../lib/api";
import { Button } from "./ui/button";
import { Input } from "./ui/input";
import { Label } from "./ui/label";
import { Switch } from "./ui/switch";

/**
 * Project-level env vars (constants like BASE_URL, ADMIN_EMAIL).
 *
 * Three lists rendered in one panel:
 *   active     — expanded at runtime via {{env.KEY}}
 *   suggested  — AI proposed; user can accept/reject
 *   rejected   — collapsed by default, just so we don't re-suggest
 *
 * Secrets are Fernet-encrypted at rest (server-side); the UI only
 * shows a masked '••••1598' tail. Editing a secret to an empty value
 * is interpreted as 'keep existing' so the user can update other
 * fields without re-pasting the secret.
 */
export default function EnvVarsManager({ projectId }) {
  const [data, setData] = useState({ active: [], suggested: [], rejected: [] });
  const [loading, setLoading] = useState(false);
  const [draft, setDraft] = useState(emptyDraft());
  const [showSecrets, setShowSecrets] = useState(false);

  const load = async () => {
    if (!projectId) return;
    setLoading(true);
    try {
      const d = await api.listEnvVars(projectId);
      setData(d);
    } catch (e) {
      toast.error(formatApiErrorDetail(e.response?.data?.detail) || "Failed to load variables");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId]);

  const save = async (next) => {
    try {
      const merged = await api.saveEnvVars(projectId, next);
      setData(merged);
    } catch (e) {
      toast.error(formatApiErrorDetail(e.response?.data?.detail) || "Save failed");
    }
  };

  const updateActive = (idx, patch) => {
    const next = data.active.map((e, i) => (i === idx ? { ...e, ...patch } : e));
    setData({ ...data, active: next });
  };

  const persistActive = async () => {
    // Send active + rejected (suggestions are managed by accept/reject below).
    const payload = [...data.active, ...data.rejected].map(stripUiOnly);
    await save(payload);
    toast.success("Variables saved");
  };

  const removeActive = async (key) => {
    try {
      const merged = await api.deleteEnvVar(projectId, key);
      setData(merged);
    } catch (e) {
      toast.error(formatApiErrorDetail(e.response?.data?.detail) || "Delete failed");
    }
  };

  const addNew = async () => {
    const key = (draft.key || "").trim().toUpperCase();
    if (!/^[A-Z][A-Z0-9_]{1,40}$/.test(key)) {
      toast.error(
        "Key must be UPPER_SNAKE_CASE, start with a letter, ≤ 41 chars",
      );
      return;
    }
    const payload = [
      ...data.active,
      ...data.rejected,
      {
        key,
        value: draft.value,
        secret: !!draft.secret,
        description: draft.description,
        status: "active",
        source: "user",
      },
    ].map(stripUiOnly);
    await save(payload);
    setDraft(emptyDraft());
    toast.success(`Added ${key}`);
  };

  const acceptSuggestion = async (key) => {
    try {
      const merged = await api.acceptEnvVar(projectId, key);
      setData(merged);
      toast.success(`Accepted ${key}. Set its value below.`);
    } catch (e) {
      toast.error(formatApiErrorDetail(e.response?.data?.detail) || "Accept failed");
    }
  };

  const rejectSuggestion = async (key) => {
    try {
      const merged = await api.rejectEnvVar(projectId, key);
      setData(merged);
    } catch (e) {
      toast.error(formatApiErrorDetail(e.response?.data?.detail) || "Reject failed");
    }
  };

  return (
    <div className="space-y-6">
      {/* Header */}
      <div>
        <h3 className="font-heading text-lg font-bold">Project variables</h3>
        <p className="text-sm text-gray-600 dark:text-gray-300 mt-1">
          Constants you reference across cases as <code>{"{{env.KEY}}"}</code>.
          Secrets are encrypted at rest and redacted from logs. Greenlight
          will also propose new variables when it spots a value being repeated.
        </p>
      </div>

      {/* AI suggestions */}
      {data.suggested && data.suggested.length > 0 && (
        <section
          className="border border-emerald-200 dark:border-emerald-800 bg-emerald-50/50 dark:bg-emerald-950/50 p-3"
          data-testid="env-vars-suggested"
        >
          <div className="flex items-center gap-2 mb-2">
            <Sparkles size={14} className="text-emerald-600" />
            <div className="font-heading font-bold text-sm">
              Suggested by Greenlight
            </div>
          </div>
          <ul className="space-y-2">
            {data.suggested.map((s) => (
              <li
                key={s.key}
                className="flex items-start gap-2 text-sm"
                data-testid={`env-suggested-${s.key}`}
              >
                <code className="font-mono bg-white dark:bg-gray-800 dark:text-gray-200 border border-gray-200 dark:border-gray-700 px-2 py-0.5 text-[12px]">
                  {s.key}
                </code>
                <div className="flex-1 min-w-0">
                  {s.rationale && (
                    <div className="text-gray-700 dark:text-gray-200">{s.rationale}</div>
                  )}
                  {s.from_area && (
                    <div className="text-[11px] text-gray-500 mt-0.5">
                      Spotted in <i>{s.from_area}</i>
                    </div>
                  )}
                </div>
                <Button
                  size="sm"
                  variant="outline"
                  className="gap-1"
                  onClick={() => acceptSuggestion(s.key)}
                >
                  <Check size={12} /> Add
                </Button>
                <Button
                  size="sm"
                  variant="ghost"
                  className="gap-1 text-gray-500 dark:text-gray-400"
                  onClick={() => rejectSuggestion(s.key)}
                >
                  <X size={12} /> Skip
                </Button>
              </li>
            ))}
          </ul>
        </section>
      )}

      {/* Active rows */}
      <section data-testid="env-vars-active">
        <div className="flex items-center justify-between mb-2">
          <div className="font-heading font-bold text-sm">
            Active variables{" "}
            <span className="text-gray-500 font-normal text-xs">
              ({data.active.length})
            </span>
          </div>
          <Button
            size="sm"
            variant="ghost"
            className="gap-1 text-gray-500 dark:text-gray-400"
            onClick={() => setShowSecrets((v) => !v)}
            title="Reveal secrets while editing"
          >
            {showSecrets ? <EyeOff size={12} /> : <Eye size={12} />}
            {showSecrets ? "Hide secrets" : "Reveal"}
          </Button>
        </div>

        {data.active.length === 0 ? (
          <div className="text-xs text-gray-500 italic">
            No variables yet. Add one below.
          </div>
        ) : (
          <div className="space-y-2">
            {data.active.map((ev, i) => (
              <div
                key={ev.key}
                className="grid gap-2 items-start"
                style={{ gridTemplateColumns: "180px 1fr 110px auto" }}
                data-testid={`env-row-${ev.key}`}
              >
                <code className="font-mono bg-gray-50 dark:bg-gray-800 border border-gray-200 dark:border-gray-700 px-2 py-1.5 text-[12px] dark:text-gray-200 truncate">
                  {ev.key}
                </code>
                <Input
                  type={ev.secret && !showSecrets ? "password" : "text"}
                  value={
                    ev.secret && !showSecrets && ev.value_set
                      ? ev.value_masked || "•••••••"
                      : ev.value || ""
                  }
                  placeholder={
                    ev.secret && ev.value_set
                      ? "Leave blank to keep current secret"
                      : ""
                  }
                  onChange={(e) => updateActive(i, { value: e.target.value })}
                />
                <div className="flex items-center gap-2 text-[11px] text-gray-600 dark:text-gray-300">
                  <Switch
                    checked={!!ev.secret}
                    onCheckedChange={(v) => updateActive(i, { secret: v })}
                  />
                  Secret
                </div>
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() => removeActive(ev.key)}
                  className="text-gray-400 hover:text-red-600"
                  data-testid={`env-delete-${ev.key}`}
                >
                  <Trash2 size={14} />
                </Button>
                {ev.description && (
                  <div className="col-span-4 text-[11px] text-gray-500 -mt-1">
                    {ev.description}
                  </div>
                )}
              </div>
            ))}
            <div className="flex justify-end pt-2">
              <Button
                size="sm"
                onClick={persistActive}
                disabled={loading}
                data-testid="env-save-active"
              >
                Save changes
              </Button>
            </div>
          </div>
        )}
      </section>

      {/* New row */}
      <section
        className="border border-gray-200 dark:border-gray-700 bg-gray-50 dark:bg-gray-900 p-3"
        data-testid="env-vars-new"
      >
        <div className="font-heading font-bold text-sm mb-2">Add a variable</div>
        <div
          className="grid gap-2"
          style={{ gridTemplateColumns: "180px 1fr 110px auto" }}
        >
          <Input
            placeholder="MY_VARIABLE"
            value={draft.key}
            onChange={(e) => setDraft({ ...draft, key: e.target.value })}
            data-testid="env-new-key"
          />
          <Input
            type={draft.secret && !showSecrets ? "password" : "text"}
            placeholder="value"
            value={draft.value}
            onChange={(e) => setDraft({ ...draft, value: e.target.value })}
            data-testid="env-new-value"
          />
          <div className="flex items-center gap-2 text-[11px] text-gray-600 dark:text-gray-300">
            <Switch
              checked={!!draft.secret}
              onCheckedChange={(v) => setDraft({ ...draft, secret: v })}
            />
            Secret
          </div>
          <Button
            size="sm"
            onClick={addNew}
            className="gap-1"
            data-testid="env-add-btn"
          >
            <Plus size={12} /> Add
          </Button>
          <Input
            className="col-span-4"
            placeholder="Description (optional)"
            value={draft.description}
            onChange={(e) =>
              setDraft({ ...draft, description: e.target.value })
            }
          />
        </div>
      </section>
    </div>
  );
}

function emptyDraft() {
  return { key: "", value: "", secret: false, description: "" };
}

function stripUiOnly(ev) {
  // The backend doesn't accept value_set / value_masked — they're
  // read-only mask helpers we generate on render.
  const { value_set, value_masked, ...rest } = ev;
  return rest;
}
