import React, { useState } from "react";
import { Link } from "react-router-dom";
import { MarketingTopNav, MarketingFooter } from "../components/MarketingChrome";
import {
  getDemoStubLoginUrl,
  getDemoWizardPath,
  DEMO_STUB_CREDENTIALS,
} from "../lib/demo";
import { useAuth } from "../lib/AuthContext";
import { track } from "../lib/analytics";
import { Play, Sparkles, ExternalLink, ArrowRight, Copy, Check } from "lucide-react";
import { toast } from "sonner";

function CopyBtn({ text, label, testId }) {
  const [ok, setOk] = useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setOk(true);
      toast.success(`Copied ${label}`);
      setTimeout(() => setOk(false), 2000);
    } catch {
      toast.error("Copy failed");
    }
  };
  return (
    <button
      type="button"
      onClick={copy}
      className="inline-flex items-center gap-1 text-[11px] font-mono text-emerald-700 hover:underline"
      data-testid={testId}
    >
      {ok ? <Check size={12} /> : <Copy size={12} />}
      {label}
    </button>
  );
}

const STEPS = [
  {
    n: 1,
    title: "Open the demo app",
    body: "Static HTML at /demo-stub — no backend, nothing to break. Sign in with demo / demo-secret.",
  },
  {
    n: 2,
    title: "Run the onboarding wizard",
    body: "We pre-fill the demo URL, form auth, and a sample flow description.",
  },
  {
    n: 3,
    title: "Watch your first execution",
    body: "Greenlight generates a plan and runs Playwright against the stub — not your prod app.",
  },
];

export default function Demo() {
  const { isAuthed } = useAuth();
  const stubUrl = getDemoStubLoginUrl();
  const wizardHref = isAuthed ? getDemoWizardPath() : `/login?next=${encodeURIComponent(getDemoWizardPath())}`;

  return (
    <div className="min-h-screen bg-white dark:bg-gray-950 text-gray-900 dark:text-gray-100">
      <MarketingTopNav />
      <section className="max-w-[960px] mx-auto px-4 sm:px-6 lg:px-8 py-16 sm:py-24">
        <div
          className="inline-flex items-center gap-2 text-[11px] font-mono uppercase tracking-[0.2em] text-emerald-700 bg-emerald-50 border border-emerald-200 px-2 py-1"
          data-testid="demo-pill"
        >
          <Sparkles size={12} /> Dedicated demo app — runs against our sandbox, not your site
        </div>
        <h1 className="font-heading text-4xl sm:text-5xl font-black tracking-tighter mt-5">
          Try Greenlight in two minutes.
        </h1>
        <p className="mt-4 text-gray-600 dark:text-gray-300 max-w-[600px] text-sm sm:text-base">
          A safe sandbox for your first run: point Greenlight at our bundled
          “Acme Billing” demo app — real login form, real flows — instead of
          experimenting on your production site.
        </p>

        <ol className="mt-10 space-y-4" data-testid="demo-steps">
          {STEPS.map((s) => (
            <li
              key={s.n}
              className="flex gap-4 border border-gray-200 dark:border-gray-700 p-4"
            >
              <span className="font-mono text-lg font-bold text-emerald-600 shrink-0">
                {s.n}
              </span>
              <div>
                <div className="font-semibold">{s.title}</div>
                <p className="text-sm text-gray-600 dark:text-gray-400 mt-1">{s.body}</p>
              </div>
            </li>
          ))}
        </ol>

        <div className="mt-10 grid sm:grid-cols-2 gap-4">
          <a
            href={stubUrl}
            target="_blank"
            rel="noopener noreferrer"
            onClick={() => track("demo_stub_opened", { location: "demo_page" })}
            className="border border-gray-200 dark:border-gray-700 p-6 hover:border-emerald-500 transition-colors"
            data-testid="demo-open-stub"
          >
            <ExternalLink size={20} className="text-emerald-600" />
            <h2 className="font-heading text-lg font-bold mt-3">Open the demo app</h2>
            <p className="text-sm text-gray-600 dark:text-gray-400 mt-2">
              Login:{" "}
              <span className="font-mono">
                {DEMO_STUB_CREDENTIALS.username} / {DEMO_STUB_CREDENTIALS.password}
              </span>
            </p>
            <div className="mt-3">
              <CopyBtn text={stubUrl} label="Copy stub URL" testId="demo-copy-stub-url" />
            </div>
          </a>

          <Link
            to={wizardHref}
            onClick={() => track("cta_click", { location: "demo_page", variant: "wizard" })}
            className="border border-emerald-400 dark:border-emerald-700 bg-emerald-50 dark:bg-emerald-950 p-6 hover:bg-emerald-100 dark:hover:bg-emerald-900 transition-colors"
            data-testid="demo-wizard-cta"
          >
            <Play size={20} className="text-emerald-600" />
            <h2 className="font-heading text-lg font-bold mt-3">Run the onboarding wizard</h2>
            <p className="text-sm text-gray-600 dark:text-gray-300 mt-2">
              Creates a demo project, saves form auth, and jumps to plan generation.
            </p>
            <span className="inline-flex items-center gap-1 mt-4 text-sm font-semibold text-emerald-800 dark:text-emerald-300">
              Start wizard <ArrowRight size={14} />
            </span>
          </Link>
        </div>

        <p className="mt-10 text-xs font-mono text-gray-500 flex flex-wrap items-center gap-3">
          <span>Stub: {stubUrl}</span>
          <CopyBtn
            text={`${DEMO_STUB_CREDENTIALS.username}\t${DEMO_STUB_CREDENTIALS.password}`}
            label="Copy credentials"
            testId="demo-copy-creds"
          />
        </p>
      </section>
      <MarketingFooter />
    </div>
  );
}