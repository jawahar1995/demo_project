import React, { createContext, useContext, useEffect, useState, useCallback, useRef } from "react";
import { api, setAuthToken, setCsrfToken, getUserId } from "./api";
import { track } from "./analytics";

const AuthContext = createContext({
  user: null,
  loading: true,
  isAuthed: false,
  isAdmin: false,
  login: async () => { },
  register: async () => { },
  logout: () => { },
  refreshSession: async () => { },
});

function pinUserIdToReal(userId) {
  try {
    localStorage.setItem("qassist.user_id", userId);
  } catch { }
}

function restoreAnonUserId() {
  try {
    localStorage.removeItem("qassist.user_id");
    getUserId();
  } catch { }
}

// Phase G-1 — JWT moved out of localStorage. Auth state lives in:
//   * httpOnly cookie  ← the actual session credential (set by server)
//   * sessionStorage   ← the CSRF token (mirrored from login response)
//   * sessionStorage   ← JWT Bearer fallback for cross-origin (cookie blocked)
// Migration of pre-G1 sessions: on first run we drop any qassist.jwt
// from localStorage so we never replay it as a Bearer header.
function _migrateOutLocalStorageJwt() {
  try {
    if (localStorage.getItem("qassist.jwt")) {
      localStorage.removeItem("qassist.jwt");
    }
  } catch { }
}

function _saveSessionJwt(token) {
  try { sessionStorage.setItem("greenlight.session_jwt", token); } catch { }
}
function _loadSessionJwt() {
  try { return sessionStorage.getItem("greenlight.session_jwt"); } catch { return null; }
}
function _clearSessionJwt() {
  try { sessionStorage.removeItem("greenlight.session_jwt"); } catch { }
}

export const AuthProvider = ({ children }) => {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);
  // Bump to ignore stale /auth/me responses (e.g. started before login cookie existed).
  const authEpochRef = useRef(0);

  const fetchMe = useCallback(async () => {
    const epoch = ++authEpochRef.current;
    _migrateOutLocalStorageJwt();
    // Restore fallback Bearer JWT for cross-origin when cookie is blocked
    const fallbackJwt = _loadSessionJwt();
    setAuthToken(fallbackJwt);
    try {
      // The session cookie is sent automatically (withCredentials: true).
      // /auth/me returns the user + the per-session CSRF token.
      const me = await api.authMe();
      if (epoch !== authEpochRef.current) return;
      setUser(me);
      if (me?.id) pinUserIdToReal(me.id);
      if (me?.csrf_token) setCsrfToken(me.csrf_token);
    } catch {
      if (epoch !== authEpochRef.current) return;
      setUser(null);
      setCsrfToken(null);
    } finally {
      if (epoch === authEpochRef.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    // SSO callback lands with ?csrf_token=… on :3000; cookie may already be set via proxy.
    try {
      const params = new URLSearchParams(window.location.search);
      const csrf = params.get("csrf_token");
      if (csrf) {
        authEpochRef.current += 1;
        setCsrfToken(csrf);
        params.delete("csrf_token");
        params.delete("sso");
        const qs = params.toString();
        const path = window.location.pathname + (qs ? `?${qs}` : "");
        window.history.replaceState({}, "", path);
      }
    } catch {
      /* ignore */
    }
    fetchMe();
  }, [fetchMe]);

  const login = async (email, password) => {
    authEpochRef.current += 1;
    const r = await api.authLogin(email, password);
    setAuthToken(r.token); // Bearer fallback for cross-origin when cookie is dropped
    _saveSessionJwt(r.token);
    setCsrfToken(r.csrf_token);
    if (r.user?.id) pinUserIdToReal(r.user.id);
    setUser(r.user);
    setLoading(false);
    track("login", { method: "password", role: r.user?.role || "user" });
    return r.user;
  };

  const register = async (email, password, name) => {
    authEpochRef.current += 1;
    const r = await api.authRegister(email, password, name);
    setAuthToken(null);
    _clearSessionJwt();
    setCsrfToken(null);
    setUser(null);
    setLoading(false);
    track("sign_up", { method: "password" });
    return r;
  };

  const logout = async () => {
    authEpochRef.current += 1;
    setAuthToken(null);
    _clearSessionJwt();
    setCsrfToken(null);
    setUser(null);
    setLoading(false);
    restoreAnonUserId();
    try {
      await api.authLogout();
    } catch {
      /* swallow — server-side logout is best-effort */
    }
  };

  return (
    <AuthContext.Provider
      value={{
        user,
        loading,
        isAuthed: !!user,
        isAdmin: (user?.role || "user") === "admin",
        login,
        register,
        logout,
        refreshSession: fetchMe,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
};

export const useAuth = () => useContext(AuthContext);
