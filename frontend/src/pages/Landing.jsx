import React from "react";
import { Link, Navigate } from "react-router-dom";
import { useAuth } from "../lib/AuthContext";
import { GreenlightLogo } from "../components/Brand";
import { MarketingTopNav, MarketingFooter } from "../components/MarketingChrome";
import { RichInline } from "../components/RichInline";
import { FAQS, faqsByCategory } from "../lib/faqs";
import { track } from "../lib/analytics";
import {
  Sparkles,
  Play,
  Wand2,
  GitBranch,
  LifeBuoy,
  BarChart3,
  Zap,
  Shield,
  Workflow,
  CheckCircle2,
  ArrowRight,
  Terminal,
  Bell,
  Cpu,
  Scale,
  KeyRound,
  Layers,
  MessageSquare,
  MousePointer2,
  Gauge,
} from "lucide-react";

// One-page marketing landing. Public at `/` when the user is signed out.
// Authed users are redirected to /dashboard so the root route is always
// "useful" depending on their state.

export default function Landing() {
  const { isAuthed, loading } = useAuth();
  if (!loading && isAuthed) return <Navigate to="/dashboard" replace />;

  return (
    <div className="min-h-screen overflow-x-hidden bg-white dark:bg-gray-950 text-gray-900 dark:text-gray-100">
      {/* Order: hook (hero) → orient (wedges, tour, how) → depth
          (features, CI) → convince (comparison, stats) → close (FAQ,
          CTA). Comparison sits AFTER the product is understood — a
          vs-Mabl table means nothing to someone who arrived 10 seconds
          ago. */}
      <MarketingTopNav />
      <Hero />
      <TrustBar />
      <PersonalityWedges />
      <ProductTour />
      <HowItWorks />
      <FeatureGrid />
      <CodeShowcase />
      <CompetitorComparison />
      <Stats />
      <IntegrationsStrip />
      <FAQ />
      <CTA />
      <MarketingFooter />
    </div>
  );
}

// ---------- Top nav ----------------------------------------------------
// (shared MarketingTopNav lives in components/MarketingChrome.jsx)

// ---------- Hero -------------------------------------------------------

const Hero = () => (
  <section className="relative overflow-hidden">
    <div className="absolute inset-0 pointer-events-none">
      <div className="absolute -top-32 -left-32 w-[480px] h-[480px] rounded-full bg-emerald-100/70 dark:bg-emerald-900/25 blur-3xl" />
      <div className="absolute -bottom-32 -right-32 w-[520px] h-[520px] rounded-full bg-blue-100/60 dark:bg-blue-900/20 blur-3xl" />
    </div>

    <div className="relative max-w-[1200px] mx-auto px-4 sm:px-6 lg:px-8 pt-16 pb-20 sm:pt-24 sm:pb-28 grid lg:grid-cols-12 gap-10 items-center">
      <div className="lg:col-span-7 min-w-0">
        <div
          className="inline-flex items-center gap-2 text-[11px] font-mono uppercase tracking-[0.2em] text-emerald-700 bg-emerald-50 border border-emerald-200 dark:text-emerald-300 dark:bg-emerald-950 dark:border-emerald-800 px-2 py-1"
          data-testid="hero-pill"
        >
          <Sparkles size={12} /> AI-generated · Playwright-backed · CI-wired
        </div>
        <h1 className="font-brand text-4xl sm:text-5xl lg:text-6xl font-bold mt-5">
          Ship with a{" "}
          <span className="text-emerald-600 whitespace-nowrap">
            Greenlight.
          </span>
        </h1>
        <p className="mt-5 text-base sm:text-lg text-gray-600 dark:text-gray-300 max-w-[620px]">
          Greenlight writes, runs, and self-heals browser tests for your web app.
          Point it at a URL — it discovers the flows, generates a test plan,
          runs headless Playwright on every PR, and tells you{" "}
          <b>which release is safe to push</b>.
        </p>

        <div className="mt-7 flex flex-wrap items-center gap-3">
          <Link
            to="/login?mode=register"
            onClick={() => track("cta_click", { location: "hero", variant: "primary" })}
            className="inline-flex items-center gap-2 bg-emerald-600 hover:bg-emerald-700 text-white px-5 py-3 text-sm font-semibold transition-colors"
            data-testid="hero-cta-primary"
          >
            Start testing — it's free <ArrowRight size={14} />
          </Link>
          <Link
            to="/demo"
            onClick={() => track("cta_click", { location: "hero", variant: "demo" })}
            className="inline-flex items-center gap-2 border border-gray-300 dark:border-gray-600 hover:border-gray-400 px-5 py-3 text-sm font-semibold"
            data-testid="hero-cta-demo"
          >
            Try the demo app
          </Link>
          <div className="text-xs font-mono text-gray-500 ml-1">
            ✓ No credit card  ✓ Works with your CI today
          </div>
        </div>

        <ul className="mt-8 grid grid-cols-2 gap-y-2 gap-x-4 text-sm text-gray-700 dark:text-gray-300 max-w-[560px]">
          {[
            "AI writes your first 25–50 tests",
            "Self-heals selectors automatically",
            "PR-aware — runs on every push",
            "XLSX · CSV · PDF reports",
            "Slack / Teams / email priority alerts",
            "Works with GitHub, GitLab, Azure, CircleCI",
          ].map((t) => (
            <li key={t} className="flex items-start gap-2">
              <CheckCircle2 size={14} className="text-emerald-600 mt-0.5" />
              <span>{t}</span>
            </li>
          ))}
        </ul>
      </div>

      {/* App preview — three real product screenshots cycling on a 4s timer.
          Falls back to the CSS mock if the public/screens/ assets are missing. */}
      <div className="lg:col-span-5 min-w-0" data-testid="hero-preview">
        <AppPreviewCarousel />
      </div>
    </div>
  </section>
);

const PRODUCT_SHOTS = [
  { src: "/screens/dashboard.jpg", caption: "Live dashboard · pass/fail trend" },
  { src: "/screens/executions.jpg", caption: "Executions · AI cost breakdown" },
  { src: "/screens/cicd.jpg", caption: "Drop-in CI/CD pipelines" },
];

const AppPreviewCarousel = () => {
  const [idx, setIdx] = React.useState(0);
  const [failed, setFailed] = React.useState(() => new Set());
  React.useEffect(() => {
    const t = setInterval(
      () => setIdx((v) => (v + 1) % PRODUCT_SHOTS.length),
      4500,
    );
    return () => clearInterval(t);
  }, []);

  // If every shot 404s (e.g. first deploy before capture_screens.py ran),
  // fall back to the original CSS mock so the hero still looks alive.
  if (failed.size === PRODUCT_SHOTS.length) return <AppPreviewMock />;

  const shot = PRODUCT_SHOTS[idx];
  return (
    <div className="relative">
      <div className="bg-white border border-gray-300 shadow-2xl rounded-sm overflow-hidden transform lg:rotate-[0.4deg]">
        <div className="flex items-center gap-1.5 bg-gray-100 px-3 py-2 border-b border-gray-200 dark:border-gray-700">
          <span className="w-2.5 h-2.5 rounded-full bg-red-400" />
          <span className="w-2.5 h-2.5 rounded-full bg-amber-400" />
          <span className="w-2.5 h-2.5 rounded-full bg-emerald-400" />
          <span className="ml-3 text-[10px] font-mono text-gray-500 truncate">
            app.greenlightyourapp.com{shot.src.replace("/screens", "").replace(".jpg", "")}
          </span>
        </div>
        <div className="relative aspect-[16/10] bg-gray-50 overflow-hidden">
          {PRODUCT_SHOTS.map((s, i) => (
            <img
              key={s.src}
              src={s.src}
              alt={s.caption}
              loading="eager"
              onError={() =>
                setFailed((prev) => {
                  const n = new Set(prev);
                  n.add(s.src);
                  return n;
                })
              }
              className={`absolute inset-0 w-full h-full object-cover object-top transition-opacity duration-700 ${i === idx ? "opacity-100" : "opacity-0"
                }`}
              data-testid={`hero-shot-${i}`}
            />
          ))}
        </div>
      </div>
      {/* Caption + dots */}
      <div className="mt-3 flex items-center justify-between text-[11px] font-mono text-gray-500 dark:text-gray-400">
        <span data-testid="hero-shot-caption">{shot.caption}</span>
        <span className="flex items-center gap-1.5">
          {PRODUCT_SHOTS.map((s, i) => (
            <button
              key={s.src}
              onClick={() => setIdx(i)}
              className={`w-1.5 h-1.5 rounded-full transition-colors ${i === idx ? "bg-emerald-600" : "bg-gray-300 hover:bg-gray-400"
                }`}
              aria-label={`Show shot ${i + 1}`}
              data-testid={`hero-shot-dot-${i}`}
            />
          ))}
        </span>
      </div>
      {/* Floating "Self-healed" badge */}
      <div className="absolute -bottom-4 -left-3 bg-white border border-gray-200 shadow-lg px-3 py-2 text-[11px] font-mono items-center gap-2 hidden sm:flex">
        <Wand2 size={13} className="text-emerald-600" />
        <span>
          Self-healed <b>3 selectors</b> — no one had to touch the code.
        </span>
      </div>
    </div>
  );
};

const AppPreviewMock = () => (
  <div className="relative">
    <div className="bg-white border border-gray-300 shadow-2xl rounded-sm overflow-hidden transform lg:rotate-[0.4deg]">
      {/* Fake window chrome */}
      <div className="flex items-center gap-1.5 bg-gray-100 px-3 py-2 border-b border-gray-200 dark:border-gray-700">
        <span className="w-2.5 h-2.5 rounded-full bg-red-400" />
        <span className="w-2.5 h-2.5 rounded-full bg-amber-400" />
        <span className="w-2.5 h-2.5 rounded-full bg-emerald-400" />
        <span className="ml-3 text-[10px] font-mono text-gray-500 dark:text-gray-400">
          app.greenlightyourapp.com/dashboard
        </span>
      </div>
      <div className="grid grid-cols-12 min-h-[340px]">
        {/* Sidebar */}
        <div className="col-span-4 bg-gray-50 border-r border-gray-200 p-3 space-y-1 text-[11px] font-mono">
          <div className="flex items-center gap-1.5 px-2 py-1.5 bg-white border border-gray-200 text-emerald-700 font-semibold">
            <GreenlightLogo size={10} className="text-emerald-600" />
            Dashboard
          </div>
          <div className="px-2 py-1 text-gray-500 dark:text-gray-400">Projects</div>
          <div className="px-2 py-1 text-gray-500 dark:text-gray-400">Settings</div>
          <div className="mt-3 text-[9px] uppercase tracking-wider text-gray-400 px-2">
            Projects
          </div>
          <div className="px-2 py-0.5 text-gray-700 dark:text-gray-200">★ Checkout flow</div>
          <div className="px-2 py-0.5 text-gray-700 dark:text-gray-200">★ Sign-up onboarding</div>
          <div className="px-2 py-0.5 text-gray-500 dark:text-gray-400">Admin panel</div>
        </div>
        {/* Main */}
        <div className="col-span-8 p-4 space-y-3">
          <div className="text-[10px] font-mono uppercase tracking-wider text-gray-400 dark:text-gray-500 dark:text-gray-400">
            Overview
          </div>
          <div className="font-heading text-xl font-black tracking-tighter">
            Dashboard
          </div>
          <div className="grid grid-cols-3 gap-2">
            <MiniStat label="Projects" value="12" />
            <MiniStat label="Passed" value="48" color="text-emerald-700" />
            <MiniStat label="Failed" value="2" color="text-red-600" />
          </div>
          <div className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 p-3">
            <div className="text-[10px] font-mono text-gray-500 mb-2">
              Recent trend
            </div>
            <div className="flex items-end gap-1 h-16">
              {[10, 18, 14, 22, 20, 26, 32, 30].map((h, i) => (
                <div
                  key={`bar-${i}-${h}`}
                  style={{ height: `${h * 2}px` }}
                  className="flex-1 bg-emerald-500/80 rounded-t-sm"
                />
              ))}
            </div>
          </div>
          <div className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 p-2 flex items-center justify-between text-[11px] font-mono">
            <span className="text-gray-700 dark:text-gray-200">exec_9f2c · Checkout flow</span>
            <span className="px-1.5 py-0.5 bg-emerald-50 text-emerald-700 border border-emerald-200">
              PASSED
            </span>
          </div>
        </div>
      </div>
    </div>
    {/* Floating "Self-healed" badge */}
    <div className="absolute -bottom-4 -left-3 bg-white border border-gray-200 shadow-lg px-3 py-2 text-[11px] font-mono flex items-center gap-2 hidden sm:flex">
      <Wand2 size={13} className="text-emerald-600" />
      <span>
        Self-healed <b>3 selectors</b> on the last run.
      </span>
    </div>
  </div>
);

const MiniStat = ({ label, value, color = "" }) => (
  <div className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 px-2 py-1.5">
    <div className="text-[9px] font-mono uppercase tracking-wider text-gray-400">
      {label}
    </div>
    <div className={`font-heading text-lg font-black tabular ${color}`}>
      {value}
    </div>
  </div>
);

// ---------- Personality wedges (W1-5) ---------------------------------

const WEDGES = [
  {
    icon: Scale,
    title: "Dual license",
    body: "Evaluate free under Polyform NC. Subscribe to Pro for commercial production — no quote-only gate for self-hosters.",
  },
  {
    icon: KeyRound,
    title: "Explainable self-heal",
    body: "Failures surface root-cause summaries and heal attempts on one timeline — not a black-box “AI fixed it.”",
  },
  {
    icon: Layers,
    title: "API + browser hybrid",
    body: "One plan JSON: HTTP contract steps and Playwright UI steps share variables in the same case.",
  },
  {
    icon: GitBranch,
    title: "Tests what changed",
    body: "Push a commit or open a PR — Greenlight reads the diff, writes targeted cases for the change, runs them on the right environment, and reports back to your PR and Teams.",
  },
];

const PersonalityWedges = () => (
  <section
    id="why-greenlight"
    className="border-y border-gray-200 dark:border-gray-800 bg-gray-50 dark:bg-gray-900"
    data-testid="marketing-wedges"
  >
    <div className="max-w-[1200px] mx-auto px-4 sm:px-6 lg:px-8 py-16 sm:py-20">
      <div className="text-[11px] font-mono uppercase tracking-[0.25em] text-emerald-700 text-center">
        Why teams pick Greenlight
      </div>
      <h2 className="font-heading text-3xl sm:text-4xl font-black tracking-tighter mt-2 text-center">
        Four concrete reasons — none of them “AI-powered testing.”
      </h2>
      <div className="mt-10 grid md:grid-cols-2 lg:grid-cols-4 gap-6">
        {WEDGES.map(({ icon: Icon, title, body }) => (
          <div
            key={title}
            className="bg-white dark:bg-gray-800 border border-gray-200 dark:border-gray-700 p-6"
          >
            <Icon size={22} className="text-emerald-600 mb-3" />
            <h3 className="font-heading text-lg font-bold">{title}</h3>
            <p className="mt-2 text-sm text-gray-600 dark:text-gray-300 leading-relaxed">{body}</p>
          </div>
        ))}
      </div>
    </div>
  </section>
);

const COMPARISON_ROWS = [
  { label: "Self-host + source available", gl: "Yes (NC license)", mabl: "No", testim: "No", diy: "Yes" },
  { label: "Published pricing", gl: "Yes (/pricing)", mabl: "Quote-only", testim: "Quote-only", diy: "Free (your time)" },
  { label: "Explainable heal + root cause", gl: "Built-in", mabl: "Partial", testim: "Partial", diy: "You build it" },
  { label: "API + UI in one plan", gl: "Native", mabl: "Yes", testim: "Browser-first", diy: "Separate tools" },
  { label: "Real Chromium (Playwright)", gl: "Yes", mabl: "Yes", testim: "Yes", diy: "Yes" },
  { label: "Visual ML baselines", gl: "Pixel diff + UI", mabl: "Industry lead", testim: "Strong", diy: "Add-on" },
  { label: "Chat-driven testing (Teams agent)", gl: "Built-in", mabl: "No", testim: "No", diy: "No" },
  { label: "Human take-over mid-run (captcha/OTP)", gl: "Built-in", mabl: "No", testim: "No", diy: "Manual" },
  { label: "Tests the diff of each commit/PR", gl: "Built-in", mabl: "Selection only", testim: "Partial", diy: "You build it" },
];

const CompetitorComparison = () => (
  <section id="comparison" className="max-w-[1200px] mx-auto px-4 sm:px-6 lg:px-8 py-16 sm:py-20" data-testid="marketing-comparison">
    <div className="text-[11px] font-mono uppercase tracking-[0.25em] text-emerald-700">
      Honest comparison
    </div>
    <h2 className="font-heading text-3xl sm:text-4xl font-black tracking-tighter mt-2">
      Greenlight vs the usual suspects.
    </h2>
    <p className="mt-3 text-sm text-gray-600 dark:text-gray-300 max-w-[640px]">
      We do not claim parity on enterprise visual ML or device grids. We win on sovereignty,
      explainability, and hybrid plans — see our{" "}
      <Link to="/pricing" className="text-emerald-700 font-semibold hover:underline">pricing</Link>{" "}
      and <Link to="/demo" className="text-emerald-700 font-semibold hover:underline">live demo</Link>.
    </p>
    <div className="mt-8 max-w-full overflow-x-auto overscroll-x-contain border border-gray-200 dark:border-gray-700">
      <table className="w-full text-sm text-left min-w-[640px]">
        <thead className="bg-gray-100 dark:bg-gray-800 font-mono text-[11px] uppercase tracking-wider">
          <tr>
            <th className="px-4 py-3">Criterion</th>
            <th className="px-4 py-3 text-emerald-800 dark:text-emerald-400">Greenlight</th>
            <th className="px-4 py-3">Mabl</th>
            <th className="px-4 py-3">Testim</th>
            <th className="px-4 py-3">DIY Playwright</th>
          </tr>
        </thead>
        <tbody>
          {COMPARISON_ROWS.map((row) => (
            <tr key={row.label} className="border-t border-gray-200 dark:border-gray-700">
              <td className="px-4 py-3 font-medium">{row.label}</td>
              <td className="px-4 py-3 text-emerald-800 dark:text-emerald-300">{row.gl}</td>
              <td className="px-4 py-3 text-gray-600 dark:text-gray-400">{row.mabl}</td>
              <td className="px-4 py-3 text-gray-600 dark:text-gray-400">{row.testim}</td>
              <td className="px-4 py-3 text-gray-600 dark:text-gray-400">{row.diy}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  </section>
);

// ---------- Product tour video ----------------------------------------

const ProductTour = () => {
  const videoRef = React.useRef(null);
  const [playing, setPlaying] = React.useState(true);

  const togglePlay = () => {
    const v = videoRef.current;
    if (!v) return;
    if (v.paused) {
      v.play();
      setPlaying(true);
      track("tour_play", {});
    } else {
      v.pause();
      setPlaying(false);
    }
  };

  return (
    <section
      className="border-y border-gray-200 bg-gradient-to-br from-gray-950 via-gray-900 to-emerald-950"
      data-testid="product-tour-section"
    >
      <div className="max-w-[1100px] mx-auto px-4 sm:px-6 lg:px-8 py-16 sm:py-20">
        <div className="text-center max-w-[720px] mx-auto">
          <div className="text-[11px] font-mono uppercase tracking-[0.25em] text-emerald-300">
            44-second tour
          </div>
          <h2 className="font-heading text-3xl sm:text-4xl font-black tracking-tighter mt-2 text-white">
            See the full flow, faster than your coffee gets cold.
          </h2>
          <p className="mt-3 text-sm sm:text-base text-gray-400 leading-relaxed">
            Landing → dashboard → CI/CD docs → Slack/Teams/Discord setup — end to end, no voiceover.
          </p>
        </div>

        <div
          className="relative mt-10 mx-auto max-w-[980px] border border-gray-800 bg-black shadow-[0_20px_60px_-20px_rgba(16,185,129,0.4)]"
          data-testid="product-tour-player"
        >
          {/* Chrome-style window bar for aesthetic framing */}
          <div className="flex items-center gap-1.5 px-4 py-2.5 border-b border-gray-800 bg-gray-900/60">
            <span className="w-2.5 h-2.5 rounded-full bg-red-400/80" />
            <span className="w-2.5 h-2.5 rounded-full bg-amber-400/80" />
            <span className="w-2.5 h-2.5 rounded-full bg-emerald-400/80" />
            <span className="ml-3 text-[10px] font-mono text-gray-500 tracking-wider">
              greenlightyourapp.com — product tour
            </span>
          </div>

          <video
            ref={videoRef}
            poster="/tour-poster.jpg"
            autoPlay
            muted
            loop
            playsInline
            preload="metadata"
            className="w-full block aspect-video bg-black"
            data-testid="product-tour-video"
          >
            {/* webm first — it covers Chromium (Chrome, Edge, headless) with
                a codec we fully control; mp4 (H.264) is the Safari/iOS
                fallback. Browsers pick the first supported <source>. */}
            <source src="/tour.webm" type="video/webm" />
            <source src="/tour.mp4" type="video/mp4" />
          </video>

          {/* Subtle pause toggle — autoplay is the default, but respectful
              of anyone who wants to freeze the frame */}
          <button
            type="button"
            onClick={togglePlay}
            aria-label={playing ? "Pause tour" : "Play tour"}
            data-testid="product-tour-toggle"
            className="absolute bottom-3 right-3 px-3 py-1.5 text-[11px] font-mono uppercase tracking-wider bg-black/70 text-white border border-white/20 hover:bg-black/90 hover:border-emerald-400 transition-colors"
          >
            {playing ? "❚❚ Pause" : "▶ Play"}
          </button>
        </div>

        <div className="mt-8 text-center">
          <Link
            to="/login?mode=register"
            onClick={() => track("cta_click", { location: "tour_cta", variant: "signup" })}
            className="inline-flex items-center gap-2 bg-emerald-500 hover:bg-emerald-400 text-gray-950 text-sm font-semibold px-5 py-2.5 transition-colors"
            data-testid="product-tour-cta"
          >
            Try it yourself — free <ArrowRight size={14} />
          </Link>
        </div>
      </div>
    </section>
  );
};

// ---------- Trust bar --------------------------------------------------

const TrustBar = () => (
  <section className="border-y border-gray-200 dark:border-gray-800 bg-gray-50/60 dark:bg-gray-900/60">
    <div className="max-w-[1200px] mx-auto px-4 sm:px-6 lg:px-8 py-5 flex items-center justify-between gap-4 flex-wrap text-[11px] font-mono uppercase tracking-[0.25em] text-gray-500 dark:text-gray-400">
      <span data-testid="trust-line">
        Built for teams that ship daily.
      </span>
      <div className="flex items-center gap-5 flex-wrap">
        <span className="flex items-center gap-1.5">
          <GitBranch size={13} /> GitHub
        </span>
        <span className="flex items-center gap-1.5">
          <GitBranch size={13} /> GitLab
        </span>
        <span className="flex items-center gap-1.5">
          <Workflow size={13} /> CircleCI
        </span>
        <span className="flex items-center gap-1.5">
          <Workflow size={13} /> Azure DevOps
        </span>
        <span className="flex items-center gap-1.5">
          <Bell size={13} /> Slack · Teams · Discord · Resend
        </span>
      </div>
    </div>
  </section>
);

// ---------- Feature grid ----------------------------------------------

const FEATURES = [
  {
    icon: Sparkles,
    title: "AI generates your first test plan",
    body:
      "Point Greenlight at a URL. Your own LLM key (any model via OpenRouter) reads the DOM, infers user flows, and authors modules → groups → cases you can edit.",
  },
  {
    icon: Wand2,
    title: "Self-healing selectors",
    body:
      "When a selector breaks, the AI sees the failure context, rewrites it, and re-runs — no human in the loop. Tracked in a self-heal ledger.",
  },
  {
    icon: GitBranch,
    title: "Pipelines, not bolt-ons",
    body:
      "Paste-ready YAML for GitHub Actions, GitLab CI, CircleCI, and Azure DevOps — with your project ID + branch rules pre-wired.",
  },
  {
    icon: Zap,
    title: "Live execution, not a wait screen",
    body:
      "Pause, resume, or force-abort a run mid-step. Every case streams screenshots, console logs, and network so you can debug live.",
  },
  {
    icon: MousePointer2,
    title: "Take control mid-run",
    body:
      "Captcha? OTP? Click Take Control and your mouse and keyboard drive the live Chromium page — solve it, release, and the run carries on. No VNC setup.",
  },
  {
    icon: MessageSquare,
    title: "Chat with Greenlight in Teams",
    body:
      "Ask the agent for run status, release-ready reports, or to test a project — right from Microsoft Teams. It proposes, you approve, every action audited.",
  },
  {
    icon: BarChart3,
    title: "Analytics built for humans",
    body:
      "Failure clusters classified as Product / Runner / Flaky / Network. AI token spend broken down per module, group, and case.",
  },
  {
    icon: Gauge,
    title: "Parallel runs, distributed workers",
    body:
      "Wave-scheduled cases across chromium / firefox / webkit, backed by a worker queue that scales from one box to a fleet — self-hosted or cloud.",
  },
  {
    icon: LifeBuoy,
    title: "Ticketing + customer analytics",
    body:
      "Built-in feedback, tickets, threaded conversations — plus an admin view of top customers by usage and spend. One less SaaS to buy.",
  },
];

const FeatureGrid = () => (
  <section
    id="features"
    className="py-20 sm:py-28 max-w-[1200px] mx-auto px-4 sm:px-6 lg:px-8"
  >
    <div className="flex items-end justify-between flex-wrap gap-4 mb-10">
      <div>
        <div className="text-[11px] font-mono uppercase tracking-[0.25em] text-emerald-700">
          What you get
        </div>
        <h2 className="font-heading text-3xl sm:text-4xl font-black tracking-tighter mt-2">
          QA that keeps up with the speed of your team.
        </h2>
      </div>
      <p className="max-w-[420px] text-sm text-gray-600 dark:text-gray-400">
        Every feature below is shipped, tested, and part of the free tier.
        No enterprise gating, no "contact sales" dance.
      </p>
    </div>

    <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
      {FEATURES.map((f, i) => {
        const Icon = f.icon;
        return (
          <div
            key={f.title}
            className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 p-5 hover:border-emerald-400 dark:hover:border-emerald-500 transition-colors"
            data-testid={`feature-${i}`}
          >
            <div className="flex items-center justify-center w-10 h-10 bg-emerald-50 text-emerald-700 border border-emerald-200">
              <Icon size={18} />
            </div>
            <h3 className="font-heading text-lg font-bold mt-4">{f.title}</h3>
            <p className="text-sm text-gray-600 dark:text-gray-300 mt-2 leading-relaxed">
              {f.body}
            </p>
          </div>
        );
      })}
    </div>
  </section>
);

// ---------- How it works ----------------------------------------------

const STEPS = [
  {
    n: "01",
    icon: Terminal,
    title: "Add your URL",
    body:
      "One-minute onboarding. Add the URL, optional login creds (encrypted at rest), and Greenlight's auth-discovery takes care of the rest.",
  },
  {
    n: "02",
    icon: Sparkles,
    title: "AI discovers & writes cases",
    body:
      "Greenlight crawls the app, infers flows, and generates a test plan structured as modules → groups → cases. Edit or regenerate anytime.",
  },
  {
    n: "03",
    icon: Play,
    title: "Run — manually, scheduled, or on PR",
    body:
      "Headless Playwright executes the plan. Watch it live, take control when a captcha or OTP needs a human, and let fails block your CI automatically.",
  },
  {
    n: "04",
    icon: Shield,
    title: "Green means go",
    body:
      "Priority-routed alerts (Slack, Microsoft Teams, Discord, email), auto-healed selectors, and a full audit trail so the next PR is just as safe as the last.",
  },
];

const HowItWorks = () => (
  <section id="how" className="bg-gray-50 dark:bg-gray-900 border-y border-gray-200 dark:border-gray-800">
    <div className="max-w-[1200px] mx-auto px-4 sm:px-6 lg:px-8 py-20 sm:py-28">
      <div className="text-[11px] font-mono uppercase tracking-[0.25em] text-emerald-700">
        From URL to "safe to ship" in 4 steps
      </div>
      <h2 className="font-heading text-3xl sm:text-4xl font-black tracking-tighter mt-2 max-w-[720px]">
        A QA team in your terminal. Without hiring a QA team.
      </h2>

      <ol className="mt-10 grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-5">
        {STEPS.map((s, i) => {
          const Icon = s.icon;
          return (
            <li
              key={s.n}
              className="relative bg-white dark:bg-gray-800 border border-gray-200 dark:border-gray-700 p-5"
              data-testid={`step-${i}`}
            >
              <div className="absolute -top-3 left-5 text-[10px] font-mono font-bold tracking-[0.25em] bg-emerald-600 text-white px-2 py-0.5">
                {s.n}
              </div>
              <Icon size={20} className="text-emerald-600" />
              <h3 className="font-heading text-base font-bold mt-4">
                {s.title}
              </h3>
              <p className="text-sm text-gray-600 dark:text-gray-300 mt-2 leading-relaxed">
                {s.body}
              </p>
            </li>
          );
        })}
      </ol>
    </div>
  </section>
);

// ---------- Code showcase ----------------------------------------------

const CodeShowcase = () => (
  <section className="max-w-[1200px] mx-auto px-4 sm:px-6 lg:px-8 py-20 sm:py-24">
    <div className="grid lg:grid-cols-12 gap-10 items-center">
      <div className="lg:col-span-5 min-w-0">
        <div className="text-[11px] font-mono uppercase tracking-[0.25em] text-emerald-700">
          Drop-in CI
        </div>
        <h2 className="font-heading text-3xl sm:text-4xl font-black tracking-tighter mt-2">
          Works with whatever CI you already have.
        </h2>
        <p className="mt-4 text-sm text-gray-600 dark:text-gray-300 max-w-[520px]">
          One-click download of a{" "}
          <code className="font-mono bg-gray-100 dark:bg-gray-700 px-1.5 py-0.5 text-[12px]">
            .yml
          </code>{" "}
          tailored to your project — with branch rules, artifact uploads, and a
          non-zero exit on failure already wired. A typical pipeline run finishes in about 10 minutes.
        </p>
        <div className="mt-5 flex flex-wrap items-center gap-2">
          {["GitHub Actions", "GitLab CI", "CircleCI", "Azure DevOps"].map(
            (t) => (
              <span
                key={t}
                className="text-[11px] font-mono uppercase tracking-wider px-2 py-1 bg-emerald-50 text-emerald-700 border border-emerald-200"
              >
                {t}
              </span>
            )
          )}
        </div>
      </div>

      <div className="lg:col-span-7 min-w-0">
        <div
          className="max-w-full overflow-hidden bg-gray-950 text-gray-100 border border-gray-800 shadow-xl"
          data-testid="marketing-code"
        >
          <div className="flex items-center justify-between px-3 py-1.5 border-b border-gray-800 text-[10px] font-mono uppercase tracking-wider text-gray-400">
            <span>.github/workflows/greenlight.yml</span>
            <span className="text-emerald-400">ready to paste</span>
          </div>
          <pre className="max-w-full px-4 py-4 text-[12px] leading-relaxed overflow-x-auto whitespace-pre-wrap">
            <code>{`name: QA · checkout-flow

on: [pull_request]

jobs:
  greenlight:
    runs-on: ubuntu-latest
    steps:
      - name: Trigger Greenlight run
        run: |
          EXEC=$(curl -sS -X POST \\
            "https://api.greenlightyourapp.com/projects/$PROJECT/execute" \\
            -H "Content-Type: application/json" \\
            -d '{"trigger":"cicd"}' | jq -r '.id')
      - name: Wait for verdict
        run: |
          while true; do
            S=$(curl -sS ".../executions/$EXEC" | jq -r '.status')
            case "$S" in passed|failed|stopped) break ;; esac
            sleep 5
          done
          [ "$S" = "passed" ] || exit 1`}</code>
          </pre>
        </div>
      </div>
    </div>
  </section>
);

// ---------- Stats ------------------------------------------------------

const Stats = () => (
  <section className="bg-emerald-600 text-white">
    <div className="max-w-[1200px] mx-auto px-4 sm:px-6 lg:px-8 py-14 grid grid-cols-2 md:grid-cols-4 gap-8">
      {/* Honest-numbers rule: every figure here must be verifiable in
          the product (no invented benchmark multipliers). */}
      {[
        ["~10 min", "from PR open to verdict"],
        ["25–50", "tests AI-written from one URL"],
        ["3", "engines — chromium · firefox · webkit"],
        ["$0", "to start — free tier forever"],
      ].map(([n, l], i) => (
        <div key={n} data-testid={`stat-${i}`}>
          <div className="font-heading text-4xl sm:text-5xl font-black tracking-tighter">
            {n}
          </div>
          <div className="text-sm opacity-90 mt-1 font-mono">{l}</div>
        </div>
      ))}
    </div>
  </section>
);

// ---------- Integrations ---------------------------------------------

const Integrations = [
  "GitHub",
  "GitLab",
  "CircleCI",
  "Azure DevOps",
  "Slack",
  "Microsoft Teams",
  "Discord",
  "Resend",
  "OpenRouter",
  "Claude",
  "GPT",
  "Gemini",
  "Playwright",
];

const IntegrationsStrip = () => (
  <section
    id="integrations"
    className="max-w-[1200px] mx-auto px-4 sm:px-6 lg:px-8 py-20 sm:py-24"
  >
    <div className="flex items-end justify-between flex-wrap gap-4 mb-10">
      <div>
        <div className="text-[11px] font-mono uppercase tracking-[0.25em] text-emerald-700">
          Plays well with others
        </div>
        <h2 className="font-heading text-3xl sm:text-4xl font-black tracking-tighter mt-2">
          Integrations out of the box.
        </h2>
      </div>
      <p className="max-w-[420px] text-sm text-gray-600 dark:text-gray-300">
        Bring your existing stack. Greenlight uses your OpenRouter key for
        any LLM and ships emails via Resend.
      </p>
    </div>
    <div className="flex flex-wrap gap-2" data-testid="marketing-integrations">
      {Integrations.map((t) => (
        <span
          key={t}
          className="inline-flex items-center gap-1.5 text-sm font-mono px-3 py-2 border border-gray-300 dark:border-gray-600 bg-white dark:bg-gray-800 hover:border-emerald-500 transition-colors"
        >
          <Cpu size={12} className="text-emerald-600" />
          {t}
        </span>
      ))}
    </div>
  </section>
);

// ---------- FAQ --------------------------------------------------------
// (FAQS source-of-truth lives in lib/faqs.js — shared with the in-app
// HelpPage so the two never drift.)

const FAQ = () => (
  <section className="bg-gray-50 dark:bg-gray-900 border-y border-gray-200 dark:border-gray-800">
    <div className="max-w-[900px] mx-auto px-4 sm:px-6 lg:px-8 py-20 sm:py-24">
      <div className="text-[11px] font-mono uppercase tracking-[0.25em] text-emerald-700 text-center">
        FAQ
      </div>
      <h2 className="font-heading text-3xl sm:text-4xl font-black tracking-tighter mt-2 text-center">
        Everything you'd ask a sales engineer — without the call.
      </h2>
      <p className="mt-3 text-center text-sm text-gray-600 dark:text-gray-400 max-w-[640px] mx-auto">
        Still stuck?{" "}
        <Link to="/login?mode=register" className="text-emerald-700 font-semibold hover:underline">
          Spin up a free account
        </Link>{" "}
        and try your own URL. It's the fastest way to know if Greenlight fits.
      </p>
      <div className="mt-8 space-y-8" data-testid="marketing-faqs">
        {faqsByCategory().map((cat) => (
          <div key={cat.key} data-testid={`marketing-faq-cat-${cat.key}`}>
            <h4 className="text-[10px] uppercase tracking-[0.25em] text-emerald-700 font-mono mb-3">
              {cat.label}
            </h4>
            <div className="space-y-2">
              {cat.items.map((f, i) => (
                <details
                  key={i}
                  className="bg-white dark:bg-gray-800 dark:text-gray-200 border border-gray-200 dark:border-gray-700 p-4 group"
                  data-testid={`marketing-faq-${cat.key}-${i}`}
                >
                  <summary className="cursor-pointer list-none flex items-center justify-between gap-3">
                    <span className="font-semibold text-sm dark:text-gray-100">{f.q}</span>
                    <span className="text-xl text-gray-400 group-open:rotate-45 transition-transform">
                      +
                    </span>
                  </summary>
                  <p className="mt-3 text-sm text-gray-600 dark:text-gray-300 leading-relaxed">
                    <RichInline text={f.a} />
                  </p>
                </details>
              ))}
            </div>
          </div>
        ))}
      </div>
      {/* JSON-LD so Google indexes the FAQ answers as rich results.
          The payload is JSON.stringify of a hardcoded FAQS array — no
          user-controlled input crosses this boundary, so DOMPurify is
          intentionally NOT applied (it would strip the <script> tag and
          break SEO). Reviewed for XSS audit. */}
      <script
        type="application/ld+json"
        // eslint-disable-next-line react/no-danger
        dangerouslySetInnerHTML={{
          __html: JSON.stringify({
            "@context": "https://schema.org",
            "@type": "FAQPage",
            mainEntity: FAQS.map((f) => ({
              "@type": "Question",
              name: f.q,
              acceptedAnswer: {
                "@type": "Answer",
                text: f.a.replace(/[*`\[\]()]|\([^)]+\)/g, ""),
              },
            })),
          }),
        }}
      />
    </div>
  </section>
);

// ---------- CTA --------------------------------------------------------

const CTA = () => (
  <section className="max-w-[1200px] mx-auto px-4 sm:px-6 lg:px-8 py-20 sm:py-28">
    <div className="relative overflow-hidden border border-emerald-300 dark:border-emerald-800 bg-emerald-50 dark:bg-emerald-950 px-8 py-14 sm:px-14 sm:py-16">
      <div className="absolute -top-20 -right-20 w-[320px] h-[320px] rounded-full bg-emerald-200/60 dark:bg-emerald-800/30 blur-3xl pointer-events-none" />
      <div className="relative max-w-[720px]">
        <h2 className="font-heading text-3xl sm:text-4xl lg:text-5xl font-black tracking-tighter dark:text-gray-100">
          Stop guessing whether the deploy will break.
        </h2>
        <p className="mt-4 text-sm sm:text-base text-gray-700 dark:text-gray-200 max-w-[560px]">
          Two minutes to wire it up. Zero headcount. One green light between
          you and production.
        </p>
        <div className="mt-6 flex flex-wrap gap-3">
          <Link
            to="/login?mode=register"
            onClick={() => track("cta_click", { location: "footer_cta", variant: "primary" })}
            className="inline-flex items-center gap-2 bg-emerald-600 hover:bg-emerald-700 text-white px-5 py-3 text-sm font-semibold transition-colors"
            data-testid="footer-cta-primary"
          >
            Create your free account <ArrowRight size={14} />
          </Link>
          <Link
            to="/cicd"
            onClick={() => track("cta_click", { location: "footer_cta", variant: "docs" })}
            className="inline-flex items-center gap-2 border border-emerald-700 dark:border-emerald-600 text-emerald-800 dark:text-emerald-300 hover:bg-emerald-100 dark:hover:bg-emerald-900 px-5 py-3 text-sm font-semibold"
            data-testid="footer-cta-secondary"
          >
            See the CI/CD docs
          </Link>
        </div>
      </div>
    </div>
  </section>
);

// ---------- Footer -----------------------------------------------------
// (shared MarketingFooter lives in components/MarketingChrome.jsx)
