import React, { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import {
  Compass,
  Layers,
  Database,
  Shield,
  Zap,
  BookOpen,
  GitBranch,
  MessageSquare,
  Sparkles,
  Workflow,
  Server,
  LineChart,
  Lock,
  ArrowRight,
  ArrowDown,
  Chrome,
  Bot,
  Mail,
  Code2,
  Puzzle,
  Milestone,
  Palette,
  Cpu,
  Webhook,
  Send,
  KeyRound,
  FileText,
  Gauge,
  ChevronRight,
} from "lucide-react";
import { RichInline } from "../components/RichInline";

// =======================================================================
// Public "Architecture & design philosophy" doc at /architecture.
// Rendered inside DocsShell (marketing chrome for anon, app shell for authed).
// Docs-style layout: sticky left sidebar nav + long-form sections with
// scroll-spy, an SVG architecture diagram, and iconography throughout.
// =======================================================================

const PRINCIPLES = [
  {
    icon: Shield,
    title: "Fail safely, heal transparently",
    body:
      "Tests fail. Selectors rot. That's not the exception — it's the default state of modern web apps. We design around this reality: every selector failure is captured with DOM + console + screenshot context, the AI proposes a patch, the run retries in-session, and the heal is **logged to an audit ledger** the team can reject or pin. No silent mutations, no black boxes.",
  },
  {
    icon: Zap,
    title: "Zero config to first green",
    body:
      "Paste a URL, click *Discover*. The AI crawls, infers user journeys, generates a test plan of **modules → groups → cases**, and runs the first suite headlessly — all without the user opening a config file. Opinionated defaults over knobs. If you outgrow them, every knob is there; you just don't meet it on day one.",
  },
  {
    icon: LineChart,
    title: "Signal over noise",
    body:
      "A red CI pipeline that cries wolf trains teams to ignore it. Failures are clustered into **Product / Runner / Flaky / Network** classes using DOM + console heuristics with bulk-fix suggestions shipping alongside every cluster. Per-execution health snapshots let PMs and engineers both see at a glance whether the last run uncovered real regressions.",
  },
  {
    icon: Lock,
    title: "Secrets are sacred",
    body:
      "OpenRouter keys, auth credentials, Resend tokens — all **Fernet-encrypted at rest** with a per-deployment master key and decrypted only inside the sandboxed browser at run time. They never enter LLM prompts, never appear in reports, never replay across projects.",
  },
];

const FEATURE_FAMILIES = [
  {
    icon: Sparkles,
    name: "AI test authoring",
    items: [
      "URL-driven discovery crawler — AI infers modules, groups, and cases from your live app",
      "Model-agnostic via OpenRouter — Claude Sonnet / GPT-5.2 / Gemini / 60+ models, single billing relationship",
      "Bring-your-own test cases — import existing Playwright, or hand-write in the in-app editor",
      "Multi-environment auth discovery (login form detection, bearer tokens, OAuth) with encrypted credential vault",
    ],
  },
  {
    icon: Workflow,
    name: "Execution engine",
    items: [
      "Headless Chromium via Playwright, sandboxed per execution",
      "Parallel workers for regression suites (200–500 cases in 30–60 minutes typical)",
      "In-session selector self-healing with DOM + console + screenshot context",
      "Force-abort + cross-tab run awareness (upcoming: live kill-signal indicator)",
    ],
  },
  {
    icon: LineChart,
    name: "Analytics & reports",
    items: [
      "Failure clustering: Product / Runner / Flaky / Network — one-prompt bulk fix per cluster",
      "Per-execution health summaries with accessibility + visual-diff snapshots",
      "Per-execution LLM token + cost breakdown (module / group / case)",
      "PDF, CSV, XLSX exports + email digests (Resend)",
    ],
  },
  {
    icon: GitBranch,
    name: "CI/CD & webhooks",
    items: [
      "One-click YAML for GitHub Actions, GitLab CI, CircleCI, Azure DevOps",
      "Any CI that can `curl` works via the public REST API",
      "GitHub webhook verification for auto-trigger on push / PR",
      "Scheduled runs (upcoming: croniter-based input)",
    ],
  },
  {
    icon: MessageSquare,
    name: "Chat & email alerts",
    items: [
      "Unified Connect-a-chat-channel wizard: Slack (2 steps), Teams (3 steps incl. Workflows), Discord (1 step)",
      "Priority routing: per-tag / per-priority mentions + email escalation",
      "Customer Service ticket events pipe into the same chat plumbing",
      "Fire-and-forget, never blocks the API response",
    ],
  },
  {
    icon: Server,
    name: "Platform & Customer Service",
    items: [
      "JWT cookie auth (PyJWT + bcrypt) + SAML 2.0 SSO for enterprise teams, per-deployment secret, 7-day tokens",
      "Built-in support portal: tickets, conversations, feedback, admin analytics",
      "Admin audit trails on every settings mutation",
      "Public SEO endpoints (sitemap.xml, robots.txt, FAQPage JSON-LD)",
    ],
  },
];

const STACK_ROWS = [
  { icon: Palette, layer: "Frontend", choice: "React 19 + Tailwind (Emerald theme) + Shadcn UI", why: "Standard, battle-tested, fast iteration" },
  { icon: Compass, layer: "State / routing", choice: "React Router v7 + context hooks", why: "Boring and reliable — no global store yet, no need" },
  { icon: Server, layer: "Backend", choice: "FastAPI + Motor (async MongoDB)", why: "Type-safe Pydantic models, Mongo for schema-light data" },
  { icon: Chrome, layer: "Browser runner", choice: "Playwright (headless Chromium)", why: "First-class selector healing + network interception + screenshots" },
  { icon: Bot, layer: "AI gateway", choice: "OpenRouter (single provider)", why: "Model-agnostic; one key, one bill, 60+ models" },
  { icon: KeyRound, layer: "Auth", choice: "PyJWT + bcrypt, 7-day HS256 tokens + SAML SSO", why: "Standard JWT with enterprise SSO layered on" },
  { icon: FileText, layer: "Reports / email", choice: "ReportLab (PDF) + Resend (transactional)", why: "Deterministic, self-hosted PDF pipeline; Resend for deliverability" },
  { icon: Lock, layer: "Secrets at rest", choice: "Fernet symmetric encryption", why: "Per-deployment master key; decrypt only in the sandboxed browser" },
  { icon: Gauge, layer: "Observability", choice: "Structured FastAPI logs + execution-level token + cost ledger", why: "Every AI call is line-itemed; no black-box spend" },
];

const EXTENSION_POINTS = [
  {
    title: "Add a new CI target",
    steps: [
      "Drop a builder into `frontend/src/lib/cicdBuilders.js` returning a YAML string",
      "Register it in the `CI_TARGETS` array — that's it",
      "The `/cicd` page picks it up, renders a tab, and generates a download button",
    ],
  },
  {
    title: "Add a new chat provider",
    steps: [
      "Add a config entry to `CHAT_PROVIDERS` in `components/ChatAlertsSetup.jsx`",
      "Implement `build_<provider>_payload()` + `build_ticket_<provider>_payload()` in `backend/notify_service.py`",
      "Route it in `detect_provider()` and both `post_stuck_alert` + `post_ticket_alert`",
    ],
  },
  {
    title: "Add a new AI model",
    steps: [
      "Model-agnostic via OpenRouter — any listed model works with zero code change",
      "For non-OpenRouter providers, extend `ai_service.py` with the new SDK and a model-key mapping",
      "Token accounting + cost breakdown is centralised in `_record_llm_usage()` — one place to update",
    ],
  },
];

// Table of contents for the sticky sidebar. `id` maps to the <section id>.
const TOC = [
  { id: "overview", label: "Overview", icon: Compass },
  { id: "principles", label: "Design principles", icon: Shield },
  { id: "diagram", label: "System diagram", icon: Workflow },
  { id: "features", label: "Feature families", icon: Layers },
  { id: "stack", label: "Tech stack", icon: Database },
];

// =======================================================================
export default function Architecture() {
  const [active, setActive] = useState("overview");

  // Scroll-spy: flag the nearest section to the top of the viewport.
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

  return (
    <div className="bg-white dark:bg-gray-900 text-gray-900 dark:text-gray-100">
      <Hero />
      <div className="max-w-[1280px] mx-auto px-4 sm:px-6 lg:px-8">
        <div className="lg:grid lg:grid-cols-[220px_minmax(0,1fr)] lg:gap-10 xl:gap-14">
          <SideNav active={active} />
          <div className="min-w-0 py-10 sm:py-14 space-y-20 sm:space-y-24">
            <Overview />
            <Principles />
            <SystemDiagram />
            <FeatureFamilies />
            <Stack />
          </div>
        </div>
      </div>
      <CTA />
    </div>
  );
}

// ---------- Sidebar nav (sticky) ---------------------------------------

const SideNav = ({ active }) => (
  <aside
    className="hidden lg:block"
    aria-label="Architecture sections"
    data-testid="architecture-sidenav"
  >
    <nav className="sticky top-24 py-10">
      <div className="text-[10px] font-mono uppercase tracking-[0.25em] text-gray-400 dark:text-gray-500 px-3 mb-3">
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
                    ? "border-emerald-600 bg-emerald-50/70 dark:bg-emerald-900/20 text-emerald-900 dark:text-emerald-100 font-semibold"
                    : "border-transparent text-gray-600 dark:text-gray-400 hover:text-gray-900 dark:hover:text-gray-100 hover:bg-gray-50 dark:hover:bg-gray-800"
                }`}
                data-testid={`architecture-navlink-${id}`}
                aria-current={isActive ? "true" : "false"}
              >
                <Icon
                  size={14}
                  className={isActive ? "text-emerald-700 dark:text-emerald-400" : "text-gray-400 dark:text-gray-500 group-hover:text-gray-600 dark:group-hover:text-gray-300"}
                />
                <span className="flex-1">{label}</span>
                {isActive && <ChevronRight size={12} className="text-emerald-700 dark:text-emerald-400" />}
              </a>
            </li>
          );
        })}
      </ul>
      <div className="mt-8 mx-3 border-t border-gray-200 dark:border-gray-700 pt-5">
        <Link
          to="/login?mode=register"
          className="inline-flex w-full items-center justify-center gap-1.5 bg-emerald-600 hover:bg-emerald-700 text-white text-[12px] font-semibold px-3 py-2 transition-colors"
          data-testid="architecture-sidenav-cta"
        >
          Try Greenlight <ArrowRight size={12} />
        </Link>
        <Link
          to="/cicd"
          className="mt-2 inline-flex w-full items-center justify-center gap-1.5 border border-gray-300 dark:border-gray-600 hover:border-emerald-400 text-gray-700 dark:text-gray-300 text-[12px] px-3 py-2 transition-colors"
        >
          CI/CD docs
        </Link>
      </div>
    </nav>
  </aside>
);

// ---------- Hero -------------------------------------------------------

const Hero = () => (
  <section className="border-b border-gray-200 dark:border-gray-800 bg-gradient-to-br from-emerald-50/70 via-white to-white dark:from-emerald-950/30 dark:via-gray-900 dark:to-gray-900">
    <div className="max-w-[1280px] mx-auto px-4 sm:px-6 lg:px-8 py-14 sm:py-20">
      <div className="text-[11px] font-mono uppercase tracking-[0.25em] text-emerald-700 dark:text-emerald-400">
        Documentation · Architecture
      </div>
      <h1
        className="font-heading text-4xl sm:text-5xl lg:text-6xl font-black tracking-tighter mt-3 max-w-[820px] text-gray-900 dark:text-gray-100"
        data-testid="architecture-hero-title"
      >
        How Greenlight is built, and why.
      </h1>
      <p className="mt-5 text-base sm:text-lg text-gray-600 dark:text-gray-400 max-w-[720px] leading-relaxed">
        A deploy-confidence layer for modern web teams: AI-authored Playwright
        suites, self-healing selectors, failure clustering, priority-routed
        alerts. This page is the blueprint — the principles we design
        against, the components that make it work, and the seams where
        you'd extend it.
      </p>
      <div className="mt-7 flex flex-wrap items-center gap-5 text-xs font-mono text-gray-500 dark:text-gray-400">
        <HeroStat icon={Compass} value="4" label="design principles" />
        <HeroStat icon={Layers} value="6" label="feature families" />
        <HeroStat icon={Database} value="9" label="stack layers" />
      </div>
    </div>
  </section>
);

const HeroStat = ({ icon: Icon, value, label }) => (
  <div className="inline-flex items-center gap-2">
    <div className="w-7 h-7 bg-emerald-100 dark:bg-emerald-900/40 border border-emerald-200 dark:border-emerald-800 text-emerald-700 dark:text-emerald-400 flex items-center justify-center">
      <Icon size={13} />
    </div>
    <span className="text-gray-900 dark:text-gray-100 font-bold text-sm tabular">{value}</span>
    <span>{label}</span>
  </div>
);

// ---------- Overview ---------------------------------------------------

const Overview = () => (
  <section id="overview" className="scroll-mt-24">
    <EyebrowRow icon={Compass} text="Overview" />
    <h2 className="font-heading text-2xl sm:text-3xl font-black tracking-tight mt-2 text-gray-900 dark:text-gray-100">
      A QA copilot that ships with the app it tests.
    </h2>
    <div className="mt-5 grid md:grid-cols-3 gap-4">
      <OverviewCard
        icon={Sparkles}
        title="AI-authored plans"
        body="Point it at a URL; a plan appears. Regenerate any case with a prompt. Fix-with-AI on failures."
      />
      <OverviewCard
        icon={Chrome}
        title="Real browser runs"
        body="Headless Chromium, sandboxed per execution. Self-healing selectors with DOM + screenshot context."
      />
      <OverviewCard
        icon={Webhook}
        title="Ships where your team lives"
        body="Slack / Teams / Discord / email alerts — priority-routed, fire-and-forget, never blocks."
      />
    </div>
  </section>
);

const OverviewCard = ({ icon: Icon, title, body }) => (
  <div className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 p-5 hover:border-emerald-400 dark:hover:border-emerald-600 transition-colors">
    <div className="w-9 h-9 bg-emerald-100 dark:bg-emerald-900/40 border border-emerald-200 dark:border-emerald-800 text-emerald-700 dark:text-emerald-400 flex items-center justify-center">
      <Icon size={17} />
    </div>
    <div className="font-heading text-sm font-bold mt-3">{title}</div>
    <p className="text-[13px] text-gray-600 dark:text-gray-400 mt-1.5 leading-relaxed">{body}</p>
  </div>
);

// ---------- Principles -------------------------------------------------

const Principles = () => (
  <section id="principles" className="scroll-mt-24">
    <SectionHeader
      icon={Shield}
      eyebrow="Design philosophy"
      title="Four principles we refuse to compromise on."
      subtitle="Every design decision, from the failure taxonomy to the self-heal ledger, is downstream of these four."
    />
    <div className="mt-8 grid md:grid-cols-2 gap-4">
      {PRINCIPLES.map((p, i) => {
        const Icon = p.icon;
        return (
          <div
            key={p.title}
            className="relative border border-gray-200 dark:border-gray-700 p-6 bg-white dark:bg-gray-800 hover:border-emerald-400 dark:hover:border-emerald-600 transition-colors"
            data-testid={`architecture-principle-${p.title.split(" ")[0].toLowerCase()}`}
          >
            <div className="absolute -top-3 left-6 text-[10px] font-mono tracking-[0.2em] bg-white dark:bg-gray-800 px-2 text-gray-400 dark:text-gray-500">
              {String(i + 1).padStart(2, "0")}
            </div>
            <div className="w-10 h-10 bg-emerald-100 dark:bg-emerald-900/40 border border-emerald-200 dark:border-emerald-800 text-emerald-700 dark:text-emerald-400 flex items-center justify-center">
              <Icon size={20} />
            </div>
            <h3 className="font-heading text-lg font-bold mt-4">{p.title}</h3>
            <p className="text-sm text-gray-600 dark:text-gray-400 mt-2 leading-relaxed">
              <RichInline text={p.body} />
            </p>
          </div>
        );
      })}
    </div>
  </section>
);

// ---------- System diagram ---------------------------------------------

const SystemDiagram = () => (
  <section id="diagram" className="scroll-mt-24">
    <SectionHeader
      icon={Workflow}
      eyebrow="System architecture"
      title="A request's journey through Greenlight."
      subtitle="Every arrow is enforced by a real module — no magic layers."
    />
    <div
      className="mt-8 bg-gray-950 border border-gray-800 p-4 sm:p-8"
      data-testid="architecture-diagram"
    >
      <DiagramSvg />
    </div>
    <div className="grid sm:grid-cols-3 gap-4 mt-5">
      <DiagramNote
        n="1"
        title="Stateless API tier"
        body="FastAPI workers are shared-nothing. All persistence lives in Mongo; auth is JWT so any replica can serve any request."
      />
      <DiagramNote
        n="2"
        title="Sandboxed runner"
        body="Playwright runs in its own subprocess. Secrets are decrypted inside it only — never reach the LLM, never logged in reports."
      />
      <DiagramNote
        n="3"
        title="Fire-and-forget alerts"
        body="Webhook posts spawn as asyncio tasks. Slow Slack never slows ticket creation; failed webhook never fails the API."
      />
    </div>
  </section>
);

// Simplified diagram pieces — reusable box + connector primitives rendered
// as HTML (responsive, crisp on retina, no canvas/libraries required).
const DiagramSvg = () => (
  <div
    className="relative text-gray-200 font-mono text-[12px] select-none"
    aria-label="Greenlight system architecture diagram"
  >
    <DiagramRow>
      <DiagramBox icon={Chrome} title="Browser · React + Tailwind" subtitle="Landing · Dashboard · Project · /cicd · /support" tone="sky" full />
    </DiagramRow>
    <DiagramArrow label="REST + JWT (axios + interceptors)" />
    <DiagramRow>
      <DiagramBox
        icon={Server}
        title="FastAPI · Motor (async Mongo)"
        subtitle="/auth · /projects · /executions · /discoveries · /tickets · /settings · /seo · /changelog"
        tone="emerald"
        full
      />
    </DiagramRow>
    <DiagramFanOut />
    <DiagramRow cols={4}>
      <DiagramBox icon={Database} title="MongoDB" subtitle="Motor async driver · schema-light collections" tone="violet" />
      <DiagramBox icon={Chrome} title="Playwright runner" subtitle="Sandboxed · self-healing · screenshot replay" tone="emerald" />
      <DiagramBox icon={Bot} title="OpenRouter ⇌ AI" subtitle="Claude · GPT-5.2 · Gemini · 60+ models" tone="amber" />
      <DiagramBox icon={Mail} title="Resend" subtitle="Transactional email · digests · escalations" tone="rose" />
    </DiagramRow>
    <DiagramConverge />
    <DiagramRow>
      <DiagramBox
        icon={Send}
        title="Outbound webhooks · fire-and-forget"
        subtitle="Slack · Microsoft Teams · Discord · GitHub / GitLab CI triggers"
        tone="indigo"
        full
      />
    </DiagramRow>
  </div>
);

const TONE = {
  sky:     { bg: "bg-sky-500/10",     border: "border-sky-400/50",     text: "text-sky-200",     iconBg: "bg-sky-500/20",     iconText: "text-sky-300" },
  emerald: { bg: "bg-emerald-500/10", border: "border-emerald-400/50", text: "text-emerald-100", iconBg: "bg-emerald-500/20", iconText: "text-emerald-300" },
  violet:  { bg: "bg-violet-500/10",  border: "border-violet-400/50",  text: "text-violet-200",  iconBg: "bg-violet-500/20",  iconText: "text-violet-300" },
  amber:   { bg: "bg-amber-500/10",   border: "border-amber-400/50",   text: "text-amber-200",   iconBg: "bg-amber-500/20",   iconText: "text-amber-300" },
  rose:    { bg: "bg-rose-500/10",    border: "border-rose-400/50",    text: "text-rose-200",    iconBg: "bg-rose-500/20",    iconText: "text-rose-300" },
  indigo:  { bg: "bg-indigo-500/10",  border: "border-indigo-400/50",  text: "text-indigo-200",  iconBg: "bg-indigo-500/20",  iconText: "text-indigo-300" },
};

const DiagramRow = ({ children, cols = 1 }) => {
  const gridClass =
    cols === 1
      ? "grid-cols-1"
      : cols === 2
      ? "grid-cols-1 md:grid-cols-2"
      : cols === 3
      ? "grid-cols-2 md:grid-cols-3"
      : "grid-cols-2 md:grid-cols-4";
  return <div className={`grid ${gridClass} gap-3`}>{children}</div>;
};

const DiagramBox = ({ icon: Icon, title, subtitle, tone = "emerald", full = false }) => {
  const t = TONE[tone] || TONE.emerald;
  return (
    <div
      className={`border ${t.border} ${t.bg} px-4 py-3 flex items-start gap-3 ${full ? "w-full" : ""}`}
    >
      <div className={`${t.iconBg} ${t.iconText} w-8 h-8 border ${t.border} flex items-center justify-center shrink-0`}>
        <Icon size={15} />
      </div>
      <div className="min-w-0">
        <div className={`font-semibold text-[13px] ${t.text} truncate`}>{title}</div>
        {subtitle && (
          <div className="text-[11px] text-gray-400 mt-0.5 leading-snug break-words">
            {subtitle}
          </div>
        )}
      </div>
    </div>
  );
};

const DiagramArrow = ({ label }) => (
  <div className="flex flex-col items-center py-2">
    <div className="w-px h-5 bg-emerald-500/50" />
    <ArrowDown size={14} className="text-emerald-400 -my-1" />
    {label && (
      <span className="text-[10px] font-mono text-emerald-300/80 mt-1 tracking-wider uppercase">
        {label}
      </span>
    )}
    <div className="w-px h-3 bg-emerald-500/50 mt-1" />
  </div>
);

const DiagramFanOut = () => (
  <div className="py-2" aria-hidden="true">
    <svg viewBox="0 0 400 48" className="w-full h-10" preserveAspectRatio="none">
      <path d="M200 0 V16 H50 V40" stroke="rgba(16,185,129,0.5)" strokeWidth="1.4" fill="none" />
      <path d="M200 16 H150 V40" stroke="rgba(16,185,129,0.5)" strokeWidth="1.4" fill="none" />
      <path d="M200 16 H250 V40" stroke="rgba(16,185,129,0.5)" strokeWidth="1.4" fill="none" />
      <path d="M200 16 H350 V40" stroke="rgba(16,185,129,0.5)" strokeWidth="1.4" fill="none" />
      {[50, 150, 250, 350].map((x) => (
        <polygon
          key={x}
          points={`${x - 4},40 ${x + 4},40 ${x},46`}
          fill="rgb(52,211,153)"
        />
      ))}
    </svg>
  </div>
);

const DiagramConverge = () => (
  <div className="py-2" aria-hidden="true">
    <svg viewBox="0 0 400 48" className="w-full h-10" preserveAspectRatio="none">
      <path d="M50 0 V16 H200 V40" stroke="rgba(99,102,241,0.55)" strokeWidth="1.4" fill="none" />
      <path d="M150 0 V16" stroke="rgba(99,102,241,0.55)" strokeWidth="1.4" fill="none" />
      <path d="M250 0 V16" stroke="rgba(99,102,241,0.55)" strokeWidth="1.4" fill="none" />
      <path d="M350 0 V16 H200" stroke="rgba(99,102,241,0.55)" strokeWidth="1.4" fill="none" />
      <polygon points="196,40 204,40 200,46" fill="rgb(129,140,248)" />
    </svg>
  </div>
);

const DiagramNote = ({ n, title, body }) => (
  <div className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 p-4">
    <div className="flex items-center gap-2">
      <span className="inline-flex w-6 h-6 items-center justify-center bg-emerald-600 text-white text-[11px] font-mono font-bold">
        {n}
      </span>
      <div className="font-semibold text-sm text-gray-900 dark:text-gray-100">{title}</div>
    </div>
    <div className="mt-2 text-[13px] text-gray-600 dark:text-gray-400 leading-relaxed">{body}</div>
  </div>
);

// ---------- Feature families ------------------------------------------

const FeatureFamilies = () => (
  <section id="features" className="scroll-mt-24">
    <SectionHeader
      icon={Layers}
      eyebrow="Feature families"
      title="Six domains, one cohesive platform."
      subtitle="Not a hairball of scripts — the app is organised around six crisp domains. Each owns its own routes, models, and UI surface."
    />
    <div className="mt-8 grid md:grid-cols-2 gap-4">
      {FEATURE_FAMILIES.map((f, i) => {
        const Icon = f.icon;
        return (
          <div
            key={f.name}
            className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 hover:border-emerald-400 dark:hover:border-emerald-600 transition-colors"
            data-testid={`architecture-family-${i}`}
          >
            <div className="border-b border-gray-200 dark:border-gray-700 px-5 py-3 flex items-center gap-2">
              <div className="w-7 h-7 bg-emerald-100 dark:bg-emerald-900/40 border border-emerald-200 dark:border-emerald-800 text-emerald-700 dark:text-emerald-400 flex items-center justify-center">
                <Icon size={14} />
              </div>
              <h3 className="font-heading text-sm font-bold uppercase tracking-wider">
                {f.name}
              </h3>
            </div>
            <ul className="px-5 py-4 space-y-2 text-sm text-gray-700 dark:text-gray-300 leading-relaxed">
              {f.items.map((item) => (
                <li key={item} className="flex gap-2">
                  <span className="text-emerald-600 dark:text-emerald-400 font-bold mt-0.5">·</span>
                  <span>
                    <RichInline text={item} />
                  </span>
                </li>
              ))}
            </ul>
          </div>
        );
      })}
    </div>
  </section>
);

// ---------- Stack -----------------------------------------------------

const Stack = () => (
  <section id="stack" className="scroll-mt-24">
    <SectionHeader
      icon={Database}
      eyebrow="Tech stack"
      title="Boring choices where boring wins. Sharp choices where sharp matters."
      subtitle="Every row has a reason."
    />
    <div
      className="mt-8 border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 overflow-x-auto"
      data-testid="architecture-stack"
    >
      <table className="min-w-full text-sm">
        <thead className="bg-gray-50 dark:bg-gray-900 border-b border-gray-200 dark:border-gray-700">
          <tr>
            <th className="text-left px-4 py-3 font-mono text-[10px] uppercase tracking-[0.2em] text-gray-500 dark:text-gray-400 w-[200px]">
              Layer
            </th>
            <th className="text-left px-4 py-3 font-mono text-[10px] uppercase tracking-[0.2em] text-gray-500 dark:text-gray-400">
              Choice
            </th>
            <th className="text-left px-4 py-3 font-mono text-[10px] uppercase tracking-[0.2em] text-gray-500 dark:text-gray-400">
              Why
            </th>
          </tr>
        </thead>
        <tbody className="divide-y divide-gray-200 dark:divide-gray-700">
          {STACK_ROWS.map(({ icon: Icon, layer, choice, why }) => (
            <tr key={layer} className="hover:bg-gray-50/60 dark:hover:bg-gray-800/60">
              <td className="px-4 py-3 font-heading font-bold text-gray-900 dark:text-gray-100">
                <div className="flex items-center gap-2.5">
                  <div className="w-7 h-7 bg-emerald-50 dark:bg-emerald-900/30 border border-emerald-200 dark:border-emerald-800 text-emerald-700 dark:text-emerald-400 flex items-center justify-center shrink-0">
                    <Icon size={13} />
                  </div>
                  {layer}
                </div>
              </td>
              <td className="px-4 py-3 font-mono text-[12px] text-gray-700 dark:text-gray-300">{choice}</td>
              <td className="px-4 py-3 text-gray-600 dark:text-gray-400">{why}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  </section>
);

// ---------- Extensibility --------------------------------------------

const Extensibility = () => (
  <section id="extend" className="scroll-mt-24">
    <SectionHeader
      icon={Puzzle}
      eyebrow="Extend it"
      title="Where to plug in new things."
      subtitle="The surfaces with the highest extensibility value — small config files + one implementation module each."
    />
    <div className="mt-8 grid md:grid-cols-3 gap-4">
      {EXTENSION_POINTS.map((x, i) => (
        <div
          key={x.title}
          className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 p-5 hover:border-emerald-400 dark:hover:border-emerald-600 transition-colors"
          data-testid={`architecture-extension-${i}`}
        >
          <div className="flex items-center gap-2">
            <div className="w-7 h-7 bg-emerald-600 text-white flex items-center justify-center text-[11px] font-mono font-bold">
              {String(i + 1).padStart(2, "0")}
            </div>
            <h3 className="font-heading text-base font-bold">{x.title}</h3>
          </div>
          <ol className="mt-3 space-y-2 text-xs text-gray-600 dark:text-gray-400 leading-relaxed list-decimal list-inside">
            {x.steps.map((s) => (
              <li key={s}>
                <RichInline text={s} />
              </li>
            ))}
          </ol>
        </div>
      ))}
    </div>
  </section>
);

// ---------- Roadmap ---------------------------------------------------

const Roadmap = () => (
  <section id="roadmap" className="scroll-mt-24">
    <SectionHeader
      icon={Milestone}
      eyebrow="Ahead of us"
      title="What's next on the build plan."
      subtitle="The architecture above is shipped. These are the next meaningful additions — roughly in priority order."
    />
    <ul className="mt-8 space-y-3" data-testid="architecture-roadmap">
      {[
        ["P1", Cpu, "Croniter-driven scheduled runs", "Schedule suites to run every Monday 08:00 UTC, every 4 hours, etc. — parsed via the standard `croniter` cron-expression syntax."],
        ["P1", Code2, "Backend refactor: per-domain routers", "Split the monolithic `server.py` into domain routers (`auth.py`, `projects.py`, `executions.py`, `discoveries.py`, `seo.py`). Zero behaviour change — just mass-maintainability."],
        ["P2", Chrome, "Cross-tab run awareness", "Live \"kill signal\" indicator next to the RUN ON selector when another tab/user is already driving the shared execution, to avoid double-abort races."],
        ["P2", Database, "Execution auto-archive", "Daily cron sweeps executions older than 30 days to `is_archived=true`. Keeps the default list instantly fast; audit trail preserved."],
      ].map(([tier, Icon, title, body]) => (
        <li key={title} className="flex gap-4 border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 p-5 hover:border-emerald-300 dark:hover:border-emerald-700 transition-colors">
          <span
            className={`shrink-0 inline-flex h-6 w-14 items-center justify-center text-[10px] font-mono font-bold tracking-wider ${
              tier === "P1"
                ? "bg-red-100 dark:bg-red-900/40 text-red-700 dark:text-red-400 border border-red-200 dark:border-red-800"
                : tier === "DONE"
                ? "bg-emerald-100 dark:bg-emerald-900/40 text-emerald-800 dark:text-emerald-400 border border-emerald-300 dark:border-emerald-800"
                : "bg-amber-100 dark:bg-amber-900/40 text-amber-700 dark:text-amber-400 border border-amber-200 dark:border-amber-800"
            }`}
          >
            {tier}
          </span>
          <div className="flex items-start gap-3 min-w-0 flex-1">
            <div className="w-8 h-8 bg-gray-100 dark:bg-gray-700 border border-gray-200 dark:border-gray-600 text-gray-600 dark:text-gray-400 flex items-center justify-center shrink-0">
              <Icon size={15} />
            </div>
            <div className="min-w-0">
              <div className="font-heading text-sm font-bold">{title}</div>
              <div className="text-xs text-gray-600 dark:text-gray-400 mt-1 leading-relaxed">
                <RichInline text={body} />
              </div>
            </div>
          </div>
        </li>
      ))}
    </ul>
  </section>
);

// ---------- CTA -------------------------------------------------------

const CTA = () => (
  <section className="border-t border-gray-200 dark:border-gray-800 bg-gradient-to-br from-white via-white to-emerald-50/50 dark:from-gray-900 dark:via-gray-900 dark:to-emerald-950/30">
    <div className="max-w-[900px] mx-auto px-4 sm:px-6 lg:px-8 py-16 sm:py-20 text-center">
      <div className="inline-flex w-12 h-12 items-center justify-center bg-emerald-100 dark:bg-emerald-900/40 border border-emerald-200 dark:border-emerald-800 text-emerald-700 dark:text-emerald-400">
        <BookOpen size={22} />
      </div>
      <h2 className="font-heading text-3xl sm:text-4xl font-black tracking-tighter mt-4 text-gray-900 dark:text-gray-100">
        That's the blueprint. Now try it.
      </h2>
      <p className="mt-4 text-sm sm:text-base text-gray-600 dark:text-gray-400 max-w-[560px] mx-auto">
        Blueprints only tell you so much. Paste your staging URL — the AI will
        crawl and generate your first test plan in ~10 minutes.
      </p>
      <div className="mt-8 flex items-center justify-center gap-3 flex-wrap">
        <Link
          to="/login?mode=register"
          className="inline-flex items-center gap-2 bg-emerald-600 hover:bg-emerald-700 text-white text-sm font-semibold px-5 py-2.5 transition-colors"
          data-testid="architecture-cta-signup"
        >
          Create a free account <ArrowRight size={14} />
        </Link>
        <Link
          to="/cicd"
          className="inline-flex items-center gap-2 border border-emerald-700 dark:border-emerald-600 text-emerald-800 dark:text-emerald-400 hover:bg-emerald-50 dark:hover:bg-emerald-950/30 text-sm font-semibold px-5 py-2.5 transition-colors"
          data-testid="architecture-cta-cicd"
        >
          Browse the CI/CD docs
        </Link>
      </div>
    </div>
  </section>
);

// ---------- Section header helper ------------------------------------

const EyebrowRow = ({ icon: Icon, text }) => (
  <div className="flex items-center gap-2 text-[11px] font-mono uppercase tracking-[0.25em] text-emerald-700 dark:text-emerald-400">
    {Icon && <Icon size={13} />}
    {text}
  </div>
);

const SectionHeader = ({ icon: Icon, eyebrow, title, subtitle }) => (
  <div className="max-w-[760px]">
    <EyebrowRow icon={Icon} text={eyebrow} />
    <h2 className="font-heading text-3xl sm:text-4xl font-black tracking-tighter mt-2 text-gray-900 dark:text-gray-100">
      {title}
    </h2>
    {subtitle && (
      <p className="mt-3 text-sm sm:text-base leading-relaxed text-gray-600 dark:text-gray-400">
        {subtitle}
      </p>
    )}
  </div>
);
