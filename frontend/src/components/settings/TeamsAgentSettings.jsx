import React, { useCallback, useEffect, useState } from "react";
import { api } from "../../lib/api";
import { Button } from "../ui/button";
import {
  MessageSquare, Copy, RefreshCw, Trash, ShieldCheck, Clock, CheckCircle2,
  AlertTriangle, ExternalLink,
} from "lucide-react";
import { toast } from "sonner";

/* Phase D1 — Teams chat agent settings.
   Generate one-time link codes, see/revoke bound chat identities, and
   read the audit trail of everything the agent did on your behalf. */

const INTENT_LABELS = {
  link: "Linked chat",
  status: "Status query",
  report: "Report request",
  run: "Run proposal",
  generate_plan: "Plan generation",
  usage: "Usage query",
  projects: "Project list",
  use: "Default project",
  unlink: "Unlinked chat",
  approve: "Approval",
  cancel: "Cancelled proposal",
  qa_monitor: "🤖 Auto QA Monitor",
};

export default function TeamsAgentSettings() {
  const [bindings, setBindings] = useState([]);
  const [configured, setConfigured] = useState(true);
  const [botConfigured, setBotConfigured] = useState(false);
  const [actions, setActions] = useState([]);
  const [code, setCode] = useState(null);
  const [loading, setLoading] = useState(true);
  const [minting, setMinting] = useState(false);

  const refresh = useCallback(async () => {
    try {
      const [b, a] = await Promise.all([
        api.listTeamsBindings(),
        api.listAgentActions(30),
      ]);
      setBindings(b.bindings || []);
      setConfigured(Boolean(b.configured));
      setBotConfigured(Boolean(b.bot_configured));
      setActions(a.actions || []);
    } catch (e) {
      toast.error("Couldn't load Teams agent state");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { refresh(); }, [refresh]);

  const mintCode = async () => {
    setMinting(true);
    try {
      const out = await api.createTeamsBindingCode();
      setCode(out);
    } catch (e) {
      toast.error("Couldn't generate a link code");
    } finally {
      setMinting(false);
    }
  };

  const revoke = async (id) => {
    try {
      await api.revokeTeamsBinding(id);
      toast.success("Binding revoked");
      refresh();
    } catch {
      toast.error("Couldn't revoke that binding");
    }
  };

  const copyCommand = () => {
    if (!code) return;
    navigator.clipboard?.writeText(`link ${code.code}`);
    toast.success("Copied — paste it in Teams after @mentioning the bot");
  };

  return (
    <div className="max-w-3xl space-y-8" data-testid="teams-agent-settings">
      <div>
        <div className="flex items-center gap-2 mb-1">
          <MessageSquare size={16} className="text-emerald-600" />
          <h2 className="text-base font-semibold text-gray-900 dark:text-gray-100">Teams chat agent</h2>
        </div>
        <p className="text-sm text-gray-500 dark:text-gray-400">
          Chat with Greenlight from Microsoft Teams: ask for run status and reports,
          propose runs and AI plan generation — every action needs your explicit
          approval in the chat, and everything is audited below.
        </p>
      </div>

      {!configured && !botConfigured && (
        <div className="flex items-start gap-2 p-3 rounded-md border border-amber-200 dark:border-amber-800 bg-amber-50 dark:bg-amber-900/20 text-sm text-amber-800 dark:text-amber-200">
          <AlertTriangle size={15} className="mt-0.5 shrink-0" />
          <div>
            No Teams transport is configured on this deployment yet. An operator can
            either register an <span className="font-medium">Azure Bot</span> (recommended —
            buttons + proactive run-finished posts; see <code className="text-xs">docs/teams-agent.md</code>,
            env <code className="text-xs">MICROSOFT_APP_ID</code> / <code className="text-xs">MICROSOFT_APP_PASSWORD</code>)
            or create an <span className="font-medium">Outgoing Webhook</span> in Teams
            (replies only, pointing at <code className="text-xs">/api/agent/teams/messages</code>,
            env <code className="text-xs">TEAMS_OUTGOING_WEBHOOK_SECRETS</code>).
          </div>
        </div>
      )}

      {(configured || botConfigured) && (
        <div className="flex items-center gap-4 text-xs text-gray-500 dark:text-gray-400">
          <span className={`flex items-center gap-1 ${botConfigured ? "text-emerald-600 dark:text-emerald-400" : ""}`}>
            <span className={`w-1.5 h-1.5 rounded-full ${botConfigured ? "bg-emerald-500" : "bg-gray-300 dark:bg-gray-600"}`} />
            Azure bot {botConfigured ? "active — buttons + proactive results" : "not configured"}
          </span>
          <span className={`flex items-center gap-1 ${configured ? "text-emerald-600 dark:text-emerald-400" : ""}`}>
            <span className={`w-1.5 h-1.5 rounded-full ${configured ? "bg-emerald-500" : "bg-gray-300 dark:bg-gray-600"}`} />
            Outgoing webhook {configured ? "active — @mention replies" : "not configured"}
          </span>
        </div>
      )}

      {/* Step 1 — link code */}
      <section className="border border-gray-200 dark:border-gray-700 rounded-lg p-4 space-y-3">
        <div className="flex items-center justify-between">
          <div>
            <h3 className="text-sm font-medium text-gray-900 dark:text-gray-100">Link this account to a Teams chat</h3>
            <p className="text-xs text-gray-500 dark:text-gray-400 mt-0.5">
              Codes are one-time and expire after 15 minutes. The chat only ever gets
              your existing Greenlight role — nothing more.
            </p>
          </div>
          <Button size="sm" onClick={mintCode} disabled={minting} data-testid="generate-link-code">
            <RefreshCw size={14} className={minting ? "animate-spin mr-1.5" : "mr-1.5"} />
            Generate link code
          </Button>
        </div>
        {code && (
          <div className="flex items-center gap-3 p-3 rounded-md bg-gray-50 dark:bg-gray-900 border border-gray-200 dark:border-gray-700">
            <code className="text-lg font-mono font-semibold tracking-wider text-emerald-700 dark:text-emerald-400">
              link {code.code}
            </code>
            <Button size="sm" variant="outline" onClick={copyCommand}>
              <Copy size={13} className="mr-1" /> Copy
            </Button>
            <span className="text-xs text-gray-400 flex items-center gap-1">
              <Clock size={12} /> expires {new Date(code.expires_at).toLocaleTimeString()}
            </span>
          </div>
        )}
        <ol className="text-xs text-gray-500 dark:text-gray-400 list-decimal ml-4 space-y-1">
          <li>In Teams, @mention the Greenlight bot in any channel where the outgoing webhook is installed.</li>
          <li>Send the <code>link GL-…</code> command above.</li>
          <li>Then try <code>help</code>, <code>projects</code>, <code>status</code>, or <code>run &lt;project&gt;</code>.</li>
        </ol>
      </section>

      {/* Step 2 — bound identities */}
      <section className="border border-gray-200 dark:border-gray-700 rounded-lg p-4">
        <h3 className="text-sm font-medium text-gray-900 dark:text-gray-100 mb-2 flex items-center gap-1.5">
          <ShieldCheck size={14} className="text-emerald-600" /> Linked chat identities
        </h3>
        {loading ? (
          <p className="text-xs text-gray-400">Loading…</p>
        ) : bindings.length === 0 ? (
          <p className="text-xs text-gray-400">No Teams chats are linked to your account yet.</p>
        ) : (
          <ul className="divide-y divide-gray-100 dark:divide-gray-800">
            {bindings.map((b) => (
              <li key={b.id} className="flex items-center justify-between py-2">
                <div>
                  <div className="text-sm text-gray-800 dark:text-gray-200">{b.chat_user_name || "Teams user"}</div>
                  <div className="text-xs text-gray-400">
                    linked {b.created_at?.slice(0, 10)} · last used {b.last_used_at?.slice(0, 16)?.replace("T", " ") || "never"}
                  </div>
                </div>
                <Button size="sm" variant="ghost" onClick={() => revoke(b.id)} data-testid={`revoke-binding-${b.id}`}>
                  <Trash size={13} className="text-red-500" />
                </Button>
              </li>
            ))}
          </ul>
        )}
      </section>

      {/* Step 3 — audit trail */}
      <section className="border border-gray-200 dark:border-gray-700 rounded-lg p-4">
        <h3 className="text-sm font-medium text-gray-900 dark:text-gray-100 mb-2 flex items-center gap-1.5">
          <CheckCircle2 size={14} className="text-emerald-600" /> Agent audit trail
        </h3>
        <p className="text-xs text-gray-500 dark:text-gray-400 mb-3">
          Every intent the agent handled on your behalf, with its approval state.
        </p>
        {actions.length === 0 ? (
          <p className="text-xs text-gray-400">Nothing yet — the trail fills in as you chat.</p>
        ) : (
          <ul className="space-y-2">
            {actions.map((a) => (
              <li key={a.id} className="text-xs flex items-start gap-2">
                <span className="shrink-0 mt-0.5 px-1.5 py-0.5 rounded bg-gray-100 dark:bg-gray-800 text-gray-600 dark:text-gray-300 font-medium">
                  {INTENT_LABELS[a.intent] || a.intent}
                </span>
                <span className="text-gray-500 dark:text-gray-400 truncate">
                  “{a.input_text}”
                  {a.approval_state && a.approval_state !== "n/a" && (
                    <span className={`ml-1.5 font-medium ${a.approval_state === "approved" ? "text-emerald-600" : a.approval_state === "rejected" ? "text-red-500" : "text-amber-600"}`}>
                      {a.approval_state}
                    </span>
                  )}
                </span>
                {a.linked_execution_id && a.project_id && (
                  <a
                    href={`/projects/${a.project_id}/executions/${a.linked_execution_id}`}
                    className="shrink-0 text-emerald-600 hover:underline flex items-center gap-0.5"
                  >
                    run <ExternalLink size={10} />
                  </a>
                )}
                <span className="shrink-0 ml-auto text-gray-300 dark:text-gray-600">
                  {a.created_at?.slice(5, 16)?.replace("T", " ")}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
