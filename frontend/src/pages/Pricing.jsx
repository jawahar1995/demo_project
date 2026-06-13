import React, { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { MarketingTopNav, MarketingFooter } from "../components/MarketingChrome";
import { api } from "../lib/api";
import { useAuth } from "../lib/AuthContext";
import { track } from "../lib/analytics";
import { CheckCircle2, ArrowRight, CreditCard, Server, ShieldCheck, HelpCircle } from "lucide-react";
import { toast } from "sonner";
import BillingQuantityPicker from "../components/BillingQuantityPicker";

export default function Pricing() {
  const { isAuthed, loading, refreshSession } = useAuth();
  const [searchParams] = useSearchParams();
  const [cfg, setCfg] = useState(null);
  const [cfgLoading, setCfgLoading] = useState(true);
  const [cfgError, setCfgError] = useState(false);
  const [busy, setBusy] = useState(false);
  const [seats, setSeats] = useState(1);
  const [projects, setProjects] = useState(1);
  const units = Math.max(1, seats * projects);

  useEffect(() => {
    refreshSession?.();
  }, [refreshSession]);

  useEffect(() => {
    let alive = true;
    setCfgLoading(true);
    api
      .getBillingConfig()
      .then((data) => {
        if (!alive) return;
        setCfg(data || { enabled: false });
        setCfgError(false);
      })
      .catch(() => {
        if (!alive) return;
        setCfg({ enabled: false });
        setCfgError(true);
      })
      .finally(() => {
        if (alive) setCfgLoading(false);
      });
    return () => {
      alive = false;
    };
  }, []);

  const checkoutToastHandled = useRef(false);

  useEffect(() => {
    if (checkoutToastHandled.current) return;
    const success = searchParams.get("success") === "1";
    const canceled = searchParams.get("canceled") === "1";
    if (!success && !canceled) return;

    checkoutToastHandled.current = true;

    const toastKey = success ? "gl_pricing_success_toast" : "gl_pricing_canceled_toast";
    if (!sessionStorage.getItem(toastKey)) {
      sessionStorage.setItem(toastKey, "1");
      if (success) toast.success("Subscription started — thank you!");
      else toast.message("Checkout canceled — no charge.");
      setTimeout(() => sessionStorage.removeItem(toastKey), 15000);
    }

    const next = new URLSearchParams(searchParams);
    next.delete("success");
    next.delete("canceled");
    window.history.replaceState(
      {},
      "",
      `/pricing${next.toString() ? `?${next}` : ""}`,
    );
  }, [searchParams]);

  const startCheckout = async () => {
    if (loading) return;
    if (!isAuthed) {
      track("cta_click", { location: "pricing", variant: "sign_in_for_checkout" });
      window.location.href = "/login?next=/pricing";
      return;
    }
    setBusy(true);
    try {
      const origin = window.location.origin;
      const { url } = await api.createBillingCheckoutSession({
        seats,
        projects,
        success_url: `${origin}/billing?success=1&session_id={CHECKOUT_SESSION_ID}`,
        cancel_url: `${origin}/billing?canceled=1`,
      });
      track("pricing_checkout_started", {});
      if (url) window.location.href = url;
      else toast.error("No checkout URL returned.");
    } catch (e) {
      const msg = e?.response?.data?.detail || e?.message || "Checkout unavailable";
      toast.error(typeof msg === "string" ? msg : "Checkout unavailable");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="min-h-screen bg-white dark:bg-gray-950 text-gray-900 dark:text-gray-100">
      <MarketingTopNav activeHash="pricing" />
      <section className="max-w-[900px] mx-auto px-4 sm:px-6 lg:px-8 py-16 sm:py-24">
        <div className="text-[11px] font-mono uppercase tracking-[0.25em] text-emerald-700 text-center">
          Pricing
        </div>
        <h1 className="font-heading text-4xl sm:text-5xl font-black tracking-tighter mt-3 text-center">
          One plan. No sales call.
        </h1>
        <p className="mt-4 text-center text-gray-600 dark:text-gray-300 max-w-[560px] mx-auto text-sm sm:text-base">
          Self-host under Polyform NC for free. <strong className="font-semibold">Greenlight PRO</strong> is
          for commercial production — billed per seat × active project per month.
        </p>

        <div className="mt-12 grid gap-5 lg:grid-cols-2 items-stretch">
          <div
            className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-900 p-8 sm:p-10"
            data-testid="pricing-free-card"
          >
            <div className="flex items-start justify-between gap-4">
              <div>
                <h2 className="font-heading text-2xl font-black">Free self-host</h2>
                <p className="text-sm text-gray-600 dark:text-gray-300 mt-1">
                  For individuals, evaluation, and noncommercial use.
                </p>
              </div>
              <Server size={22} className="text-gray-500" />
            </div>
            <div className="mt-6 font-heading text-3xl font-black">$0</div>
            <div className="text-xs font-mono text-gray-500 mt-1">No credit card</div>
            <ul className="mt-8 space-y-2 text-sm">
              {[
                "Run Greenlight on your own infrastructure",
                "AI plan generation and Playwright execution",
                "Timeline V2, reports, and self-healing selectors",
                "Use your MongoDB, storage, and LLM key",
                "Polyform Noncommercial license",
              ].map((t) => (
                <li key={t} className="flex items-start gap-2">
                  <CheckCircle2 size={16} className="text-emerald-600 mt-0.5 shrink-0" />
                  <span>{t}</span>
                </li>
              ))}
            </ul>
            <Link
              to="/login?mode=register"
              className="mt-8 inline-flex items-center gap-2 border border-gray-300 dark:border-gray-600 px-5 py-3 text-sm font-semibold hover:border-gray-400"
              data-testid="pricing-free-start-btn"
            >
              Start free <ArrowRight size={14} />
            </Link>
          </div>

          <div
            className="border-2 border-emerald-500 dark:border-emerald-600 bg-emerald-50/50 dark:bg-emerald-950/40 p-8 sm:p-10"
            data-testid="pricing-pro-card"
          >
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div>
              <h2 className="font-heading text-2xl font-black">{cfg?.price_label || "Greenlight PRO"}</h2>
              <p className="text-sm text-gray-600 dark:text-gray-300 mt-1">
                Commercial license · seats × projects · email support
              </p>
            </div>
            <div className="text-right">
              <div className="font-heading text-2xl sm:text-3xl font-black text-emerald-700 dark:text-emerald-400 leading-tight">
                {cfgLoading
                  ? "Loading price..."
                  : cfgError
                    ? "Price unavailable"
                    : cfg?.unit_price_label || "Configured in Stripe"}
              </div>
              <div className="text-xs font-mono text-gray-500 mt-1">Billed monthly · cancel anytime</div>
            </div>
          </div>

          <ul className="mt-8 space-y-2 text-sm">
            {[
              "One billable unit = one seat on one active project",
              "PRO runs jump the queue — priority claim ahead of free-tier executions",
              "Same product: real Chromium, explainable heal, hybrid API+UI",
              "Commit & PR-triggered testing of what changed, reports back to GitHub, Slack, and Teams",
              "Teams chat agent — ask for status, reports, or propose runs from chat",
              "Watch runs live and take control for captchas, OTPs, manual checks",
              "Priority email support",
              "Self-host or cloud — your Mongo, your LLM key",
              "Grandfathered launch pricing for early PRO subscribers",
            ].map((t) => (
              <li key={t} className="flex items-start gap-2">
                <CheckCircle2 size={16} className="text-emerald-600 mt-0.5 shrink-0" />
                <span>{t}</span>
              </li>
            ))}
          </ul>

          {cfg?.enabled && isAuthed && !loading && (
            <div className="mt-8">
              <BillingQuantityPicker
                seats={seats}
                projects={projects}
                onSeatsChange={setSeats}
                onProjectsChange={setProjects}
                maxSeats={cfg?.max_seats || 50}
                maxProjects={cfg?.max_projects || 50}
                unitPriceLabel={cfg?.unit_price_label}
                disabled={busy}
                idPrefix="pricing"
              />
            </div>
          )}

          <div className="mt-8 flex flex-wrap gap-3">
            {cfg?.enabled ? (
              <button
                type="button"
                disabled={busy || loading || cfgLoading}
                onClick={startCheckout}
                className="inline-flex items-center gap-2 bg-emerald-600 hover:bg-emerald-700 disabled:opacity-60 text-white px-5 py-3 text-sm font-semibold"
                data-testid="pricing-checkout-btn"
              >
                <CreditCard size={16} />
                {busy
                  ? "Redirecting…"
                  : loading
                    ? "Checking session…"
                    : isAuthed
                      ? `Subscribe to PRO — ${units} unit${units === 1 ? "" : "s"}`
                      : "Sign in to subscribe"}
                <ArrowRight size={14} />
              </button>
            ) : (
              <p className="text-sm text-amber-800 dark:text-amber-200 bg-amber-50 dark:bg-amber-950 border border-amber-200 dark:border-amber-800 px-4 py-3 font-mono">
                {cfgError
                  ? "Pricing config could not be loaded. Try again before subscribing."
                  : "Stripe is not configured on this deployment. Set STRIPE_SECRET_KEY and STRIPE_PRICE_ID in backend/.env."}
              </p>
            )}
            <Link
              to="/#comparison"
              className="inline-flex items-center gap-2 border border-gray-300 dark:border-gray-600 px-5 py-3 text-sm font-semibold"
            >
              Compare vs Mabl &amp; Testim
            </Link>
          </div>
        </div>

        {/* v1.1.x — managed-cloud demand signal (P1 item 5) */}
        </div>

        <CloudWaitlist />

        <PricingFaq />

        <p className="mt-8 text-center text-xs text-gray-500 dark:text-gray-400 font-mono max-w-[640px] mx-auto">
          Evaluating for internal QA? Use the{" "}
          <Link to="/login?mode=register" className="text-emerald-700 underline">free NC license</Link>
          . Pro is for teams shipping commercial products on customer infrastructure.
        </p>
      </section>
      <MarketingFooter />
    </div>
  );
}

/* Managed-cloud waitlist — zero-commitment email capture so we can size
   demand for a hosted Greenlight before building multi-tenant cloud. */
function PricingFaq() {
  const rows = [
    {
      q: "Can I use Greenlight for free?",
      a: "Yes. Self-hosted noncommercial use is free under the included license. Commercial production use needs PRO.",
    },
    {
      q: "Why does the PRO price load from billing config?",
      a: "The page uses the live deployment billing configuration so it does not show stale hardcoded pricing.",
    },
    {
      q: "Is annual billing available?",
      a: "Monthly billing is live today. Annual billing is handled by invoice until it is exposed in checkout.",
    },
  ];
  return (
    <div className="mt-10 border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-900 p-6" data-testid="pricing-faq">
      <div className="flex items-center gap-2">
        <HelpCircle size={16} className="text-emerald-600" />
        <h3 className="font-heading text-lg font-black">FAQ</h3>
      </div>
      <div className="mt-4 grid gap-4 sm:grid-cols-3">
        {rows.map((row) => (
          <div key={row.q} className="text-sm">
            <div className="font-semibold flex items-start gap-1.5">
              <ShieldCheck size={14} className="text-emerald-600 mt-0.5 shrink-0" />
              {row.q}
            </div>
            <p className="mt-1 text-gray-600 dark:text-gray-300">{row.a}</p>
          </div>
        ))}
      </div>
    </div>
  );
}

function CloudWaitlist() {
  const [email, setEmail] = React.useState("");
  const [done, setDone] = React.useState(false);
  const [busy, setBusy] = React.useState(false);

  const submit = async (e) => {
    e.preventDefault();
    if (!email.trim()) return;
    setBusy(true);
    try {
      await api.joinWaitlist(email.trim());
      setDone(true);
      track("cloud_waitlist_joined", {});
    } catch (err) {
      const msg = err?.response?.data?.detail;
      toast.error(typeof msg === "string" ? msg : "Couldn't join the waitlist — try again");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      className="mt-10 border border-gray-200 dark:border-gray-700 bg-gray-50 dark:bg-gray-900 p-6 text-center"
      data-testid="cloud-waitlist"
    >
      <div className="text-[11px] font-mono uppercase tracking-[0.25em] text-emerald-700">
        Don't want to self-host?
      </div>
      <h3 className="font-heading text-xl font-black tracking-tight mt-1">
        Greenlight Cloud — managed hosting, coming soon.
      </h3>
      <p className="mt-1.5 text-sm text-gray-600 dark:text-gray-300 max-w-[480px] mx-auto">
        Same product, run by us: browsers, workers, and storage included. Join the
        waitlist and we'll email you when early access opens. No spam, no commitment.
      </p>
      {done ? (
        <p className="mt-4 text-sm font-semibold text-emerald-700 dark:text-emerald-400" data-testid="cloud-waitlist-done">
          ✓ You're on the list — we'll be in touch.
        </p>
      ) : (
        <form onSubmit={submit} className="mt-4 flex items-center justify-center gap-2 flex-wrap">
          <input
            type="email"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="you@company.com"
            className="h-10 w-64 px-3 text-sm border border-gray-300 dark:border-gray-600 bg-white dark:bg-gray-800 dark:text-gray-100"
            data-testid="cloud-waitlist-email"
          />
          <button
            type="submit"
            disabled={busy}
            className="h-10 px-4 bg-emerald-600 hover:bg-emerald-700 disabled:opacity-60 text-white text-sm font-semibold"
            data-testid="cloud-waitlist-submit"
          >
            {busy ? "Joining…" : "Join the waitlist"}
          </button>
        </form>
      )}
    </div>
  );
}
