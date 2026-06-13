/**
 * Phase 9.2 — Accept-invite landing page.
 *
 * Public route — anyone with the token URL can hit it. Reads invite
 * metadata, then either accepts (if logged in with matching email)
 * or redirects to /login?mode=register&email=...&accept_token=...
 * to complete signup before accepting.
 */
import React, { useEffect, useState } from "react";
import { useSearchParams, useNavigate, Link } from "react-router-dom";
import { toast } from "sonner";
import { formatApiErrorDetail } from "../lib/utils";
import { Mail, Building2, Loader2, AlertTriangle, Check } from "lucide-react";
import { GreenlightWordmark } from "../components/Brand";
import { api } from "../lib/api";
import { useAuth } from "../lib/AuthContext";
import { useOrg } from "../lib/OrgContext";

function stashPendingInvite(token, email) {
  try {
    const raw = sessionStorage.getItem("greenlight.pending_invites") || "[]";
    const list = JSON.parse(raw);
    if (!list.some((s) => s.token === token)) {
      list.push({ token, email });
      sessionStorage.setItem("greenlight.pending_invites", JSON.stringify(list));
    }
  } catch {}
}

export default function AcceptInvite() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const token = params.get("token");
  const { isAuthed, user, loading: authLoading } = useAuth();
  const { refreshOrgs, switchOrg } = useOrg();
  const [invite, setInvite] = useState(null);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState(null);
  const [accepting, setAccepting] = useState(false);

  useEffect(() => {
    if (!token) {
      setErr({ kind: "missing", message: "No invite token in URL." });
      setLoading(false);
      return;
    }
    api
      .getInviteByToken(token)
      .then((inv) => {
        setInvite(inv);
        stashPendingInvite(token, inv.email);
      })
      .catch((e) => {
        const status = e.response?.status;
        const detail = e.response?.data?.detail || e.message;
        setErr({ kind: status === 404 ? "missing" : "error", message: detail });
      })
      .finally(() => setLoading(false));
  }, [token]);

  const accept = async () => {
    if (!isAuthed) {
      // Route to register / login flow with the invite email pre-filled.
      const url =
        `/login?mode=register&email=${encodeURIComponent(invite.email)}` +
        `&accept_token=${encodeURIComponent(token)}`;
      navigate(url);
      return;
    }
    if (
      (user?.email || "").toLowerCase() !== (invite?.email || "").toLowerCase()
    ) {
      // Wrong account — handled by render below; this guard is just defence
      // in depth.
      return;
    }
    setAccepting(true);
    try {
      const res = await api.acceptInvite(token);
      toast.success(`Joined ${invite.org_name}`);
      // Clear from sessionStorage stash
      try {
        const raw = sessionStorage.getItem("greenlight.pending_invites") || "[]";
        const list = JSON.parse(raw).filter((s) => s.token !== token);
        sessionStorage.setItem("greenlight.pending_invites", JSON.stringify(list));
      } catch {}
      await refreshOrgs();
      if (res?.org_id) await switchOrg(res.org_id);
      navigate("/dashboard");
    } catch (e) {
      toast.error(formatApiErrorDetail(e.response?.data?.detail) || "Could not accept invite");
    } finally {
      setAccepting(false);
    }
  };

  return (
    <div
      className="min-h-screen bg-gradient-to-br from-gray-50 via-white to-emerald-50 dark:from-gray-950 dark:via-gray-900 dark:to-gray-950 flex items-center justify-center px-4"
      data-testid="accept-invite-page"
    >
      <div className="w-full max-w-md bg-white dark:bg-gray-900 border border-gray-200 dark:border-gray-700 shadow-sm">
        <div className="px-6 pt-6 pb-3 border-b border-gray-200 dark:border-gray-700">
          <GreenlightWordmark subtitle="AI QA Platform" />
          <div className="flex items-center gap-2 mt-6">
            <Mail size={18} className="text-emerald-600" />
            <h1 className="font-heading text-xl font-black tracking-tighter">
              Team invite
            </h1>
          </div>
        </div>
        <div className="px-6 py-6">
          {(authLoading || loading) && (
            <div className="flex items-center gap-2 text-sm text-gray-500">
              <Loader2 size={14} className="animate-spin" /> Loading invite…
            </div>
          )}
          {!loading && err && (
            <div
              className="space-y-3"
              data-testid="accept-invite-error"
            >
              <div className="flex items-start gap-2 text-sm text-red-700 dark:text-red-300">
                <AlertTriangle size={16} className="mt-0.5 shrink-0" />
                <div>
                  <div className="font-semibold">
                    {err.kind === "missing"
                      ? "This invite is invalid"
                      : "Could not load invite"}
                  </div>
                  <div className="text-xs mt-1">
                    {err.message ||
                      "The link may be expired, revoked, or already used. Contact the org admin."}
                  </div>
                </div>
              </div>
              <Link
                to="/dashboard"
                className="inline-block text-xs text-emerald-600 hover:underline"
              >
                Go to dashboard →
              </Link>
            </div>
          )}
          {!loading && invite && !err && (
            <div className="space-y-5">
              <div className="text-sm leading-relaxed">
                <span className="font-semibold">
                  {invite.invited_by_email || "An admin"}
                </span>{" "}
                invited you to join{" "}
                <span className="inline-flex items-center gap-1 px-1.5 py-0.5 bg-emerald-50 dark:bg-emerald-900/30 text-emerald-800 dark:text-emerald-300 font-mono text-xs">
                  <Building2 size={11} /> {invite.org_name}
                </span>{" "}
                as{" "}
                <span className="px-1.5 py-0.5 bg-sky-100 dark:bg-sky-900/30 text-sky-800 dark:text-sky-300 font-mono text-[11px] uppercase">
                  {invite.role}
                </span>
                .
              </div>
              <div className="text-xs text-gray-500 font-mono">
                Invite email: {invite.email}
              </div>

              {/* Already-accepted */}
              {invite.status === "accepted" && (
                <div className="p-3 bg-emerald-50 dark:bg-emerald-900/20 border border-emerald-200 dark:border-emerald-800 text-xs flex items-center gap-2">
                  <Check size={13} className="text-emerald-600" />
                  You're already a member of {invite.org_name}.
                </div>
              )}

              {/* Revoked / expired */}
              {(invite.status === "revoked" || invite.status === "expired") && (
                <div
                  className="p-3 bg-amber-50 dark:bg-amber-900/20 border border-amber-200 dark:border-amber-800 text-xs"
                  data-testid="accept-invite-error"
                >
                  This invite has been {invite.status}. Contact the org admin for a fresh link.
                </div>
              )}

              {/* Wrong account */}
              {isAuthed && invite.status === "pending" && (user?.email || "").toLowerCase() !== invite.email.toLowerCase() && (
                <div
                  className="p-3 bg-amber-50 dark:bg-amber-900/20 border border-amber-200 dark:border-amber-800 text-xs"
                  data-testid="accept-invite-error"
                >
                  This invite is for <b>{invite.email}</b>, but you're signed in as <b>{user?.email}</b>. Sign out and sign in with the right account, or ask the inviter to send a new invite to your address.
                </div>
              )}

              {/* Accept button — happy path */}
              {invite.status === "pending" &&
                (!isAuthed ||
                  (user?.email || "").toLowerCase() === invite.email.toLowerCase()) && (
                  <button
                    onClick={accept}
                    disabled={accepting}
                    className="w-full bg-emerald-600 text-white py-2.5 text-sm font-medium hover:bg-emerald-700 disabled:opacity-50 inline-flex items-center justify-center gap-2"
                    data-testid="accept-invite-button"
                  >
                    {accepting && <Loader2 size={14} className="animate-spin" />}
                    {isAuthed ? "Accept invite" : "Sign up & accept"}
                  </button>
              )}

              {invite.status === "accepted" && (
                <Link
                  to="/dashboard"
                  className="block w-full bg-emerald-600 text-white py-2.5 text-sm font-medium hover:bg-emerald-700 text-center"
                >
                  Go to dashboard
                </Link>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
