import React, { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Mail, KeyRound, CheckCircle2 } from "lucide-react";
import { toast } from "sonner";
import { GreenlightWordmark } from "../components/Brand";
import { api } from "../lib/api";

export function ForgotPassword() {
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState(false);

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      await api.authForgotPassword(email.trim());
      setSent(true);
      toast.success("Check your email for a reset link");
    } catch (err) {
      toast.error(err.response?.data?.detail || "Could not request a reset link");
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthCard title="Reset password" subtitle="Enter your account email and we will send a reset link.">
      <form onSubmit={submit} className="space-y-4">
        {sent && (
          <div className="border border-emerald-200 bg-emerald-50 text-emerald-900 px-3 py-2 text-sm" data-testid="forgot-password-sent">
            <div className="flex items-center gap-2 font-semibold">
              <CheckCircle2 size={15} /> Request received
            </div>
            <p className="text-xs mt-1">
              If an account exists for that email, a reset link has been sent.
            </p>
          </div>
        )}
        <Field
          icon={<Mail size={14} />}
          label="Email"
          type="email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          autoComplete="email"
          testid="forgot-password-email"
          required
        />
        <button
          type="submit"
          disabled={busy || !email.trim()}
          className="w-full bg-emerald-600 text-white font-semibold text-sm py-2.5 hover:bg-emerald-700 disabled:opacity-50 transition-colors"
          data-testid="forgot-password-submit"
        >
          {busy ? "Sending..." : "Send reset link"}
        </button>
        <div className="text-xs text-gray-500 dark:text-gray-400 text-center font-mono">
          <Link to="/login" className="text-emerald-600 hover:underline">Back to sign in</Link>
        </div>
      </form>
    </AuthCard>
  );
}

export function ResetPassword() {
  const [searchParams] = useSearchParams();
  const token = searchParams.get("token") || "";
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      await api.authResetPassword(token, password);
      setDone(true);
      toast.success("Password updated");
    } catch (err) {
      toast.error(err.response?.data?.detail || "Could not reset password");
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthCard title="Choose a new password" subtitle="Reset links expire after one hour.">
      {done ? (
        <div className="space-y-4">
          <div className="border border-emerald-200 bg-emerald-50 text-emerald-900 px-3 py-2 text-sm" data-testid="reset-password-done">
            Your password has been updated.
          </div>
          <Link
            to="/login"
            className="block text-center bg-emerald-600 text-white font-semibold text-sm py-2.5 hover:bg-emerald-700 transition-colors"
          >
            Sign in
          </Link>
        </div>
      ) : (
        <form onSubmit={submit} className="space-y-4">
          {!token && (
            <div className="border border-red-200 bg-red-50 text-red-800 px-3 py-2 text-sm" data-testid="reset-password-missing-token">
              Reset token is missing. Request a fresh link.
            </div>
          )}
          <Field
            icon={<KeyRound size={14} />}
            label="New password"
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoComplete="new-password"
            testid="reset-password-password"
            required
          />
          <button
            type="submit"
            disabled={busy || !token || password.length < 6}
            className="w-full bg-emerald-600 text-white font-semibold text-sm py-2.5 hover:bg-emerald-700 disabled:opacity-50 transition-colors"
            data-testid="reset-password-submit"
          >
            {busy ? "Saving..." : "Reset password"}
          </button>
          <div className="text-xs text-gray-500 dark:text-gray-400 text-center font-mono">
            <Link to="/forgot-password" className="text-emerald-600 hover:underline">Request a fresh link</Link>
          </div>
        </form>
      )}
    </AuthCard>
  );
}

function AuthCard({ title, subtitle, children }) {
  return (
    <div className="min-h-screen bg-gradient-to-br from-gray-50 via-white to-blue-50 dark:from-gray-950 dark:via-gray-900 dark:to-gray-950 flex items-center justify-center px-4">
      <div className="w-full max-w-md bg-white dark:bg-gray-800 border border-gray-200 dark:border-gray-700 shadow-sm">
        <div className="px-6 pt-6 pb-3 border-b border-gray-200 dark:border-gray-700">
          <GreenlightWordmark subtitle="Account recovery" />
          <h1 className="font-brand text-3xl font-bold mt-6">{title}</h1>
          <p className="text-xs text-gray-500 dark:text-gray-400 font-mono mt-1">{subtitle}</p>
        </div>
        <div className="px-6 py-5">{children}</div>
      </div>
    </div>
  );
}

const Field = ({ icon, label, type, testid, ...rest }) => (
  <div className="space-y-1">
    <label className="text-[10px] font-mono uppercase tracking-[0.15em] text-gray-500 dark:text-gray-400 flex items-center gap-1.5">
      {icon}
      {label}
    </label>
    <input
      type={type}
      className="w-full border border-gray-300 dark:border-gray-600 px-3 py-2 text-sm focus:outline-none focus:ring-1 focus:ring-emerald-500 focus:border-emerald-500 bg-white dark:bg-gray-700 dark:text-gray-100"
      data-testid={testid}
      {...rest}
    />
  </div>
);
