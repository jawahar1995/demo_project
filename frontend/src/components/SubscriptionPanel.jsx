import React, { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api";
import { useAuth } from "../lib/AuthContext";
import { toast } from "sonner";
import BillingQuantityPicker from "./BillingQuantityPicker";
import {
  BadgeCheck,
  CheckCircle2,
  CreditCard,
  ExternalLink,
  Sparkles,
  ArrowRight,
  Shield,
  Settings2,
  Save,
} from "lucide-react";

const FREE_FEATURES = [
  "Polyform NC license — internal QA & evaluation",
  "Full product: Chromium runner, heal, hybrid API + UI",
  "Self-host on your infrastructure",
];

const PRO_FEATURES = [
  "Commercial license for production deployments",
  "Billed per seat × active project (adjust anytime)",
  "Priority email support",
  "Grandfathered launch pricing while in beta",
];

export default function SubscriptionPanel({ compact = false }) {
  const { isAuthed, loading: authLoading } = useAuth();
  const [sub, setSub] = useState(null);
  const [cfg, setCfg] = useState(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [seats, setSeats] = useState(1);
  const [projects, setProjects] = useState(1);

  const load = useCallback(async () => {
    if (!isAuthed) {
      setSub(null);
      setLoading(false);
      return;
    }
    setLoading(true);
    try {
      const [s, c] = await Promise.all([
        api.getBillingSubscription(),
        api.getBillingConfig(),
      ]);
      setSub(s);
      setCfg(c);
      setSeats(s?.seats ?? 1);
      setProjects(s?.projects ?? 1);
    } catch {
      setSub({ plan: "free", commercial_license: false, checkout_enabled: false });
    } finally {
      setLoading(false);
    }
  }, [isAuthed]);

  useEffect(() => {
    if (!authLoading) load();
  }, [authLoading, load]);

  const isPro = sub?.plan === "pro" && sub?.commercial_license;
  const checkoutOn = cfg?.enabled && sub?.checkout_enabled !== false;
  const priceName = sub?.price_label || cfg?.price_label || "Greenlight PRO";
  const unitPrice = sub?.unit_price_label || cfg?.unit_price_label || "A$399 / seat / project / month";
  const maxSeats = sub?.max_seats || cfg?.max_seats || 50;
  const maxProjects = sub?.max_projects || cfg?.max_projects || 50;
  const planLabel = isPro ? (sub?.plan_display || "Greenlight PRO") : "Free (NC)";
  const canceling = sub?.cancel_at_period_end;
  const units = Math.max(1, seats * projects);

  const startCheckout = async () => {
    if (!isAuthed) {
      window.location.href = "/login?next=/billing";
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
      if (url) window.location.href = url;
      else toast.error("No checkout URL returned.");
    } catch (e) {
      const msg = e?.response?.data?.detail || e?.message || "Checkout unavailable";
      toast.error(typeof msg === "string" ? msg : "Checkout unavailable");
    } finally {
      setBusy(false);
    }
  };

  const updateQuantity = async () => {
    setBusy(true);
    try {
      await api.updateBillingQuantity({ seats, projects });
      toast.success("Subscription updated — Stripe will prorate your next invoice.");
      await load();
    } catch (e) {
      const msg = e?.response?.data?.detail || e?.message || "Update failed";
      toast.error(typeof msg === "string" ? msg : "Update failed");
    } finally {
      setBusy(false);
    }
  };

  const syncFromStripe = async () => {
    setBusy(true);
    try {
      await api.syncBillingFromStripe();
      toast.success("Plan updated from Stripe.");
      await load();
    } catch (e) {
      const msg = e?.response?.data?.detail || e?.message || "Sync failed";
      toast.error(typeof msg === "string" ? msg : "Sync failed");
    } finally {
      setBusy(false);
    }
  };

  const openPortal = async () => {
    setBusy(true);
    try {
      const { url } = await api.createBillingPortalSession();
      if (url) window.location.href = url;
      else toast.error("Could not open billing portal.");
    } catch (e) {
      const msg = e?.response?.data?.detail || e?.message || "Billing portal unavailable";
      toast.error(typeof msg === "string" ? msg : "Billing portal unavailable");
    } finally {
      setBusy(false);
    }
  };

  const dimsChanged =
    isPro &&
    (seats !== (sub?.seats ?? 1) || projects !== (sub?.projects ?? 1));

  if (authLoading || loading) {
    return (
      <div
        className={`border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 animate-pulse ${
          compact ? "p-4" : "p-6"
        }`}
        data-testid="subscription-loading"
      >
        <div className="h-4 w-32 bg-gray-200 dark:bg-gray-700 rounded" />
        <div className="h-8 w-48 bg-gray-100 dark:bg-gray-700 rounded mt-4" />
      </div>
    );
  }

  if (compact) {
    return (
      <div
        className="border border-gray-200 dark:border-gray-700 bg-gradient-to-br from-white to-emerald-50/40 dark:from-gray-800 dark:to-emerald-950/30 p-5 flex flex-wrap items-center justify-between gap-4"
        data-testid="subscription-card-compact"
      >
        <div className="flex items-start gap-3 min-w-0">
          <div
            className={`shrink-0 p-2.5 ${
              isPro
                ? "bg-emerald-600 text-white"
                : "bg-gray-100 dark:bg-gray-700 text-gray-600 dark:text-gray-300"
            }`}
          >
            {isPro ? <BadgeCheck size={20} /> : <Shield size={20} />}
          </div>
          <div className="min-w-0">
            <div className="text-[10px] uppercase tracking-[0.25em] text-gray-500 dark:text-gray-400">
              Your plan
            </div>
            <div className="font-heading text-xl font-black tracking-tight mt-0.5 flex items-center gap-2 flex-wrap">
              {planLabel}
              {isPro && (
                <span className="text-[10px] font-mono font-normal uppercase tracking-wider text-emerald-700 dark:text-emerald-400 bg-emerald-100 dark:bg-emerald-900/50 px-2 py-0.5">
                  {canceling ? "Canceling" : "PRO"}
                </span>
              )}
            </div>
            <p className="text-xs text-gray-600 dark:text-gray-400 mt-1 max-w-[420px]">
              {isPro
                ? `${sub?.seats ?? 1} seats × ${sub?.projects ?? 1} projects (${sub?.billing_units ?? units} units)`
                : "NC license for evaluation. Upgrade to Greenlight PRO for production."}
            </p>
          </div>
        </div>
        <div className="flex flex-wrap gap-2 shrink-0">
          <Link
            to="/billing"
            className="inline-flex items-center gap-1.5 text-sm font-medium border border-gray-300 dark:border-gray-600 px-3 py-2 hover:bg-gray-50 dark:hover:bg-gray-700"
            data-testid="subscription-manage-link"
          >
            Plan details
            <ArrowRight size={14} />
          </Link>
          {!isPro && checkoutOn && (
            <button
              type="button"
              disabled={busy}
              onClick={startCheckout}
              className="inline-flex items-center gap-1.5 text-sm font-semibold bg-emerald-600 hover:bg-emerald-700 disabled:opacity-60 text-white px-3 py-2"
              data-testid="subscription-upgrade-compact"
            >
              <CreditCard size={14} />
              {busy ? "Redirecting…" : "Upgrade to PRO"}
            </button>
          )}
        </div>
      </div>
    );
  }

  return (
    <div className="max-w-[720px]" data-testid="subscription-panel-full">
      <div className="flex items-start justify-between gap-4 flex-wrap mb-6">
        <div>
          <div className="text-[10px] uppercase tracking-[0.25em] text-gray-500 dark:text-gray-400">
            Plan & billing
          </div>
          <h2 className="font-heading text-2xl font-black tracking-tight mt-1">
            {planLabel}
          </h2>
          <p className="text-sm text-gray-600 dark:text-gray-400 mt-1">
            {isPro
              ? `${priceName} · ${sub?.seats ?? seats} seats × ${sub?.projects ?? projects} projects`
              : "Self-host free under Polyform NC, or upgrade for commercial production."}
          </p>
        </div>
        <div
          className={`inline-flex items-center gap-2 px-3 py-2 text-sm font-mono uppercase tracking-wider ${
            isPro
              ? "bg-emerald-600 text-white"
              : "bg-gray-100 dark:bg-gray-700 text-gray-700 dark:text-gray-200"
          }`}
        >
          {isPro ? <BadgeCheck size={16} /> : <Sparkles size={16} />}
          {isPro ? "PRO" : "FREE"}
        </div>
      </div>

      {isPro && sub?.can_edit_quantity && (
        <div className="mb-6">
          <BillingQuantityPicker
            seats={seats}
            projects={projects}
            onSeatsChange={setSeats}
            onProjectsChange={setProjects}
            maxSeats={maxSeats}
            maxProjects={maxProjects}
            unitPriceLabel={unitPrice}
            disabled={busy || canceling}
            idPrefix="subscription-edit"
          />
          {dimsChanged && !canceling && (
            <button
              type="button"
              disabled={busy}
              onClick={updateQuantity}
              className="mt-3 inline-flex items-center gap-2 bg-emerald-600 hover:bg-emerald-700 disabled:opacity-60 text-white px-4 py-2 text-sm font-semibold"
              data-testid="subscription-update-quantity"
            >
              <Save size={16} />
              {busy ? "Updating…" : "Update subscription in Stripe"}
            </button>
          )}
          <p className="text-xs text-gray-500 dark:text-gray-400 mt-2 font-mono">
            Changes prorate on your next invoice. Total billable units = seats × projects.
          </p>
        </div>
      )}

      {!isPro && checkoutOn && (
        <div className="mb-6">
          <BillingQuantityPicker
            seats={seats}
            projects={projects}
            onSeatsChange={setSeats}
            onProjectsChange={setProjects}
            maxSeats={maxSeats}
            maxProjects={maxProjects}
            unitPriceLabel={unitPrice}
            disabled={busy}
            idPrefix="subscription-checkout"
          />
        </div>
      )}

      <div className="grid sm:grid-cols-2 gap-4 mb-6">
        <div
          className={`border p-5 ${
            !isPro
              ? "border-emerald-500 dark:border-emerald-600 bg-emerald-50/30 dark:bg-emerald-950/20"
              : "border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800"
          }`}
        >
          <div className="font-heading font-bold text-sm">Free (NC)</div>
          <p className="text-xs text-gray-500 dark:text-gray-400 mt-1 mb-3 font-mono">
            Evaluation & internal QA
          </p>
          <ul className="space-y-1.5 text-xs text-gray-700 dark:text-gray-300">
            {FREE_FEATURES.map((t) => (
              <li key={t} className="flex gap-2">
                <CheckCircle2 size={14} className="text-gray-400 shrink-0 mt-0.5" />
                {t}
              </li>
            ))}
          </ul>
          {!isPro && (
            <div className="mt-4 text-[10px] font-mono uppercase tracking-wider text-emerald-700 dark:text-emerald-400">
              Current plan
            </div>
          )}
        </div>

        <div
          className={`border p-5 ${
            isPro
              ? "border-emerald-500 dark:border-emerald-600 bg-emerald-50/40 dark:bg-emerald-950/30"
              : "border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800"
          }`}
        >
          <div className="font-heading font-bold text-sm">{priceName}</div>
          <p className="text-xs text-gray-500 dark:text-gray-400 mt-1 mb-1 font-mono">
            {unitPrice}
          </p>
          <p className="text-xs text-gray-500 dark:text-gray-400 mb-3">
            Each billable unit = one seat on one active project
          </p>
          <ul className="space-y-1.5 text-xs text-gray-700 dark:text-gray-300">
            {PRO_FEATURES.map((t) => (
              <li key={t} className="flex gap-2">
                <CheckCircle2 size={14} className="text-emerald-600 shrink-0 mt-0.5" />
                {t}
              </li>
            ))}
          </ul>
          {isPro && (
            <div className="mt-4 text-[10px] font-mono uppercase tracking-wider text-emerald-700 dark:text-emerald-400">
              Current · {sub?.billing_units ?? units} units
              {canceling ? " · canceling at period end" : ""}
            </div>
          )}
        </div>
      </div>

      <div className="flex flex-wrap gap-3 border-t border-gray-200 dark:border-gray-700 pt-6">
        {!isPro && checkoutOn && (
          <button
            type="button"
            disabled={busy}
            onClick={startCheckout}
            className="inline-flex items-center gap-2 bg-emerald-600 hover:bg-emerald-700 disabled:opacity-60 text-white px-5 py-2.5 text-sm font-semibold"
            data-testid="subscription-upgrade-full"
          >
            <CreditCard size={16} />
            {busy
              ? "Redirecting to Stripe…"
              : `Subscribe — ${units} unit${units === 1 ? "" : "s"}`}
          </button>
        )}
        {isPro && (sub?.can_manage_billing || canceling) && (
          <button
            type="button"
            disabled={busy}
            onClick={openPortal}
            className="inline-flex items-center gap-2 border border-gray-300 dark:border-gray-600 px-5 py-2.5 text-sm font-semibold hover:bg-gray-50 dark:hover:bg-gray-700"
            data-testid="subscription-manage-portal"
          >
            <Settings2 size={16} />
            {busy ? "Opening…" : "Cancel subscription"}
          </button>
        )}
        {isPro && !sub?.can_manage_billing && (
          <p className="text-sm text-amber-800 dark:text-amber-200 bg-amber-50 dark:bg-amber-950 border border-amber-200 dark:border-amber-800 px-4 py-3 font-mono">
            Paid in Stripe but not linked — use Sync from Stripe below.
          </p>
        )}
        {!isPro && checkoutOn && (
          <button
            type="button"
            disabled={busy}
            onClick={syncFromStripe}
            className="inline-flex items-center gap-2 text-sm font-medium text-emerald-800 dark:text-emerald-300 underline-offset-2 hover:underline"
            data-testid="subscription-sync-stripe"
          >
            Already paid? Sync from Stripe
          </button>
        )}
        {!checkoutOn && !isPro && (
          <p className="text-sm text-amber-800 dark:text-amber-200 bg-amber-50 dark:bg-amber-950 border border-amber-200 dark:border-amber-800 px-4 py-3 font-mono">
            Stripe checkout is not configured on this deployment.
          </p>
        )}
        <Link
          to="/pricing"
          className="inline-flex items-center gap-2 text-sm font-medium border border-gray-300 dark:border-gray-600 px-4 py-2.5 hover:bg-gray-50 dark:hover:bg-gray-700"
          data-testid="subscription-public-pricing"
        >
          Public pricing page
          <ExternalLink size={14} />
        </Link>
      </div>

      <InvoicesSection />
    </div>
  );
}
/* Invoices — self-serve receipts (hosted page + direct PDF) without a
   trip through the Stripe portal. Renders nothing for users with no
   Stripe history. */
function InvoicesSection() {
  const [invoices, setInvoices] = useState(null);

  useEffect(() => {
    let alive = true;
    api
      .listBillingInvoices()
      .then((d) => alive && setInvoices(d.invoices || []))
      .catch(() => alive && setInvoices([]));
    return () => {
      alive = false;
    };
  }, []);

  if (!invoices || invoices.length === 0) return null;

  const fmtAmount = (cents, currency) =>
    `${((cents || 0) / 100).toFixed(2)} ${currency || ""}`.trim();
  const fmtDate = (unix) =>
    unix ? new Date(unix * 1000).toISOString().slice(0, 10) : "—";

  return (
    <div className="border-t border-gray-200 dark:border-gray-700 pt-6 mt-6" data-testid="billing-invoices">
      <h3 className="font-heading text-base font-bold mb-3 dark:text-gray-100">Invoices</h3>
      <ul className="divide-y divide-gray-100 dark:divide-gray-800 text-sm">
        {invoices.map((inv) => (
          <li key={inv.id} className="py-2.5 flex flex-wrap items-center gap-x-4 gap-y-1">
            <span className="font-mono text-xs text-gray-500 dark:text-gray-400 w-24">{fmtDate(inv.created)}</span>
            <span className="font-medium min-w-0 flex-1 truncate dark:text-gray-200">
              {inv.number || inv.id}
            </span>
            <span className="font-mono text-xs">{fmtAmount(inv.amount_paid || inv.amount_due, inv.currency)}</span>
            <span
              className={`text-[10px] font-mono uppercase tracking-wider px-1.5 py-0.5 border ${
                inv.status === "paid"
                  ? "text-emerald-700 dark:text-emerald-400 border-emerald-200 dark:border-emerald-800 bg-emerald-50 dark:bg-emerald-950"
                  : "text-gray-500 dark:text-gray-400 border-gray-200 dark:border-gray-700"
              }`}
            >
              {inv.status}
            </span>
            {inv.invoice_pdf && (
              <a
                href={inv.invoice_pdf}
                className="text-emerald-700 dark:text-emerald-400 text-xs font-semibold hover:underline"
                data-testid={`invoice-pdf-${inv.id}`}
              >
                Download PDF
              </a>
            )}
            {inv.hosted_invoice_url && (
              <a
                href={inv.hosted_invoice_url}
                target="_blank"
                rel="noopener noreferrer"
                className="text-gray-500 dark:text-gray-400 text-xs hover:underline"
              >
                View
              </a>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}
