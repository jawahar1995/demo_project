import React, { useState, useEffect } from "react";
import { useNavigate, useLocation, Link, useSearchParams } from "react-router-dom";
import { useAuth } from "../lib/AuthContext";
import { toast } from "sonner";
import { Mail, KeyRound, User } from "lucide-react";
import { GreenlightWordmark } from "../components/Brand";
import { api } from "../lib/api";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { loginSchema, registerSchema } from "../lib/schemas";

function formatApiErrorDetail(detail) {
  if (detail == null) return "Something went wrong. Please try again.";
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail))
    return detail
      .map((e) => (e && typeof e.msg === "string" ? e.msg : JSON.stringify(e)))
      .filter(Boolean)
      .join(" · ");
  if (detail && typeof detail.msg === "string") return detail.msg;
  return String(detail);
}

export default function Login() {
  const [searchParams] = useSearchParams();
  const [mode, setMode] = useState(
    searchParams.get("mode") === "register" ? "register" : "login",
  );
  const [busy, setBusy] = useState(false);
  const [submitError, setSubmitError] = useState("");
  const { login, register } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();

  const schema = mode === "login" ? loginSchema : registerSchema;
  const {
    register: formRegister,
    handleSubmit,
    formState: { errors },
    setValue,
  } = useForm({ resolver: zodResolver(schema) });

  const [ssoState, setSsoState] = useState({
    google: { loading: true, configured: false, redirect_url: null },
    github: { loading: true, configured: false, redirect_url: null },
  });
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const data = await api.authSsoProviders();
        if (!cancelled && data) {
          setSsoState({
            google: data.google || { loading: false, configured: false, redirect_url: null },
            github: data.github || { loading: false, configured: false, redirect_url: null },
          });
        }
      } catch {
        if (!cancelled) setSsoState((s) => ({ google: { ...s.google, loading: false }, github: { ...s.github, loading: false } }));
      }
    })();
    return () => { cancelled = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const startSSO = (provider) => {
    setSubmitError("");
    const s = ssoState[provider];
    if (s && s.configured && s.redirect_url) {
      window.location.href = s.redirect_url;
    } else {
      toast.error(
        `${provider === "google" ? "Google" : "GitHub"} SSO is not configured on this deployment.`,
      );
    }
  };

  const chatUrlParam =
    ["slack_url", "teams_url", "discord_url"]
      .map((k) => [k, searchParams.get(k)])
      .find(([, v]) => !!v);
  const nextParam = searchParams.get("next");
  const safeNext =
    nextParam && nextParam.startsWith("/") && !nextParam.startsWith("//")
      ? nextParam
      : null;
  const redirectTo = safeNext
    ? safeNext
    : chatUrlParam
      ? `/cicd?${chatUrlParam[0]}=${encodeURIComponent(chatUrlParam[1])}`
      : (location.state?.from?.pathname || "/dashboard");

  const submit = async (data) => {
    setBusy(true);
    setSubmitError("");
    try {
      let registrationResult = null;
      const normalizedEmail = data.email.trim();
      if (mode === "login") {
        await login(normalizedEmail, data.password);
        toast.success("Welcome back");
      } else {
        registrationResult = await register(normalizedEmail, data.password, (data.name || "").trim());
        if (registrationResult?.email_verification?.sent) {
          toast.success("Account created. Check your email to confirm it.");
        } else {
          const deliveryMessage = registrationResult?.email_verification?.message;
          toast.error(
            deliveryMessage
              ? `Account created, but confirmation email was not sent: ${deliveryMessage}`
              : "Account created, but confirmation email delivery is not configured.",
          );
        }
      }

      // Phase 9.2 — if landed here from /accept-invite, complete the
      // invite flow before falling through to onboarding/dashboard.
      const acceptToken = searchParams.get("accept_token");
      if (acceptToken) {
        if (mode === "register") {
          navigate(
            verificationUrlFor(normalizedEmail, registrationResult, `/accept-invite?token=${acceptToken}`),
            { replace: true },
          );
          return;
        }
        try {
          await api.acceptInvite(acceptToken);
          toast.success("Invite accepted");
        } catch (e) {
          toast.error(e.response?.data?.detail || "Could not accept invite");
        }
        navigate("/dashboard", { replace: true });
        return;
      }

      if (mode === "register") {
        navigate(
          verificationUrlFor(normalizedEmail, registrationResult, "/onboarding"),
          { replace: true },
        );
        return;
      }

      // Phase 8 — un-onboarded users go to the wizard, but only when
      // we're heading to the default /dashboard. An explicit
      // redirect-to-deep-link (e.g. coming from a chat-channel
      // setup link) wins.
      let target = redirectTo;
      const isDefaultRedirect = redirectTo === "/dashboard";
      if (isDefaultRedirect) {
        try {
          const prefs = await api.getUserPrefs();
          if (!prefs?.onboarded_at) {
            target = mode === "register" ? "/onboarding" : "/onboarding";
          }
        } catch {
          // If prefs fetch fails, default to dashboard — don't block login.
        }
      }
      navigate(target, { replace: true });
    } catch (err) {
      const detail = formatApiErrorDetail(err.response?.data?.detail) || "Failed";
      setSubmitError(detail);
      toast.error(detail);
    } finally {
      setBusy(false);
    }
  };

  const switchMode = (nextMode) => {
    setSubmitError("");
    setMode(nextMode);
  };

  const verificationUrlFor = (normalizedEmail, registrationResult, next) => {
    const sent = !!registrationResult?.email_verification?.sent;
    const deliveryMessage = sent ? "" : (registrationResult?.email_verification?.message || "");
    return `/verify-email?email=${encodeURIComponent(normalizedEmail)}&sent=${sent ? "1" : "0"}&delivery_error=${encodeURIComponent(deliveryMessage)}&next=${encodeURIComponent(next)}`;
  };

  return (
    <div className="min-h-screen bg-gradient-to-br from-gray-50 via-white to-blue-50 dark:from-gray-950 dark:via-gray-900 dark:to-gray-950 flex items-center justify-center px-4">
      <div
        className="w-full max-w-md bg-white dark:bg-gray-800 border border-gray-200 dark:border-gray-700 shadow-sm"
        data-testid="login-card"
      >
        <div className="px-6 pt-6 pb-3 border-b border-gray-200 dark:border-gray-700">
          <GreenlightWordmark subtitle="AI QA Platform" />
          <h1 className="font-brand text-3xl font-bold mt-6">
            {mode === "login" ? "Sign in" : "Create account"}
          </h1>
          <p className="text-xs text-gray-500 dark:text-gray-400 font-mono mt-1">
            {mode === "login"
              ? "Use your email and password to continue."
              : "Create your account, then confirm your email."}
          </p>
        </div>

        <form onSubmit={handleSubmit(submit)} className="px-6 py-5 space-y-4">
          {(ssoState.google.configured || ssoState.github.configured) && (
            <div className="space-y-2" data-testid="sso-buttons">
              {ssoState.google.configured && (
                <button
                  type="button"
                  onClick={() => startSSO("google")}
                  disabled={ssoState.google.loading}
                  className="w-full flex items-center justify-center gap-2 border border-gray-300 dark:border-gray-600 hover:bg-gray-50 dark:hover:bg-gray-700 disabled:opacity-50 py-2 text-sm font-medium"
                  data-testid="sso-google-btn"
                >
                  <svg width="16" height="16" viewBox="0 0 48 48" aria-hidden>
                    <path fill="#FFC107" d="M43.6 20.5H42V20H24v8h11.3c-1.6 4.7-6 8-11.3 8-6.6 0-12-5.4-12-12s5.4-12 12-12c3.1 0 5.9 1.2 8 3l5.7-5.7C33.6 6.1 29 4 24 4 12.9 4 4 12.9 4 24s8.9 20 20 20 20-8.9 20-20c0-1.3-.1-2.4-.4-3.5z" />
                    <path fill="#FF3D00" d="M6.3 14.7l6.6 4.8C14.8 15.1 19 12 24 12c3.1 0 5.9 1.2 8 3.2l5.6-5.6C33.6 6.1 29 4 24 4 15 4 7.3 9.4 4 17.4l2.3 2.7z" />
                    <path fill="#4CAF50" d="M24 44c5.2 0 9.9-1.9 13.4-5l-6.3-4.8c-1.8 1.2-4.1 1.9-7.1 1.9-5.3 0-9.7-3.3-11.3-8H6.3v.1C9.4 38.6 16 44 24 44z" />
                    <path fill="#1976D2" d="M43.6 20.5H42V20H24v8h11.3c-.8 2.5-2.3 4.6-4.3 6l6.3 4.8C41.1 35 44 29.9 44 24c0-1.3-.1-2.4-.4-3.5z" />
                  </svg>
                  Continue with Google
                </button>
              )}
              {ssoState.github.configured && (
                <button
                  type="button"
                  onClick={() => startSSO("github")}
                  disabled={ssoState.github.loading}
                  className="w-full flex items-center justify-center gap-2 border border-gray-300 hover:bg-gray-50 disabled:opacity-50 py-2 text-sm font-medium"
                  data-testid="sso-github-btn"
                >
                  <svg width="16" height="16" viewBox="0 0 16 16" fill="currentColor" aria-hidden>
                    <path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.013 8.013 0 0016 8c0-4.42-3.58-8-8-8z" />
                  </svg>
                  Continue with GitHub
                </button>
              )}
            </div>
          )}
          {(ssoState.google.configured || ssoState.github.configured) && (
            <div className="flex items-center gap-3">
              <hr className="flex-1 border-gray-200 dark:border-gray-700" />
              <span className="text-[10px] font-mono text-gray-400 dark:text-gray-500 uppercase tracking-wider">or</span>
              <hr className="flex-1 border-gray-200 dark:border-gray-700" />
            </div>
          )}
          {mode === "register" && (
            <div>
              <Field icon={<User size={14} />} label="Name" type="text"
                placeholder="Jane Doe" testid="login-name"
                {...formRegister("name")} />
              {errors.name && (
                <p className="text-xs text-destructive mt-1" data-testid="login-name-error">{errors.name.message}</p>
              )}
            </div>
          )}
          <div>
            <Field icon={<Mail size={14} />} label="Email" type="email"
              placeholder="you@company.com" autoComplete="email"
              testid="login-email" {...formRegister("email")} />
            {errors.email && (
              <p className="text-xs text-destructive mt-1" data-testid="login-email-error">{errors.email.message}</p>
            )}
          </div>
          <div>
            <Field icon={<KeyRound size={14} />} label="Password" type="password"
              placeholder={mode === "login" ? "········" : "Min 6 characters"}
              autoComplete={mode === "login" ? "current-password" : "new-password"}
              testid="login-password" {...formRegister("password")} />
            {errors.password && (
              <p className="text-xs text-destructive mt-1" data-testid="login-password-error">{errors.password.message}</p>
            )}
          </div>
          <button
            type="submit"
            disabled={busy}
            className="w-full bg-emerald-600 text-white font-semibold text-sm py-2.5 hover:bg-emerald-700 disabled:opacity-50 transition-colors"
            data-testid="login-submit"
          >
            {busy ? "Please wait…" : mode === "login" ? "Sign in" : "Create account"}
          </button>
          {submitError && (
            <div
              className="border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-800 dark:border-red-800 dark:bg-red-950/40 dark:text-red-200"
              role="alert"
              data-testid="login-submit-error"
            >
              {submitError}
            </div>
          )}
          <div className="text-xs text-gray-500 dark:text-gray-400 text-center font-mono">
            {mode === "login" ? (
              <>
                No account?{" "}
                <button type="button" onClick={() => switchMode("register")}
                  className="text-emerald-600 hover:underline" data-testid="go-register">
                  Create one
                </button>
                <span className="mx-2 text-gray-300">|</span>
                <Link to="/forgot-password" className="text-emerald-600 hover:underline" data-testid="forgot-password-link">
                  Forgot password?
                </Link>
              </>
            ) : (
              <>
                Already have one?{" "}
                <button type="button" onClick={() => switchMode("login")}
                  className="text-emerald-600 hover:underline" data-testid="go-login">
                  Sign in
                </button>
              </>
            )}
          </div>
        </form>

        <div className="px-6 py-3 border-t border-gray-200 dark:border-gray-700 text-[10px] font-mono text-gray-400 dark:text-gray-500 text-center">
          <Link to="/changelog" className="hover:underline">
            What's new →
          </Link>
        </div>
      </div>
    </div>
  );
}

const Field = ({ icon, label, type, placeholder, autoComplete, testid, ...rest }) => {
  const inputId = rest.name ? `login-${rest.name}` : testid;
  return (
    <div className="space-y-1">
      <label
        htmlFor={inputId}
        className="text-[10px] font-mono uppercase tracking-[0.15em] text-gray-500 dark:text-gray-400 flex items-center gap-1.5"
      >
        {icon}
        {label}
      </label>
      <input
        id={inputId}
        type={type}
        placeholder={placeholder}
        autoComplete={autoComplete}
        className="w-full border border-gray-300 dark:border-gray-600 px-3 py-2 text-sm focus:outline-none focus:ring-1 focus:ring-emerald-500 focus:border-emerald-500 bg-white dark:bg-gray-700 dark:text-gray-100"
        data-testid={testid}
        {...rest}
      />
    </div>
  );
};
