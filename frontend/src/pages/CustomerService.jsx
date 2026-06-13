import React, { useEffect, useMemo, useState } from "react";
import { NavLink, Outlet, useParams, useNavigate } from "react-router-dom";
import { api } from "../lib/api";
import { useAuth } from "../lib/AuthContext";
import { toast } from "sonner";
import { formatApiErrorDetail } from "../lib/utils";
import {
  MessageSquare,
  Ticket,
  MessagesSquare,
  LifeBuoy,
  BarChart3,
  Send,
  User as UserIcon,
  ShieldCheck,
  Bell,
} from "lucide-react";
import { Button } from "../components/ui/button";
import { RichInline } from "../components/RichInline";
import { FAQS as MARKETING_FAQS, faqsByCategory } from "../lib/faqs";
import {
  ChatAlertsSetup,
  isAuthedChatProvider,
} from "../components/ChatAlertsSetup";

const STATUS_COLORS = {
  open: "bg-blue-100 dark:bg-blue-950 text-blue-700 dark:text-blue-300 border-blue-200 dark:border-blue-800",
  in_progress: "bg-amber-100 dark:bg-amber-950 text-amber-700 dark:text-amber-300 border-amber-200 dark:border-amber-800",
  waiting_customer: "bg-purple-100 dark:bg-purple-950 text-purple-700 dark:text-purple-300 border-purple-200 dark:border-purple-800",
  resolved: "bg-emerald-100 dark:bg-emerald-950 text-emerald-700 dark:text-emerald-300 border-emerald-200 dark:border-emerald-800",
  closed: "bg-gray-100 dark:bg-gray-800 text-gray-700 dark:text-gray-300 border-gray-200 dark:border-gray-600",
};
const PRIORITY_COLORS = {
  low: "text-gray-500 dark:text-gray-400",
  medium: "text-emerald-600",
  high: "text-amber-600",
  urgent: "text-red-600",
};

// ---------- Shell ------------------------------------------------------

export function CustomerServiceLayout() {
  const { isAdmin } = useAuth();
  return (
    <div className="px-4 sm:px-6 lg:px-8 py-6 sm:py-8 max-w-[1200px] mx-auto">
      <div className="mb-6">
        <div className="text-[10px] uppercase tracking-[0.25em] text-gray-500 dark:text-gray-400">
          Customer Service
        </div>
        <h1 className="font-heading text-4xl sm:text-5xl font-black tracking-tighter mt-1 flex dark:text-gray-100 items-center gap-3">
          <LifeBuoy size={36} className="text-emerald-600" />
          Support
          {isAdmin && (
            <span
              className="inline-flex items-center gap-1 text-[11px] font-mono uppercase tracking-wider px-2 py-0.5 border border-emerald-300 bg-emerald-50 text-emerald-700 rounded-sm align-middle"
              data-testid="cs-admin-badge"
            >
              <ShieldCheck size={11} /> admin
            </span>
          )}
        </h1>
      </div>

      <div
        className="flex flex-wrap items-center gap-1 border-b border-gray-200 mb-6"
        data-testid="cs-subnav"
      >
        <SubLink to="/support/feedback" icon={<MessageSquare size={13} />} testid="cs-nav-feedback">
          Feedback
        </SubLink>
        <SubLink to="/support/tickets" icon={<Ticket size={13} />} testid="cs-nav-tickets">
          Tickets
        </SubLink>
        <SubLink
          to="/support/conversations"
          icon={<MessagesSquare size={13} />}
          testid="cs-nav-conversations"
        >
          Conversations
        </SubLink>
        <SubLink to="/support/help" icon={<LifeBuoy size={13} />} testid="cs-nav-help">
          Help
        </SubLink>
        {isAdmin && (
          <SubLink
            to="/support/notifications"
            icon={<Bell size={13} />}
            testid="cs-nav-notifications"
          >
            Notifications
          </SubLink>
        )}
        {isAdmin && (
          <SubLink
            to="/support/analytics"
            icon={<BarChart3 size={13} />}
            testid="cs-nav-analytics"
          >
            Analytics
          </SubLink>
        )}
      </div>

      <Outlet />
    </div>
  );
}

const SubLink = ({ to, icon, children, testid }) => (
  <NavLink
    to={to}
    data-testid={testid}
    className={({ isActive }) =>
      `inline-flex items-center gap-1.5 px-3 py-2 text-xs font-mono uppercase tracking-wider border-b-2 -mb-px transition-colors ${
        isActive
          ? "border-emerald-600 text-gray-900 dark:text-gray-100"
          : "border-transparent text-gray-500 dark:text-gray-400 hover:text-gray-900 dark:hover:text-gray-200"
      }`
    }
  >
    {icon}
    {children}
  </NavLink>
);

// ---------- Feedback ---------------------------------------------------

export function FeedbackPage() {
  const { isAdmin } = useAuth();
  const [rows, setRows] = useState([]);
  const [category, setCategory] = useState("general");
  const [message, setMessage] = useState("");
  const [rating, setRating] = useState(5);
  const [busy, setBusy] = useState(false);

  const reload = () =>
    api
      .listFeedback()
      .then(setRows)
      .catch(() => setRows([]));

  useEffect(() => {
    reload();
  }, []);

  const submit = async (e) => {
    e.preventDefault();
    if (!message.trim()) return;
    setBusy(true);
    try {
      await api.createFeedback({ category, message: message.trim(), rating });
      toast.success("Thanks for the feedback!");
      setMessage("");
      reload();
    } catch (err) {
      toast.error(formatApiErrorDetail(err.response?.data?.detail) || "Could not submit");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-6" data-testid="feedback-page">
      <form
        onSubmit={submit}
        className="lg:col-span-5 border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 p-4"
        data-testid="feedback-form"
      >
        <h2 className="font-heading text-lg font-bold">Leave feedback</h2>
        <p className="text-xs text-gray-500 dark:text-gray-400 font-mono mt-1">
          Tell us what's working, what's not, or suggest a feature.
        </p>
        <label className="block mt-3">
          <span className="text-[10px] uppercase tracking-[0.25em] text-gray-500 dark:text-gray-400">
            Category
          </span>
          <select
            value={category}
            onChange={(e) => setCategory(e.target.value)}
            className="mt-1 w-full border border-gray-300 dark:border-gray-600 bg-white dark:bg-gray-700 dark:text-gray-100 px-3 py-2 text-sm"
            data-testid="feedback-category"
          >
            <option value="general">General</option>
            <option value="bug">Bug report</option>
            <option value="feature">Feature request</option>
            <option value="onboarding">Onboarding</option>
            <option value="pricing">Pricing</option>
          </select>
        </label>
        <label className="block mt-3">
          <span className="text-[10px] uppercase tracking-[0.25em] text-gray-500 dark:text-gray-400">
            Rating
          </span>
          <div className="flex items-center gap-1 mt-1">
            {[1, 2, 3, 4, 5].map((n) => (
              <button
                key={n}
                type="button"
                onClick={() => setRating(n)}
                className={`text-lg leading-none w-7 h-7 ${
                  n <= rating ? "text-amber-500" : "text-gray-300 dark:text-gray-600 dark:text-gray-300"
                }`}
                data-testid={`feedback-rating-${n}`}
                aria-label={`${n} stars`}
              >
                ★
              </button>
            ))}
          </div>
        </label>
        <label className="block mt-3">
          <span className="text-[10px] uppercase tracking-[0.25em] text-gray-500 dark:text-gray-400">
            Message
          </span>
          <textarea
            value={message}
            onChange={(e) => setMessage(e.target.value)}
            rows={6}
            className="mt-1 w-full border border-gray-300 dark:border-gray-600 bg-white dark:bg-gray-700 dark:text-gray-100 px-3 py-2 text-sm"
            placeholder="Anything is fair game…"
            data-testid="feedback-message"
            required
          />
        </label>
        <Button
          type="submit"
          disabled={busy || !message.trim()}
          className="mt-3 bg-emerald-600 hover:bg-emerald-700 w-full"
          data-testid="feedback-submit"
        >
          <Send size={14} className="mr-1.5" /> Send feedback
        </Button>
      </form>

      <div className="lg:col-span-7" data-testid="feedback-list">
        <div className="text-[10px] uppercase tracking-[0.25em] text-gray-500 mb-2">
          {isAdmin ? "All feedback (admin view)" : "Your past feedback"}
        </div>
        {rows.length === 0 && (
          <div className="border border-dashed border-gray-300 p-6 text-center text-xs text-gray-400 dark:text-gray-500 font-mono">
            No feedback yet.
          </div>
        )}
        <ul className="space-y-2">
          {rows.map((f) => (
            <li
              key={f.id}
              className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 p-3"
              data-testid={`feedback-item-${f.id}`}
            >
              <div className="flex items-center justify-between">
                <div className="text-xs font-mono">
                  <span className="uppercase tracking-wider text-gray-500 dark:text-gray-400">
                    {f.category}
                  </span>
                  {f.rating && (
                    <span className="ml-2 text-amber-500">
                      {"★".repeat(f.rating)}
                    </span>
                  )}
                </div>
                <div className="text-[10px] font-mono text-gray-400">
                  {f.created_at?.slice(0, 16).replace("T", " ")}
                </div>
              </div>
              <div className="mt-1 text-sm whitespace-pre-wrap">{f.message}</div>
              {isAdmin && (
                <div className="mt-2 text-[11px] font-mono text-gray-500 dark:text-gray-400">
                  from {f.user_email}
                </div>
              )}
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}

// ---------- Tickets (list + create) -----------------------------------

export function TicketsPage() {
  const { isAdmin } = useAuth();
  const [rows, setRows] = useState([]);
  const [filter, setFilter] = useState("all");
  const [showNew, setShowNew] = useState(false);
  const [form, setForm] = useState({ subject: "", body: "", priority: "medium" });
  const [busy, setBusy] = useState(false);
  const navigate = useNavigate();

  const reload = () =>
    api
      .listTickets(filter === "all" ? null : filter)
      .then(setRows)
      .catch(() => setRows([]));

  useEffect(() => {
    reload();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [filter]);

  const submit = async (e) => {
    e.preventDefault();
    if (!form.subject.trim() || !form.body.trim()) return;
    setBusy(true);
    try {
      const t = await api.createTicket(form);
      toast.success("Ticket opened");
      setShowNew(false);
      setForm({ subject: "", body: "", priority: "medium" });
      navigate(`/support/tickets/${t.id}`);
    } catch (err) {
      toast.error(formatApiErrorDetail(err.response?.data?.detail) || "Could not open ticket");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div data-testid="tickets-page">
      <div className="flex items-center justify-between gap-2 mb-4 flex-wrap">
        <div className="flex items-center gap-2">
          <span className="text-[10px] uppercase tracking-[0.25em] text-gray-500 dark:text-gray-400">
            Filter
          </span>
          <select
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            className="border border-gray-300 dark:border-gray-600 bg-white dark:bg-gray-700 dark:text-gray-100 px-2 py-1 text-xs"
            data-testid="tickets-filter"
          >
            <option value="all">All</option>
            <option value="open">Open</option>
            <option value="in_progress">In progress</option>
            <option value="waiting_customer">Waiting customer</option>
            <option value="resolved">Resolved</option>
            <option value="closed">Closed</option>
          </select>
        </div>
        <Button
          onClick={() => setShowNew((v) => !v)}
          className="bg-emerald-600 hover:bg-emerald-700"
          data-testid="tickets-new-btn"
        >
          {showNew ? "Cancel" : "New ticket"}
        </Button>
      </div>

      {showNew && (
        <form
          onSubmit={submit}
          className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 p-4 mb-4 grid gap-3"
          data-testid="ticket-new-form"
        >
          <input
            value={form.subject}
            onChange={(e) => setForm({ ...form, subject: e.target.value })}
            placeholder="Subject"
            required
            className="border border-gray-300 dark:border-gray-600 bg-white dark:bg-gray-700 dark:text-gray-100 px-3 py-2 text-sm"
            data-testid="ticket-subject"
          />
          <textarea
            value={form.body}
            onChange={(e) => setForm({ ...form, body: e.target.value })}
            placeholder="Describe the issue…"
            rows={5}
            required
            className="border border-gray-300 dark:border-gray-600 bg-white dark:bg-gray-700 dark:text-gray-100 px-3 py-2 text-sm"
            data-testid="ticket-body"
          />
          <div className="flex items-center gap-2">
            <span className="text-[10px] uppercase tracking-[0.25em] text-gray-500 dark:text-gray-400">
              Priority
            </span>
            <select
              value={form.priority}
              onChange={(e) => setForm({ ...form, priority: e.target.value })}
              className="border border-gray-300 dark:border-gray-600 bg-white dark:bg-gray-700 dark:text-gray-100 px-2 py-1 text-xs"
              data-testid="ticket-priority"
            >
              <option value="low">low</option>
              <option value="medium">medium</option>
              <option value="high">high</option>
              <option value="urgent">urgent</option>
            </select>
            <Button
              type="submit"
              disabled={busy}
              className="ml-auto bg-emerald-600 hover:bg-emerald-700"
              data-testid="ticket-create-submit"
            >
              {busy ? "Opening…" : "Open ticket"}
            </Button>
          </div>
        </form>
      )}

      {rows.length === 0 && (
        <div className="border border-dashed border-gray-300 p-8 text-center text-xs text-gray-400 dark:text-gray-500 font-mono">
          No tickets yet.
        </div>
      )}

      <ul className="divide-y divide-gray-200 border border-gray-200 bg-white">
        {rows.map((t) => (
          <li key={t.id} data-testid={`ticket-row-${t.id}`}>
            <NavLink
              to={`/support/tickets/${t.id}`}
              className="flex items-center gap-3 px-4 py-3 hover:bg-gray-50 dark:hover:bg-gray-800"
            >
              <span
                className={`text-[10px] font-mono uppercase tracking-wider px-2 py-0.5 border ${STATUS_COLORS[t.status] || "bg-gray-100 text-gray-500 border-gray-200 dark:border-gray-700"}`}
              >
                {t.status?.replace("_", " ")}
              </span>
              <span
                className={`text-[10px] font-mono uppercase tracking-wider ${PRIORITY_COLORS[t.priority] || ""}`}
              >
                {t.priority}
              </span>
              <span className="flex-1 min-w-0">
                <span className="font-medium text-sm truncate block">
                  {t.subject}
                </span>
                <span className="text-[11px] font-mono text-gray-400">
                  #{t.id.slice(3, 11)} ·{" "}
                  {(t.comments?.length || 0)} repl
                  {(t.comments?.length || 0) === 1 ? "y" : "ies"} ·{" "}
                  {t.updated_at?.slice(0, 16).replace("T", " ")}
                </span>
              </span>
              {isAdmin && (
                <span className="text-[11px] font-mono text-gray-500 truncate max-w-[200px]">
                  {t.user_email}
                </span>
              )}
            </NavLink>
          </li>
        ))}
      </ul>
    </div>
  );
}

// ---------- Single ticket conversation ---------------------------------

export function TicketDetailPage() {
  const { ticketId } = useParams();
  const { user, isAdmin } = useAuth();
  const [t, setT] = useState(null);
  const [reply, setReply] = useState("");
  const [busy, setBusy] = useState(false);

  const load = () =>
    api
      .getTicket(ticketId)
      .then(setT)
      .catch(() => setT(null));

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ticketId]);

  if (!t)
    return (
      <div className="text-xs font-mono text-gray-400" data-testid="ticket-loading">
        Loading…
      </div>
    );

  const sendReply = async (e) => {
    e.preventDefault();
    if (!reply.trim()) return;
    setBusy(true);
    try {
      const updated = await api.addTicketComment(ticketId, reply.trim());
      setT(updated);
      setReply("");
    } catch (err) {
      toast.error(formatApiErrorDetail(err.response?.data?.detail) || "Could not send reply");
    } finally {
      setBusy(false);
    }
  };

  const changeStatus = async (status) => {
    try {
      const u = await api.updateTicket(ticketId, { status });
      setT(u);
      toast.success(`Marked ${status.replace("_", " ")}`);
    } catch (err) {
      toast.error(formatApiErrorDetail(err.response?.data?.detail) || "Could not change status");
    }
  };

  return (
    <div className="max-w-[900px]" data-testid="ticket-detail">
      <NavLink
        to="/support/tickets"
        className="text-xs font-mono text-gray-500 dark:text-gray-400 hover:text-gray-900 dark:hover:text-gray-200"
        data-testid="ticket-back"
      >
        ← Back to tickets
      </NavLink>
      <div className="mt-3 border border-gray-200 bg-white p-4">
        <div className="flex items-start justify-between gap-3 flex-wrap">
          <div>
            <h2 className="font-heading text-2xl font-black tracking-tighter">
              {t.subject}
            </h2>
            <div className="text-[11px] font-mono text-gray-500 mt-1">
              #{t.id.slice(3)} · opened{" "}
              {t.created_at?.slice(0, 16).replace("T", " ")} by{" "}
              <b>{t.user_email}</b>
            </div>
          </div>
          <div className="flex items-center gap-1 flex-wrap">
            <span
              className={`text-[10px] font-mono uppercase tracking-wider px-2 py-0.5 border ${STATUS_COLORS[t.status] || "bg-gray-100 text-gray-500 border-gray-200 dark:border-gray-700"}`}
              data-testid="ticket-status-badge"
            >
              {t.status?.replace("_", " ")}
            </span>
            <span
              className={`text-[10px] font-mono uppercase tracking-wider ${PRIORITY_COLORS[t.priority] || ""}`}
            >
              {t.priority}
            </span>
          </div>
        </div>
        <div className="mt-3 text-sm whitespace-pre-wrap" data-testid="ticket-body-view">
          {t.body}
        </div>

        {/* Status controls */}
        <div className="mt-4 flex flex-wrap gap-2">
          {isAdmin &&
            ["open", "in_progress", "waiting_customer", "resolved"].map(
              (s) =>
                s !== t.status && (
                  <button
                    key={s}
                    onClick={() => changeStatus(s)}
                    className="text-[11px] font-mono px-2 py-1 border border-gray-300 hover:bg-gray-50 dark:hover:bg-gray-800"
                    data-testid={`ticket-status-${s}`}
                  >
                    Mark {s.replace("_", " ")}
                  </button>
                ),
            )}
          {!isAdmin && t.status !== "closed" && (
            <button
              onClick={() => changeStatus("closed")}
              className="text-[11px] font-mono px-2 py-1 border border-gray-300 hover:bg-gray-50 dark:hover:bg-gray-800"
              data-testid="ticket-close"
            >
              Close ticket
            </button>
          )}
        </div>
      </div>

      {/* Comments */}
      <div className="mt-4 space-y-2" data-testid="ticket-comments">
        {(t.comments || []).map((c) => (
          <div
            key={c.id}
            className={`border p-3 ${
              c.author_role === "admin"
                ? "border-emerald-200 bg-emerald-50"
                : "border-gray-200 bg-white"
            }`}
            data-testid={`ticket-comment-${c.id}`}
          >
            <div className="text-[11px] font-mono text-gray-500 flex items-center gap-2">
              {c.author_role === "admin" ? (
                <ShieldCheck size={11} className="text-emerald-600" />
              ) : (
                <UserIcon size={11} />
              )}
              <b>{c.author_name || c.author_email}</b>
              <span>·</span>
              <span>{c.created_at?.slice(0, 16).replace("T", " ")}</span>
            </div>
            <div className="mt-1 text-sm whitespace-pre-wrap">{c.body}</div>
          </div>
        ))}
      </div>

      {t.status !== "closed" && (
        <form
          onSubmit={sendReply}
          className="mt-4 border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 p-3"
          data-testid="ticket-reply-form"
        >
          <textarea
            value={reply}
            onChange={(e) => setReply(e.target.value)}
            placeholder={
              isAdmin ? "Reply to the customer…" : "Add more info / reply…"
            }
            rows={4}
            className="w-full border border-gray-200 dark:border-gray-600 bg-white dark:bg-gray-700 dark:text-gray-100 px-3 py-2 text-sm"
            data-testid="ticket-reply-body"
          />
          <div className="mt-2 flex justify-end">
            <Button
              type="submit"
              disabled={busy || !reply.trim()}
              className="bg-emerald-600 hover:bg-emerald-700"
              data-testid="ticket-reply-submit"
            >
              <Send size={14} className="mr-1.5" /> Send reply
            </Button>
          </div>
        </form>
      )}
      {/* eslint-disable-next-line no-unused-vars */}
      {false && user && <div />}
    </div>
  );
}

// ---------- Conversations (index of tickets with unread hints) --------

export function ConversationsPage() {
  const { isAdmin } = useAuth();
  const [rows, setRows] = useState([]);
  useEffect(() => {
    api
      .listTickets()
      .then((ts) => {
        // sort active first
        ts.sort((a, b) => {
          const activeRank = (t) =>
            t.status === "closed" ? 2 : t.status === "resolved" ? 1 : 0;
          return activeRank(a) - activeRank(b);
        });
        setRows(ts);
      })
      .catch(() => setRows([]));
  }, []);

  if (rows.length === 0)
    return (
      <div
        className="border border-dashed border-gray-300 p-8 text-center text-xs text-gray-400 dark:text-gray-500 font-mono"
        data-testid="conversations-empty"
      >
        No conversations yet. Open a ticket first.
      </div>
    );

  return (
    <div className="space-y-2" data-testid="conversations-page">
      {rows.map((t) => {
        const last = (t.comments || []).slice(-1)[0];
        const awaitingYou = isAdmin
          ? t.status === "open" || t.status === "in_progress"
          : t.status === "waiting_customer";
        return (
          <NavLink
            key={t.id}
            to={`/support/tickets/${t.id}`}
            className="block border border-gray-200 bg-white hover:bg-gray-50 px-4 py-3"
            data-testid={`conv-row-${t.id}`}
          >
            <div className="flex items-center justify-between gap-2">
              <span className="font-medium text-sm truncate">{t.subject}</span>
              {awaitingYou && (
                <span
                  className="text-[10px] font-mono uppercase tracking-wider px-2 py-0.5 bg-amber-100 text-amber-700 border border-amber-200"
                  data-testid={`conv-needs-reply-${t.id}`}
                >
                  Needs your reply
                </span>
              )}
            </div>
            <div className="text-[11px] font-mono text-gray-400 mt-0.5 truncate">
              {last ? (
                <>
                  <b>{last.author_name || last.author_email}:</b> {last.body}
                </>
              ) : (
                "(no replies yet)"
              )}
            </div>
          </NavLink>
        );
      })}
    </div>
  );
}

// ---------- Help --------------------------------------------------------

const SHORTCUTS = [
  ["g d", "Go to Dashboard"],
  ["g p", "Go to Projects"],
  ["/", "Focus search (where available)"],
  ["⇧ ?", "Show this help panel"],
];
// FAQ source-of-truth lives in lib/faqs.js — shared with marketing.

export function HelpPage() {
  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-6" data-testid="help-page">
      <div className="lg:col-span-8 space-y-4">
        <div>
          <h2 className="font-heading text-lg font-bold">Frequently asked questions</h2>
          <p className="text-xs text-gray-500 dark:text-gray-400 font-mono uppercase tracking-wider mt-1">
            Same answers as the public site — kept in lockstep so you never get conflicting info.
          </p>
        </div>
        <div className="space-y-4">
          {faqsByCategory().map((cat) => (
            <div key={cat.key} data-testid={`faq-cat-${cat.key}`}>
              <h4 className="text-[10px] uppercase tracking-[0.25em] text-emerald-700 font-mono mb-2">
                {cat.label}
              </h4>
              <div className="space-y-2">
                {cat.items.map((f, i) => (
                  <details
                    key={f.q}
                    className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 p-4 group"
                    data-testid={`faq-${cat.key}-${i}`}
                  >
                    <summary className="cursor-pointer list-none flex items-center justify-between gap-3 dark:text-gray-100">
                      <span className="text-sm font-semibold">{f.q}</span>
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
      </div>
      <div className="lg:col-span-4 space-y-4">
        <h2 className="font-heading text-lg font-bold">Keyboard shortcuts</h2>
        <ul className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 divide-y divide-gray-200 dark:divide-gray-700">
          {SHORTCUTS.map(([k, v]) => (
            <li key={k} className="flex items-center justify-between px-3 py-2">
              <kbd className="font-mono text-[11px] bg-gray-100 dark:bg-gray-700 dark:text-gray-200 px-1.5 py-0.5 border border-gray-300 dark:border-gray-600">
                {k}
              </kbd>
              <span className="text-xs text-gray-600 dark:text-gray-300 ml-2">{v}</span>
            </li>
          ))}
        </ul>
        <div className="border border-gray-200 dark:border-gray-700 bg-blue-50 dark:bg-blue-950 p-4" data-testid="help-contact">
          <h3 className="font-heading text-base font-bold">Contact support</h3>
          <p className="text-xs text-gray-600 dark:text-gray-300 mt-1">
            Still stuck? Open a ticket — a human (or an admin in your org) will
            reply in the Conversations panel.
          </p>
          <NavLink
            to="/support/tickets"
            className="inline-block mt-3 bg-emerald-600 hover:bg-emerald-700 text-white text-sm px-3 py-1.5"
            data-testid="help-new-ticket"
          >
            Open a ticket →
          </NavLink>
        </div>
      </div>
    </div>
  );
}

// ---------- Admin: notification settings ------------------------------

const CS_EVENT_LABELS = {
  new_ticket: "New ticket opened",
  new_message: "New reply on existing ticket",
  status_change: "Ticket status changed (admin actions)",
};

export function CustomerServiceNotificationsPage() {
  const { isAdmin } = useAuth();
  const [settings, setSettings] = useState(null);
  const [loading, setLoading] = useState(true);
  const [testing, setTesting] = useState(false);

  const reload = async () => {
    try {
      setSettings(await api.request("GET", "/cs/settings"));
    } catch (e) {
      toast.error("Failed to load CS settings");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (isAdmin) reload();
    else setLoading(false);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isAdmin]);

  if (!isAdmin) {
    return (
      <div
        className="border border-amber-200 bg-amber-50 p-4 text-sm text-amber-800"
        data-testid="cs-notifications-no-admin"
      >
        Notification settings are admin-only.
      </div>
    );
  }
  if (loading || !settings) {
    return (
      <div className="text-xs font-mono uppercase tracking-wider text-gray-400 py-8">
        Loading…
      </div>
    );
  }

  const persist = async (patch) => {
    const next = await api.request("PUT", "/cs/settings", patch);
    setSettings(next);
    return next;
  };

  const toggleEvent = async (ev) => {
    const cur = new Set(settings.notify_events || []);
    cur.has(ev) ? cur.delete(ev) : cur.add(ev);
    try {
      await persist({ notify_events: Array.from(cur) });
    } catch (e) {
      toast.error(formatApiErrorDetail(e?.response?.data?.detail) || e.message);
    }
  };

  const toggleEnabled = async (v) => {
    try {
      await persist({ notify_enabled: v });
      toast.success(v ? "Ticket alerts enabled" : "Ticket alerts paused");
    } catch (e) {
      toast.error(formatApiErrorDetail(e?.response?.data?.detail) || e.message);
    }
  };

  const sendTest = async () => {
    if (!settings.notify_webhook_url) {
      toast.error("Save a webhook URL first");
      return;
    }
    setTesting(true);
    try {
      await api.request("POST", "/cs/settings/test");
      toast.success("Test message sent — check your channel");
    } catch (e) {
      toast.error(formatApiErrorDetail(e?.response?.data?.detail) || e.message);
    } finally {
      setTesting(false);
    }
  };

  return (
    <div className="space-y-6" data-testid="cs-notifications-page">
      <ChatAlertsSetup
        isAuthed={true}
        title="Pipe new tickets into your team's chat"
        subtitle="When a customer opens a ticket or replies on an existing one, ping a Slack / Microsoft Teams / Discord channel so a human can pick it up before it ages."
        badge="Customer Service"
        initialUrl={settings.notify_webhook_url || ""}
        explainerOverride={(cfg) => (
          <>
            On every selected event, Greenlight posts a {cfg.label} message:
            ticket subject, priority, requester email, status, and a short
            preview of the body. An <b>Open ticket</b> button deep-links the
            on-call admin straight into{" "}
            <NavLink to="/support/tickets" className="text-emerald-700 font-semibold hover:underline">
              the support inbox
            </NavLink>
            . Toggle which events fire below.
          </>
        )}
        successFallback={(label) =>
          `${label} alerts saved — toggle "Send alerts" below to start sending`
        }
        onSave={async ({ url }) => {
          await persist({ notify_webhook_url: url, notify_enabled: true });
          return { successMessage: "Webhook saved & alerts enabled" };
        }}
        analyticsContext={{ surface: "customer_service" }}
      />

      <section
        className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 p-5 space-y-4"
        data-testid="cs-notifications-controls"
      >
        <div className="flex items-center justify-between">
          <div>
            <h3 className="font-heading text-base font-bold">Status</h3>
            <p className="text-xs text-gray-500 mt-0.5">
              {settings.notify_webhook_url ? (
                <>
                  Webhook saved (
                  <span className="font-mono">
                    {new URL(settings.notify_webhook_url).hostname}
                  </span>
                  )
                </>
              ) : (
                "No webhook saved yet"
              )}
            </p>
          </div>
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={sendTest}
              disabled={!settings.notify_webhook_url || testing}
              className="text-xs font-semibold border border-emerald-700 text-emerald-800 hover:bg-emerald-50 disabled:opacity-50 px-3 py-1.5 transition-colors"
              data-testid="cs-notifications-test-btn"
            >
              {testing ? "Sending…" : "Send test message"}
            </button>
            <label className="inline-flex items-center gap-2 text-xs font-semibold cursor-pointer select-none">
              <input
                type="checkbox"
                checked={!!settings.notify_enabled}
                onChange={(e) => toggleEnabled(e.target.checked)}
                disabled={!settings.notify_webhook_url}
                className="accent-emerald-600 w-4 h-4"
                data-testid="cs-notifications-enabled-toggle"
              />
              Send alerts
            </label>
          </div>
        </div>

        <div>
          <div className="text-[10px] uppercase tracking-wider text-gray-500 font-mono mb-2">
            Fire on these events
          </div>
          <div className="grid sm:grid-cols-3 gap-2">
            {Object.entries(CS_EVENT_LABELS).map(([ev, label]) => {
              const active = (settings.notify_events || []).includes(ev);
              return (
                <label
                  key={ev}
                  className={`flex items-start gap-2 p-3 border cursor-pointer transition-colors ${
                    active
                      ? "border-emerald-400 bg-emerald-50"
                      : "border-gray-200 bg-white hover:border-gray-400"
                  }`}
                  data-testid={`cs-event-${ev}`}
                >
                  <input
                    type="checkbox"
                    checked={active}
                    onChange={() => toggleEvent(ev)}
                    className="accent-emerald-600 mt-0.5"
                  />
                  <div>
                    <div className="text-xs font-semibold">{label}</div>
                    <div className="text-[11px] text-gray-500 font-mono">{ev}</div>
                  </div>
                </label>
              );
            })}
          </div>
        </div>

        {settings.updated_by && (
          <div className="text-[11px] text-gray-400 font-mono">
            Last updated by {settings.updated_by}
            {settings.updated_at && (
              <> · {new Date(settings.updated_at).toLocaleString()}</>
            )}
          </div>
        )}
      </section>
    </div>
  );
}

// ---------- Admin analytics -------------------------------------------

const usd = (n) => "$" + (Number(n) || 0).toFixed(n >= 1 ? 2 : 3);

export function CustomerAnalyticsPage() {
  const [data, setData] = useState(null);
  const [busy, setBusy] = useState(true);
  useEffect(() => {
    api
      .customerAnalytics(50)
      .then(setData)
      .catch(() => setData(null))
      .finally(() => setBusy(false));
  }, []);

  if (busy)
    return (
      <div className="text-xs font-mono text-gray-400" data-testid="analytics-loading">
        Loading…
      </div>
    );
  if (!data)
    return (
      <div className="text-xs font-mono text-gray-400" data-testid="analytics-error">
        Could not load analytics.
      </div>
    );

  const t = data.totals;
  return (
    <div data-testid="customer-analytics">
      <div className="grid grid-cols-2 md:grid-cols-6 border border-gray-200 bg-white mb-5">
        <TotalStat label="Users" value={t.users} />
        <TotalStat label="Projects" value={t.projects} />
        <TotalStat label="Executions" value={t.executions} />
        <TotalStat label="AI spend" value={usd(t.ai_spend_usd)} />
        <TotalStat label="Open tickets" value={t.open_tickets} />
        <TotalStat label="Feedback" value={t.open_feedback} />
      </div>

      <h2 className="font-heading text-lg font-bold mb-2">
        Top users by AI spend & usage
      </h2>
      <div className="border border-gray-200 bg-white overflow-x-auto">
        <table className="min-w-full text-xs">
          <thead className="bg-gray-50 text-[10px] font-mono uppercase tracking-wider text-gray-500 dark:text-gray-400">
            <tr>
              <th className="text-left px-3 py-2">User</th>
              <th className="text-right px-3 py-2">Projects</th>
              <th className="text-right px-3 py-2">Executions</th>
              <th className="text-right px-3 py-2">AI spend</th>
              <th className="text-right px-3 py-2">Open tickets</th>
              <th className="text-left px-3 py-2">Joined</th>
            </tr>
          </thead>
          <tbody>
            {data.top_users.map((u) => (
              <tr
                key={u.user_id}
                className="border-t border-gray-100 dark:border-gray-800 hover:bg-gray-50 dark:hover:bg-gray-800"
                data-testid={`analytics-row-${u.user_id}`}
              >
                <td className="px-3 py-2 font-mono">
                  <div className="font-semibold text-gray-900">
                    {u.name || u.email}
                  </div>
                  <div className="text-[11px] text-gray-500 dark:text-gray-400">{u.email}</div>
                </td>
                <td className="px-3 py-2 text-right tabular">{u.projects}</td>
                <td className="px-3 py-2 text-right tabular">{u.executions}</td>
                <td className="px-3 py-2 text-right tabular text-amber-700 font-mono">
                  {usd(u.ai_spend_usd)}
                </td>
                <td className="px-3 py-2 text-right tabular">
                  {u.open_tickets}
                </td>
                <td className="px-3 py-2 text-gray-500 font-mono">
                  {u.created_at?.slice(0, 10)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

const TotalStat = ({ label, value }) => (
  <div className="px-3 py-3 border-r border-gray-200 last:border-r-0">
    <div className="text-[10px] font-mono uppercase tracking-wider text-gray-500 dark:text-gray-400">
      {label}
    </div>
    <div className="font-heading text-xl font-black tabular mt-0.5">
      {value}
    </div>
  </div>
);
