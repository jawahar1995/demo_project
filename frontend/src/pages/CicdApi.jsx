import React, { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api";
import { useAuth } from "../lib/AuthContext";
import { CI_TARGETS } from "../lib/cicdBuilders";
import {
  GitBranch,
  Copy,
  ExternalLink,
  Download,
  Lock,
  Compass,
  Rocket,
  Clock,
  FileDown,
  Filter,
  Workflow,
  MessageSquare,
  BookOpen,
  ArrowRight,
  Terminal,
  ChevronRight,
  FolderOpen,
} from "lucide-react";
import { toast } from "sonner";
import { ChatAlertsSetup } from "../components/ChatAlertsSetup";

// Canonical public API base shown in every copy-paste snippet on /cicd.
// Override for self-hosters via REACT_APP_PUBLIC_API_URL. The default is the
// current public site URL so CI users copy the same /api contract they see in
// the browser. Self-hosters can still override with REACT_APP_PUBLIC_API_URL.
// production-ready YAML (the whole point of this page).
const PUBLIC_API_BASE = (() => {
  const browserOrigin =
    typeof window !== "undefined" && window.location?.origin
      ? window.location.origin
      : "";
  const raw = (
    process.env.REACT_APP_PUBLIC_API_URL || browserOrigin || "https://greenlightyourapp.com"
  ).replace(/\/+$/, "");
  return raw.endsWith("/api") ? raw : `${raw}/api`;
})();
const SWAGGER_DOCS_URL = `${PUBLIC_API_BASE}/docs`;

const CodeBlock = ({ children, lang = "bash", id, onDownload, downloadLabel, tryItOp, tryItLabel }) => {
  const copy = () => {
    navigator.clipboard.writeText(children);
    toast.success("Copied to clipboard");
  };
  const tryItHref = tryItOp
    ? `${SWAGGER_DOCS_URL}#/default/${tryItOp}`
    : null;
  return (
    <div
      className="relative mt-2 mb-4 bg-gray-950 text-gray-100 border border-gray-800"
      data-testid={`code-${id}`}
    >
      <div className="flex items-center justify-between px-3 py-1.5 border-b border-gray-800 text-[10px] font-mono uppercase tracking-wider text-gray-400">
        <span>{lang}</span>
        <div className="flex items-center gap-3">
          {tryItHref && (
            <a
              href={tryItHref}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 text-emerald-300 hover:text-emerald-100 border border-emerald-700/60 hover:border-emerald-400 bg-emerald-950/40 hover:bg-emerald-900/50 px-1.5 py-0.5 transition-colors"
              data-testid={`try-live-${id}`}
              title="Open this endpoint in the public Swagger UI"
            >
              <ExternalLink size={10} /> {tryItLabel || "Try it live"}
            </a>
          )}
          {onDownload && (
            <button
              onClick={onDownload}
              className="inline-flex items-center gap-1 hover:text-white"
              data-testid={`download-${id}`}
            >
              <Download size={11} /> {downloadLabel || "Download"}
            </button>
          )}
          <button
            onClick={copy}
            className="inline-flex items-center gap-1 hover:text-white"
            data-testid={`copy-${id}`}
          >
            <Copy size={11} /> Copy
          </button>
        </div>
      </div>
      <pre className="px-4 py-3 text-[12px] leading-relaxed overflow-x-auto whitespace-pre-wrap">
        <code>{children}</code>
      </pre>
    </div>
  );
};

function CiPipelineSection({ selectedProject, apiBase }) {
  const [active, setActive] = useState(CI_TARGETS[0].id);
  const target = useMemo(
    () => CI_TARGETS.find((t) => t.id === active) || CI_TARGETS[0],
    [active],
  );
  const yml = useMemo(
    () => target.build({ project: selectedProject, apiBase }),
    [target, selectedProject, apiBase],
  );
  const ruleCount = selectedProject?.branch_rules?.length || 0;

  const downloadYml = () => {
    const fname = target.downloadName(selectedProject);
    const blob = new Blob([yml], { type: "text/yaml;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = fname;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
    toast.success(`${fname} downloaded`);
  };

  return (
    <section id="pipelines" className="scroll-mt-24 mb-8" data-testid="ci-pipeline-section">
      <SectionHeader
        icon={Workflow}
        eyebrow="Step 5 · Pipeline templates"
        title="Full pipeline config — ready to paste"
        subtitle={ruleCount > 0
          ? `Pre-wired with this project's ID and all ${ruleCount} branch rule${ruleCount > 1 ? "s" : ""} — the right plan runs automatically per branch.`
          : "No branch rules yet — every run uses the active plan. Configure rules under Project Settings → GitHub."
        }
      />

      <div
        className="mt-3 flex flex-wrap items-center gap-1 border-b border-gray-200 dark:border-gray-700"
        role="tablist"
        data-testid="ci-tabs"
      >
        {CI_TARGETS.map((t) => (
          <button
            key={t.id}
            role="tab"
            aria-selected={active === t.id}
            onClick={() => setActive(t.id)}
            data-testid={`ci-tab-${t.id}`}
            className={`px-3 py-2 text-xs font-mono uppercase tracking-wider border-b-2 -mb-px transition-colors ${
              active === t.id
                ? "border-emerald-600 text-emerald-900 dark:text-emerald-100"
                : "border-transparent text-gray-500 dark:text-gray-400 hover:text-gray-900 dark:hover:text-gray-100"
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      <div className="mt-3 flex items-center gap-2 text-[11px] font-mono text-gray-500 dark:text-gray-400">
        <span className="text-gray-400">target file:</span>
        <code className="bg-gray-100 dark:bg-gray-800 px-1.5 py-0.5 text-gray-800 dark:text-gray-100">
          {target.filename(selectedProject)}
        </code>
      </div>

      <CodeBlock
        id={`ci-${target.id}`}
        lang={target.lang}
        onDownload={downloadYml}
        downloadLabel={`Download ${target.filename(selectedProject).split("/").pop()}`}
      >
        {yml}
      </CodeBlock>
    </section>
  );
}

// Table of contents for the sticky sidebar nav — `id` maps to <section id>.
const TOC = [
  { id: "overview", label: "Overview", icon: Compass },
  { id: "project", label: "Pick a project", icon: FolderOpen },
  { id: "trigger", label: "Trigger a run", icon: Rocket },
  { id: "wait", label: "Wait for result", icon: Clock },
  { id: "report", label: "Download report", icon: FileDown },
  { id: "filter", label: "Filter CI/CD runs", icon: Filter },
  { id: "pipelines", label: "Pipeline templates", icon: Workflow },
  { id: "chat-alerts", label: "Chat alerts", icon: MessageSquare },
  { id: "schemas", label: "OpenAPI schemas", icon: BookOpen },
];

export default function CicdApi() {
  const { isAuthed } = useAuth();
  const [projects, setProjects] = useState([]);
  const [selected, setSelected] = useState("");
  const [active, setActive] = useState("overview");

  useEffect(() => {
    if (!isAuthed) return;
    api.listProjects()
      .then((p) => {
        const arr = Array.isArray(p) ? p : (p?.projects || []);
        setProjects(arr);
        if (arr[0]) setSelected(arr[0].id);
      })
      .catch(() => {});
  }, [isAuthed]);

  // Scroll-spy: highlight the section nearest the viewport top.
  useEffect(() => {
    const obs = new IntersectionObserver(
      (entries) => {
        const visible = entries
          .filter((e) => e.isIntersecting)
          .sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top);
        if (visible[0]) setActive(visible[0].target.id);
      },
      { rootMargin: "-120px 0px -60% 0px", threshold: [0, 1] },
    );
    TOC.forEach(({ id }) => {
      const el = document.getElementById(id);
      if (el) obs.observe(el);
    });
    return () => obs.disconnect();
  }, []);

  const selectedProject = useMemo(
    () => projects.find((p) => p.id === selected) || null,
    [projects, selected],
  );
  const pid = selected || "<project_id>";
  const base = PUBLIC_API_BASE;

  const curlTrigger = `curl -s -X POST "${base}/projects/${pid}/execute" \\
  -H "Authorization: Bearer $GREENLIGHT_API_TOKEN" \\
  -H "Content-Type: application/json" \\
  -d '{
    "trigger": "cicd",
    "plan_id": null,
    "override_url": null
  }'`;

  const curlWait = `# Poll until complete
EXEC_ID=$(curl -s -X POST "${base}/projects/${pid}/execute" \\
  -H "Authorization: Bearer $GREENLIGHT_API_TOKEN" \\
  -H "Content-Type: application/json" \\
  -d '{"trigger":"cicd"}' | jq -r '.id')

while true; do
  STATUS=$(curl -s "${base}/executions/$EXEC_ID" \\
    -H "Authorization: Bearer $GREENLIGHT_API_TOKEN" | jq -r '.status')
  echo "status: $STATUS"
  case "$STATUS" in
    passed|failed|stopped) break;;
  esac
  sleep 5
done

# Exit non-zero on failure so the pipeline fails
[ "$STATUS" = "passed" ] || exit 1`;

  const downloadReport = `curl -s "${base}/executions/<execution_id>/export?fmt=xlsx" \\
  -H "Authorization: Bearer $GREENLIGHT_API_TOKEN" \\
  -o qa-report.xlsx`;

  const filterByTrigger = `# List only CI/CD-triggered executions
curl -s "${base}/projects/${pid}/executions?trigger=cicd,api" \\
  -H "Authorization: Bearer $GREENLIGHT_API_TOKEN" | jq '.'`;

  return (
    <div className="bg-white dark:bg-[#090d12] text-gray-900 dark:text-gray-100">
      <Hero />
      <div className="max-w-[1280px] mx-auto px-4 sm:px-6 lg:px-8">
        <div className="lg:grid lg:grid-cols-[220px_minmax(0,1fr)] lg:gap-10 xl:gap-14">
          <SideNav active={active} />
          <div className="min-w-0 py-10 sm:py-14 space-y-16 sm:space-y-20">
            <Overview />

            <section id="project" className="scroll-mt-24">
              <SectionHeader
                icon={FolderOpen}
                eyebrow="Setup"
                title="Pick a project"
                subtitle="All examples below auto-fill with this project's ID."
              />
              <div className="mt-5">
                {isAuthed ? (
                  <select
                    value={selected}
                    onChange={(e) => setSelected(e.target.value)}
                    className="border border-gray-300 dark:border-gray-700 px-3 py-2 text-sm bg-white dark:bg-gray-900 dark:text-gray-100 font-mono"
                    data-testid="cicd-project-select"
                  >
                    {projects.length === 0 && (
                      <option>No projects — create one first</option>
                    )}
                    {projects.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name} ({p.id})
                      </option>
                    ))}
                  </select>
                ) : (
                  <div
                    className="flex items-start gap-3 border border-emerald-200 dark:border-emerald-800/70 bg-emerald-50 dark:bg-emerald-950/30 px-4 py-3 text-sm"
                    data-testid="cicd-signin-nudge"
                  >
                    <Lock size={16} className="text-emerald-700 dark:text-emerald-300 mt-0.5 shrink-0" />
                    <div>
                      <div className="text-gray-900 dark:text-gray-100 font-medium">
                        Sign in to auto-fill your project ID
                      </div>
                      <div className="text-xs text-gray-600 dark:text-gray-300 mt-1">
                        The snippets below use{" "}
                        <code className="font-mono bg-white dark:bg-gray-800 border border-emerald-200 dark:border-emerald-800 px-1 dark:text-gray-200">
                          &lt;project_id&gt;
                        </code>{" "}
                        as a placeholder.{" "}
                        <Link
                          to="/login"
                          className="text-emerald-700 dark:text-emerald-300 font-semibold hover:underline"
                          data-testid="cicd-signin-link"
                        >
                          Sign in
                        </Link>{" "}
                        or{" "}
                        <Link
                          to="/login?mode=register"
                          className="text-emerald-700 dark:text-emerald-300 font-semibold hover:underline"
                          data-testid="cicd-signup-link"
                        >
                          create a free account
                        </Link>{" "}
                        and every snippet on this page will fill in your real ID.
                      </div>
                    </div>
                  </div>
                )}
                <div className="mt-3 text-xs text-gray-600 dark:text-gray-300">
                  Store a Greenlight API token in your CI secrets as{" "}
                  <code className="font-mono bg-gray-100 dark:bg-gray-800 border border-gray-200 dark:border-gray-700 px-1 py-0.5 dark:text-gray-100">
                    GREENLIGHT_API_TOKEN
                  </code>
                  . Generate or rotate tokens from Settings -> API keys & tokens.
                </div>
              </div>
            </section>

            <section id="trigger" className="scroll-mt-24">
              <SectionHeader
                icon={Rocket}
                eyebrow="Step 1"
                title="Trigger a test plan"
                subtitle="Returns immediately with the execution ID. The run happens asynchronously — poll or wait for a webhook."
              />
              <CodeBlock
                id="trigger"
                lang="bash"
                tryItOp="start_execution_api_projects__project_id__execute_post"
              >
                {curlTrigger}
              </CodeBlock>
              <details className="text-xs mt-1">
                <summary className="cursor-pointer text-gray-500 font-mono uppercase tracking-wider">
                  Request body fields
                </summary>
                <div className="mt-2 text-[12px] font-mono text-gray-700 dark:text-gray-200 pl-4 space-y-1">
                  <div>
                    <b>trigger</b> — one of <code>cicd, api, manual</code> (labels the
                    run in the UI + emails)
                  </div>
                  <div>
                    <b>plan_id</b> — null/absent → active plan; pass{" "}
                    <code>plan_smoke</code> etc. for a specific plan
                  </div>
                  <div>
                    <b>override_url</b> — point the run at a different URL (per-branch
                    preview envs)
                  </div>
                  <div>
                    <b>case_ids</b>[] — run only a subset
                  </div>
                  <div>
                    <b>env_id</b> — pick a named environment
                  </div>
                </div>
              </details>
            </section>

            <section id="wait" className="scroll-mt-24">
              <SectionHeader
                icon={Clock}
                eyebrow="Step 2"
                title="Wait for the result (block pipeline)"
                subtitle="A simple poll-and-exit loop. Makes the pipeline fail if any test failed."
              />
              <CodeBlock
                id="wait"
                lang="bash"
                tryItOp="get_execution_api_executions__execution_id__get"
                tryItLabel="Try GET /executions/{id}"
              >
                {curlWait}
              </CodeBlock>
            </section>

            <section id="report" className="scroll-mt-24">
              <SectionHeader
                icon={FileDown}
                eyebrow="Step 3"
                title="Download the report artifact"
                subtitle={
                  <>
                    Formats: <code className="font-mono bg-gray-100 dark:bg-gray-800 dark:text-gray-200 px-1">xlsx</code>{" "}
                    (per-module sheets),{" "}
                    <code className="font-mono bg-gray-100 dark:bg-gray-800 dark:text-gray-200 px-1">csv</code>,{" "}
                    <code className="font-mono bg-gray-100 dark:bg-gray-800 dark:text-gray-200 px-1">pdf</code>{" "}
                    (use the <code className="font-mono bg-gray-100 dark:bg-gray-800 dark:text-gray-200 px-1">/pdf</code>{" "}
                    endpoint).
                  </>
                }
              />
              <CodeBlock
                id="dl"
                lang="bash"
                tryItOp="export_execution_api_executions__execution_id__export_get"
              >
                {downloadReport}
              </CodeBlock>
            </section>

            <section id="filter" className="scroll-mt-24">
              <SectionHeader
                icon={Filter}
                eyebrow="Step 4"
                title="See only CI/CD runs in the UI"
                subtitle="The Executions tab filter is also exposed on the API — query for the trigger you care about."
              />
              <CodeBlock
                id="filter"
                lang="bash"
                tryItOp="list_executions_api_projects__project_id__executions_get"
              >
                {filterByTrigger}
              </CodeBlock>
            </section>

            <CiPipelineSection selectedProject={selectedProject} apiBase={base} />

            <section id="chat-alerts" className="scroll-mt-24">
              <SectionHeader
                icon={MessageSquare}
                eyebrow="Step 6 · Alerts"
                title="Connect a chat channel"
                subtitle="Pipe failing runs into Slack / Microsoft Teams / Discord so the right humans see the red before the deploy ships."
              />
              <div className="mt-5">
                <ChatAlertsSetup
                  isAuthed={isAuthed}
                  headerSlot={
                    isAuthed ? (
                      <div className="flex items-center gap-2 text-xs">
                        <span className="text-gray-500 font-mono uppercase tracking-wider">
                          Save to project
                        </span>
                        <select
                          value={selected || ""}
                          onChange={(e) => setSelected(e.target.value)}
                          className="border border-gray-300 dark:border-gray-700 px-2 py-1 text-xs bg-white dark:bg-gray-900 dark:text-gray-100 font-mono"
                          data-testid="chat-setup-project-select"
                        >
                          {projects.length === 0 && (
                            <option value="">No projects — create one first</option>
                          )}
                          {projects.map((p) => (
                            <option key={p.id} value={p.id}>
                              {p.name}
                            </option>
                          ))}
                        </select>
                      </div>
                    ) : null
                  }
                  saveDisabledReason={
                    isAuthed && !selected ? "Pick a project first" : ""
                  }
                  onSave={async ({ url, provider }) => {
                    if (!selected) {
                      throw new Error("Pick a project first");
                    }
                    const updated = await api.updateProject(selected, {
                      notify_webhook_url: url,
                      notify_enabled: true,
                    });
                    setProjects((ps) =>
                      ps.map((p) => (p.id === selected ? { ...p, ...(updated || {}) } : p)),
                    );
                    return {
                      successMessage: `${
                        provider === "teams"
                          ? "Microsoft Teams"
                          : provider === "discord"
                            ? "Discord"
                            : "Slack"
                      } alerts enabled for this project`,
                    };
                  }}
                  analyticsContext={{ surface: "cicd" }}
                  badge="New"
                />
              </div>
            </section>

            <section id="schemas" className="scroll-mt-24">
              <SectionHeader
                icon={BookOpen}
                eyebrow="Reference"
                title="Response schemas"
                subtitle="The full OpenAPI (Swagger) spec — every endpoint, every field, live against the backend you're connected to."
              />
              <div className="mt-5">
                <a
                  href={SWAGGER_DOCS_URL}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-2 border border-emerald-600 dark:border-emerald-500 bg-white dark:bg-gray-900 text-emerald-700 dark:text-emerald-300 hover:bg-emerald-50 dark:hover:bg-emerald-950/50 text-sm font-semibold px-4 py-2 transition-colors"
                  data-testid="openapi-docs-link"
                >
                  <BookOpen size={14} />
                  Open OpenAPI (Swagger) docs
                  <ExternalLink size={12} />
                </a>
              </div>
            </section>
          </div>
        </div>
      </div>
    </div>
  );
}

// ---------- Hero -------------------------------------------------------

const Hero = () => (
  <section className="border-b border-gray-200 dark:border-gray-800 bg-gradient-to-br from-emerald-50/70 via-white to-white dark:from-gray-900 dark:via-[#090d12] dark:to-emerald-950/25">
    <div className="max-w-[1280px] mx-auto px-4 sm:px-6 lg:px-8 py-14 sm:py-20">
      <div className="text-[11px] font-mono uppercase tracking-[0.25em] text-emerald-700 dark:text-emerald-300">
        Documentation · CI/CD &amp; API
      </div>
      <h1
        className="font-heading text-4xl sm:text-5xl lg:text-6xl font-black tracking-tighter mt-3 max-w-[820px] flex items-center gap-4 flex-wrap text-gray-900 dark:text-gray-100"
        data-testid="cicd-hero-title"
      >
        <span className="inline-flex w-14 h-14 items-center justify-center bg-emerald-600 dark:bg-emerald-500 text-white dark:text-gray-950">
          <GitBranch size={30} />
        </span>
        Ship with confidence from any pipeline.
      </h1>
      <p className="mt-5 text-base sm:text-lg text-gray-600 dark:text-gray-300 max-w-[720px] leading-relaxed">
        Trigger test plans from any CI/CD pipeline, block the deploy on
        failure, and download the report as an artifact. All HTTP · no SDK ·
        works with any CI that can <code className="font-mono bg-gray-100 dark:bg-gray-800 px-1.5 py-0.5 text-[14px] dark:text-emerald-100">curl</code>.
      </p>
      <div className="mt-7 flex flex-wrap items-center gap-5 text-xs font-mono text-gray-500 dark:text-gray-400">
        <HeroStat icon={Terminal} value="4" label="CI targets" />
        <HeroStat icon={Rocket} value="6" label="step recipes" />
        <HeroStat icon={MessageSquare} value="3" label="chat providers" />
      </div>
    </div>
  </section>
);

const HeroStat = ({ icon: Icon, value, label }) => (
  <div className="inline-flex items-center gap-2">
    <div className="w-7 h-7 bg-emerald-100 dark:bg-emerald-950/50 border border-emerald-200 dark:border-emerald-800 text-emerald-700 dark:text-emerald-300 flex items-center justify-center">
      <Icon size={13} />
    </div>
    <span className="text-gray-900 dark:text-gray-100 font-bold text-sm tabular">{value}</span>
    <span>{label}</span>
  </div>
);

// ---------- Sidebar nav (sticky) ---------------------------------------

const SideNav = ({ active }) => (
  <aside
    className="hidden lg:block"
    aria-label="CI/CD doc sections"
    data-testid="cicd-sidenav"
  >
    <nav className="sticky top-24 py-10">
      <div className="text-[10px] font-mono uppercase tracking-[0.25em] text-gray-400 px-3 mb-3">
        On this page
      </div>
      <ul className="space-y-0.5">
        {TOC.map(({ id, label, icon: Icon }) => {
          const isActive = active === id;
          return (
            <li key={id}>
              <a
                href={`#${id}`}
                className={`group flex items-center gap-2.5 px-3 py-2 text-[13px] border-l-2 transition-colors ${
                  isActive
                    ? "border-emerald-600 dark:border-emerald-400 bg-emerald-50/70 dark:bg-emerald-950/40 text-emerald-900 dark:text-emerald-100 font-semibold"
                    : "border-transparent text-gray-600 dark:text-gray-400 hover:text-gray-900 dark:hover:text-gray-100 hover:bg-gray-50 dark:hover:bg-gray-800"
                }`}
                data-testid={`cicd-navlink-${id}`}
                aria-current={isActive ? "true" : "false"}
              >
                <Icon
                  size={14}
                  className={isActive ? "text-emerald-700 dark:text-emerald-300" : "text-gray-400 group-hover:text-gray-600 dark:text-gray-300"}
                />
                <span className="flex-1">{label}</span>
                {isActive && <ChevronRight size={12} className="text-emerald-700 dark:text-emerald-300" />}
              </a>
            </li>
          );
        })}
      </ul>
      <div className="mt-8 mx-3 border-t border-gray-200 dark:border-gray-800 pt-5">
        <Link
          to="/login?mode=register"
          className="inline-flex w-full items-center justify-center gap-1.5 bg-emerald-600 hover:bg-emerald-700 text-white text-[12px] font-semibold px-3 py-2 transition-colors"
          data-testid="cicd-sidenav-cta"
        >
          Try Greenlight <ArrowRight size={12} />
        </Link>
        <Link
          to="/architecture"
          className="mt-2 inline-flex w-full items-center justify-center gap-1.5 border border-gray-300 dark:border-gray-600 hover:border-emerald-400 text-gray-700 dark:text-gray-200 text-[12px] px-3 py-2 transition-colors"
        >
          Architecture
        </Link>
      </div>
    </nav>
  </aside>
);

// ---------- Overview (intro cards) -------------------------------------

const OVERVIEW_CARDS = [
  {
    icon: Rocket,
    title: "Trigger from any CI",
    body: "One curl POST — GitHub Actions, GitLab CI, CircleCI, Azure DevOps, Jenkins, anything that can hit HTTP.",
  },
  {
    icon: Clock,
    title: "Block on failure",
    body: "Poll the execution endpoint, exit non-zero when the run ends red. Your deploy won't ship on broken tests.",
  },
  {
    icon: FileDown,
    title: "Grab the report",
    body: "Pull the XLSX / CSV / PDF artifact — the same report you'd see in the UI, attach it to the build.",
  },
];

const Overview = () => (
  <section id="overview" className="scroll-mt-24">
    <SectionHeader
      icon={Compass}
      eyebrow="Overview"
      title="Six HTTP calls to wire Greenlight into any pipeline."
      subtitle="The flow: trigger → poll → download. Every snippet below is copy-paste-ready and auto-fills your project ID once you sign in."
    />
    <div className="mt-6 grid md:grid-cols-3 gap-4">
      {OVERVIEW_CARDS.map((c) => {
        const Icon = c.icon;
        return (
          <div
            key={c.title}
            className="border border-gray-200 dark:border-gray-800 bg-white dark:bg-gray-900 p-5 hover:border-emerald-400 dark:hover:border-emerald-600 transition-colors"
            data-testid={`cicd-overview-${c.title.split(" ")[0].toLowerCase()}`}
          >
            <div className="w-9 h-9 bg-emerald-100 dark:bg-emerald-950/50 border border-emerald-200 dark:border-emerald-800 text-emerald-700 dark:text-emerald-300 flex items-center justify-center">
              <Icon size={17} />
            </div>
            <div className="font-heading text-sm font-bold mt-3 text-gray-900 dark:text-gray-100">{c.title}</div>
            <p className="text-[13px] text-gray-600 dark:text-gray-300 mt-1.5 leading-relaxed">{c.body}</p>
          </div>
        );
      })}
    </div>
  </section>
);

// ---------- Section header helper -------------------------------------

const SectionHeader = ({ icon: Icon, eyebrow, title, subtitle }) => (
  <div className="max-w-[760px]">
    <div className="flex items-center gap-2 text-[11px] font-mono uppercase tracking-[0.25em] text-emerald-700 dark:text-emerald-300">
      {Icon && <Icon size={13} />}
      {eyebrow}
    </div>
    <h2 className="font-heading text-2xl sm:text-3xl font-black tracking-tighter mt-2 text-gray-900 dark:text-gray-100">
      {title}
    </h2>
    {subtitle && (
      <p className="mt-2.5 text-sm sm:text-[15px] leading-relaxed text-gray-600 dark:text-gray-300">
        {subtitle}
      </p>
    )}
  </div>
);

function BACKEND_URL_FOR_DOCS() {
  // Kept as a thin wrapper for any legacy callers; the canonical public
  // Swagger URL is PUBLIC_API_BASE + /docs (served by FastAPI through
  // the /api/* ingress rule so it's reachable on every deployment).
  return PUBLIC_API_BASE;
}
