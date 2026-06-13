import React, { useState, useMemo } from "react";
import {
  ChevronRight,
  ChevronDown,
  Sparkles,
  Trash2,
  Wand2,
  Loader2,
  Download,
  Copy,
  ChevronDown as ChevDownIcon,
  FileText,
  Braces,
} from "lucide-react";
import { Button } from "./ui/button";
import { Checkbox } from "./ui/checkbox";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogFooter,
} from "./ui/dialog";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "./ui/dropdown-menu";
import { Textarea } from "./ui/textarea";
import { Label } from "./ui/label";
import { Input } from "./ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "./ui/select";
import { api } from "../lib/api";
import { formatApiErrorDetail } from "../lib/utils";
import { toast } from "sonner";

const priorityColor = {
  critical: "text-red-700 font-bold",
  high: "text-red-600",
  medium: "text-amber-600",
  low: "text-gray-500 dark:text-gray-400",
};

// Map of journey/semantic_role values to a short display label + tone.
// Falls back to a neutral pill when the role isn't recognised so we
// never block the LLM from inventing new ones.
const SEMANTIC_ROLE_BADGE = {
  "auth.signin":           { label: "Sign in",   tone: "bg-indigo-50 dark:bg-indigo-950 text-indigo-700 dark:text-indigo-300 border-indigo-200 dark:border-indigo-800" },
  "auth.signup":           { label: "Sign up",   tone: "bg-indigo-50 dark:bg-indigo-950 text-indigo-700 dark:text-indigo-300 border-indigo-200 dark:border-indigo-800" },
  "auth.signout":          { label: "Sign out",  tone: "bg-indigo-50 dark:bg-indigo-950 text-indigo-700 dark:text-indigo-300 border-indigo-200 dark:border-indigo-800" },
  "commerce.checkout":     { label: "Checkout",  tone: "bg-amber-50 dark:bg-amber-950 text-amber-700 dark:text-amber-300 border-amber-200 dark:border-amber-800" },
  "navigation.search":     { label: "Search",    tone: "bg-sky-50 dark:bg-sky-950 text-sky-700 dark:text-sky-300 border-sky-200 dark:border-sky-800" },
  "navigation.list":       { label: "Browse",    tone: "bg-sky-50 dark:bg-sky-950 text-sky-700 dark:text-sky-300 border-sky-200 dark:border-sky-800" },
  "navigation.detail":     { label: "Detail",    tone: "bg-sky-50 dark:bg-sky-950 text-sky-700 dark:text-sky-300 border-sky-200 dark:border-sky-800" },
  "navigation.dashboard":  { label: "Dashboard", tone: "bg-emerald-50 dark:bg-emerald-950 text-emerald-700 dark:text-emerald-300 border-emerald-200 dark:border-emerald-800" },
  "feature.settings":      { label: "Settings",  tone: "bg-violet-50 dark:bg-violet-950 text-violet-700 dark:text-violet-300 border-violet-200 dark:border-violet-800" },
  "feature.create":        { label: "Create",    tone: "bg-emerald-50 dark:bg-emerald-950 text-emerald-700 dark:text-emerald-300 border-emerald-200 dark:border-emerald-800" },
  "feature.edit":          { label: "Edit",      tone: "bg-emerald-50 dark:bg-emerald-950 text-emerald-700 dark:text-emerald-300 border-emerald-200 dark:border-emerald-800" },
};

function semanticBadgeFor(role) {
  if (!role) return null;
  return (
    SEMANTIC_ROLE_BADGE[role] || {
      label: role,
      tone: "bg-gray-50 dark:bg-gray-800 text-gray-700 dark:text-gray-300 border-gray-200 dark:border-gray-700",
    }
  );
}

export const TestPlanView = ({
  projectId,
  plan,
  onGenerate,
  generating,
  onChange,
  selectedCases,
  onSelectionChange,
}) => {
  const [expanded, setExpanded] = useState({});
  const [editCase, setEditCase] = useState(null);
  const [editInstruction, setEditInstruction] = useState("");
  const [regenerating, setRegenerating] = useState(false);
  const [datasetCase, setDatasetCase] = useState(null);
  const [datasetDraft, setDatasetDraft] = useState([]);
  const [savingDatasets, setSavingDatasets] = useState(false);
  const [metaCase, setMetaCase] = useState(null);
  const [metaPriority, setMetaPriority] = useState("medium");
  const [metaTagsText, setMetaTagsText] = useState("");
  const [savingMeta, setSavingMeta] = useState(false);

  React.useEffect(() => {
    if (metaCase) {
      setMetaPriority(metaCase.priority || "medium");
      setMetaTagsText((metaCase.tags || []).join(", "));
    }
  }, [metaCase]);

  const saveMeta = async () => {
    setSavingMeta(true);
    try {
      const tags = metaTagsText
        .split(",")
        .map((t) => t.trim())
        .filter(Boolean);
      await api.patchCase(projectId, metaCase.id, {
        priority: metaPriority,
        tags,
      });
      toast.success("Priority & tags updated");
      setMetaCase(null);
      onChange?.();
    } catch (e) {
      toast.error(formatApiErrorDetail(e.response?.data?.detail) || "Save failed");
    } finally {
      setSavingMeta(false);
    }
  };

  React.useEffect(() => {
    if (datasetCase) {
      setDatasetDraft(
        (datasetCase.datasets || []).map((d) => ({
          name: d.name || "",
          varsText: JSON.stringify(d.vars || {}, null, 2),
        }))
      );
    }
  }, [datasetCase]);

  const saveDatasets = async () => {
    setSavingDatasets(true);
    try {
      const datasets = [];
      for (const d of datasetDraft) {
        if (!d.name.trim()) continue;
        let vars;
        try {
          vars = JSON.parse(d.varsText || "{}");
        } catch {
          toast.error(`Invalid JSON for "${d.name}"`);
          setSavingDatasets(false);
          return;
        }
        datasets.push({ name: d.name.trim(), vars });
      }
      await api.patchCase(projectId, datasetCase.id, { datasets });
      toast.success(
        datasets.length
          ? `Saved ${datasets.length} dataset${datasets.length > 1 ? "s" : ""}`
          : "Datasets cleared"
      );
      setDatasetCase(null);
      onChange?.();
    } catch (e) {
      toast.error(formatApiErrorDetail(e.response?.data?.detail) || "Save failed");
    } finally {
      setSavingDatasets(false);
    }
  };

  const toggle = (id) =>
    setExpanded((prev) => ({ ...prev, [id]: !prev[id] }));

  // Selection helpers
  const allCaseIds = useMemo(() => {
    const out = [];
    for (const m of plan?.modules || []) {
      for (const g of m.groups || []) {
        for (const c of g.cases || []) out.push(c.id);
      }
    }
    return out;
  }, [plan]);

  const selectionSet = useMemo(
    () => new Set(selectedCases || []),
    [selectedCases]
  );

  const setSelection = (next) => {
    onSelectionChange(Array.from(next));
  };

  const toggleCase = (caseId) => {
    const next = new Set(selectionSet);
    next.has(caseId) ? next.delete(caseId) : next.add(caseId);
    setSelection(next);
  };

  const groupCaseIds = (g) => (g.cases || []).map((c) => c.id);
  const moduleCaseIds = (m) =>
    (m.groups || []).flatMap((g) => groupCaseIds(g));

  const checkboxState = (ids) => {
    if (!ids.length) return false;
    const sel = ids.filter((id) => selectionSet.has(id)).length;
    if (sel === 0) return false;
    if (sel === ids.length) return true;
    return "indeterminate";
  };

  const toggleMany = (ids, currentlyAllOn) => {
    const next = new Set(selectionSet);
    if (currentlyAllOn) {
      ids.forEach((id) => next.delete(id));
    } else {
      ids.forEach((id) => next.add(id));
    }
    setSelection(next);
  };

  const submitRegenerate = async () => {
    setRegenerating(true);
    try {
      await api.regenerateCase(projectId, editCase.id, editInstruction);
      toast.success("Case regenerated");
      setEditCase(null);
      setEditInstruction("");
      onChange?.();
    } catch (e) {
      toast.error(formatApiErrorDetail(e.response?.data?.detail) || "AI edit failed");
    } finally {
      setRegenerating(false);
    }
  };

  const deleteCase = async (caseId) => {
    if (!window.confirm("Delete this test case?")) return;
    await api.deleteCase(projectId, caseId);
    toast.success("Case deleted");
    onChange?.();
  };

  const [copying, setCopying] = useState(false);
  const [copyDialogOpen, setCopyDialogOpen] = useState(false);
  const [copyPlanName, setCopyPlanName] = useState("");
  const [copyPlanDesc, setCopyPlanDesc] = useState("");

  const openCopyDialog = () => {
    if (!selectionSet.size) return;
    setCopyPlanName(`${plan?.name || "Plan"} (selection)`);
    setCopyPlanDesc(
      `Copied ${selectionSet.size} case${selectionSet.size === 1 ? "" : "s"} from "${
        plan?.name || "source"
      }" on ${new Date().toLocaleDateString()}`
    );
    setCopyDialogOpen(true);
  };

  const submitCopyDialog = async () => {
    if (!copyPlanName.trim()) {
      toast.error("Plan name is required");
      return;
    }
    setCopying(true);
    try {
      const newPlan = await api.clonePlan(plan.id, {
        name: copyPlanName.trim(),
        description: copyPlanDesc.trim(),
        case_ids: Array.from(selectionSet),
      });
      toast.success(
        `Created "${newPlan.name}" with ${selectionSet.size} case(s)`
      );
      onSelectionChange([]);
      setCopyDialogOpen(false);
      onChange?.();
    } catch (e) {
      toast.error(formatApiErrorDetail(e.response?.data?.detail) || "Copy failed");
    } finally {
      setCopying(false);
    }
  };

  if (!plan?.modules?.length) {
    return (
      <div className="border border-dashed border-gray-300 dark:border-gray-600 p-12 text-center">
        <Sparkles size={28} className="mx-auto text-emerald-600 mb-3" />
        <div className="font-heading text-xl font-bold mb-2 dark:text-gray-100">
          No test plan yet
        </div>
        <div className="text-sm text-gray-500 dark:text-gray-400 mb-4 max-w-md mx-auto">
          Let AI analyze your project URL and propose a complete test plan with
          modules, groups and cases.
        </div>
        <Button
          onClick={onGenerate}
          disabled={generating}
          className="bg-emerald-600 hover:bg-emerald-700"
          data-testid="empty-generate-plan-btn"
        >
          {generating ? "Generating..." : "Generate with AI"}
        </Button>
      </div>
    );
  }

  const allOn = checkboxState(allCaseIds);

  return (
    <div
      className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 ai-glow"
      data-testid="test-plan-view"
    >
      <div className="px-6 py-4 border-b border-gray-200 dark:border-gray-700 flex items-center justify-between flex-wrap gap-2">
        <div className="flex items-center gap-3">
          <Checkbox
            checked={allOn === true}
            data-state={allOn === "indeterminate" ? "indeterminate" : undefined}
            onCheckedChange={() => toggleMany(allCaseIds, allOn === true)}
            data-testid="select-all-checkbox"
          />
          <div className="flex items-center gap-2">
            <Sparkles size={14} className="text-emerald-600" />
            <span className="font-heading font-bold dark:text-gray-100">
              {plan.name || "Plan"}
            </span>
            <span className="text-[10px] font-mono uppercase tracking-wider text-gray-400 dark:text-gray-500 dark:text-gray-400">
              {selectionSet.size > 0
                ? `${selectionSet.size} selected`
                : `${allCaseIds.length} cases`}
            </span>
          </div>
        </div>
        <div className="flex items-center gap-2">
          {selectionSet.size > 0 && (
            <Button
              size="sm"
              variant="outline"
              onClick={openCopyDialog}
              disabled={copying}
              data-testid="copy-selected-to-plan-btn"
              className="gap-1"
            >
              <Copy size={12} />
              Copy {selectionSet.size} to new plan
            </Button>
          )}
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button
                size="sm"
                data-testid="download-testplan-btn"
                className="gap-1 bg-emerald-600 hover:bg-emerald-700 text-white"
              >
                <Download size={12} />
                Download test plan
                <ChevDownIcon size={11} className="opacity-80" />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="w-40">
              <DropdownMenuItem asChild>
                <a
                  href={api.planExportUrl(plan.id, "xlsx")}
                  data-testid="export-plan-xlsx-btn"
                  className="flex items-center gap-2 cursor-pointer"
                >
                  <Download size={12} className="opacity-60" /> XLSX
                </a>
              </DropdownMenuItem>
              <DropdownMenuItem asChild>
                <a
                  href={api.planExportUrl(plan.id, "csv")}
                  data-testid="export-plan-csv-btn"
                  className="flex items-center gap-2 cursor-pointer"
                >
                  <Download size={12} className="opacity-60" /> CSV
                </a>
              </DropdownMenuItem>
              <DropdownMenuItem asChild>
                <a
                  href={api.planExportUrl(plan.id, "md")}
                  data-testid="export-plan-md-btn"
                  className="flex items-center gap-2 cursor-pointer"
                >
                  <FileText size={12} className="opacity-60" /> Markdown · manual test script
                </a>
              </DropdownMenuItem>
              <DropdownMenuItem asChild>
                <a
                  href={api.planExportUrl(plan.id, "json")}
                  data-testid="export-plan-json-btn"
                  className="flex items-center gap-2 cursor-pointer"
                >
                  <Braces size={12} className="opacity-60" /> JSON · structured
                </a>
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
          <div className="text-xs text-gray-500 dark:text-gray-400 font-mono hidden sm:block">
            updated {plan.updated_at?.slice(0, 19).replace("T", " ")}
          </div>
        </div>
      </div>

      <div className="p-4 sm:p-6 space-y-3">
        {plan.modules.map((m) => {
          const isOpen = expanded[m.id] !== false;
          const ids = moduleCaseIds(m);
          const state = checkboxState(ids);
          return (
            <div key={m.id} className="border-l-2 border-gray-200 dark:border-gray-700 pl-3 sm:pl-4">
              <div className="flex items-center gap-2">
                <Checkbox
                  checked={state === true}
                  data-state={
                    state === "indeterminate" ? "indeterminate" : undefined
                  }
                  onCheckedChange={() => toggleMany(ids, state === true)}
                  data-testid={`module-checkbox-${m.id}`}
                />
                <button
                  onClick={() => toggle(m.id)}
                  className="flex items-center gap-2 group min-w-0"
                  data-testid={`module-toggle-${m.id}`}
                >
                  {isOpen ? (
                    <ChevronDown size={14} />
                  ) : (
                    <ChevronRight size={14} />
                  )}
                  <span className="font-heading font-bold text-base truncate dark:text-gray-100">
                    {m.name}
                  </span>
                  <span className="text-xs font-mono text-gray-400 dark:text-gray-500 shrink-0">
                    {ids.length} cases
                  </span>
                </button>
                {m.journey && m.journey !== "feature" && (() => {
                  const b = semanticBadgeFor(`navigation.${m.journey}`) ||
                    SEMANTIC_ROLE_BADGE[`feature.${m.journey}`] ||
                    semanticBadgeFor(`auth.${m.journey}`) || {
                      label: m.journey,
                      tone: "bg-gray-50 dark:bg-gray-800 text-gray-700 dark:text-gray-300 border-gray-200 dark:border-gray-700",
                    };
                  return (
                    <span
                      className={`text-[10px] font-mono uppercase tracking-wider px-2 py-0.5 border ${b.tone}`}
                      title={`Journey: ${m.journey} (score ${m.journey_score ?? "-"})`}
                      data-testid={`module-journey-${m.id}`}
                    >
                      {m.journey}
                    </span>
                  );
                })()}
              </div>
              {m.description && (
                <div className="text-xs text-gray-500 dark:text-gray-400 ml-9 mt-1">
                  {m.description}
                </div>
              )}
              {isOpen && (
                <div className="mt-3 ml-3 sm:ml-6 space-y-3">
                  {(m.groups || []).map((g) => {
                    const open = expanded[g.id] !== false;
                    const gIds = groupCaseIds(g);
                    const gState = checkboxState(gIds);
                    return (
                      <div
                        key={g.id}
                        className="border-l-2 border-gray-200 dark:border-gray-700 pl-3 sm:pl-4"
                      >
                        <div className="flex items-center gap-2">
                          <Checkbox
                            checked={gState === true}
                            data-state={
                              gState === "indeterminate"
                                ? "indeterminate"
                                : undefined
                            }
                            onCheckedChange={() =>
                              toggleMany(gIds, gState === true)
                            }
                            data-testid={`group-checkbox-${g.id}`}
                          />
                          <button
                            onClick={() => toggle(g.id)}
                            className="flex items-center gap-2 min-w-0"
                            data-testid={`group-toggle-${g.id}`}
                          >
                            {open ? (
                              <ChevronDown size={12} />
                            ) : (
                              <ChevronRight size={12} />
                            )}
                            <span className="font-semibold text-sm truncate dark:text-gray-100">
                              {g.name}
                            </span>
                            <span className="text-xs font-mono text-gray-400 dark:text-gray-500 shrink-0">
                              {gIds.length} cases
                            </span>
                          </button>
                        </div>
                        {open && (
                          <div className="mt-2 ml-3 sm:ml-6 space-y-2">
                            {(g.cases || []).map((c) => (
                              <div
                                key={c.id}
                                className="border border-gray-200 dark:border-gray-700 p-3 flex gap-2 dark:bg-gray-800"
                                data-testid={`case-${c.id}`}
                              >
                                <Checkbox
                                  checked={selectionSet.has(c.id)}
                                  onCheckedChange={() => toggleCase(c.id)}
                                  data-testid={`case-checkbox-${c.id}`}
                                  className="mt-1 shrink-0"
                                />
                                <div className="flex-1 min-w-0">
                                  <div className="flex items-start justify-between gap-2">
                                    <div className="flex-1 min-w-0">
                                      <div className="flex items-center gap-2 flex-wrap">
                                        <span className="font-medium text-sm dark:text-gray-100">
                                          {c.name}
                                        </span>
                                        <span
                                          className={`text-[10px] font-mono uppercase ${
                                            priorityColor[c.priority] ||
                                            priorityColor.low
                                          }`}
                                        >
                                          {c.priority}
                                        </span>
                                        {c.type && (
                                          <span className="text-[10px] font-mono uppercase text-gray-400">
                                            {c.type}
                                          </span>
                                        )}
                                        {(() => {
                                          const b = semanticBadgeFor(c.semantic_role);
                                          if (!b) return null;
                                          return (
                                            <span
                                              className={`text-[10px] font-mono uppercase tracking-wider px-2 py-0.5 border ${b.tone}`}
                                              title={`Semantic role: ${c.semantic_role}`}
                                              data-testid={`case-semantic-role-${c.id}`}
                                            >
                                              {b.label}
                                            </span>
                                          );
                                        })()}
                                        {(c.steps || []).some(
                                          (s) =>
                                            s.action === "semantic_action" ||
                                            s.action === "semantic_assert" ||
                                            s.semantic_target,
                                        ) && (
                                          <span
                                            className="text-[10px] font-mono uppercase tracking-wider px-2 py-0.5 bg-emerald-50 text-emerald-700 border border-emerald-200"
                                            title="Uses accessibility-tree (semantic) targets"
                                            data-testid={`case-uses-semantic-${c.id}`}
                                          >
                                            a11y
                                          </span>
                                        )}
                                        {c.requires_role && c.requires_role !== "user" && (
                                          <span
                                            className={
                                              "text-[10px] font-mono uppercase tracking-wider px-2 py-0.5 border " +
                                              (c.requires_role === "admin"
                                                ? "bg-purple-50 dark:bg-purple-950 text-purple-700 dark:text-purple-300 border-purple-200 dark:border-purple-800"
                                                : "bg-gray-50 dark:bg-gray-800 text-gray-600 dark:text-gray-300 border-gray-200 dark:border-gray-700")
                                            }
                                            title={`Needs ${c.requires_role} credentials at run time`}
                                            data-testid={`case-role-${c.id}`}
                                          >
                                            {c.requires_role}
                                          </span>
                                        )}
                                      </div>
                                      {c.description && (
                                        <div className="text-xs text-gray-500 dark:text-gray-400 mt-1">
                                          {c.description}
                                        </div>
                                      )}
                                    </div>
                                    <div className="flex gap-1 shrink-0">
                                      <button
                                        onClick={() => {
                                          setEditCase(c);
                                          setEditInstruction("");
                                        }}
                                        className="text-gray-400 hover:text-emerald-600"
                                        data-testid={`ai-edit-case-${c.id}`}
                                        title="AI edit"
                                      >
                                        <Wand2 size={12} />
                                      </button>
                                      <button
                                        onClick={() => deleteCase(c.id)}
                                        className="text-gray-300 hover:text-red-600"
                                        data-testid={`delete-case-${c.id}`}
                                        title="Delete case"
                                      >
                                        <Trash2 size={12} />
                                      </button>
                                    </div>
                                  </div>
                                  <ol className="mt-2 ml-2 space-y-1 list-decimal list-inside">
                                    {(c.steps || []).map((s, i) => (
                                      <li
                                        key={i}
                                        className="text-xs font-mono text-gray-600 dark:text-gray-300 break-words"
                                      >
                                        <span className="text-emerald-600">
                                          {s.action}
                                        </span>{" "}
                                        {s.description ||
                                          s.url ||
                                          s.selector ||
                                          s.text ||
                                          ""}
                                      </li>
                                    ))}
                                  </ol>
                                  {(c.tags || []).length > 0 && (
                                    <div className="mt-2 flex flex-wrap gap-1">
                                      {c.tags.map((t) => (
                                        <span
                                          key={t}
                                          className="text-[10px] font-mono uppercase tracking-wider px-2 py-0.5 bg-gray-100 dark:bg-gray-800 dark:text-gray-300 text-gray-700 border border-gray-200 dark:border-gray-700"
                                          data-testid={`case-tag-${c.id}-${t}`}
                                        >
                                          {t}
                                        </span>
                                      ))}
                                    </div>
                                  )}
                                  {(c.datasets || []).length > 0 && (
                                    <div
                                      className="mt-2 text-[10px] font-mono text-gray-600 dark:text-gray-300"
                                      data-testid={`case-datasets-summary-${c.id}`}
                                    >
                                      ▸ runs with{" "}
                                      <span className="font-bold text-blue-700">
                                        {c.datasets.length}
                                      </span>{" "}
                                      dataset{c.datasets.length === 1 ? "" : "s"}
                                      :{" "}
                                      {c.datasets.map((d) => d.name).join(", ")}
                                    </div>
                                  )}
                                  <div className="mt-1 flex gap-3">
                                    <button
                                      type="button"
                                      onClick={() => setDatasetCase(c)}
                                      className="text-[10px] font-mono uppercase tracking-wider text-emerald-600 hover:underline"
                                      data-testid={`edit-datasets-${c.id}`}
                                    >
                                      Edit datasets
                                    </button>
                                    <button
                                      type="button"
                                      onClick={() => setMetaCase(c)}
                                      className="text-[10px] font-mono uppercase tracking-wider text-emerald-600 hover:underline"
                                      data-testid={`edit-meta-${c.id}`}
                                    >
                                      Edit priority & tags
                                    </button>
                                  </div>
                                </div>
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          );
        })}
      </div>

      <Dialog
        open={!!editCase}
        onOpenChange={(v) => !v && setEditCase(null)}
      >
        <DialogContent
          className="max-w-lg"
          data-testid="ai-edit-case-dialog"
        >
          <DialogHeader>
            <DialogTitle className="font-heading">
              <span className="inline-flex items-center gap-2">
                <Sparkles size={14} className="text-emerald-600" /> AI edit case
              </span>
            </DialogTitle>
          </DialogHeader>
          <div className="text-sm">
            <div className="font-semibold">{editCase?.name}</div>
            <div className="text-xs text-gray-500 dark:text-gray-400 font-mono">
              {(editCase?.steps || []).length} steps · {editCase?.priority}
            </div>
          </div>
          <Label>Instruction (optional)</Label>
          <Textarea
            rows={4}
            value={editInstruction}
            onChange={(e) => setEditInstruction(e.target.value)}
            placeholder="e.g. add a step to verify error message when password is wrong; use text= selectors only; add wait before assertion..."
            data-testid="ai-edit-instruction"
          />
          <DialogFooter>
            <Button variant="outline" onClick={() => setEditCase(null)}>
              Cancel
            </Button>
            <Button
              onClick={submitRegenerate}
              disabled={regenerating}
              className="bg-emerald-600 hover:bg-emerald-700"
              data-testid="submit-ai-edit-btn"
            >
              {regenerating ? (
                <Loader2 size={14} className="mr-2 animate-spin" />
              ) : (
                <Wand2 size={14} className="mr-2" />
              )}
              {regenerating ? "Regenerating..." : "Regenerate with AI"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog
        open={!!datasetCase}
        onOpenChange={(v) => !v && setDatasetCase(null)}
      >
        <DialogContent
          className="max-w-2xl"
          data-testid="datasets-dialog"
        >
          <DialogHeader>
            <DialogTitle className="font-heading">Datasets</DialogTitle>
          </DialogHeader>
          <div className="text-sm">
            <div className="font-semibold">{datasetCase?.name}</div>
            <div className="text-xs text-gray-500 dark:text-gray-400">
              The case will run once per dataset, with{" "}
              <code className="bg-gray-100 dark:bg-gray-800 px-1">{"{{var}}"}</code> placeholders
              in step text/url/value/selector replaced from each dataset's
              variables.
            </div>
          </div>
          <div className="space-y-3">
            {datasetDraft.map((d, i) => (
              <div
                key={i}
                className="border border-gray-200 dark:border-gray-700 p-3 space-y-2 dark:bg-gray-800"
                data-testid={`dataset-row-${i}`}
              >
                <div className="flex items-center justify-between gap-2">
                  <Input
                    placeholder="Dataset name (e.g. valid-email, missing-name)"
                    value={d.name}
                    onChange={(e) =>
                      setDatasetDraft((prev) =>
                        prev.map((x, j) =>
                          j === i ? { ...x, name: e.target.value } : x
                        )
                      )
                    }
                    data-testid={`dataset-name-${i}`}
                    className="h-8 text-sm flex-1"
                  />
                  <Button
                    type="button"
                    size="sm"
                    variant="ghost"
                    onClick={() =>
                      setDatasetDraft((prev) => prev.filter((_, j) => j !== i))
                    }
                    data-testid={`dataset-remove-${i}`}
                  >
                    ✕
                  </Button>
                </div>
                <Textarea
                  rows={4}
                  value={d.varsText}
                  onChange={(e) =>
                    setDatasetDraft((prev) =>
                      prev.map((x, j) =>
                        j === i ? { ...x, varsText: e.target.value } : x
                      )
                    )
                  }
                  placeholder='{"email": "qa@example.com", "name": "Priya"}'
                  data-testid={`dataset-vars-${i}`}
                  className="font-mono text-xs"
                />
              </div>
            ))}
            <Button
              type="button"
              size="sm"
              variant="outline"
              onClick={() =>
                setDatasetDraft((prev) => [
                  ...prev,
                  { name: "", varsText: "{}" },
                ])
              }
              data-testid="dataset-add-btn"
            >
              + Add dataset
            </Button>
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setDatasetCase(null)}>
              Cancel
            </Button>
            <Button
              onClick={saveDatasets}
              disabled={savingDatasets}
              className="bg-emerald-600 hover:bg-emerald-700"
              data-testid="datasets-save-btn"
            >
              {savingDatasets ? "Saving..." : "Save datasets"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog
        open={!!metaCase}
        onOpenChange={(v) => !v && setMetaCase(null)}
      >
        <DialogContent className="max-w-md" data-testid="meta-dialog">
          <DialogHeader>
            <DialogTitle className="font-heading">
              Priority & tags
            </DialogTitle>
          </DialogHeader>
          <div className="text-sm mb-1">
            <div className="font-semibold">{metaCase?.name}</div>
          </div>
          <div className="space-y-3">
            <div>
              <Label>Priority</Label>
              <Select value={metaPriority} onValueChange={setMetaPriority}>
                <SelectTrigger data-testid="meta-priority-select">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="critical">critical</SelectItem>
                  <SelectItem value="high">high</SelectItem>
                  <SelectItem value="medium">medium</SelectItem>
                  <SelectItem value="low">low</SelectItem>
                </SelectContent>
              </Select>
              <p className="text-[10px] font-mono text-gray-500 mt-1">
                Used by notification routing rules to ping the right team on
                failure.
              </p>
            </div>
            <div>
              <Label>Tags (comma-separated)</Label>
              <Input
                value={metaTagsText}
                onChange={(e) => setMetaTagsText(e.target.value)}
                placeholder="smoke, critical-flow, checkout"
                data-testid="meta-tags-input"
                className="font-mono text-xs"
              />
            </div>
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setMetaCase(null)}>
              Cancel
            </Button>
            <Button
              onClick={saveMeta}
              disabled={savingMeta}
              className="bg-emerald-600 hover:bg-emerald-700"
              data-testid="meta-save-btn"
            >
              {savingMeta ? "Saving..." : "Save"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog
        open={copyDialogOpen}
        onOpenChange={(v) => !v && setCopyDialogOpen(false)}
      >
        <DialogContent
          className="max-w-md"
          data-testid="copy-to-new-plan-dialog"
        >
          <DialogHeader>
            <DialogTitle className="font-heading flex items-center gap-2">
              <Copy size={16} /> Copy to new plan
            </DialogTitle>
          </DialogHeader>
          <div className="space-y-1 text-sm">
            <div className="border border-blue-200 bg-blue-50 text-blue-900 px-3 py-2">
              <span className="font-mono text-xs">
                {selectionSet.size} case
                {selectionSet.size === 1 ? "" : "s"} selected
              </span>{" "}
              will be copied into a new plan with fresh IDs. The original plan
              is unchanged.
            </div>
          </div>
          <div className="space-y-3 pt-1">
            <div>
              <Label>New plan name</Label>
              <Input
                value={copyPlanName}
                onChange={(e) => setCopyPlanName(e.target.value)}
                placeholder="Regression v2"
                autoFocus
                data-testid="copy-plan-name-input"
              />
            </div>
            <div>
              <Label>Description (optional)</Label>
              <Textarea
                rows={2}
                value={copyPlanDesc}
                onChange={(e) => setCopyPlanDesc(e.target.value)}
                placeholder="Why this plan exists — e.g. 'Critical flows for pre-release smoke'"
                data-testid="copy-plan-desc-input"
              />
            </div>
          </div>
          <DialogFooter>
            <Button
              variant="outline"
              onClick={() => setCopyDialogOpen(false)}
              disabled={copying}
            >
              Cancel
            </Button>
            <Button
              onClick={submitCopyDialog}
              disabled={copying || !copyPlanName.trim()}
              className="bg-emerald-600 hover:bg-emerald-700"
              data-testid="copy-plan-confirm-btn"
            >
              {copying ? (
                <>
                  <Loader2 size={12} className="mr-1.5 animate-spin" />
                  Copying...
                </>
              ) : (
                <>
                  <Copy size={12} className="mr-1.5" />
                  Create plan
                </>
              )}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
};
