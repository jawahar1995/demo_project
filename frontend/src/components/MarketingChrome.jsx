import React from "react";
import { Link } from "react-router-dom";
import { GreenlightWordmark } from "./Brand";
import ThemeToggle from "./ThemeToggle";
import { track } from "../lib/analytics";
import { useAuth } from "../lib/AuthContext";

// Shared marketing chrome used by both the landing page and the public
// docs pages (/changelog, /cicd) so a visitor browsing from Google lands
// in a page that looks like the rest of the marketing site — not a
// half-rendered app shell behind a login wall.

const APP_VERSION = "v1.9.18";

function _accountLabel(user) {
  const name = (user?.name || "").trim();
  if (name) return name;
  const email = (user?.email || "").trim();
  if (email) return email.split("@")[0];
  return "Dashboard";
}

export const MarketingTopNav = ({ activeHash }) => {
  const { user, loading, isAuthed } = useAuth();

  return (
    <header
      className="sticky top-0 z-40 bg-white/90 backdrop-blur border-b border-gray-200 dark:bg-gray-900/90 dark:border-gray-800"
      data-testid="marketing-topnav"
    >
      <div className="max-w-[1200px] mx-auto px-3 sm:px-6 lg:px-8 py-3 flex items-center justify-between gap-2 sm:gap-4 min-w-0">
        <Link to="/" data-testid="marketing-brand" className="min-w-0 shrink">
          <GreenlightWordmark subtitle="" compact />
        </Link>
        <nav
          className="hidden md:flex items-center gap-6 text-sm text-gray-700 dark:text-gray-300"
          data-testid="marketing-nav"
        >
          <Link
            to="/#features"
            className={`hover:text-emerald-700 dark:hover:text-emerald-400 ${activeHash === "features" ? "text-emerald-700 dark:text-emerald-400 font-semibold" : ""}`}
          >
            Features
          </Link>
          <Link
            to="/#how"
            className={`hover:text-emerald-700 dark:hover:text-emerald-400 ${activeHash === "how" ? "text-emerald-700 dark:text-emerald-400 font-semibold" : ""}`}
          >
            How it works
          </Link>
          <Link
            to="/cicd"
            className={`hover:text-emerald-700 dark:hover:text-emerald-400 ${activeHash === "cicd" ? "text-emerald-700 dark:text-emerald-400 font-semibold" : ""}`}
            data-testid="marketing-nav-cicd"
          >
            CI/CD docs
          </Link>
          <Link
            to="/changelog"
            className={`hover:text-emerald-700 dark:hover:text-emerald-400 ${activeHash === "changelog" ? "text-emerald-700 dark:text-emerald-400 font-semibold" : ""}`}
            data-testid="marketing-nav-changelog"
          >
            Release notes
          </Link>
          <Link
            to="/demo"
            className={`hover:text-emerald-700 dark:hover:text-emerald-400 ${activeHash === "demo" ? "text-emerald-700 dark:text-emerald-400 font-semibold" : ""}`}
            data-testid="marketing-nav-demo"
          >
            Demo
          </Link>
          <Link
            to="/pricing"
            className={`hover:text-emerald-700 dark:hover:text-emerald-400 ${activeHash === "pricing" ? "text-emerald-700 dark:text-emerald-400 font-semibold" : ""}`}
            data-testid="marketing-nav-pricing"
          >
            Pricing
          </Link>
        </nav>
        <div className="flex items-center gap-1.5 sm:gap-2 shrink-0">
          <ThemeToggle />
          {loading ? (
            <span
              className="text-xs font-mono text-gray-400 dark:text-gray-500 px-3 py-1.5"
              data-testid="marketing-auth-loading"
            >
              …
            </span>
          ) : isAuthed ? (
            <Link
              to="/dashboard"
              onClick={() => track("cta_click", { location: "top_nav", variant: "dashboard" })}
              className="text-sm font-semibold text-emerald-700 dark:text-emerald-400 hover:underline px-3 py-1.5 max-w-[180px] truncate"
              data-testid="marketing-dashboard"
              title={user?.email || undefined}
            >
              {_accountLabel(user)}
            </Link>
          ) : (
            <>
              <Link
                to="/login"
                onClick={() => track("cta_click", { location: "top_nav", variant: "sign_in" })}
                className="hidden sm:inline-flex text-sm font-medium text-gray-700 dark:text-gray-300 hover:text-emerald-700 dark:hover:text-emerald-400 px-3 py-1.5"
                data-testid="marketing-sign-in"
              >
                Sign in
              </Link>
              <Link
                to="/login?mode=register"
                onClick={() => track("cta_click", { location: "top_nav", variant: "get_started" })}
                className="text-sm font-semibold text-white bg-emerald-600 hover:bg-emerald-700 dark:bg-emerald-500 dark:hover:bg-emerald-600 px-3 sm:px-4 py-2 transition-colors whitespace-nowrap"
                data-testid="marketing-get-started"
              >
                <span className="hidden sm:inline">Get started free</span>
                <span className="sm:hidden">Start</span>
              </Link>
            </>
          )}
        </div>
      </div>
    </header>
  );
};

export const MarketingFooter = () => (
  <footer className="border-t border-gray-200 dark:border-gray-800 bg-white dark:bg-gray-900 mt-20">
    <div className="max-w-[1200px] mx-auto px-4 sm:px-6 lg:px-8 py-10 grid grid-cols-2 md:grid-cols-5 gap-6 text-sm">
      <div className="col-span-2">
        <GreenlightWordmark subtitle="AI QA Platform" />
        <p className="mt-4 text-xs text-gray-500 dark:text-gray-400 max-w-[320px] font-mono">
          The deploy confidence layer for modern web teams.
        </p>
      </div>
      <div>
        <div className="text-[11px] font-mono uppercase tracking-[0.2em] text-gray-400 dark:text-gray-500 mb-2">
          Product
        </div>
        <ul className="space-y-1.5 text-gray-700 dark:text-gray-300">
          <li><Link to="/#features" className="hover:text-emerald-700 dark:hover:text-emerald-400">Features</Link></li>
          <li><Link to="/#how" className="hover:text-emerald-700 dark:hover:text-emerald-400">How it works</Link></li>
          <li><Link to="/#integrations" className="hover:text-emerald-700 dark:hover:text-emerald-400">Integrations</Link></li>
          <li><Link to="/demo" className="hover:text-emerald-700 dark:hover:text-emerald-400">Demo app</Link></li>
          <li><Link to="/pricing" className="hover:text-emerald-700 dark:hover:text-emerald-400">Pricing</Link></li>
        </ul>
      </div>
      <div>
        <div className="text-[11px] font-mono uppercase tracking-[0.2em] text-gray-400 dark:text-gray-500 mb-2">
          Documentation
        </div>
        <ul className="space-y-1.5 text-gray-700 dark:text-gray-300" data-testid="footer-nav-docs">
          <li>
            <Link
              to="/architecture"
              className="hover:text-emerald-700 dark:hover:text-emerald-400"
              data-testid="footer-nav-architecture"
            >
              Architecture
            </Link>
          </li>
          <li><Link to="/cicd" className="hover:text-emerald-700 dark:hover:text-emerald-400">CI/CD &amp; API</Link></li>
          <li><Link to="/changelog" className="hover:text-emerald-700 dark:hover:text-emerald-400">Release notes</Link></li>
        </ul>
      </div>
      <div>
        <div className="text-[11px] font-mono uppercase tracking-[0.2em] text-gray-400 dark:text-gray-500 mb-2">
          Get started
        </div>
        <ul className="space-y-1.5 text-gray-700 dark:text-gray-300">
          <li><Link to="/login?mode=register" className="hover:text-emerald-700 dark:hover:text-emerald-400" data-testid="footer-nav-signup">Sign up</Link></li>
          <li><Link to="/login" className="hover:text-emerald-700 dark:hover:text-emerald-400" data-testid="footer-nav-signin">Sign in</Link></li>
        </ul>
      </div>
    </div>
    <div className="border-t border-gray-200 dark:border-gray-800 text-center text-[11px] font-mono text-gray-400 dark:text-gray-500 py-4">
      <Link
        to="/changelog"
        className="hover:text-emerald-700 dark:hover:text-emerald-400"
        data-testid="footer-version-link"
      >
        {APP_VERSION}
      </Link>{" "}
      <span aria-hidden="true">&middot;</span>{" "}
      Powered by <span className="text-emerald-600 dark:text-emerald-400 font-semibold">Greenlight</span> · © {new Date().getFullYear()}
    </div>
  </footer>
);
