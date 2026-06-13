import React, { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { CheckCircle2, MailCheck, RefreshCw, XCircle } from "lucide-react";
import { toast } from "sonner";
import { GreenlightWordmark } from "../components/Brand";
import { api } from "../lib/api";
import { useAuth } from "../lib/AuthContext";

function safeNext(value) {
  return value && value.startsWith("/") && !value.startsWith("//") ? value : "/dashboard";
}

export default function VerifyEmail() {
  const [searchParams] = useSearchParams();
  const { user, refreshSession } = useAuth();
  const email = searchParams.get("email") || user?.email || "";
  const next = safeNext(searchParams.get("next"));
  const token = searchParams.get("token") || "";
  const verifiedFromRedirect = searchParams.get("verified") === "1";
  const errorFromRedirect = searchParams.get("error");
  const deliveryError = searchParams.get("delivery_error");
  const sent = searchParams.get("sent");
  const [busy, setBusy] = useState(false);
  const [resent, setResent] = useState(sent === "1");
  const [verifyState, setVerifyState] = useState({
    checking: !!token && !verifiedFromRedirect && !errorFromRedirect,
    verified: verifiedFromRedirect,
    error: errorFromRedirect || "",
  });

  useEffect(() => {
    if (!token || verifiedFromRedirect || errorFromRedirect) return;
    let cancelled = false;
    setVerifyState({ checking: true, verified: false, error: "" });
    api.authVerifyEmail(token)
      .then(async () => {
        if (cancelled) return;
        setVerifyState({ checking: false, verified: true, error: "" });
        await refreshSession?.();
      })
      .catch((err) => {
        if (cancelled) return;
        setVerifyState({
          checking: false,
          verified: false,
          error: err.response?.data?.detail || "Confirmation link failed",
        });
      });
    return () => {
      cancelled = true;
    };
  }, [token, verifiedFromRedirect, errorFromRedirect, refreshSession]);

  const verified = verifyState.verified;
  const error = verifyState.error;
  const checking = verifyState.checking;

  const resend = async () => {
    setBusy(true);
    try {
      const result = await api.authResendVerification(email || null);
      if (result?.already_verified) {
        toast.success("Email is already confirmed");
        await refreshSession?.();
      } else if (result?.sent) {
        setResent(true);
        toast.success("Confirmation email sent");
      } else {
        toast.error(result?.message || "Email delivery is not configured yet");
      }
    } catch (err) {
      toast.error(err.response?.data?.detail || "Could not send confirmation email");
    } finally {
      setBusy(false);
    }
  };

  const icon = verified ? (
    <CheckCircle2 className="text-emerald-600" size={28} />
  ) : error ? (
    <XCircle className="text-red-600" size={28} />
  ) : (
    <MailCheck className="text-emerald-600" size={28} />
  );

  return (
    <div className="min-h-screen bg-gray-50 dark:bg-gray-950 flex items-center justify-center px-4">
      <div className="w-full max-w-lg bg-white dark:bg-gray-900 border border-gray-200 dark:border-gray-700 shadow-sm">
        <div className="px-6 pt-6 pb-4 border-b border-gray-200 dark:border-gray-700">
          <GreenlightWordmark subtitle="Email confirmation" />
        </div>
        <div className="px-6 py-7">
          <div className="flex items-start gap-3">
            <div className="mt-1">{icon}</div>
            <div>
              <h1 className="font-heading text-2xl font-black tracking-tighter">
                {verified ? "Email confirmed" : error ? "Confirmation link failed" : checking ? "Confirming email" : "Check your inbox"}
              </h1>
              <p className="text-sm text-gray-600 dark:text-gray-300 mt-2 leading-6">
                {verified
                  ? "Your Greenlight account is confirmed. You can continue using your workspace."
                  : error
                    ? error
                    : checking
                      ? "One moment while we confirm your account."
                    : resent
                      ? `We sent a confirmation link${email ? ` to ${email}` : ""}. Open it to finish account setup.`
                      : "Confirm your email so account and workspace notifications stay tied to the right person."}
              </p>
            </div>
          </div>

          {!verified && !checking && (
            <div className="mt-6 bg-gray-50 dark:bg-gray-800 border border-gray-200 dark:border-gray-700 px-4 py-3">
              <p className="text-xs text-gray-500 dark:text-gray-400 font-mono">
                The confirmation link expires after 24 hours. If it is missing, check spam or send a fresh link.
              </p>
              {deliveryError && (
                <p className="text-xs text-red-700 dark:text-red-300 font-mono mt-2" data-testid="email-delivery-error">
                  Delivery issue: {deliveryError}
                </p>
              )}
            </div>
          )}

          <div className="mt-6 flex flex-col sm:flex-row gap-2">
            {verified ? (
              <Link
                to={next}
                className="inline-flex justify-center bg-emerald-600 text-white font-semibold text-sm px-4 py-2.5 hover:bg-emerald-700 transition-colors"
              >
                Continue
              </Link>
            ) : checking ? null : (
              <button
                type="button"
                onClick={resend}
                disabled={busy}
                className="inline-flex items-center justify-center gap-2 bg-emerald-600 text-white font-semibold text-sm px-4 py-2.5 hover:bg-emerald-700 disabled:opacity-50 transition-colors"
              >
                <RefreshCw size={15} className={busy ? "animate-spin" : ""} />
                {busy ? "Sending..." : "Resend confirmation"}
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
