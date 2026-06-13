/**
 * Phase 9.2 — OrgSwitcher
 *
 * Mounted in the AppLayout nav header. Shows the active org name +
 * role pill, opens a dropdown with all the user's orgs, a "Create
 * new org" affordance, and a "Pending invites" entry if any are
 * stashed by the AcceptInvite landing page.
 */
import React, { useEffect, useState } from "react";
import { Building2, Check, Plus, Mail, ChevronDown } from "lucide-react";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "./ui/dropdown-menu";
import { useOrg } from "../lib/OrgContext";
import { api } from "../lib/api";
import { formatApiErrorDetail } from "../lib/utils";
import CreateOrgModal from "./CreateOrgModal";
import { toast } from "sonner";

const ROLE_STYLES = {
  owner: "bg-emerald-100 text-emerald-800 dark:bg-emerald-900/40 dark:text-emerald-300",
  admin: "bg-sky-100 text-sky-800 dark:bg-sky-900/40 dark:text-sky-300",
  editor: "bg-violet-100 text-violet-800 dark:bg-violet-900/40 dark:text-violet-300",
  viewer: "bg-gray-100 text-gray-700 dark:bg-gray-800 dark:text-gray-300",
};

function RolePill({ role }) {
  const cls = ROLE_STYLES[role] || ROLE_STYLES.viewer;
  return (
    <span className={`ml-1 inline-flex items-center px-1.5 py-0.5 text-[10px] font-mono uppercase tracking-wider ${cls}`}>
      {role || "member"}
    </span>
  );
}

export default function OrgSwitcher() {
  const { orgs, activeOrg, switchOrg, refreshOrgs } = useOrg();
  const [createOpen, setCreateOpen] = useState(false);
  const [pendingInvites, setPendingInvites] = useState([]);

  useEffect(() => {
    api
      .listMyPendingInvites()
      .then((rows) => setPendingInvites(Array.isArray(rows) ? rows : []))
      .catch(() => setPendingInvites([]));
  }, [orgs.length]);

  const handleSwitch = async (id) => {
    try {
      await switchOrg(id);
    } catch (e) {
      toast.error(formatApiErrorDetail(e.response?.data?.detail) || "Could not switch org");
    }
  };

  const acceptStashed = async (token) => {
    try {
      const res = await api.acceptInvite(token);
      toast.success("Invite accepted");
      // remove from sessionStorage
      try {
        const raw = sessionStorage.getItem("greenlight.pending_invites") || "[]";
        const list = JSON.parse(raw).filter((s) => s.token !== token);
        sessionStorage.setItem("greenlight.pending_invites", JSON.stringify(list));
      } catch {}
      await refreshOrgs();
      if (res?.org_id) await switchOrg(res.org_id);
    } catch (e) {
      toast.error(formatApiErrorDetail(e.response?.data?.detail) || "Could not accept invite");
    }
  };

  if (!orgs.length) return null;

  return (
    <>
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <button
            className="hidden md:inline-flex items-center gap-1.5 px-2 py-1 border border-gray-200 dark:border-gray-700 hover:bg-gray-50 dark:hover:bg-gray-800 text-xs"
            data-testid="org-switcher-trigger"
            aria-label="Switch organization"
          >
            <Building2 size={13} className="text-emerald-600" />
            <span
              className="font-medium truncate max-w-[12ch]"
              data-testid="org-switcher-current"
            >
              {activeOrg?.name || "Personal"}
            </span>
            {activeOrg?.role && <RolePill role={activeOrg.role} />}
            <ChevronDown size={12} className="text-gray-400" />
          </button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end" className="w-72">
          <div className="px-3 py-1.5 text-[10px] uppercase tracking-[0.25em] text-gray-400 font-mono">
            Your orgs ({orgs.length})
          </div>
          {orgs.map((o) => {
            const isActive = o.org_id === activeOrg?.org_id;
            return (
              <DropdownMenuItem
                key={o.org_id}
                data-testid={`org-switcher-option-${o.org_id}`}
                onClick={() => !isActive && handleSwitch(o.org_id)}
                className={isActive ? "bg-gray-50 dark:bg-gray-800" : ""}
              >
                <Building2 size={13} className="mr-2 shrink-0 text-gray-500" />
                <span className="truncate flex-1">{o.name}</span>
                <RolePill role={o.role} />
                {isActive && <Check size={13} className="ml-1 text-emerald-600" />}
              </DropdownMenuItem>
            );
          })}
          <DropdownMenuSeparator />
          <DropdownMenuItem
            onClick={() => setCreateOpen(true)}
            data-testid="org-switcher-create"
          >
            <Plus size={13} className="mr-2 text-emerald-600" />
            Create new org
          </DropdownMenuItem>
          {pendingInvites.length > 0 && (
            <>
              <DropdownMenuSeparator />
              <div className="px-3 py-1.5 text-[10px] uppercase tracking-[0.25em] text-gray-400 font-mono">
                Pending invites ({pendingInvites.length})
              </div>
              {pendingInvites.map((inv) => (
                <DropdownMenuItem
                  key={inv.token}
                  data-testid="org-switcher-pending-invites"
                  onClick={() => acceptStashed(inv.token)}
                >
                  <Mail size={13} className="mr-2 text-amber-500" />
                  <span className="truncate text-xs">{inv.email}</span>
                  <span className="ml-auto text-[10px] text-emerald-600 font-mono">Accept</span>
                </DropdownMenuItem>
              ))}
            </>
          )}
        </DropdownMenuContent>
      </DropdownMenu>
      <CreateOrgModal
        open={createOpen}
        onClose={() => setCreateOpen(false)}
      />
    </>
  );
}
