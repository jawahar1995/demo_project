import React from "react";
import { Navigate, useLocation } from "react-router-dom";
import { useAuth } from "../lib/AuthContext";

// Wrap routes that require the user to be signed in. Admin-only routes
// should set adminOnly.
export const ProtectedRoute = ({ children, adminOnly = false }) => {
  const { loading, isAuthed, isAdmin } = useAuth();
  const location = useLocation();

  if (loading) {
    return (
      <div
        className="min-h-screen flex items-center justify-center text-xs font-mono text-gray-400"
        data-testid="auth-loading"
      >
        Checking session…
      </div>
    );
  }
  if (!isAuthed) {
    return (
      <Navigate
        to="/login"
        replace
        state={{ from: location }}
        data-testid="auth-redirect"
      />
    );
  }
  if (adminOnly && !isAdmin) {
    return (
      <div
        className="min-h-[60vh] flex flex-col items-center justify-center gap-2 text-sm"
        data-testid="admin-denied"
      >
        <div className="font-heading text-2xl font-black">403 — Admin only</div>
        <div className="font-mono text-xs text-gray-500 dark:text-gray-400">
          Your account doesn't have admin access.
        </div>
      </div>
    );
  }
  return children;
};
