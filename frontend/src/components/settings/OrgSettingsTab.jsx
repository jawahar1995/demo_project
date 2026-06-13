/**
 * Phase 9.2 — OrgSettingsTab
 *
 * The Settings → Organization tab. Renders header / members table /
 * pending invites / invite form / archive section, all scoped to the
 * active org from OrgContext.
 */
import React, { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { formatApiErrorDetail } from "../../lib/utils";
import {
  Building2,
  Users,
  Mail,
  Trash2,
  Copy,
  AlertTriangle,
  Crown,
  ArrowRightLeft,
  LogOut,
  Activity,
  ChevronDown,
} from "lucide-react";
import { api } from "../../lib/api";
import { useOrg } from "../../lib/OrgContext";
import { useAuth } from "../../lib/AuthContext";
import { OrgLlmUsage } from "../OrgLlmUsage";

const ROLES = ["viewer", "editor", "admin"];

function _isPersonal(o) {
  if (!o) return true;
  if (o.kind === "personal") return true;
  return (o.name || "").startsWith("Personal — ");
}

function emailValid(s) {
  if (!s) return false;
  return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(s.trim());
}

function formatAuditTs(ts) {
  if (!ts) return "—";
  try {
    const d = new Date(ts);
    return d.toLocaleString(undefined, {
      month: "short",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return ts.slice(0, 16);
  }
}

export default function OrgSettingsTab() {
  const { activeOrg, activeOrgId, orgs, refreshOrgs, switchOrg } = useOrg();
  const { user } = useAuth();
  const navigate = useNavigate();
  const [members, setMembers] = useState([]);
  const [invites, setInvites] = useState([]);
  const [audit, setAudit] = useState([]);
  const [loading, setLoading] = useState(true);
  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteRole, setInviteRole] = useState("editor");
  const [inviteBusy, setInviteBusy] = useState(false);
  const [lastInvite, setLastInvite] = useState(null);
  const [confirmArchive, setConfirmArchive] = useState(false);
  const [emailFailedInviteId, setEmailFailedInviteId] = useState(null);
  const [linkModalUrl, setLinkModalUrl] = useState(null);
  // Phase 9.4
  const [transferOpen, setTransferOpen] = useState(false);
  const [transferTargetId, setTransferTargetId] = useState("");
  const [transferConfirmName, setTransferConfirmName] = useState("");
  const [transferBusy, setTransferBusy] = useState(false);
  const [leaveOpen, setLeaveOpen] = useState(false);
  const [leaveBusy, setLeaveBusy] = useState(false);
  const [showExpired, setShowExpired] = useState(false);

  const isPersonal = _isPersonal(activeOrg);
  const myRole = activeOrg?.role || "viewer";
  const canAdmin = myRole === "owner" || myRole === "admin";
  const canOwner = myRole === "owner";

  const load = React.useCallback(async () => {
    if (!activeOrgId) return;
    setLoading(true);
    try {
      const [m, inv, aud] = await Promise.all([
        api.listOrgMembers(activeOrgId).catch(() => []),
        canAdmin
          ? api.listOrgInvites(activeOrgId).catch(() => [])
          : Promise.resolve([]),
        canAdmin
          ? api.getOrgAudit(activeOrgId, 50).catch(() => [])
          : Promise.resolve([]),
      ]);
      setMembers(Array.isArray(m) ? m : []);
      setInvites(Array.isArray(inv) ? inv : []);
      setAudit(Array.isArray(aud) ? aud : []);
    } finally {
      setLoading(false);
    }
  }, [activeOrgId, canAdmin]);

  useEffect(() => {
    load();
  }, [load]);

  // Phase 9.4 — refresh the audit widget every 30s while the tab is
  // visible. The other tables refresh on action via the existing
  // load() call, so this stays narrow.
  useEffect(() => {
    if (!activeOrgId || !canAdmin) return;
    let stopped = false;
    const tick = async () => {
      if (stopped || document.visibilityState !== "visible") return;
      try {
        const aud = await api.getOrgAudit(activeOrgId, 50);
        if (!stopped) setAudit(Array.isArray(aud) ? aud : []);
      } catch {/* ignore */}
    };
    const t = setInterval(tick, 30000);
    return () => {
      stopped = true;
      clearInterval(t);
    };
  }, [activeOrgId, canAdmin]);

  const ownerMember = useMemo(
    () => members.find((m) => m.role === "owner"),
    [members],
  );

  const sendInvite = async (e) => {
    e.preventDefault();
    if (!emailValid(inviteEmail) || inviteBusy) return;
    setInviteBusy(true);
    setLastInvite(null);
    try {
      const res = await api.createOrgInvite(activeOrgId, {
        email: inviteEmail.trim(),
        role: inviteRole,
      });
      if (res.email_sent === false) {
        // Phase 9.3 — soft-error toast + auto-highlight the new row's
        // Copy link button so the inviter can fall back to manual share.
        toast.warning(
          "Invite created, but email delivery failed. Use the Copy link button to share manually.",
          { id: "invite-email-failed-toast" },
        );
        setEmailFailedInviteId(res.id);
        // Auto-clear pulse after 12s so it doesn't loop forever
        setTimeout(() => setEmailFailedInviteId((cur) => (cur === res.id ? null : cur)), 12000);
      } else {
        toast.success("Invite sent");
      }
      setLastInvite(res);
      setInviteEmail("");
      await load();
    } catch (err) {
      toast.error(formatApiErrorDetail(err.response?.data?.detail) || "Could not create invite");
    } finally {
      setInviteBusy(false);
    }
  };

  const changeRole = async (uid, role) => {
    try {
      await api.updateOrgMember(activeOrgId, uid, { role });
      toast.success("Role updated");
      await load();
    } catch (err) {
      toast.error(formatApiErrorDetail(err.response?.data?.detail) || "Could not change role");
    }
  };

  const removeMember = async (uid) => {
    if (!window.confirm("Remove this member from the org?")) return;
    try {
      await api.removeOrgMember(activeOrgId, uid);
      toast.success("Member removed");
      await load();
    } catch (err) {
      toast.error(formatApiErrorDetail(err.response?.data?.detail) || "Could not remove member");
    }
  };

  const revokeInvite = async (id) => {
    try {
      await api.revokeOrgInvite(activeOrgId, id);
      toast.success("Invite revoked");
      await load();
    } catch (err) {
      toast.error(formatApiErrorDetail(err.response?.data?.detail) || "Could not revoke");
    }
  };

  const copyInviteLink = async (id) => {
    try {
      const { accept_url } = await api.getInviteCopyLink(activeOrgId, id);
      try {
        await navigator.clipboard.writeText(accept_url);
        toast.success("Invite link copied to clipboard");
      } catch {
        // Clipboard API unavailable / permission denied — surface the
        // URL in an inline modal so the user can select-all + copy.
        setLinkModalUrl(accept_url);
      }
      // Stop the row pulse once the user has copied
      setEmailFailedInviteId((cur) => (cur === id ? null : cur));
    } catch (err) {
      toast.error(formatApiErrorDetail(err.response?.data?.detail) || "Could not get invite link");
    }
  };

  const archive = async () => {
    try {
      await api.deleteOrg(activeOrgId);
      toast.success("Organization archived");
      // Switch to user's personal org if available
      await refreshOrgs();
      const personal = orgs.find((o) => _isPersonal(o));
      if (personal) await switchOrg(personal.org_id);
    } catch (err) {
      toast.error(formatApiErrorDetail(err.response?.data?.detail) || "Could not archive");
    }
    setConfirmArchive(false);
  };

  // Phase 9.4 — transfer ownership
  const transferableMembers = useMemo(
    () => members.filter((m) => m.user_id !== user?.id && m.role !== "owner"),
    [members, user],
  );
  const transferOk =
    transferTargetId &&
    transferConfirmName.trim() === (activeOrg?.name || "").trim() &&
    !transferBusy;

  const doTransfer = async () => {
    if (!transferOk) return;
    setTransferBusy(true);
    try {
      await api.transferOrgOwnership(activeOrgId, transferTargetId);
      toast.success("Ownership transferred");
      setTransferOpen(false);
      setTransferTargetId("");
      setTransferConfirmName("");
      await refreshOrgs();
      await load();
    } catch (err) {
      toast.error(formatApiErrorDetail(err.response?.data?.detail) || "Could not transfer ownership");
    } finally {
      setTransferBusy(false);
    }
  };

  // Phase 9.4 — leave org
  const doLeave = async () => {
    setLeaveBusy(true);
    try {
      await api.leaveOrg(activeOrgId);
      toast.success("You left the organization");
      setLeaveOpen(false);
      await refreshOrgs();
      const personal = orgs.find((o) => _isPersonal(o));
      if (personal) await switchOrg(personal.org_id);
      navigate("/dashboard");
    } catch (err) {
      toast.error(formatApiErrorDetail(err.response?.data?.detail) || "Could not leave org");
    } finally {
      setLeaveBusy(false);
    }
  };

  const inviteAcceptUrl = (token) =>
    `${window.location.origin}/accept-invite?token=${token}`;

  if (!activeOrgId) {
    return (
      <div className="p-8 text-sm text-gray-500" data-testid="settings-org-tab">
        No active organization.
      </div>
    );
  }

  return (
    <div
      className="px-4 sm:px-6 lg:px-8 py-6 space-y-8 max-w-5xl"
      data-testid="settings-org-tab"
    >
      {/* Header card */}
      <section className="border border-gray-200 dark:border-gray-700 p-5 bg-white dark:bg-gray-900">
        <div className="flex items-start gap-4">
          <div className="w-10 h-10 bg-emerald-50 dark:bg-emerald-900/30 flex items-center justify-center">
            <Building2 size={20} className="text-emerald-600" />
          </div>
          <div className="flex-1 min-w-0">
            <div className="flex items-center gap-2 flex-wrap">
              <h2 className="font-heading text-xl font-bold truncate">
                {activeOrg?.name || "—"}
              </h2>
              <span
                className={`px-1.5 py-0.5 text-[10px] font-mono uppercase tracking-wider ${
                  isPersonal
                    ? "bg-gray-100 text-gray-700 dark:bg-gray-800 dark:text-gray-300"
                    : "bg-emerald-100 text-emerald-800 dark:bg-emerald-900/40 dark:text-emerald-300"
                }`}
              >
                {isPersonal ? "personal" : "shared"}
              </span>
              <span className="px-1.5 py-0.5 text-[10px] font-mono uppercase tracking-wider bg-sky-100 text-sky-800 dark:bg-sky-900/40 dark:text-sky-300">
                you are {myRole}
              </span>
            </div>
            <div className="text-xs text-gray-500 mt-1 flex items-center gap-3 flex-wrap font-mono">
              <span>
                <Users size={11} className="inline -mt-0.5" /> {members.length} member{members.length !== 1 ? "s" : ""}
              </span>
              {ownerMember && (
                <span title="Owner">
                  <Crown size={11} className="inline -mt-0.5 text-amber-500" /> {ownerMember.email || ownerMember.user_id}
                </span>
              )}
            </div>
          </div>
        </div>
      </section>

      {/* AI / LLM usage (W2-3 per-org read-only tab) */}
      <OrgLlmUsage />

      {/* Members table */}
      <section>
        <h3 className="text-sm font-mono uppercase tracking-[0.2em] text-gray-500 mb-2">
          Members
        </h3>
        <div
          className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-900 overflow-x-auto"
          data-testid="members-table"
        >
          {loading ? (
            <div className="p-4 text-xs text-gray-500">Loading members…</div>
          ) : (
            <table className="w-full text-sm">
              <thead className="text-[11px] uppercase tracking-wider text-gray-500 border-b border-gray-200 dark:border-gray-700">
                <tr>
                  <th className="text-left px-3 py-2 font-mono">Email</th>
                  <th className="text-left px-3 py-2 font-mono">Role</th>
                  <th className="text-left px-3 py-2 font-mono">Joined</th>
                  <th className="text-right px-3 py-2 font-mono w-12"></th>
                </tr>
              </thead>
              <tbody>
                {members.map((m) => (
                  <tr
                    key={m.user_id}
                    data-testid={`member-row-${m.user_id}`}
                    className="border-b border-gray-100 dark:border-gray-800 last:border-b-0"
                  >
                    <td className="px-3 py-2 truncate max-w-[28ch]">
                      {m.email || m.user_id}
                      {m.user_id === user?.id && (
                        <span className="ml-1 text-[10px] font-mono text-emerald-600">
                          (you)
                        </span>
                      )}
                    </td>
                    <td className="px-3 py-2">
                      {canAdmin && m.role !== "owner" && m.user_id !== user?.id ? (
                        <select
                          value={m.role}
                          onChange={(e) => changeRole(m.user_id, e.target.value)}
                          className="bg-transparent border border-gray-300 dark:border-gray-700 px-1.5 py-0.5 text-xs"
                          data-testid={`member-role-${m.user_id}`}
                        >
                          {ROLES.map((r) => (
                            <option key={r} value={r}>{r}</option>
                          ))}
                        </select>
                      ) : (
                        <span className="px-1.5 py-0.5 bg-gray-100 dark:bg-gray-800 text-[11px] font-mono">
                          {m.role}
                        </span>
                      )}
                    </td>
                    <td className="px-3 py-2 text-xs font-mono text-gray-500">
                      {(m.accepted_at || m.created_at || "").slice(0, 10) || "—"}
                    </td>
                    <td className="px-3 py-2 text-right">
                      {canAdmin && m.role !== "owner" && m.user_id !== user?.id && (
                        <button
                          onClick={() => removeMember(m.user_id)}
                          className="text-red-600 hover:bg-red-50 dark:hover:bg-red-900/30 p-1"
                          title="Remove member"
                          data-testid={`member-remove-${m.user_id}`}
                        >
                          <Trash2 size={13} />
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
                {members.length === 0 && (
                  <tr>
                    <td colSpan={4} className="px-3 py-6 text-center text-xs text-gray-500">
                      No members yet.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          )}
        </div>
      </section>

      {/* Invite form (admin+ only) */}
      {canAdmin && !isPersonal && (
        <section>
          <h3 className="text-sm font-mono uppercase tracking-[0.2em] text-gray-500 mb-2">
            Invite teammates
          </h3>
          <form
            onSubmit={sendInvite}
            className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-900 p-4 flex flex-wrap items-end gap-3"
          >
            <div className="flex-1 min-w-[220px]">
              <label className="block text-[10px] uppercase tracking-[0.2em] text-gray-500 font-mono mb-1">
                Email
              </label>
              <input
                type="email"
                value={inviteEmail}
                onChange={(e) => setInviteEmail(e.target.value)}
                placeholder="teammate@example.com"
                className="w-full border border-gray-300 dark:border-gray-700 bg-white dark:bg-gray-800 px-2.5 py-1.5 text-sm focus:outline-none focus:border-emerald-500"
                data-testid="invite-form-email"
              />
            </div>
            <div>
              <label className="block text-[10px] uppercase tracking-[0.2em] text-gray-500 font-mono mb-1">
                Role
              </label>
              <select
                value={inviteRole}
                onChange={(e) => setInviteRole(e.target.value)}
                className="border border-gray-300 dark:border-gray-700 bg-white dark:bg-gray-800 px-2.5 py-1.5 text-sm focus:outline-none focus:border-emerald-500"
                data-testid="invite-form-role"
              >
                {ROLES.map((r) => (
                  <option key={r} value={r}>{r}</option>
                ))}
              </select>
            </div>
            <button
              type="submit"
              disabled={!emailValid(inviteEmail) || inviteBusy}
              className="px-3 py-1.5 bg-emerald-600 text-white hover:bg-emerald-700 disabled:opacity-50 text-sm"
              data-testid="invite-form-send"
            >
              Send invite
            </button>
            {lastInvite && lastInvite.sent === false && (
              <div className="w-full mt-1 p-2.5 bg-amber-50 dark:bg-amber-900/20 border border-amber-200 dark:border-amber-700 text-xs flex items-center gap-2">
                <AlertTriangle size={13} className="text-amber-600 shrink-0" />
                <span className="flex-1">
                  Email send failed — copy this link to share manually:
                </span>
                <button
                  type="button"
                  onClick={() => {
                    navigator.clipboard.writeText(inviteAcceptUrl(lastInvite.token));
                    toast.success("Link copied");
                  }}
                  className="border border-amber-300 px-2 py-1 hover:bg-amber-100 dark:hover:bg-amber-900/40 inline-flex items-center gap-1"
                  data-testid="invite-copy-link"
                >
                  <Copy size={11} /> copy
                </button>
              </div>
            )}
          </form>
        </section>
      )}

      {/* Pending invites table */}
      {canAdmin && !isPersonal && (
        <section>
          <h3 className="text-sm font-mono uppercase tracking-[0.2em] text-gray-500 mb-2">
            Pending invites ({invites.filter((i) => i.status === "pending").length})
          </h3>
          <div
            className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-900 overflow-x-auto"
            data-testid="invites-table"
          >
            <table className="w-full text-sm">
              <thead className="text-[11px] uppercase tracking-wider text-gray-500 border-b border-gray-200 dark:border-gray-700">
                <tr>
                  <th className="text-left px-3 py-2 font-mono">Email</th>
                  <th className="text-left px-3 py-2 font-mono">Role</th>
                  <th className="text-left px-3 py-2 font-mono">Sent</th>
                  <th className="text-left px-3 py-2 font-mono">Expires</th>
                  <th className="text-left px-3 py-2 font-mono">Status</th>
                  <th className="text-right px-3 py-2 font-mono w-12"></th>
                </tr>
              </thead>
              <tbody>
                {invites
                  .filter((i) => i.status === "pending")
                  .map((inv) => (
                  <tr
                    key={inv.id}
                    data-testid={`invite-row-${inv.id}`}
                    className="border-b border-gray-100 dark:border-gray-800 last:border-b-0"
                  >
                    <td className="px-3 py-2 truncate max-w-[24ch]">{inv.email}</td>
                    <td className="px-3 py-2">
                      <span className="px-1.5 py-0.5 bg-gray-100 dark:bg-gray-800 text-[11px] font-mono">
                        {inv.role}
                      </span>
                    </td>
                    <td className="px-3 py-2 text-xs font-mono text-gray-500">
                      {(inv.created_at || "").slice(0, 10)}
                    </td>
                    <td className="px-3 py-2 text-xs font-mono text-gray-500">
                      {(inv.expires_at || "").slice(0, 10)}
                    </td>
                    <td className="px-3 py-2">
                      <span className="px-1.5 py-0.5 text-[11px] font-mono uppercase bg-amber-100 text-amber-800 dark:bg-amber-900/40 dark:text-amber-300">
                        {inv.status}
                      </span>
                    </td>
                    <td className="px-3 py-2 text-right">
                      <div className="inline-flex items-center gap-1">
                          <button
                            onClick={() => copyInviteLink(inv.id)}
                            className={`text-emerald-700 dark:text-emerald-400 hover:bg-emerald-50 dark:hover:bg-emerald-900/30 p-1 ${emailFailedInviteId === inv.id ? "animate-pulse ring-2 ring-amber-400" : ""}`}
                            title="Copy invite link"
                            data-testid={`invite-copy-link-${inv.id}`}
                          >
                            <Copy size={13} />
                          </button>
                          <button
                            onClick={() => revokeInvite(inv.id)}
                            className="text-red-600 hover:bg-red-50 dark:hover:bg-red-900/30 p-1"
                            title="Revoke invite"
                            data-testid={`invite-revoke-${inv.id}`}
                          >
                            <Trash2 size={13} />
                          </button>
                        </div>
                    </td>
                  </tr>
                ))}
                {invites.filter((i) => i.status === "pending").length === 0 && (
                  <tr>
                    <td colSpan={6} className="px-3 py-6 text-center text-xs text-gray-500">
                      No pending invites.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
          {/* Phase 9.4 — expired invites collapse */}
          {invites.some((i) => i.status === "expired" || i.status === "revoked" || i.status === "accepted") && (
            <details
              className="mt-3 border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-900"
              open={showExpired}
              onToggle={(e) => setShowExpired(e.currentTarget.open)}
            >
              <summary className="px-3 py-2 text-xs font-mono uppercase tracking-wider text-gray-500 cursor-pointer flex items-center gap-1.5 select-none">
                <ChevronDown size={11} className={showExpired ? "rotate-0" : "-rotate-90"} />
                Past invites ({invites.filter((i) => i.status !== "pending").length})
              </summary>
              <div className="overflow-x-auto" data-testid="invite-expired-table">
                <table className="w-full text-sm">
                  <thead className="text-[11px] uppercase tracking-wider text-gray-500 border-t border-b border-gray-200 dark:border-gray-700">
                    <tr>
                      <th className="text-left px-3 py-2 font-mono">Email</th>
                      <th className="text-left px-3 py-2 font-mono">Role</th>
                      <th className="text-left px-3 py-2 font-mono">Sent</th>
                      <th className="text-left px-3 py-2 font-mono">Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {invites
                      .filter((i) => i.status !== "pending")
                      .map((inv) => (
                        <tr key={inv.id} className="border-b border-gray-100 dark:border-gray-800 last:border-b-0">
                          <td className="px-3 py-2 truncate max-w-[24ch] text-gray-500">{inv.email}</td>
                          <td className="px-3 py-2">
                            <span className="px-1.5 py-0.5 bg-gray-100 dark:bg-gray-800 text-[11px] font-mono">
                              {inv.role}
                            </span>
                          </td>
                          <td className="px-3 py-2 text-xs font-mono text-gray-500">
                            {(inv.created_at || "").slice(0, 10)}
                          </td>
                          <td className="px-3 py-2">
                            <span
                              className={`px-1.5 py-0.5 text-[11px] font-mono uppercase ${
                                inv.status === "accepted"
                                  ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-900/40 dark:text-emerald-300"
                                  : inv.status === "expired"
                                  ? "bg-gray-200 text-gray-700 dark:bg-gray-800 dark:text-gray-400"
                                  : "bg-gray-100 text-gray-700 dark:bg-gray-800 dark:text-gray-300"
                              }`}
                            >
                              {inv.status}
                            </span>
                          </td>
                        </tr>
                      ))}
                  </tbody>
                </table>
              </div>
            </details>
          )}
        </section>
      )}

      {/* Phase 9.4 — Recent activity (audit widget) */}
      {canAdmin && (
        <section data-testid="org-audit-widget">
          <h3 className="text-sm font-mono uppercase tracking-[0.2em] text-gray-500 mb-2 flex items-center gap-1.5">
            <Activity size={12} /> Recent activity
          </h3>
          <div className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-900 overflow-x-auto">
            {audit.length === 0 ? (
              <div className="p-4 text-xs text-gray-500">No recent activity.</div>
            ) : (
              <table className="w-full text-sm">
                <thead className="text-[11px] uppercase tracking-wider text-gray-500 border-b border-gray-200 dark:border-gray-700">
                  <tr>
                    <th className="text-left px-3 py-2 font-mono w-32">When</th>
                    <th className="text-left px-3 py-2 font-mono">Action</th>
                    <th className="text-left px-3 py-2 font-mono">Actor</th>
                    <th className="text-left px-3 py-2 font-mono">Target</th>
                  </tr>
                </thead>
                <tbody>
                  {audit.slice(0, 20).map((row) => {
                    const actor = members.find((m) => m.user_id === row.actor_user_id);
                    const actorLabel = actor?.email || row.actor_user_id || "—";
                    const targetLabel =
                      row.after?.email ||
                      row.after?.name ||
                      row.resource_id ||
                      "—";
                    return (
                      <tr
                        key={row.id}
                        data-testid={`org-audit-row-${row.id}`}
                        className="border-b border-gray-100 dark:border-gray-800 last:border-b-0"
                      >
                        <td className="px-3 py-2 text-xs font-mono text-gray-500 whitespace-nowrap">
                          {formatAuditTs(row.ts)}
                        </td>
                        <td className="px-3 py-2">
                          <span className="px-1.5 py-0.5 bg-emerald-50 dark:bg-emerald-900/30 text-emerald-700 dark:text-emerald-300 text-[11px] font-mono">
                            {row.action}
                          </span>
                        </td>
                        <td className="px-3 py-2 text-xs truncate max-w-[24ch]">{actorLabel}</td>
                        <td className="px-3 py-2 text-xs font-mono text-gray-500 truncate max-w-[24ch]">
                          {targetLabel}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            )}
          </div>
        </section>
      )}

      {/* Phase 9.4 — Transfer ownership (owner-only, non-personal) */}
      {canOwner && !isPersonal && (
        <section className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-900 p-5">
          <div className="flex items-start gap-3">
            <ArrowRightLeft size={20} className="text-emerald-700 shrink-0 mt-0.5" />
            <div className="flex-1">
              <h3 className="font-heading font-bold">Transfer ownership</h3>
              <p className="text-xs text-gray-500 mt-1">
                Hand the owner role to another existing member. You will
                be demoted to admin. The new owner can re-transfer back.
              </p>
              <button
                onClick={() => setTransferOpen(true)}
                disabled={transferableMembers.length === 0}
                className="mt-3 px-3 py-1.5 border border-emerald-300 dark:border-emerald-700 text-emerald-700 dark:text-emerald-300 text-sm hover:bg-emerald-50 dark:hover:bg-emerald-900/30 disabled:opacity-50 disabled:cursor-not-allowed"
                data-testid="transfer-ownership-button"
                title={
                  transferableMembers.length === 0
                    ? "Invite another member first"
                    : "Transfer ownership to a teammate"
                }
              >
                Transfer ownership…
              </button>
            </div>
          </div>
        </section>
      )}

      {/* Phase 9.4 — Leave organization (non-personal, hidden for sole-owner edge case) */}
      {!isPersonal && (
        <section className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-900 p-5">
          <div className="flex items-start gap-3">
            <LogOut size={20} className="text-gray-700 dark:text-gray-300 shrink-0 mt-0.5" />
            <div className="flex-1">
              <h3 className="font-heading font-bold">Leave organization</h3>
              <p className="text-xs text-gray-500 mt-1">
                You'll lose access to this org's projects, executions,
                and shared data. Personal data remains untouched.
              </p>
              <button
                onClick={() => setLeaveOpen(true)}
                disabled={canOwner}
                className="mt-3 px-3 py-1.5 border border-gray-300 dark:border-gray-700 text-sm hover:bg-gray-50 dark:hover:bg-gray-800 disabled:opacity-50 disabled:cursor-not-allowed"
                data-testid="leave-org-button"
                title={
                  canOwner
                    ? "Transfer ownership first — owners can't leave"
                    : "Leave this organization"
                }
              >
                Leave {activeOrg?.name || "organization"}
              </button>
            </div>
          </div>
        </section>
      )}

      {/* Soft-archive section (owner-only, non-personal) */}
      {canOwner && !isPersonal && (
        <section className="border border-red-200 dark:border-red-900/40 bg-red-50/50 dark:bg-red-900/10 p-5">
          <div className="flex items-start gap-3">
            <AlertTriangle size={20} className="text-red-600 shrink-0 mt-0.5" />
            <div className="flex-1">
              <h3 className="font-heading font-bold text-red-700 dark:text-red-300">
                Archive this organization
              </h3>
              <p className="text-xs text-red-700 dark:text-red-300/80 mt-1">
                Members will lose access immediately. Projects stay archived
                until restored by support. This is owner-only.
              </p>
              {confirmArchive ? (
                <div className="mt-3 flex items-center gap-2">
                  <button
                    onClick={archive}
                    className="px-3 py-1.5 bg-red-600 text-white text-sm hover:bg-red-700"
                    data-testid="org-archive-confirm"
                  >
                    Yes, archive {activeOrg?.name}
                  </button>
                  <button
                    onClick={() => setConfirmArchive(false)}
                    className="px-3 py-1.5 border border-gray-300 dark:border-gray-700 text-sm hover:bg-gray-50 dark:hover:bg-gray-800"
                  >
                    Cancel
                  </button>
                </div>
              ) : (
                <button
                  onClick={() => setConfirmArchive(true)}
                  className="mt-3 px-3 py-1.5 border border-red-300 dark:border-red-700 text-red-700 dark:text-red-300 text-sm hover:bg-red-100 dark:hover:bg-red-900/30"
                  data-testid="org-archive-button"
                >
                  Archive organization…
                </button>
              )}
            </div>
          </div>
        </section>
      )}
      {/* Phase 9.3 — inline modal fallback when navigator.clipboard fails */}
      {linkModalUrl && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4"
          role="dialog"
          aria-modal="true"
          data-testid="invite-link-fallback-modal"
        >
          <div className="w-full max-w-lg bg-white dark:bg-gray-900 border border-gray-200 dark:border-gray-700 shadow-xl">
            <div className="px-5 py-3 border-b border-gray-200 dark:border-gray-700 flex items-center gap-2">
              <Copy size={14} className="text-emerald-600" />
              <h3 className="font-heading text-base font-bold">Invite link</h3>
            </div>
            <div className="px-5 py-4 space-y-3">
              <p className="text-xs text-gray-500">
                Your browser blocked the clipboard write. Select the link
                below and copy it manually.
              </p>
              <input
                type="text"
                readOnly
                value={linkModalUrl}
                onFocus={(e) => e.target.select()}
                className="w-full border border-gray-300 dark:border-gray-700 px-2.5 py-1.5 text-xs font-mono bg-gray-50 dark:bg-gray-800 focus:outline-none focus:border-emerald-500"
              />
              <div className="flex items-center justify-end">
                <button
                  onClick={() => setLinkModalUrl(null)}
                  className="px-3 py-1.5 text-sm border border-gray-300 dark:border-gray-700 hover:bg-gray-50 dark:hover:bg-gray-800"
                >
                  Close
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
      {/* Phase 9.4 — Transfer-ownership confirm modal */}
      {transferOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4"
          role="dialog"
          aria-modal="true"
          data-testid="transfer-ownership-modal"
        >
          <div className="w-full max-w-lg bg-white dark:bg-gray-900 border border-gray-200 dark:border-gray-700 shadow-xl">
            <div className="px-5 py-3 border-b border-gray-200 dark:border-gray-700 flex items-center gap-2">
              <ArrowRightLeft size={14} className="text-emerald-600" />
              <h3 className="font-heading text-base font-bold">Transfer ownership</h3>
            </div>
            <div className="px-5 py-4 space-y-4">
              <p className="text-xs text-gray-500">
                The selected member will become the new owner. You will be
                demoted to <span className="font-mono">admin</span>. This
                action is reversible — the new owner can transfer back.
              </p>
              <div>
                <label className="block text-[10px] uppercase tracking-[0.2em] text-gray-500 font-mono mb-1">
                  New owner
                </label>
                <select
                  value={transferTargetId}
                  onChange={(e) => setTransferTargetId(e.target.value)}
                  className="w-full border border-gray-300 dark:border-gray-700 bg-white dark:bg-gray-800 px-2.5 py-1.5 text-sm focus:outline-none focus:border-emerald-500"
                  data-testid="transfer-ownership-target"
                >
                  <option value="">— Select a member —</option>
                  {transferableMembers.map((m) => (
                    <option key={m.user_id} value={m.user_id}>
                      {m.email || m.user_id} ({m.role})
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-[10px] uppercase tracking-[0.2em] text-gray-500 font-mono mb-1">
                  Type <span className="font-mono text-emerald-700 dark:text-emerald-400">{activeOrg?.name}</span> to confirm
                </label>
                <input
                  type="text"
                  value={transferConfirmName}
                  onChange={(e) => setTransferConfirmName(e.target.value)}
                  placeholder={activeOrg?.name || ""}
                  className="w-full border border-gray-300 dark:border-gray-700 bg-white dark:bg-gray-800 px-2.5 py-1.5 text-sm font-mono focus:outline-none focus:border-emerald-500"
                  data-testid="transfer-ownership-confirm-name"
                />
              </div>
              <div className="flex items-center justify-end gap-2 pt-2">
                <button
                  onClick={() => {
                    setTransferOpen(false);
                    setTransferTargetId("");
                    setTransferConfirmName("");
                  }}
                  className="px-3 py-1.5 text-sm border border-gray-300 dark:border-gray-700 hover:bg-gray-50 dark:hover:bg-gray-800"
                >
                  Cancel
                </button>
                <button
                  onClick={doTransfer}
                  disabled={!transferOk}
                  className="px-3 py-1.5 text-sm bg-emerald-600 text-white hover:bg-emerald-700 disabled:opacity-50 disabled:cursor-not-allowed"
                  data-testid="transfer-ownership-confirm"
                >
                  {transferBusy ? "Transferring…" : "Transfer ownership"}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Phase 9.4 — Leave-org confirm modal */}
      {leaveOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4"
          role="dialog"
          aria-modal="true"
          data-testid="leave-org-modal"
        >
          <div className="w-full max-w-md bg-white dark:bg-gray-900 border border-gray-200 dark:border-gray-700 shadow-xl">
            <div className="px-5 py-3 border-b border-gray-200 dark:border-gray-700 flex items-center gap-2">
              <LogOut size={14} className="text-gray-700 dark:text-gray-300" />
              <h3 className="font-heading text-base font-bold">Leave organization</h3>
            </div>
            <div className="px-5 py-4 space-y-3">
              <p className="text-xs text-gray-500">
                Are you sure? You'll lose access to{" "}
                <span className="font-mono text-gray-700 dark:text-gray-300">
                  {activeOrg?.name}
                </span>
                's projects and shared data.
              </p>
              <div className="flex items-center justify-end gap-2 pt-1">
                <button
                  onClick={() => setLeaveOpen(false)}
                  className="px-3 py-1.5 text-sm border border-gray-300 dark:border-gray-700 hover:bg-gray-50 dark:hover:bg-gray-800"
                >
                  Cancel
                </button>
                <button
                  onClick={doLeave}
                  disabled={leaveBusy}
                  className="px-3 py-1.5 text-sm bg-red-600 text-white hover:bg-red-700 disabled:opacity-50"
                  data-testid="leave-org-confirm"
                >
                  {leaveBusy ? "Leaving…" : "Yes, leave"}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
