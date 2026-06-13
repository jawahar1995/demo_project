// ============================================================================
// Chat alerts setup wizard — unified for Slack, Microsoft Teams, and Discord.
// Each provider has provider-specific deep-links + step copy, but the
// paste-and-save plumbing is shared so the visitor's "I want notifications"
// goal converts in one click no matter which channel they live in.
//
// Honest about what we can deep-link to: Slack and Discord both publish
// stable shortcut URLs into their integration panels; Teams does not
// (Marketplace-listed apps only) so we walk that one through Workflows +
// Power Automate templates.
//
// Usage — generic `onSave` plumbing keeps this component reusable across
// surfaces (project-level CI alerts on `/cicd`, support-level ticket alerts
// in `/support/notifications`, etc.):
//
//   <ChatAlertsSetup
//     isAuthed={true}
//     onSave={async ({ url, provider }) => {
//        await api.updateProject(projectId, { notify_webhook_url: url });
//        return { successMessage: `${provider} alerts saved` };
//     }}
//     headerSlot={<ProjectPicker />}      // optional secondary picker
//     title="Connect a chat channel"
//     subtitle="Get pinged the moment a run goes red…"
//     successFallback={(provider) => `${provider} alerts enabled`}
//     analyticsContext={{ surface: "cicd" }}
//   />
// ============================================================================
import React, { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useSearchParams } from "react-router-dom";
import {
  Save,
  ArrowRight,
  CheckCircle2,
  ExternalLink,
  MessageSquare,
} from "lucide-react";
import { toast } from "sonner";
import { formatApiErrorDetail } from "../lib/utils";
import { track } from "../lib/analytics";

export const CHAT_PROVIDERS = {
  slack: {
    id: "slack",
    label: "Slack",
    invalidLabel: "Slack",
    placeholder: "https://hooks.slack.com/services/T0/B0/...",
    expectedHost: "hooks.slack.com",
    detect: (host) => host === "hooks.slack.com",
    detectedLabel: "Slack incoming-webhook",
    paramName: "slack_url",
    steps: [
      {
        n: "01",
        title: "Open Slack's webhook setup",
        body: (
          <>
            Slack auto-redirects you to your workspace's{" "}
            <b>Incoming Webhooks</b> page — pick a channel, click{" "}
            <b>Allow</b>, and Slack hands you the URL.
          </>
        ),
        cta: {
          label: "Open Slack webhook setup",
          href: "https://my.slack.com/services/new/incoming-webhook/",
          analyticsStep: "slack_open_setup",
          testid: "chat-slack-step1",
        },
      },
      {
        n: "02",
        title: "Paste the URL ↓",
        body: (
          <>
            Copy the URL Slack shows after you click <b>Allow</b> — it ends
            with{" "}
            <code className="font-mono text-[11px] bg-gray-100 dark:bg-gray-800 dark:text-gray-200 px-1">
              /services/T…/B…/…
            </code>
            .
          </>
        ),
      },
    ],
    explainerProject: (
      <>
        On every run that exceeds your project's <b>stuck-cases threshold</b>,
        Greenlight posts a Slack message: rotating-light header, run summary,
        top 5 failing cases with `error` snippets, and an <b>Open execution</b>{" "}
        link. Channel/user mentions can be added per-priority/-tag in{" "}
        <Link to="/dashboard" className="text-emerald-700 font-semibold hover:underline">
          Project Settings → Notifications → Priority routing
        </Link>
        .
      </>
    ),
  },
  teams: {
    id: "teams",
    label: "Microsoft Teams",
    invalidLabel: "Microsoft Teams",
    placeholder: "https://prod-XX.westeurope.logic.azure.com/workflows/...",
    expectedHost: "*.webhook.office.com or *.logic.azure.com",
    detect: (host) =>
      host.endsWith(".webhook.office.com") ||
      host === "outlook.office.com" ||
      host === "outlook.office365.com" ||
      host.endsWith(".logic.azure.com"),
    detectedLabel: (url) =>
      url.includes("logic.azure.com")
        ? "Microsoft Teams (Workflow / Power Automate)"
        : "Microsoft Teams (legacy connector)",
    paramName: "teams_url",
    steps: [
      {
        n: "01",
        title: "Open Teams Workflows",
        body: (
          <>
            In Teams, click <b>Apps → Workflows</b> on the channel you want
            alerts in, or use the deep-link to jump straight there.
          </>
        ),
        cta: {
          label: "Open Teams Workflows",
          href: "https://teams.microsoft.com/l/app/c3a1996d-db0f-4857-a6ea-7aabf0266b00",
          analyticsStep: "teams_open_workflows",
          testid: "chat-teams-step1",
        },
      },
      {
        n: "02",
        title: "Pick the webhook template",
        body: (
          <>
            Choose <b>"Post to a channel when a webhook request is received"</b>.
            Teams will give you a URL ending in{" "}
            <code className="font-mono text-[11px] bg-gray-100 dark:bg-gray-800 dark:text-gray-200 px-1">.logic.azure.com</code>.
          </>
        ),
        cta: {
          label: "Open template gallery",
          href: "https://make.powerautomate.com/templates/?q=post+to+a+channel+when+a+webhook+request+is+received",
          analyticsStep: "teams_open_template",
          testid: "chat-teams-step2",
          variant: "ghost",
        },
      },
      {
        n: "03",
        title: "Paste it here ↓",
        body: (
          <>
            Copy the URL Teams shows on the last screen and paste it in the
            box below. The legacy{" "}
            <code className="font-mono text-[11px] bg-gray-100 dark:bg-gray-800 dark:text-gray-200 px-1">webhook.office.com</code>{" "}
            connector URL works too.
          </>
        ),
      },
    ],
    explainerProject: (
      <>
        On every run that exceeds your project's <b>stuck-cases threshold</b>,
        Greenlight posts an Adaptive Card to the channel: red header, run
        summary, top 5 failing cases with their priority + error, and an{" "}
        <b>Open execution</b> button. Mentions can be added per-priority/-tag in{" "}
        <Link to="/dashboard" className="text-emerald-700 font-semibold hover:underline">
          Project Settings → Notifications → Priority routing
        </Link>
        .
      </>
    ),
  },
  discord: {
    id: "discord",
    label: "Discord",
    invalidLabel: "Discord",
    placeholder: "https://discord.com/api/webhooks/123456789/abcdef...",
    expectedHost: "discord.com or discordapp.com",
    detect: (host) =>
      host === "discord.com" ||
      host === "discordapp.com" ||
      host.endsWith(".discord.com"),
    detectedLabel: "Discord channel webhook",
    paramName: "discord_url",
    steps: [
      {
        n: "01",
        title: "Create a channel webhook in Discord",
        body: (
          <>
            In Discord, right-click your channel →{" "}
            <b>Edit Channel → Integrations → Webhooks → New Webhook</b>. Click{" "}
            <b>Copy Webhook URL</b> and paste it below. Discord's "Quick
            Setup" mode is fine — no role/avatar needed.
          </>
        ),
      },
    ],
    explainerProject: (
      <>
        Greenlight posts a Discord embed (red, with title + summary +
        per-case fields) to the channel whenever a run exceeds your
        project's <b>stuck-cases threshold</b>. Role mentions
        (<code className="font-mono text-[11px] bg-gray-100 dark:bg-gray-800 dark:text-gray-200 px-1">{"<@&role_id>"}</code>)
        and user mentions can be added per-priority/-tag in{" "}
        <Link to="/dashboard" className="text-emerald-700 font-semibold hover:underline">
          Project Settings → Notifications → Priority routing
        </Link>
        .
      </>
    ),
  },
};

export const CHAT_PROVIDER_ORDER = ["slack", "teams", "discord"];

export function autoDetectProvider(url) {
  if (!url) return null;
  try {
    const h = new URL(url).hostname.toLowerCase();
    for (const id of CHAT_PROVIDER_ORDER) {
      if (CHAT_PROVIDERS[id].detect(h)) return id;
    }
  } catch {
    return null;
  }
  return null;
}

// Tiny re-export for callers that just want to ask "is this a chat URL?".
export const isAuthedChatProvider = autoDetectProvider;

export function ChatAlertsSetup({
  isAuthed,
  onSave,
  headerSlot,
  title = "Connect a chat channel",
  subtitle = "Get pinged the moment a run goes red. Pick your team's chat tool below — Greenlight saves the webhook straight into your Project Settings.",
  badge = "New",
  explainerOverride,
  successFallback = (providerLabel) => `${providerLabel} alerts saved`,
  analyticsContext = {},
  initialUrl = "",
  saveDisabledReason = "",
}) {
  const [searchParams, setSearchParams] = useSearchParams();

  // Pick initial provider + URL from any of the per-provider query params
  // (?slack_url=…, ?teams_url=…, ?discord_url=…) or from the explicit
  // `initialUrl` prop. Falls back to Slack as the default tab since it's
  // the most common chat tool.
  const initial = useMemo(() => {
    for (const id of CHAT_PROVIDER_ORDER) {
      const u = searchParams.get(CHAT_PROVIDERS[id].paramName);
      if (u) return { provider: id, url: u };
    }
    if (initialUrl) {
      const detected = autoDetectProvider(initialUrl);
      return { provider: detected || "slack", url: initialUrl };
    }
    return { provider: "slack", url: "" };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  const [provider, setProvider] = useState(initial.provider);
  const [webhookUrl, setWebhookUrl] = useState(initial.url);
  const [saving, setSaving] = useState(false);

  // Strip the query param once consumed so a refresh doesn't re-prefill.
  useEffect(() => {
    let dirty = false;
    const next = new URLSearchParams(searchParams);
    for (const id of CHAT_PROVIDER_ORDER) {
      const k = CHAT_PROVIDERS[id].paramName;
      if (next.has(k)) {
        next.delete(k);
        dirty = true;
      }
    }
    if (dirty) setSearchParams(next, { replace: true });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // If the user pastes a URL that clearly belongs to a different provider,
  // auto-flip the selected tab so the next button label / explainer match.
  useEffect(() => {
    const detected = autoDetectProvider(webhookUrl);
    if (detected && detected !== provider) setProvider(detected);
  }, [webhookUrl, provider]);

  const cfg = CHAT_PROVIDERS[provider];
  const trimmed = webhookUrl.trim();
  const validUrl =
    !!autoDetectProvider(trimmed) && autoDetectProvider(trimmed) === provider;
  const showWarning = trimmed.length > 0 && !validUrl;
  const detectedLabel =
    typeof cfg.detectedLabel === "function"
      ? cfg.detectedLabel(trimmed)
      : cfg.detectedLabel;

  const handleSave = async () => {
    if (!isAuthed) {
      toast.info("Sign in or create a free account to save the webhook");
      return;
    }
    if (!validUrl) {
      toast.error(`That doesn't look like a ${cfg.invalidLabel} webhook URL`);
      return;
    }
    setSaving(true);
    try {
      const result = (await onSave?.({ url: trimmed, provider })) || {};
      track("chat_webhook_saved", { provider, ...analyticsContext });
      toast.success(result.successMessage || successFallback(cfg.label));
      setWebhookUrl("");
    } catch (e) {
      toast.error(formatApiErrorDetail(e?.response?.data?.detail) || e?.message || "Failed to save webhook URL");
    } finally {
      setSaving(false);
    }
  };

  const stepsGridClass =
    cfg.steps.length === 1
      ? "md:grid-cols-1"
      : cfg.steps.length === 2
        ? "md:grid-cols-2"
        : "md:grid-cols-3";

  return (
    <section
      className="border border-emerald-200 dark:border-emerald-800 bg-emerald-50/40 dark:bg-emerald-950/40"
      data-testid="chat-setup-section"
    >
      <div className="px-5 py-4 border-b border-emerald-200 dark:border-emerald-800 flex items-center justify-between flex-wrap gap-3">
        <div>
          <div className="text-[10px] uppercase tracking-[0.25em] text-emerald-700 font-mono">
            One-click chat alerts
          </div>
          <h2 className="font-heading text-lg font-bold flex items-center gap-2 mt-1">
            <MessageSquare size={18} className="text-emerald-700" />
            {title}
          </h2>
          <p className="text-xs text-gray-600 dark:text-gray-300 mt-1 max-w-[640px]">{subtitle}</p>
        </div>
        {badge && (
          <span className="text-[10px] font-mono uppercase tracking-wider px-2 py-1 bg-emerald-600 text-white">
            {badge}
          </span>
        )}
      </div>

      {/* Provider tabs */}
      <div
        className="flex flex-wrap gap-1 px-5 pt-4 border-b border-emerald-200 dark:border-emerald-800"
        role="tablist"
        data-testid="chat-provider-tabs"
      >
        {CHAT_PROVIDER_ORDER.map((id) => (
          <button
            key={id}
            type="button"
            role="tab"
            aria-selected={provider === id}
            onClick={() => {
              setProvider(id);
              setWebhookUrl("");
            }}
            data-testid={`chat-tab-${id}`}
            className={`px-4 py-2 text-xs font-mono uppercase tracking-wider border-b-2 -mb-px transition-colors ${
              provider === id
                ? "border-emerald-600 text-gray-900 dark:text-gray-100 bg-white dark:bg-gray-800"
                : "border-transparent text-gray-500 dark:text-gray-400 hover:text-gray-900 dark:hover:text-gray-100"
            }`}
          >
            {CHAT_PROVIDERS[id].label}
            <span className="ml-1.5 text-[10px] text-gray-400 dark:text-gray-500">
              · {CHAT_PROVIDERS[id].steps.length} step{CHAT_PROVIDERS[id].steps.length > 1 ? "s" : ""}
            </span>
          </button>
        ))}
      </div>

      {/* Provider-specific steps */}
      <div
        className={`px-5 py-5 grid gap-4 ${stepsGridClass}`}
        data-testid={`chat-steps-${provider}`}
      >
        {cfg.steps.map((step) => (
          <ChatStep
            key={step.n}
            n={step.n}
            title={step.title}
            body={step.body}
            cta={step.cta}
          />
        ))}
      </div>

      {/* Optional secondary slot (e.g. project picker on /cicd) + URL input + Save */}
      <div className="px-5 pb-5 space-y-3">
        {isAuthed && headerSlot}

        <div className="flex items-stretch gap-2 flex-wrap">
          <input
            type="text"
            placeholder={cfg.placeholder}
            value={webhookUrl}
            onChange={(e) => setWebhookUrl(e.target.value)}
            className="flex-1 min-w-[280px] border border-gray-300 dark:border-gray-600 px-3 py-2 text-xs font-mono bg-white dark:bg-gray-700 dark:text-gray-100 focus:border-emerald-500 focus:ring-1 focus:ring-emerald-500 outline-none"
            data-testid="chat-webhook-input"
            spellCheck={false}
          />
          {isAuthed ? (
            <button
              type="button"
              onClick={handleSave}
              disabled={saving || !validUrl || !!saveDisabledReason}
              title={saveDisabledReason || ""}
              className="inline-flex items-center gap-1.5 bg-emerald-600 hover:bg-emerald-700 disabled:bg-gray-300 text-white text-xs font-semibold px-4 py-2 transition-colors"
              data-testid="chat-save-btn"
            >
              {saving ? "Saving…" : (
                <>
                  <Save size={12} /> Save to Greenlight
                </>
              )}
            </button>
          ) : (
            <Link
              to={
                validUrl
                  ? `/login?mode=register&${cfg.paramName}=${encodeURIComponent(trimmed)}`
                  : "/login?mode=register"
              }
              onClick={() =>
                track("chat_setup_clicked", {
                  provider,
                  step: "signup_to_save",
                  ...analyticsContext,
                })
              }
              className="inline-flex items-center gap-1.5 bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold px-4 py-2 transition-colors"
              data-testid="chat-signup-to-save-btn"
            >
              Sign up to save <ArrowRight size={12} />
            </Link>
          )}
        </div>

        {showWarning && (
          <div
            className="text-[11px] font-mono text-amber-700 dark:text-amber-300 bg-amber-50 dark:bg-amber-950 border border-amber-200 dark:border-amber-800 px-3 py-2"
            data-testid="chat-url-warning"
          >
            That doesn't look like a {cfg.invalidLabel} webhook URL. Expected
            host:{" "}
            <code className="bg-white dark:bg-gray-800 border border-amber-200 dark:border-amber-800 px-1 dark:text-amber-300">{cfg.expectedHost}</code>.
          </div>
        )}
        {validUrl && (
          <div
            className="text-[11px] font-mono text-emerald-700 inline-flex items-center gap-1.5"
            data-testid="chat-url-valid"
          >
            <CheckCircle2 size={12} /> Detected: {detectedLabel}
          </div>
        )}

        <details className="text-[11px] font-mono text-gray-500 dark:text-gray-400">
          <summary className="cursor-pointer uppercase tracking-wider hover:text-gray-700 dark:text-gray-200">
            What gets sent to {cfg.label}?
          </summary>
          <p className="mt-2 normal-case font-sans text-gray-600 max-w-[760px] leading-relaxed">
            {explainerOverride?.(cfg) ?? cfg.explainerProject}
          </p>
        </details>
      </div>
    </section>
  );
}

const ChatStep = ({ n, title, body, cta }) => (
  <div className="bg-white dark:bg-gray-800 border border-emerald-200 dark:border-emerald-800 p-4 relative" data-testid={`chat-step-${n}`}>
    <div className="absolute -top-2 left-4 text-[9px] font-mono font-bold tracking-[0.25em] bg-emerald-600 text-white px-1.5 py-0.5">
      {n}
    </div>
    <h3 className="font-heading text-sm font-bold mt-1 dark:text-gray-100">{title}</h3>
    <p className="text-xs text-gray-600 dark:text-gray-300 mt-1.5 leading-relaxed">{body}</p>
    {cta && (
      <a
        href={cta.href}
        target="_blank"
        rel="noreferrer"
        onClick={() => track("chat_setup_clicked", { step: cta.analyticsStep })}
        data-testid={cta.testid}
        className={`mt-3 inline-flex items-center gap-1.5 text-xs font-semibold px-3 py-2 transition-colors ${
          cta.variant === "ghost"
            ? "border border-emerald-700 dark:border-emerald-600 text-emerald-800 dark:text-emerald-300 hover:bg-emerald-100 dark:hover:bg-emerald-900"
            : "bg-emerald-600 hover:bg-emerald-700 text-white"
        }`}
      >
        {cta.label} <ExternalLink size={12} />
      </a>
    )}
  </div>
);
