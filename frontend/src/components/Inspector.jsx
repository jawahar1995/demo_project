/**
 * Phase C (v1.41) — Inspector pane.
 *
 * Right-rail editor whose mode is driven by `selection.kind`:
 *   - "plan"   : shared_vars editor placeholder + plan notes
 *   - "module" : name + description_md + icon + AI-regenerate cta
 *   - "group"  : name + description_md + tags + AI-add-cases cta
 *   - "case"   : name, intent_md, priority, tags, serial flag,
 *                produces / consumes chips, depends_on, step JSON
 *
 * Autosave: every PATCH-shaped field is debounced 800 ms; the save dot
 * top-right turns from grey → amber (dirty) → emerald (saved).
 *
 * Heavy widgets stay where they are — the legacy step-JSON editor lives
 * inside TestPlanView and is reachable from the bottom of this pane via
 * a "Edit steps in legacy editor →" link. Phase D can promote that.
 */
import React, { useEffect, useMemo, useRef, useState } from "react";
import { Link as LinkIcon, Save, Wand2, Loader2 } from "lucide-react";
import { api } from "../lib/api";
import { formatApiErrorDetail } from "../lib/utils";
import { toast } from "sonner";
import MarkdownEditor from "./MarkdownEditor";
import DevicePicker from "./DevicePicker";

const PRIORITIES = ["critical", "high", "medium", "low"];
const ICON_PRESETS = ["🚀", "🔐", "🧭", "🛒", "💳", "📦", "📊", "⚙️", "🧪", "🪪", "📨", "🪄"];

function SaveDot({ state }) {
  const cfg = {
    idle:    { color: "bg-gray-300",    title: "Idle" },
    dirty:   { color: "bg-amber-500 animate-pulse",   title: "Unsaved changes" },
    saving:  { color: "bg-sky-500 animate-pulse",     title: "Saving…" },
    saved:   { color: "bg-emerald-500", title: "Saved" },
    error:   { color: "bg-rose-500",    title: "Save failed" },
  }[state] || { color: "bg-gray-300", title: state };
  return (
    <span className={`w-2 h-2 rounded-full ${cfg.color}`} title={cfg.title} />
  );
}

/** useAutosavePatch — debounce field writes per (entity_kind, entity_id). */
function useAutosavePatch(entity, projectId, onAfterSave) {
  const [dirty, setDirty] = useState({});
  const [state, setState] = useState("idle");
  const timerRef = useRef(null);

  useEffect(() => {
    setDirty({});
    setState("idle");
    if (timerRef.current) {
      clearTimeout(timerRef.current);
      timerRef.current = null;
    }
  }, [entity?.kind, entity?.id]);

  const flush = async (snapshot) => {
    setState("saving");
    try {
      if (entity.kind === "case") {
        await api.patchCase(projectId, entity.id, snapshot);
      } else if (entity.kind === "module") {
        await api.patchModule(projectId, entity.id, snapshot);
      } else if (entity.kind === "group") {
        await api.patchGroup(projectId, entity.id, snapshot);
      } else {
        return;
      }
      setState("saved");
      setDirty({});
      onAfterSave && onAfterSave();
      setTimeout(() => setState((s) => (s === "saved" ? "idle" : s)), 1500);
    } catch (e) {
      console.error(e);
      setState("error");
      toast.error(formatApiErrorDetail(e?.response?.data?.detail) || "Save failed");
    }
  };

  const update = (patch) => {
    setDirty((d) => ({ ...d, ...patch }));
    setState("dirty");
    if (timerRef.current) clearTimeout(timerRef.current);
    timerRef.current = setTimeout(() => {
      // Snapshot the merged dirty state at flush time
      setDirty((curr) => {
        const merged = { ...curr, ...patch };
        flush(merged);
        return merged;
      });
    }, 800);
  };

  return { update, state, dirty };
}

function CopyLinkBtn({ selection }) {
  return (
    <button
      type="button"
      onClick={async () => {
        if (!selection) return;
        const url = new URL(window.location.href);
        url.searchParams.set("view", "journey");
        url.searchParams.set("select", `${selection.kind}:${selection.id}`);
        try {
          await navigator.clipboard.writeText(url.toString());
          toast.success("Link copied");
        } catch (_e) {
          toast.error("Couldn't copy");
        }
      }}
      className="text-[11px] px-1.5 py-0.5 border border-gray-300 hover:bg-gray-50 dark:hover:bg-gray-800 inline-flex items-center gap-1"
      title="Copy a deep link to this selection"
    >
      <LinkIcon size={10} /> Copy link
    </button>
  );
}

/**
 * @param {{
 *   projectId: string,
 *   plan: object,
 *   selection: {kind:'plan'|'module'|'group'|'case', id?:string} | null,
 *   onPlanChanged: ()=>void,
 *   onLegacyEditCase?: (caseId:string)=>void,
 *   onRegenerateCase?: (caseId:string)=>void,
 *   onAddCasesToGroup?: (groupId:string)=>void,
 * }} props
 */
export default function Inspector({
  projectId,
  plan,
  selection,
  onPlanChanged,
  onLegacyEditCase,
  onRegenerateCase,
  onAddCasesToGroup,
}) {
  const entity = useMemo(() => {
    if (!selection) return { kind: "plan" };
    if (selection.kind === "plan") return { kind: "plan" };
    return { kind: selection.kind, id: selection.id };
  }, [selection]);

  const { update, state, dirty } = useAutosavePatch(
    entity,
    projectId,
    onPlanChanged,
  );

  // Phase D — issue link for the currently-selected case (lazy load,
  // refreshed when selection changes). One round-trip per case
  // selection; cached for the lifetime of the selection.
  const [caseIssueLink, setCaseIssueLink] = useState(null);
  const selectionKind = selection?.kind;
  const selectionId = selection?.id;
  useEffect(() => {
    let cancelled = false;
    setCaseIssueLink(null);
    if (!projectId || selectionKind !== "case") return;
    api
      .listIssueLinks(projectId)
      .then((r) => {
        if (cancelled) return;
        const link = (r.items || []).find((x) => x.case_id === selectionId);
        setCaseIssueLink(link || null);
      })
      .catch(() => { /* non-fatal */ });
    return () => { cancelled = true; };
  }, [projectId, selectionKind, selectionId]);

  // Resolve current entity data from the plan tree
  const data = useMemo(() => {
    if (!plan || !selection) return null;
    if (selection.kind === "module") {
      return (plan.modules || []).find(
        (m) => (m.id || m.name) === selection.id,
      );
    }
    if (selection.kind === "group") {
      for (const m of plan.modules || []) {
        for (const g of m.groups || []) {
          if ((g.id || g.name) === selection.id) return g;
        }
      }
    }
    if (selection.kind === "case") {
      for (const m of plan.modules || []) {
        for (const g of m.groups || []) {
          for (const c of g.cases || []) {
            if (c.id === selection.id) return c;
          }
        }
      }
    }
    return null;
  }, [plan, selection]);

  // Merge persisted data with locally-dirty fields (so the user sees
  // their typed text instantly while the autosave is in flight).
  const view = useMemo(() => ({ ...(data || {}), ...dirty }), [data, dirty]);

  return (
    <div
      className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 flex flex-col h-full"
      data-testid="inspector-panel"
      data-selection-kind={selection?.kind || "plan"}
    >
      <div className="flex items-center justify-between px-3 py-2 border-b border-gray-200 dark:border-gray-700 bg-gray-50 dark:bg-gray-800">
        <div className="flex items-center gap-1.5">
          <span className="text-[10px] uppercase tracking-[0.2em] text-gray-500 dark:text-gray-400 font-mono">
            {selection?.kind || "plan"}
          </span>
          <SaveDot state={state} />
        </div>
        {selection && selection.kind !== "plan" && (
          <CopyLinkBtn selection={selection} />
        )}
      </div>

      <div className="flex-1 overflow-y-auto p-3">
        {!selection || selection.kind === "plan" ? (
          <PlanInspector plan={plan} />
        ) : !data ? (
          <div className="text-center text-sm text-gray-500 py-8">
            Selection no longer exists. Pick something else from the Journey
            map.
          </div>
        ) : selection.kind === "module" ? (
          <ModuleInspector
            data={view}
            onChange={update}
            onRegenerate={() =>
              toast.info(
                "Module regenerate is queued — UI hookup in Phase D",
              )
            }
          />
        ) : selection.kind === "group" ? (
          <GroupInspector
            data={view}
            onChange={update}
            onAddCases={() =>
              onAddCasesToGroup
                ? onAddCasesToGroup(view.id || view.name)
                : toast.info("AI add-cases queued — Phase D")
            }
          />
        ) : (
          <CaseInspector
            data={view}
            onChange={update}
            allCases={collectAllCases(plan)}
            issueLink={caseIssueLink}
            onLegacyEdit={() =>
              onLegacyEditCase ? onLegacyEditCase(view.id) : null
            }
            onRegenerate={() =>
              onRegenerateCase ? onRegenerateCase(view.id) : null
            }
          />
        )}
      </div>
    </div>
  );
}

// ----- per-kind inspector bodies --------------------------------------------

function PlanInspector({ plan }) {
  if (!plan) {
    return (
      <div className="text-sm text-gray-500 dark:text-gray-400">
        No plan loaded yet. Generate one to begin.
      </div>
    );
  }
  const sharedVars = plan.shared_vars || {};
  const counts = {
    modules: (plan.modules || []).length,
    groups: (plan.modules || []).reduce(
      (s, m) => s + (m.groups || []).length,
      0,
    ),
    cases: (plan.modules || []).reduce(
      (s, m) =>
        s +
        (m.groups || []).reduce((s2, g) => s2 + (g.cases || []).length, 0),
      0,
    ),
  };
  return (
    <div className="space-y-4">
      <div>
        <div className="text-[10px] uppercase tracking-[0.2em] text-gray-500 font-mono mb-1">
          Plan
        </div>
        <div className="font-bold text-lg dark:text-gray-100">{plan.name}</div>
        <div className="text-[12px] text-gray-500 mt-0.5 font-mono">
          {counts.modules} module · {counts.groups} group · {counts.cases} case
        </div>
      </div>
      <div>
        <div className="text-[10px] uppercase tracking-[0.2em] text-gray-500 font-mono mb-1">
          Shared variables
        </div>
        {Object.keys(sharedVars).length === 0 ? (
          <div className="text-[12px] text-gray-500 italic">
            None declared — declare via the JSON editor in the legacy plan
            view (List mode).
          </div>
        ) : (
          <ul className="space-y-1">
            {Object.entries(sharedVars).map(([k, v]) => (
              <li key={k} className="flex items-center justify-between text-[12px] font-mono">
                <span className="text-emerald-700">{`{{${k}}}`}</span>
                <span className="text-gray-500 dark:text-gray-400 truncate ml-2">
                  {typeof v === "string" ? v : JSON.stringify(v)}
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>
      <div className="text-[11px] text-gray-500 dark:text-gray-400">
        Click any module / group / case in the Journey map to edit it here.
      </div>
    </div>
  );
}

function ModuleInspector({ data, onChange, onRegenerate }) {
  return (
    <div className="space-y-4">
      <Field label="Name">
        <input
          type="text"
          value={data.name || ""}
          onChange={(e) => onChange({ name: e.target.value })}
          className="w-full px-2 py-1.5 border border-gray-300 dark:border-gray-600 text-sm bg-white dark:bg-gray-700 dark:text-gray-100"
          data-testid="inspector-module-name"
        />
      </Field>
      <Field label="Icon">
        <div className="flex flex-wrap gap-1.5">
          {ICON_PRESETS.map((ic) => (
            <button
              key={ic}
              type="button"
              onClick={() => onChange({ icon: ic })}
              className={`w-8 h-8 text-lg border flex items-center justify-center ${
                data.icon === ic
                  ? "border-emerald-500 bg-emerald-50"
                  : "border-gray-300 dark:border-gray-600 dark:text-gray-200 hover:border-gray-500 dark:hover:border-gray-400"
              }`}
              title={ic}
            >
              {ic}
            </button>
          ))}
          <button
            type="button"
            onClick={() => onChange({ icon: "" })}
            className="w-8 h-8 text-[10px] border border-gray-300 hover:border-rose-500 hover:bg-rose-50 hover:text-rose-700"
            title="Clear icon"
          >
            ✕
          </button>
        </div>
      </Field>
      <Field label="Description">
        <MarkdownEditor
          value={data.description_md || data.description || ""}
          onChange={(v) => onChange({ description_md: v })}
          placeholder="What this module covers, in plain English."
          testId="inspector-module-md"
        />
      </Field>
      <button
        type="button"
        onClick={onRegenerate}
        className="inline-flex items-center gap-2 text-[12px] px-2.5 py-1.5 border border-emerald-300 dark:border-emerald-700 bg-emerald-50 dark:bg-emerald-950 text-emerald-800 dark:text-emerald-300 hover:bg-emerald-100 dark:hover:bg-emerald-900"
      >
        <Wand2 size={12} /> AI: regenerate this module's cases
      </button>
    </div>
  );
}

function GroupInspector({ data, onChange, onAddCases }) {
  return (
    <div className="space-y-4">
      <Field label="Name">
        <input
          type="text"
          value={data.name || ""}
          onChange={(e) => onChange({ name: e.target.value })}
          className="w-full px-2 py-1.5 border border-gray-300 dark:border-gray-600 text-sm bg-white dark:bg-gray-700 dark:text-gray-100"
          data-testid="inspector-group-name"
        />
      </Field>
      <Field label="Description">
        <MarkdownEditor
          value={data.description_md || data.description || ""}
          onChange={(v) => onChange({ description_md: v })}
          placeholder="What this group of related cases covers."
          testId="inspector-group-md"
        />
      </Field>
      <Field label="Tags">
        <TagInput
          value={data.tags || []}
          onChange={(tags) => onChange({ tags })}
          testId="inspector-group-tags"
        />
      </Field>
      <button
        type="button"
        onClick={onAddCases}
        className="inline-flex items-center gap-2 text-[12px] px-2.5 py-1.5 border border-emerald-300 dark:border-emerald-700 bg-emerald-50 dark:bg-emerald-950 text-emerald-800 dark:text-emerald-300 hover:bg-emerald-100 dark:hover:bg-emerald-900"
      >
        <Wand2 size={12} /> AI: add cases to this group
      </button>
    </div>
  );
}

function CaseInspector({ data, onChange, allCases, onLegacyEdit, onRegenerate, issueLink }) {
  return (
    <div className="space-y-4">
      {issueLink && issueLink.issue_key && (
        <a
          href={issueLink.url || "#"}
          target="_blank"
          rel="noreferrer"
          data-testid="inspector-open-ticket-btn"
          className={`flex items-center justify-between gap-2 px-3 py-2 border rounded text-xs font-mono uppercase tracking-wider transition-colors ${
            issueLink.status === "open"
              ? "bg-rose-50 text-rose-700 border-rose-200 hover:bg-rose-100"
              : "bg-emerald-50 text-emerald-700 border-emerald-200 hover:bg-emerald-100"
          }`}
        >
          <span className="flex items-center gap-1.5">
            <LinkIcon size={12} />
            {issueLink.status === "open" ? "Open ticket" : "View ticket"} · {issueLink.issue_key}
          </span>
          <span className="text-[10px] opacity-70">
            {issueLink.provider} · {issueLink.status}
          </span>
        </a>
      )}
      <Field label="Name">
        <input
          type="text"
          value={data.name || ""}
          onChange={(e) => onChange({ name: e.target.value })}
          className="w-full px-2 py-1.5 border border-gray-300 dark:border-gray-600 text-sm bg-white dark:bg-gray-700 dark:text-gray-100"
          data-testid="inspector-case-name"
        />
      </Field>
      <Field label="Intent">
        <MarkdownEditor
          value={data.intent_md || data.description || ""}
          onChange={(v) => onChange({ intent_md: v })}
          placeholder="What the user is trying to accomplish in this case."
          testId="inspector-case-md"
        />
      </Field>
      <div className="grid grid-cols-2 gap-3">
        <Field label="Priority">
          <select
            value={data.priority || "medium"}
            onChange={(e) => onChange({ priority: e.target.value })}
            className="w-full px-2 py-1.5 border border-gray-300 dark:border-gray-600 text-sm bg-white dark:bg-gray-700 dark:text-gray-100"
            data-testid="inspector-case-priority"
          >
            {PRIORITIES.map((p) => (
              <option key={p} value={p}>
                {p}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Serial">
          <label className="flex items-center gap-2 text-[12px] mt-1">
            <input
              type="checkbox"
              checked={!!data.serial}
              onChange={(e) => onChange({ serial: e.target.checked })}
              data-testid="inspector-case-serial"
            />
            <span>Runs alone (no parallel siblings)</span>
          </label>
        </Field>
      </div>
      <Field label="Device">
        <DevicePicker
          value={data._device || ""}
          onChange={(v) => onChange({ _device: v || "" })}
        />
      </Field>
      <Field label="Tags">
        <TagInput
          value={data.tags || []}
          onChange={(tags) => onChange({ tags })}
          testId="inspector-case-tags"
        />
      </Field>
      <Field label="Produces">
        <TagInput
          value={data.produces || []}
          onChange={(produces) => onChange({ produces })}
          testId="inspector-case-produces"
          chipClass="bg-sky-50 text-sky-800 border-sky-300"
          placeholder="Variable name…"
        />
      </Field>
      <Field label="Consumes">
        <TagInput
          value={data.consumes || []}
          onChange={(consumes) => onChange({ consumes })}
          testId="inspector-case-consumes"
          chipClass="bg-purple-50 text-purple-800 border-purple-300"
          placeholder="Variable name…"
        />
      </Field>
      <Field label="Depends on (case IDs)">
        <DependsOnPicker
          value={data.depends_on || []}
          onChange={(depends_on) => onChange({ depends_on })}
          allCases={allCases}
          selfId={data.id}
        />
      </Field>
      <div className="flex gap-2">
        <button
          type="button"
          onClick={onRegenerate}
          className="inline-flex items-center gap-2 text-[12px] px-2.5 py-1.5 border border-emerald-300 dark:border-emerald-700 bg-emerald-50 dark:bg-emerald-950 text-emerald-800 dark:text-emerald-300 hover:bg-emerald-100 dark:hover:bg-emerald-900"
        >
          <Wand2 size={12} /> AI: regenerate
        </button>
        <button
          type="button"
          onClick={onLegacyEdit}
          className="inline-flex items-center gap-2 text-[12px] px-2.5 py-1.5 border border-gray-300 dark:border-gray-600 bg-white dark:bg-gray-700 text-gray-700 dark:text-gray-200 hover:bg-gray-50 dark:hover:bg-gray-800"
        >
          <Save size={12} /> Edit step JSON…
        </button>
      </div>
      <div className="text-[11px] text-gray-500 italic">
        Step JSON editing remains in the List view (Phase C scope).
      </div>
    </div>
  );
}

function Field({ label, children }) {
  return (
    <div>
      <label className="block text-[10px] uppercase tracking-[0.2em] text-gray-500 dark:text-gray-400 font-mono mb-1">
        {label}
      </label>
      {children}
    </div>
  );
}

function TagInput({ value, onChange, testId, chipClass, placeholder = "Tag…" }) {
  const [draft, setDraft] = useState("");
  return (
    <div className="flex flex-wrap items-center gap-1 px-2 py-1.5 border border-gray-300 dark:border-gray-600 bg-white dark:bg-gray-700 min-h-[36px]">
      {(value || []).map((t) => (
        <span
          key={t}
          className={`inline-flex items-center gap-1 px-1.5 py-0.5 text-[11px] border ${
            chipClass || "bg-gray-100 text-gray-700 border-gray-300 dark:border-gray-600"
          }`}
        >
          {t}
          <button
            type="button"
            onClick={() => onChange((value || []).filter((x) => x !== t))}
            className="ml-0.5 hover:text-rose-600"
            aria-label={`Remove ${t}`}
          >
            ×
          </button>
        </span>
      ))}
      <input
        type="text"
        value={draft}
        onChange={(e) => setDraft(e.target.value)}
        onKeyDown={(e) => {
          if ((e.key === "Enter" || e.key === ",") && draft.trim()) {
            e.preventDefault();
            const t = draft.trim();
            if (!(value || []).includes(t)) onChange([...(value || []), t]);
            setDraft("");
          } else if (e.key === "Backspace" && !draft && (value || []).length) {
            onChange((value || []).slice(0, -1));
          }
        }}
        placeholder={placeholder}
        className="flex-1 min-w-[80px] text-[12px] outline-none"
        data-testid={testId}
      />
    </div>
  );
}

function DependsOnPicker({ value, onChange, allCases, selfId }) {
  const [open, setOpen] = useState(false);
  const candidates = (allCases || []).filter(
    (c) => c.id !== selfId && !(value || []).includes(c.id),
  );
  return (
    <div>
      <div className="flex flex-wrap gap-1 mb-1">
        {(value || []).map((id) => {
          const c = (allCases || []).find((x) => x.id === id);
          return (
            <span
              key={id}
              className="inline-flex items-center gap-1 px-1.5 py-0.5 text-[11px] bg-gray-100 border border-gray-300 dark:border-gray-600"
            >
              <span className="font-mono">{id.slice(0, 8)}</span>
              <span className="text-gray-500 dark:text-gray-400">{c?.name?.slice(0, 24)}</span>
              <button
                type="button"
                onClick={() => onChange((value || []).filter((x) => x !== id))}
              >
                ×
              </button>
            </span>
          );
        })}
      </div>
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="text-[11px] px-2 py-1 border border-dashed border-gray-300 dark:border-gray-700 hover:border-gray-500"
      >
        {open ? "Cancel" : "+ Add dependency"}
      </button>
      {open && (
        <div className="mt-2 max-h-40 overflow-y-auto border border-gray-200 dark:border-gray-700">
          {candidates.length === 0 ? (
            <div className="px-2 py-1 text-[11px] text-gray-400 italic">
              No more cases to depend on.
            </div>
          ) : (
            candidates.map((c) => (
              <button
                key={c.id}
                type="button"
                onClick={() => {
                  onChange([...(value || []), c.id]);
                  setOpen(false);
                }}
                className="block w-full text-left px-2 py-1 text-[12px] hover:bg-gray-50 dark:hover:bg-gray-800 dark:bg-gray-900 border-b border-gray-100 dark:border-gray-800 last:border-0"
              >
                <span className="font-mono text-gray-500 mr-2">
                  {c.id.slice(0, 8)}
                </span>
                {c.name}
              </button>
            ))
          )}
        </div>
      )}
    </div>
  );
}

function collectAllCases(plan) {
  const out = [];
  for (const m of plan?.modules || []) {
    for (const g of m.groups || []) {
      for (const c of g.cases || []) out.push(c);
    }
  }
  return out;
}
