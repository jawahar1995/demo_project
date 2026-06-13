/**
 * Phase 9.2 — OrgContext
 *
 * Centralised state for the active org id + the list of orgs the
 * current user belongs to. Every data-fetching hook that's
 * org-aware reads `activeOrgId` from this context so it refetches
 * on org switch.
 */
import React, {
  createContext,
  useContext,
  useEffect,
  useState,
  useCallback,
} from "react";
import { api } from "./api";
import { useAuth } from "./AuthContext";
import { track } from "./analytics";

const OrgContext = createContext({
  orgs: [],
  activeOrgId: null,
  loading: true,
  refreshOrgs: () => {},
  switchOrg: async (_id) => {},
  activeOrg: null,
});

// Phase 9.2 — exported so non-Provider consumers (e.g. useApiRequest)
// can subscribe to the active org id without taking the full hook
// surface. Keeps the import graph cycle-free.
export const OrgCtx = OrgContext;

export const OrgProvider = ({ children }) => {
  const { isAuthed, user } = useAuth();
  const [orgs, setOrgs] = useState([]);
  const [activeOrgId, setActiveOrgId] = useState(
    () => {
      try {
        return localStorage.getItem("greenlight.active_org_id") || null;
      } catch {
        return null;
      }
    },
  );
  const [loading, setLoading] = useState(true);

  const refreshOrgs = useCallback(async () => {
    if (!isAuthed) {
      setOrgs([]);
      setActiveOrgId(null);
      setLoading(false);
      return;
    }
    try {
      const list = await api.listMyOrgs();
      const safeList = Array.isArray(list) ? list : [];
      setOrgs(safeList);
      // If stored active-org is no longer valid, fall back to first
      // owned org → first membership → null.
      const ids = new Set(safeList.map((o) => o.org_id));
      let next = activeOrgId;
      if (!next || !ids.has(next)) {
        const owned = safeList.find((o) => o.role === "owner");
        next = (owned && owned.org_id) || safeList[0]?.org_id || null;
      }
      setActiveOrgId(next);
      try {
        if (next) localStorage.setItem("greenlight.active_org_id", next);
      } catch {}
    } finally {
      setLoading(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isAuthed, user?.id]);

  useEffect(() => {
    refreshOrgs();
  }, [refreshOrgs]);

  const switchOrg = useCallback(
    async (orgId) => {
      if (!orgId || orgId === activeOrgId) return;
      const fromOrgId = activeOrgId;
      try {
        await api.setActiveOrg(orgId);
      } catch (e) {
        // backend rejected — bubble up
        throw e;
      }
      setActiveOrgId(orgId);
      try {
        localStorage.setItem("greenlight.active_org_id", orgId);
      } catch {}
      try {
        track("org_switched", {
          from_org_id: fromOrgId,
          to_org_id: orgId,
        });
      } catch {}
    },
    [activeOrgId],
  );

  const activeOrg = orgs.find((o) => o.org_id === activeOrgId) || null;

  return (
    <OrgContext.Provider
      value={{
        orgs,
        activeOrgId,
        activeOrg,
        loading,
        refreshOrgs,
        switchOrg,
      }}
    >
      {children}
    </OrgContext.Provider>
  );
};

export const useOrg = () => useContext(OrgContext);
