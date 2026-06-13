import React, { useEffect, useRef, useState } from "react";
import { useParams, Link, useNavigate } from "react-router-dom";
import { useOrg } from "../lib/OrgContext";
import { api } from "../lib/api";
import {
  Tabs,
  TabsContent,
  TabsList,
  TabsTrigger,
} from "../components/ui/tabs";
import { Button } from "../components/ui/button";
import { StatusBadge } from "../components/StatusBadge";
import { TestPlanView } from "../components/TestPlanView";
import { DependencyGraph } from "../components/DependencyGraph";
import PlanCanvas from "../components/PlanCanvas";
import { PlanLinkageHealth } from "../components/PlanLinkageHealth";
import { CaptureSuggestor } from "../components/CaptureSuggestor";
import { DiscoveryView } from "../components/DiscoveryView";
import { AnalyticsView } from "../components/AnalyticsView";
import ChangeAnalysesView from "../components/ChangeAnalysesView";
import { ProjectSettingsDialog } from "../components/ProjectSettingsDialog";
import { LlmUsageCard } from "../components/LlmUsageCard";
import DiscoveryProgress from "../components/DiscoveryProgress";
import RecordTestDialog from "../components/RecordTestDialog";
import DevicePicker from "../components/DevicePicker";
import LiveStatusPill from "../components/LiveStatusPill";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogFooter,
} from "../components/ui/dialog";
import { Textarea } from "../components/ui/textarea";
import { Label } from "../components/ui/label";
import { PlanSwitcher } from "../components/PlanSwitcher";
import {
  ArrowLeft,
  Sparkles,
  Play,
  Loader2,
  RefreshCw,
  ExternalLink,
  Settings as SettingsIcon,
  Github,
  Calendar,
  Download,
  Server,
  Trash2,
  Archive,
  ArchiveRestore,
  Video,
} from "lucide-react";
import { toast } from "sonner";
import { formatApiErrorDetail } from "../lib/utils";
import { Checkbox } from "../components/ui/checkbox";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "../components/ui/alert-dialog";

export default function ProjectDetail() {
  const { projectId } = useParams();
  const navigate = useNavigate();
  const [project, setProject] = useState(null);
  const [plans, setPlans] = useState([]);
  const [currentPlanId, setCurrentPlanId] = useState(null);
  const [plan, setPlan] = useState(null);
  const [planLoading, setPlanLoading] = useState(true);
  const [executions, setExecutions] = useState([]);
  const [showArchived, setShowArchived] = useState(false);
  const [generating, setGenerating] = useState(false);
  // Bumped on every click of Generate / Regenerate so DiscoveryProgress
  // remounts with a fresh local cache. Without this the polling
  // component can keep rendering the previous run's terminal state if
  // the backend hasn't yet flipped phase=starting.
  const [genRunId, setGenRunId] = useState(0);
  const [recordOpen, setRecordOpen] = useState(false);
  // Latest opts passed to generate() — used by the Retry button so we
  // can re-fire the same intent (replace vs append + instruction).
  const lastGenOpts = useRef({});
  const [executing, setExecuting] = useState(false);
  const [tab, setTab] = useState("plan");
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [selectedCases, setSelectedCases] = useState([]);
  const [envs, setEnvs] = useState([]);
  const [runEnvId, setRunEnvId] = useState("active");
  const [runRole, setRunRole] = useState("");
  // Phase A — per-execution parallelism override. Empty / null = use the
  // project default (project.parallelism, falls back to 1 in the runner).
  const [runParallelism, setRunParallelism] = useState("");
  // Phase E — per-execution engine matrix. Empty array = use the
  // project default (single engine). Any subset of {chromium, firefox,
  // webkit} triggers a multi-browser run that fans out one Browser per
  // engine. We pre-check the project's default engine (or chromium)
  // when the project loads.
  const [runEngines, setRunEngines] = useState([]);
  const [runDevice, setRunDevice] = useState("");

  const loadAll = async () => {
    try {
      setPlanLoading(true);
      const [p, ex, pl, ev] = await Promise.all([
        api.getProject(projectId),
        api.listExecutions(projectId, { archived_only: showArchived }),
        api.listPlans(projectId),
        api.listEnvs(projectId).catch(() => []),
      ]);
      setProject(p);
      setExecutions(ex);
      setPlans(pl);
      setEnvs(ev || []);
      // Phase E — pre-check the project's default engine once.
      setRunEngines((prev) => {
        if (prev && prev.length > 0) return prev;
        const def = (p?.browser_engine || "chromium").toLowerCase();
        return [["chromium", "firefox", "webkit"].includes(def) ? def : "chromium"];
      });
      const desiredPlan =
        currentPlanId && pl.find((x) => x.id === currentPlanId)
          ? currentPlanId
          : (pl.find((x) => x.is_active) || pl[0])?.id;
      setCurrentPlanId(desiredPlan);
      if (desiredPlan) {
        setPlan((prev) => (prev?.id === desiredPlan ? prev : null));
        const planDoc = await api.getPlan(projectId, desiredPlan);
        setPlan(planDoc);
      } else {
        setPlan(null);
      }
      setPlanLoading(false);
    } catch (err) {
      // Phase 9.2 — if the active org doesn't contain this project
      // (or it was deleted), redirect to the projects list rather
      // than show a bare 404.
      if (err?.response?.status === 404) {
        navigate("/projects", { replace: true });
        return;
      }
      setPlanLoading(false);
      throw err;
    }
  };

  // Phase 9.2 — refetch when the active org changes (e.g. via
  // OrgSwitcher). If the current project is not in the new org,
  // `loadAll`'s 404 branch sends the user back to /projects.
  const { activeOrgId } = useOrg();

  useEffect(() => {
    loadAll();
    // eslint-disable-next-line
  }, [projectId, showArchived, activeOrgId]);

  // when user switches plan
  const handlePlanChange = async (newPlanId, opts) => {
    if (opts?.reload) {
      const pl = await api.listPlans(projectId);
      setPlans(pl);
      const target = newPlanId || pl.find((p) => p.is_active)?.id || pl[0]?.id;
      setCurrentPlanId(target);
      if (target) {
        setPlanLoading(true);
        setPlan((prev) => (prev?.id === target ? prev : null));
        try {
          const planDoc = await api.getPlan(projectId, target);
          setPlan(planDoc);
        } finally {
          setPlanLoading(false);
        }
      } else {
        setPlan(null);
        setPlanLoading(false);
      }
      return;
    }
    setCurrentPlanId(newPlanId);
    setSelectedCases([]);
    setPlanLoading(true);
    setPlan(null);
    try {
      const planDoc = await api.getPlan(projectId, newPlanId);
      setPlan(planDoc);
    } finally {
      setPlanLoading(false);
    }
  };

  const [genDialogOpen, setGenDialogOpen] = useState(false);
  const [genMode, setGenMode] = useState("replace");
  const [genInstruction, setGenInstruction] = useState("");
  const [nlDescription, setNlDescription] = useState("");
  const openGenDialog = () => {
    const hasCases = plan?.modules?.length;
    if (!hasCases) {
      generate();
      return;
    }
    setGenMode("replace");
    setGenInstruction("");
    setNlDescription("");
    setGenDialogOpen(true);
  };

  const generate = async (opts = {}) => {
    lastGenOpts.current = opts;
    setGenRunId((n) => n + 1);
    setGenerating(true);
    setGenDialogOpen(false);

    const useNl = (nlDescription || opts.nlDescription || "").trim();
    if (useNl) {
      try {
        // Phase 7.4 — two-step shape preserves trust (committed plan
        // is byte-identical to the preview the user implicitly saw).
        // For this legacy dialog there's no preview UI, so we
        // immediately commit the generated tree.
        const preview = await api.nlGeneratePlan(projectId, { description: useNl });
        const saved = await api.nlGeneratePlan(projectId, {
          commit: true,
          plan: preview,
        });
        setPlan(saved);
        const pl = await api.listPlans(projectId);
        setPlans(pl);
        toast.success("Test plan generated from your description");
        setTimeout(() => setGenerating(false), 2000);
      } catch (e) {
        toast.error(formatApiErrorDetail(e.response?.data?.detail) || "NL generation failed");
        setGenerating(false);
      }
      return;
    }

    try {
      const newPlan = await api.generatePlan(projectId, currentPlanId, opts);
      if (newPlan?._awaiting_review) {
        toast("Review the generated areas, then continue to draft cases.");
        return;
      }
      setPlan(newPlan);
      const pl = await api.listPlans(projectId);
      setPlans(pl);
      toast.success(
        opts.mode === "append" ? "New ideas merged into plan" : "Test plan generated"
      );
      const smoke = newPlan?.smoke_plan;
      if (smoke && smoke.id && !smoke.already_existed) {
        toast(
          `Auto-created "Smoke" plan with ${smoke.case_count} high-priority cases`,
          { icon: "✨", duration: 4500 }
        );
      }
    } catch (e) {
      toast.error(formatApiErrorDetail(e.response?.data?.detail) || "Generation failed");
      setGenerating(false);
    }
  };

  const execute = async () => {
    if (!plan?.modules?.length) {
      toast.error("Generate a test plan first");
      return;
    }
    if (!runEngines || runEngines.length === 0) {
      toast.error("Pick at least one browser engine");
      return;
    }
    setExecuting(true);
    try {
      const ex = await api.startExecution(
        projectId,
        selectedCases.length ? { case_ids: selectedCases } : null,
        currentPlanId,
        runEnvId === "active" ? null : runEnvId,
        runParallelism === "" ? null : Number(runParallelism),
        runEngines,
        runDevice || null,
        runRole || null,
      );
      const envName =
        runEnvId === "active"
          ? envs.find((e) => e.id === project.active_env_id)?.name || "Default"
          : runEnvId === "default"
          ? "Default"
          : envs.find((e) => e.id === runEnvId)?.name || "env";
      toast.success(
        selectedCases.length
          ? `Running ${selectedCases.length} selected case${selectedCases.length > 1 ? "s" : ""} on ${envName}...`
          : `Execution started on ${envName}`
      );
      navigate(`/projects/${projectId}/executions/${ex.id}`);
    } catch (e) {
      toast.error(formatApiErrorDetail(e.response?.data?.detail) || "Failed to start");
    } finally {
      setExecuting(false);
    }
  };

  if (!project) return <div className="p-8">Loading...</div>;

  const totalCases = (plan?.modules || []).reduce(
    (acc, m) =>
      acc +
      (m.groups || []).reduce((a2, g) => a2 + (g.cases?.length || 0), 0),
    0
  );
  const hasRunnablePlan = !planLoading && !!plan?.modules?.length;

  return (
    <div className="max-w-[1400px] mx-auto px-4 sm:px-6 lg:px-8 py-6 sm:py-8">
      <Link
        to="/projects"
        className="inline-flex items-center gap-1 text-xs text-gray-500 dark:text-gray-400 hover:text-gray-900 dark:hover:text-gray-200 font-mono mb-4"
        data-testid="back-projects-link"
      >
        <ArrowLeft size={12} /> Back to projects
      </Link>

      <div className="flex items-end justify-between flex-wrap gap-3 mb-2">
        <div className="min-w-0 flex-1">
          <div className="text-[10px] uppercase tracking-[0.25em] text-gray-500 dark:text-gray-400 font-mono flex items-center gap-2 flex-wrap">
            <span>{project.id}</span>
            <LiveStatusPill projectId={project.id} />
          </div>
          <h1
            className="font-heading text-3xl sm:text-4xl font-black tracking-tighter mt-1 truncate"
            data-testid="project-title"
          >
            {project.name}
          </h1>
          <a
            href={project.url}
            target="_blank"
            rel="noreferrer"
            className="text-sm text-emerald-600 dark:text-emerald-400 hover:underline inline-flex items-center gap-1 font-mono mt-1 break-all"
          >
            {project.url} <ExternalLink size={12} />
          </a>
        </div>
        <Button
          variant="outline"
          onClick={() => setSettingsOpen(true)}
          data-testid="project-settings-btn"
          className="rounded-sm"
        >
          <SettingsIcon size={14} className="mr-2" /> Settings
        </Button>
      </div>

      {(project.github_repo || (project.schedule && project.schedule !== "off")) && (
        <div className="mt-3 flex flex-wrap gap-2 text-xs">
          {project.github_repo && (
            <span
              className="inline-flex items-center gap-1 px-2 py-1 bg-gray-100 dark:bg-gray-800 border border-gray-200 dark:border-gray-700 font-mono dark:text-gray-300"
              data-testid="github-badge"
            >
              <Github size={12} />
              {project.github_repo}
              {project.webhook_secret_set && (
                <span className="text-emerald-600">· webhook</span>
              )}
            </span>
          )}
          {project.schedule && project.schedule !== "off" && (
            <span
              className="inline-flex items-center gap-1 px-2 py-1 bg-blue-50 dark:bg-blue-950 border border-blue-200 dark:border-blue-800 text-blue-700 dark:text-blue-300 font-mono"
              data-testid="schedule-badge"
            >
              <Calendar size={12} />
              {project.schedule}
            </span>
          )}
        </div>
      )}

      {/* Sticky action bar */}
      <div className="sticky top-[57px] z-30 -mx-4 sm:-mx-6 lg:-mx-8 mt-6 px-4 sm:px-6 lg:px-8 py-3 bg-white dark:bg-gray-950 border-y border-gray-200 dark:border-gray-800 flex items-center justify-between flex-wrap gap-3">
        <PlanSwitcher
          projectId={projectId}
          plans={plans}
          currentPlanId={currentPlanId}
          onChange={handlePlanChange}
        />
        <div className="flex flex-wrap gap-2">
          <Button
            variant="outline"
            onClick={() => setRecordOpen(true)}
            data-testid="record-new-test-btn"
            className="rounded-sm"
          >
            <Video size={14} className="mr-2 text-emerald-600" />
            Record new test
          </Button>
          <Button
            variant="outline"
            onClick={openGenDialog}
            disabled={generating}
            data-testid="generate-plan-btn"
            className="rounded-sm"
          >
            {generating ? (
              <Loader2 size={14} className="mr-2 animate-spin" />
            ) : (
              <Sparkles size={14} className="mr-2" />
            )}
            {plan?.modules?.length ? "Regenerate plan" : "Generate plan"}
          </Button>
          <Button
            onClick={execute}
            disabled={executing || planLoading || !hasRunnablePlan || runEngines.length === 0}
            className="bg-emerald-600 hover:bg-emerald-700 rounded-sm"
            data-testid="execute-plan-btn"
            title={
              planLoading
                ? "Loading the selected plan"
                : runEngines.length === 0
                ? "Pick at least one engine"
                : undefined
            }
          >
            {executing ? (
              <Loader2 size={14} className="mr-2 animate-spin" />
            ) : (
              <Play size={14} className="mr-2" />
            )}
            {selectedCases.length
              ? `Run ${selectedCases.length} selected`
              : planLoading
              ? "Loading plan..."
              : "Run all tests"}
          </Button>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-2 mt-3 mb-4">
        <div className="flex items-center gap-1.5">
          <Server size={12} className="text-gray-500 dark:text-gray-400" />
          <span className="text-[11px] uppercase tracking-[0.2em] text-gray-500 dark:text-gray-400 font-mono">
            Run on
          </span>
          <select
            value={runEnvId}
            onChange={(e) => setRunEnvId(e.target.value)}
            data-testid="run-env-select"
            className="h-7 text-xs border border-gray-300 dark:border-gray-600 px-2 bg-white dark:bg-gray-700 dark:text-gray-100"
          >
            <option value="active">
              {`Active (${
                project.active_env_id
                  ? envs.find((e) => e.id === project.active_env_id)?.name ||
                    "env"
                  : "Default"
              })`}
            </option>
            <option value="default">Default (project URL)</option>
            {envs.map((e) => (
              <option key={e.id} value={e.id}>
                {e.name}
              </option>
            ))}
          </select>
        </div>
        {/* v1.1.0 — run-as role: pick which of the environment's
            credential roles this run authenticates with. */}
        {(() => {
          const envForRun =
            runEnvId === "active"
              ? envs.find((e) => e.id === project.active_env_id)
              : envs.find((e) => e.id === runEnvId);
          const roles = (envForRun?.credentials || [])
            .map((c) => c.role)
            .filter(Boolean);
          if (!roles.length) return null;
          return (
            <div className="flex items-center gap-1.5">
              <span className="text-[11px] uppercase tracking-[0.2em] text-gray-500 dark:text-gray-400 font-mono">
                As role
              </span>
              <select
                value={runRole}
                onChange={(e) => setRunRole(e.target.value)}
                data-testid="run-role-select"
                className="h-7 text-xs border border-gray-300 dark:border-gray-600 px-2 bg-white dark:bg-gray-700 dark:text-gray-100"
                title="Which environment credential role to log in as for this run"
              >
                <option value="">Default (user)</option>
                {roles.map((r) => (
                  <option key={r} value={r}>{r}</option>
                ))}
              </select>
            </div>
          );
        })()}
        <div className="flex items-center gap-1.5">
          <span className="text-[11px] uppercase tracking-[0.2em] text-gray-500 dark:text-gray-400 font-mono">
            Parallel
          </span>
          <select
            value={runParallelism}
            onChange={(e) => setRunParallelism(e.target.value)}
            data-testid="run-parallelism-select"
            className="h-7 text-xs border border-gray-300 dark:border-gray-600 px-2 bg-white dark:bg-gray-700 dark:text-gray-100"
            title="Per-execution override of project.parallelism (cap 16)"
          >
            <option value="">{`Default (${project.parallelism || 1})`}</option>
            {[1, 2, 4, 6, 8, 12, 16].map((n) => (
              <option key={n} value={n}>
                {n}
              </option>
            ))}
          </select>
        </div>
        {/* Phase E — cross-browser matrix picker. Multi-select checkbox
            trio — any subset is valid; zero selected disables Run. */}
        <div className="flex items-center gap-1.5" data-testid="run-engines-picker">
          <span
            className="text-[11px] uppercase tracking-[0.2em] text-gray-500 dark:text-gray-400 font-mono"
            title={
              "Multi-engine runs fan out one Browser per engine. " +
              "Parallelism is divided across engines (floor, min 1 each). " +
              "First-time firefox / webkit adds ~30s install."
            }
          >
            Engines
          </span>
          {[
            { id: "chromium", label: "Chromium", code: "C" },
            { id: "firefox",  label: "Firefox",  code: "F" },
            { id: "webkit",   label: "WebKit",   code: "W" },
          ].map((eng) => {
            const checked = runEngines.includes(eng.id);
            return (
              <label
                key={eng.id}
                data-testid={`run-engine-${eng.id}`}
                data-checked={checked ? "true" : "false"}
                className={`cursor-pointer select-none inline-flex items-center gap-1 px-2 h-7 border text-[11px] font-mono uppercase tracking-wider transition-colors ${
                  checked
                    ? "bg-emerald-50 border-emerald-500 text-emerald-800"
                    : "bg-white dark:bg-gray-700 border-gray-300 dark:border-gray-600 text-gray-600 dark:text-gray-300 hover:border-gray-400"
                }`}
                title={`${eng.label} (${eng.code})`}
              >
                <input
                  type="checkbox"
                  className="sr-only"
                  checked={checked}
                  onChange={() => {
                    setRunEngines((prev) =>
                      prev.includes(eng.id)
                        ? prev.filter((x) => x !== eng.id)
                        : [...prev, eng.id],
                    );
                  }}
                />
                <span className="font-bold w-3 text-center">{eng.code}</span>
                <span className="hidden md:inline">{eng.label}</span>
              </label>
            );
          })}
        </div>
        <div className="flex items-center gap-1.5">
          <span className="text-[11px] uppercase tracking-[0.2em] text-gray-500 dark:text-gray-400 font-mono">
            Device
          </span>
          <DevicePicker value={runDevice} onChange={setRunDevice} />
        </div>
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-4 mt-6 mb-8">
        <div className="border border-gray-200 dark:border-gray-700 p-4 bg-white dark:bg-gray-800">
          <div className="text-[10px] uppercase tracking-[0.25em] text-gray-500 dark:text-gray-400">
            Modules
          </div>
          <div className="font-heading text-2xl font-black mt-1 tabular dark:text-gray-100">
            {planLoading ? "..." : (plan?.modules || []).length}
          </div>
        </div>
        <div className="border border-gray-200 dark:border-gray-700 p-4 bg-white dark:bg-gray-800">
          <div className="text-[10px] uppercase tracking-[0.25em] text-gray-500 dark:text-gray-400">
            Test cases
          </div>
          <div className="font-heading text-2xl font-black mt-1 tabular dark:text-gray-100">
            {planLoading ? "..." : totalCases}
          </div>
        </div>
        <div className="border border-gray-200 dark:border-gray-700 p-4 bg-white dark:bg-gray-800">
          <div className="text-[10px] uppercase tracking-[0.25em] text-gray-500 dark:text-gray-400">
            Executions
          </div>
          <div className="font-heading text-2xl font-black mt-1 tabular dark:text-gray-100">
            {executions.length}
          </div>
        </div>
        <div className="border border-gray-200 dark:border-gray-700 p-4 bg-white dark:bg-gray-800">
          <div className="text-[10px] uppercase tracking-[0.25em] text-gray-500 dark:text-gray-400">
            Last status
          </div>
          <div className="mt-2">
            {executions[0] ? (
              <StatusBadge status={executions[0].status} />
            ) : (
              <span className="text-xs text-gray-400 dark:text-gray-500 font-mono">No runs</span>
            )}
          </div>
        </div>
      </div>

      <Tabs value={tab} onValueChange={setTab}>
        <TabsList className="bg-transparent border-b border-gray-200 rounded-none w-full justify-start h-auto p-0 gap-1 overflow-x-auto">
          {["plan", "executions", "changes", "discovery", "analytics"].map((t) => (
            <TabsTrigger
              key={t}
              value={t}
              data-testid={`tab-${t}`}
              className="rounded-none data-[state=active]:bg-transparent data-[state=active]:border-b-2 data-[state=active]:border-emerald-600 data-[state=active]:shadow-none px-4 py-2 text-sm font-medium capitalize"
            >
              {t}
            </TabsTrigger>
          ))}
        </TabsList>

        <TabsContent value="plan" className="mt-6">
          <DiscoveryProgress
            // `key` change = remount = fresh local state. Bump every
            // click so a new run never inherits the previous run's
            // terminal "done/failed" cache.
            key={genRunId}
            projectId={projectId}
            active={generating}
            onRetry={() => generate(lastGenOpts.current || {})}
            onSteer={(instruction) => {
              const prev = lastGenOpts.current || {};
              generate({
                ...prev,
                instruction,
                mode: prev.mode || "replace",
              });
            }}
            onContinue={async (editedAreas) => {
              // Pause-for-review handoff. The orchestrator paused
              // after the AREAS phase; the user has now reviewed +
              // edited the area list and clicked Continue. Fire the
              // resume endpoint with their final list.
              try {
                const newPlan = await api.generatePlanContinue(
                  projectId,
                  currentPlanId,
                  editedAreas,
                );
                setPlan(newPlan);
                setCurrentPlanId(newPlan?.id || currentPlanId);
                const pl = await api.listPlans(projectId);
                setPlans(pl);
                toast.success("Plan generated from your reviewed areas");
              } catch (e) {
                toast.error(
                  e.response?.data?.detail || "Resume failed",
                );
                setGenerating(false);
              }
            }}
            onFinished={(s) => {
              setTimeout(() => setGenerating(false), 3000);
            }}
          />
          {planLoading ? (
            <div
              className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-900 p-6 text-sm text-gray-500 dark:text-gray-400 font-mono"
              data-testid="project-plan-loading"
            >
              Loading selected plan...
            </div>
          ) : (
            <PlanCanvas
              projectId={projectId}
              plan={plan}
              executions={executions}
              onPlanChanged={loadAll}
              generating={generating}
              onGenerate={generate}
              selectedCases={selectedCases}
              onSelectionChange={setSelectedCases}
            />
          )}
        </TabsContent>

        <TabsContent value="executions" className="mt-6">
          <ExecutionsList
            projectId={projectId}
            executions={executions}
            onRefresh={loadAll}
            showArchived={showArchived}
            onToggleArchived={() => setShowArchived((v) => !v)}
          />
          <LlmUsageCard projectId={projectId} />
        </TabsContent>

        <TabsContent value="changes" className="mt-6">
          <ChangeAnalysesView projectId={projectId} />
        </TabsContent>

        <TabsContent value="discovery" className="mt-6">
          <DiscoveryView
            projectId={projectId}
            planId={currentPlanId}
            planName={plan?.name}
            onAccepted={loadAll}
          />
        </TabsContent>

        <TabsContent value="analytics" className="mt-6">
          <AnalyticsView projectId={projectId} />
        </TabsContent>
      </Tabs>

      <ProjectSettingsDialog
        open={settingsOpen}
        onOpenChange={setSettingsOpen}
        project={project}
        onSaved={loadAll}
      />

      <RecordTestDialog open={recordOpen} onOpenChange={setRecordOpen} />

      <Dialog
        open={genDialogOpen}
        onOpenChange={(v) => !v && setGenDialogOpen(false)}
      >
        <DialogContent
          className="max-w-lg"
          data-testid="regenerate-plan-dialog"
        >
          <DialogHeader>
            <DialogTitle className="font-heading flex items-center gap-2">
              <Sparkles size={16} className="text-emerald-600" />
              {plan?.modules?.length ? "Regenerate plan" : "Generate plan"}
            </DialogTitle>
          </DialogHeader>

          <div className="space-y-4 text-sm">
            <div className="border border-amber-200 bg-amber-50 text-amber-900 px-3 py-2 text-xs">
              Plan <b>{plan?.name || currentPlanId}</b> has{" "}
              <b>
                {(plan?.modules || []).reduce(
                  (n, m) =>
                    n +
                    (m.groups || []).reduce(
                      (k, g) => k + (g.cases || []).length,
                      0
                    ),
                  0
                )}{" "}
                case(s)
              </b>
              . Any per-case edits (datasets, tags, manual rewrites) will be
              preserved only in <i>Append</i> mode.
            </div>

            <div>
              <Label>Mode</Label>
              <div className="mt-2 space-y-2">
                <label
                  className={`flex items-start gap-2 border p-2 cursor-pointer ${
                    genMode === "replace"
                      ? "border-emerald-600 bg-blue-50"
                      : "border-gray-200 hover:bg-gray-50 dark:hover:bg-gray-800"
                  }`}
                  data-testid="gen-mode-replace"
                >
                  <input
                    type="radio"
                    checked={genMode === "replace"}
                    onChange={() => setGenMode("replace")}
                    className="mt-0.5"
                  />
                  <div>
                    <div className="font-medium">Replace all cases</div>
                    <div className="text-[11px] text-gray-600 dark:text-gray-300">
                      AI generates a fresh plan from scratch. Existing modules
                      and per-case edits will be overwritten.
                    </div>
                  </div>
                </label>
                <label
                  className={`flex items-start gap-2 border p-2 cursor-pointer ${
                    genMode === "append"
                      ? "border-emerald-600 bg-blue-50"
                      : "border-gray-200 hover:bg-gray-50 dark:hover:bg-gray-800"
                  }`}
                  data-testid="gen-mode-append"
                >
                  <input
                    type="radio"
                    checked={genMode === "append"}
                    onChange={() => setGenMode("append")}
                    className="mt-0.5"
                  />
                  <div>
                    <div className="font-medium">
                      Append new ideas{" "}
                      <span className="text-[10px] font-mono text-emerald-600">
                        recommended
                      </span>
                    </div>
                    <div className="text-[11px] text-gray-600 dark:text-gray-300">
                      AI only suggests what&apos;s missing. Existing cases &
                      edits stay. New modules appear alongside.
                    </div>
                  </div>
                </label>
              </div>
            </div>

            <div>
              <Label htmlFor="gen-nl-description">
                Describe what to test in plain English
              </Label>
              <p className="text-[11px] text-gray-500 mb-2">
                Uses AI to generate a complete plan from your description — no URL crawl needed.
                Leave empty to crawl the project URL instead.
              </p>
              <Textarea
                id="gen-nl-description"
                rows={4}
                value={nlDescription}
                onChange={(e) => {
                  setNlDescription(e.target.value);
                  if (e.target.value.trim()) setGenMode("replace");
                }}
                placeholder="e.g. 'Test the login flow with valid and invalid credentials, verify the dashboard shows recent activity, and check that the signup form rejects duplicate emails'"
                data-testid="gen-nl-description-input"
              />
            </div>

            {!nlDescription.trim() && (
            <div>
              <Label htmlFor="gen-instruction">
                Focus / instructions (optional)
              </Label>
              <Textarea
                id="gen-instruction"
                rows={3}
                value={genInstruction}
                onChange={(e) => setGenInstruction(e.target.value)}
                placeholder="e.g. 'Focus on checkout and payment flows', 'Skip admin pages', 'Cover the new referral feature'"
                data-testid="gen-instruction-input"
              />
            </div>
            )}
          </div>

          <DialogFooter>
            <Button
              variant="outline"
              onClick={() => setGenDialogOpen(false)}
              disabled={generating}
            >
              Cancel
            </Button>
            <Button
              onClick={() =>
                generate({ mode: genMode, instruction: genInstruction, nlDescription })
              }
              disabled={generating}
              className="bg-emerald-600 hover:bg-emerald-700"
              data-testid="gen-confirm-btn"
            >
              {nlDescription.trim() ? "Generate from description" : genMode === "append" ? "Append ideas" : "Replace all"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}

function ExecutionsList({
  projectId,
  executions,
  onRefresh,
  showArchived = false,
  onToggleArchived,
}) {
  const [page, setPage] = useState(0);
  const [pageSize, setPageSize] = useState(25);
  const [sourceFilter, setSourceFilter] = useState("all");
  const [selected, setSelected] = useState(() => new Set());
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [archiving, setArchiving] = useState(false);

  const filtered = React.useMemo(() => {
    if (sourceFilter === "all") return executions;
    if (sourceFilter === "cicd") {
      return executions.filter((e) =>
        ["cicd", "api"].includes(e.trigger || "manual")
      );
    }
    if (sourceFilter === "manual") {
      return executions.filter(
        (e) => !e.trigger || ["manual", "single_case"].includes(e.trigger)
      );
    }
    if (sourceFilter === "schedule") {
      return executions.filter((e) =>
        ["schedule", "cron"].includes(e.trigger || "")
      );
    }
    if (sourceFilter === "github") {
      return executions.filter((e) => e.trigger === "github");
    }
    return executions;
  }, [executions, sourceFilter]);
  const total = filtered.length;
  const pages = Math.max(1, Math.ceil(total / pageSize));
  React.useEffect(() => {
    if (page >= pages) setPage(0);
  }, [pages, page]);
  const slice = filtered.slice(page * pageSize, (page + 1) * pageSize);

  // Clear any selected ids that fell out of the current filter so the
  // "X selected" pill never over-reports.
  React.useEffect(() => {
    setSelected((prev) => {
      const visible = new Set(filtered.map((e) => e.id));
      const next = new Set();
      for (const id of prev) if (visible.has(id)) next.add(id);
      return next;
    });
  }, [filtered]);

  const selectedOnPage = slice.filter((e) => selected.has(e.id));
  const allOnPageSelected =
    slice.length > 0 && selectedOnPage.length === slice.length;
  const someOnPageSelected =
    selectedOnPage.length > 0 && selectedOnPage.length < slice.length;

  const togglePage = () => {
    setSelected((prev) => {
      const next = new Set(prev);
      if (allOnPageSelected) {
        for (const e of slice) next.delete(e.id);
      } else {
        for (const e of slice) next.add(e.id);
      }
      return next;
    });
  };
  const toggleOne = (id) => {
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };
  const clearSelection = () => setSelected(new Set());

  const selectedRows = executions.filter((e) => selected.has(e.id));
  const selectedRunning = selectedRows.filter((e) =>
    ["running", "paused"].includes(e.status)
  ).length;

  const performDelete = async () => {
    if (selected.size === 0) return;
    setDeleting(true);
    try {
      const ids = Array.from(selected);
      const r = await api.bulkDeleteExecutions(ids);
      toast.success(
        `Deleted ${r.deleted_executions} execution${r.deleted_executions === 1 ? "" : "s"}.`,
        {
          description: `${r.deleted_case_runs} case runs · ${r.deleted_llm_usage} AI usage rows removed.`,
        }
      );
      setConfirmOpen(false);
      clearSelection();
      onRefresh?.();
    } catch (err) {
      const d = err.response?.data?.detail;
      toast.error(
        typeof d === "string" ? d : "Could not delete the selected executions."
      );
    } finally {
      setDeleting(false);
    }
  };

  // Archive / restore uses the same selection + running-guard as delete,
  // but leaves rows in the DB so they can be reviewed later. The toggle at
  // the top of the table flips between active + archived views.
  const performArchiveToggle = async (archive) => {
    if (selected.size === 0) return;
    setArchiving(true);
    try {
      const ids = Array.from(selected);
      const r = await api.bulkArchiveExecutions(ids, archive);
      toast.success(
        archive
          ? `Archived ${r.modified} execution${r.modified === 1 ? "" : "s"} — visible under "Show archived".`
          : `Restored ${r.modified} execution${r.modified === 1 ? "" : "s"}.`
      );
      clearSelection();
      onRefresh?.();
    } catch (err) {
      const d = err.response?.data?.detail;
      toast.error(
        typeof d === "string"
          ? d
          : archive
          ? "Could not archive the selection."
          : "Could not restore the selection."
      );
    } finally {
      setArchiving(false);
    }
  };

  const sourceBadge = (trig) => {
    const t = trig || "manual";
    const map = {
      cicd: ["CI/CD", "bg-blue-100 text-blue-700 border-blue-200"],
      api: ["API", "bg-blue-100 text-blue-700 border-blue-200"],
      github: ["GitHub PR", "bg-gray-100 text-gray-700 dark:text-gray-200 border-gray-200 dark:border-gray-700"],
      schedule: ["Scheduled", "bg-amber-50 text-amber-700 border-amber-200"],
      cron: ["Scheduled", "bg-amber-50 text-amber-700 border-amber-200"],
      single_case: ["Single case", "bg-purple-50 text-purple-700 border-purple-200"],
      manual: ["Manual", "bg-emerald-50 text-emerald-700 border-emerald-200"],
    };
    const [label, cls] = map[t] || ["Manual", "bg-emerald-50 text-emerald-700 border-emerald-200"];
    return (
      <span
        className={`inline-flex items-center text-[9px] font-mono uppercase tracking-wider border px-1 py-0.5 ${cls}`}
        data-testid={`exec-trigger-${t}`}
      >
        {label}
      </span>
    );
  };

  return (
    <div className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800" data-testid="executions-list">
      <div className="px-4 sm:px-6 py-4 border-b border-gray-200 flex items-center justify-between flex-wrap gap-2">
        <h2 className="font-heading text-lg font-bold flex items-center gap-2">
          {showArchived ? "Archived executions" : "Test executions"}
          {showArchived && (
            <span
              className="text-[10px] font-mono uppercase tracking-wider px-2 py-0.5 bg-gray-200 text-gray-700 dark:text-gray-200"
              data-testid="archived-view-badge"
            >
              archive
            </span>
          )}
        </h2>
        <div className="flex items-center gap-2 flex-wrap">
          <button
            onClick={() => onToggleArchived?.()}
            className={`inline-flex items-center gap-1 text-[10px] font-mono uppercase tracking-wider px-2 py-1 border transition-colors ${
              showArchived
                ? "bg-gray-900 text-white border-gray-900"
                : "bg-white dark:bg-gray-700 text-gray-700 dark:text-gray-200 border-gray-300 dark:border-gray-600 hover:bg-gray-50 dark:hover:bg-gray-800"
            }`}
            data-testid="executions-show-archived-toggle"
          >
            <Archive size={11} />
            {showArchived ? "Show active" : "Show archived"}
          </button>
          <div
            className="flex items-center gap-1 text-[10px] font-mono uppercase tracking-wider"
            data-testid="exec-source-filter"
          >
            {[
              ["all", "All"],
              ["manual", "Manual"],
              ["cicd", "CI/CD"],
              ["schedule", "Scheduled"],
              ["github", "GitHub"],
            ].map(([k, l]) => (
              <button
                key={k}
                onClick={() => setSourceFilter(k)}
                className={`px-2 py-1 border transition-colors ${
                  sourceFilter === k
                    ? "bg-gray-900 text-white border-gray-900"
                    : "bg-white dark:bg-gray-700 text-gray-700 dark:text-gray-200 border-gray-300 dark:border-gray-600 hover:bg-gray-50 dark:hover:bg-gray-800"
                }`}
                data-testid={`exec-source-filter-${k}`}
              >
                {l}
              </button>
            ))}
          </div>
          <Button
            size="sm"
            variant="outline"
            onClick={onRefresh}
            data-testid="refresh-executions-btn"
          >
            <RefreshCw size={14} className="mr-2" />
            Refresh
          </Button>
        </div>
      </div>

      {selected.size > 0 && (
        <div
          className="px-4 sm:px-6 py-2 bg-amber-50 dark:bg-amber-950 border-b border-amber-200 dark:border-amber-800 flex items-center justify-between flex-wrap gap-2"
          data-testid="executions-bulk-bar"
        >
          <div className="flex items-center gap-3 text-xs font-mono">
            <span className="font-semibold text-amber-900 dark:text-amber-200">
              {selected.size} selected
            </span>
            <button
              onClick={clearSelection}
              className="text-amber-800 dark:text-amber-300 underline underline-offset-2 hover:text-amber-900 dark:hover:text-amber-100"
              data-testid="executions-bulk-clear"
            >
              Clear
            </button>
            {!showArchived && selectedRunning > 0 && (
              <span className="text-red-700">
                · {selectedRunning} still running — stop first
              </span>
            )}
          </div>
          <div className="flex items-center gap-2">
            {showArchived ? (
              <Button
                size="sm"
                variant="outline"
                onClick={() => performArchiveToggle(false)}
                disabled={archiving}
                data-testid="executions-bulk-restore-btn"
              >
                <ArchiveRestore size={13} className="mr-1.5" />
                {archiving ? "Restoring…" : "Restore"}
              </Button>
            ) : (
              <Button
                size="sm"
                variant="outline"
                onClick={() => performArchiveToggle(true)}
                disabled={archiving || selectedRunning > 0}
                data-testid="executions-bulk-archive-btn"
              >
                <Archive size={13} className="mr-1.5" />
                {archiving ? "Archiving…" : "Archive"}
              </Button>
            )}
            <Button
              size="sm"
              variant="destructive"
              onClick={() => setConfirmOpen(true)}
              disabled={selectedRunning > 0}
              data-testid="executions-bulk-delete-btn"
            >
              <Trash2 size={13} className="mr-1.5" /> Delete selected
            </Button>
          </div>
        </div>
      )}

      {total === 0 && (
        <div className="px-6 py-12 text-sm text-gray-400 font-mono text-center">
          {sourceFilter === "all"
            ? "No executions yet."
            : `No ${sourceFilter} executions. Try a different filter.`}
        </div>
      )}
      {total > 0 && (
        <>
          <div
            className="grid grid-cols-12 px-4 sm:px-6 py-2 border-b border-gray-200 dark:border-gray-700 bg-gray-50 dark:bg-gray-800 text-[10px] font-mono uppercase tracking-wider text-gray-500 gap-2 items-center"
            data-testid="executions-table-header"
          >
            <div className="col-span-1 flex items-center">
              <Checkbox
                checked={
                  allOnPageSelected
                    ? true
                    : someOnPageSelected
                    ? "indeterminate"
                    : false
                }
                onCheckedChange={togglePage}
                aria-label="Select all on page"
                data-testid="executions-select-all"
              />
            </div>
            <div className="col-span-4 sm:col-span-3">Execution · Plan</div>
            <div className="hidden sm:block col-span-2">Source</div>
            <div className="hidden sm:block col-span-2">Started</div>
            <div className="col-span-2">Progress</div>
            <div className="hidden sm:block col-span-1 tabular">Pass/Fail</div>
            <div className="col-span-5 sm:col-span-1 text-right">Actions</div>
          </div>
          <div className="grid-borders">
            {slice.map((e) => {
              const checked = selected.has(e.id);
              return (
                <div
                  key={e.id}
                  className={`grid grid-cols-12 px-4 sm:px-6 py-3 items-center gap-2 border-b border-gray-100 dark:border-gray-800 last:border-b-0 ${
                    checked ? "bg-amber-50/40 dark:bg-amber-950/40" : "hover:bg-gray-50 dark:hover:bg-gray-800"
                  }`}
                  data-testid={`exec-row-${e.id}`}
                >
                  <div
                    className="col-span-1 flex items-center"
                    onClick={(ev) => ev.stopPropagation()}
                  >
                    <Checkbox
                      checked={checked}
                      onCheckedChange={() => toggleOne(e.id)}
                      aria-label={`Select ${e.id}`}
                      data-testid={`exec-select-${e.id}`}
                    />
                  </div>
                  <Link
                    to={`/projects/${projectId}/executions/${e.id}`}
                    className="col-span-4 sm:col-span-3 font-mono text-xs truncate hover:text-emerald-700"
                  >
                    {e.id}
                    {e.plan_name && (
                      <span className="ml-2 text-gray-400">· {e.plan_name}</span>
                    )}
                  </Link>
                  <Link
                    to={`/projects/${projectId}/executions/${e.id}`}
                    className="hidden sm:block col-span-2"
                  >
                    {sourceBadge(e.trigger)}
                  </Link>
                  <Link
                    to={`/projects/${projectId}/executions/${e.id}`}
                    className="hidden sm:block col-span-2 text-xs text-gray-500 font-mono"
                  >
                    {e.started_at?.slice(0, 19).replace("T", " ")}
                  </Link>
                  <Link
                    to={`/projects/${projectId}/executions/${e.id}`}
                    className="col-span-2 tabular text-sm"
                  >
                    {e.completed_cases || 0}/{e.total_cases || 0}
                  </Link>
                  <Link
                    to={`/projects/${projectId}/executions/${e.id}`}
                    className="hidden sm:block col-span-1 tabular text-xs"
                  >
                    <span className="text-emerald-600">{e.passed || 0}</span>
                    {"/"}
                    <span className="text-red-600">{e.failed || 0}</span>
                  </Link>
                  <div className="col-span-5 sm:col-span-1 flex justify-end items-center gap-2">
                    <StatusBadge status={e.status} />
                    <a
                      href={api.executionExportUrl(e.id, "xlsx")}
                      onClick={(ev) => ev.stopPropagation()}
                      className="text-gray-400 hover:text-emerald-600"
                      title="Download report XLSX"
                      data-testid={`exec-download-${e.id}`}
                    >
                      <Download size={13} />
                    </a>
                  </div>
                </div>
              );
            })}
          </div>
          <div
            className="flex items-center justify-between px-4 sm:px-6 py-2 border-t border-gray-200 text-xs font-mono text-gray-600 dark:text-gray-300"
            data-testid="executions-pagination"
          >
            <div className="flex items-center gap-2">
              Rows per page
              <select
                value={pageSize}
                onChange={(e) => {
                  setPageSize(Number(e.target.value));
                  setPage(0);
                }}
                className="border border-gray-300 dark:border-gray-600 px-1 py-0.5 bg-white dark:bg-gray-700 dark:text-gray-100"
                data-testid="executions-rows-per-page"
              >
                <option value={25}>25</option>
                <option value={50}>50</option>
                <option value={100}>100</option>
              </select>
            </div>
            <div className="flex items-center gap-3">
              <span>
                {page * pageSize + 1}–{Math.min((page + 1) * pageSize, total)}{" "}
                of {total}
              </span>
              <button
                onClick={() => setPage(Math.max(0, page - 1))}
                disabled={page === 0}
                className="px-2 py-0.5 border border-gray-300 disabled:opacity-40 hover:bg-gray-50 dark:hover:bg-gray-800"
                data-testid="executions-prev-page"
              >
                ‹ Prev
              </button>
              <button
                onClick={() => setPage(Math.min(pages - 1, page + 1))}
                disabled={page >= pages - 1}
                className="px-2 py-0.5 border border-gray-300 disabled:opacity-40 hover:bg-gray-50 dark:hover:bg-gray-800"
                data-testid="executions-next-page"
              >
                Next ›
              </button>
            </div>
          </div>
        </>
      )}

      <AlertDialog open={confirmOpen} onOpenChange={setConfirmOpen}>
        <AlertDialogContent data-testid="executions-delete-dialog">
          <AlertDialogHeader>
            <AlertDialogTitle>
              Delete {selected.size} execution
              {selected.size === 1 ? "" : "s"}?
            </AlertDialogTitle>
            <AlertDialogDescription>
              This permanently removes the selected execution reports, their
              case runs, and associated AI usage rows. The test plan, test
              cases, and project settings are not affected.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <div
            className="max-h-[180px] overflow-y-auto border border-gray-200 bg-gray-50 text-[11px] font-mono px-3 py-2 space-y-0.5"
            data-testid="executions-delete-preview"
          >
            {selectedRows.slice(0, 12).map((e) => (
              <div key={e.id} className="flex items-center gap-2">
                <span className="text-gray-800 dark:text-gray-100">{e.id}</span>
                <span className="text-gray-400">
                  · {e.plan_name || "(no plan)"}
                </span>
                <span className="ml-auto text-gray-500 dark:text-gray-400">{e.status}</span>
              </div>
            ))}
            {selectedRows.length > 12 && (
              <div className="text-gray-500 dark:text-gray-400">
                … and {selectedRows.length - 12} more
              </div>
            )}
          </div>
          <AlertDialogFooter>
            <AlertDialogCancel data-testid="executions-delete-cancel">
              Cancel
            </AlertDialogCancel>
            <AlertDialogAction
              onClick={(ev) => {
                ev.preventDefault();
                performDelete();
              }}
              disabled={deleting}
              className="bg-red-600 hover:bg-red-700 focus:ring-red-600"
              data-testid="executions-delete-confirm"
            >
              {deleting ? "Deleting…" : "Delete permanently"}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}
