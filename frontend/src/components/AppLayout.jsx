import React, { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation, Link, useNavigate } from "react-router-dom";
import {
  LayoutDashboard,
  FolderKanban,
  Settings,
  CreditCard,
  Sparkles,
  Menu,
  X,
  Star,
  GitBranch,
  BookOpen,
  LifeBuoy,
  BarChart3,
  LogOut,
  Search,
} from "lucide-react";
import {
  Sheet,
  SheetContent,
  SheetTrigger,
} from "./ui/sheet";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "./ui/dropdown-menu";
import { api } from "../lib/api";
import { useAuth } from "../lib/AuthContext";
import { on as onEvent, emit } from "../lib/events";
import { BrowserStatusPill, BrowserStatusDot } from "./BrowserStatusPill";
import { CreditsStatusPill } from "./CreditsStatusPill";
import ThemeToggle from "./ThemeToggle";
import CommandPalette from "./CommandPalette";
import OrgSwitcher from "./OrgSwitcher";
import ResumeOnboardingBanner from "./ResumeOnboardingBanner";

const NavItem = ({ to, icon: Icon, label, testid, onClick }) => (
  <NavLink
    to={to}
    end={to === "/"}
    data-testid={testid}
    onClick={onClick}
    className={({ isActive }) =>
      `flex items-center gap-2 px-3 py-2 text-sm font-medium border-l-2 transition-colors ${
        isActive
          ? "border-emerald-600 text-gray-900 dark:text-gray-100 bg-gray-50 dark:bg-gray-800"
          : "border-transparent text-gray-500 dark:text-gray-400 hover:text-gray-900 dark:hover:text-gray-100 hover:bg-gray-50 dark:hover:bg-gray-800"
      }`
    }
  >
    <Icon size={16} aria-hidden="true" />
    {label}
  </NavLink>
);

import { GreenlightWordmark } from "./Brand";

const planSubtitle = (sub) => {
  if (!sub) return "Plan";
  const isPro = sub?.plan === "pro" && sub?.commercial_license;
  if (isPro) return sub?.plan_display || "Greenlight PRO";
  return sub?.plan_display || "Free";
};

const Brand = ({ planLabel = "Plan" }) => (
  <Link to="/billing" className="block group" data-testid="brand-billing-link" title="Plan & billing">
    <GreenlightWordmark
      compact
      subtitle={
        <span className="group-hover:text-emerald-600 dark:group-hover:text-emerald-400 transition-colors">
          {planLabel}
        </span>
      }
    />
  </Link>
);

const ProjectsList = ({ onClick }) => {
  const [projects, setProjects] = useState([]);
  const [favs, setFavs] = useState(new Set());

  const reload = React.useCallback(() => {
    api.listProjects().then((p) => setProjects(p || [])).catch(() => {});
    api
      .getUserPrefs()
      .then((d) => setFavs(new Set(d.favorites || [])))
      .catch(() => {});
  }, []);

  useEffect(() => {
    reload();
    const off1 = onEvent("projects:changed", reload);
    const off2 = onEvent("favorites:changed", reload);
    return () => {
      off1();
      off2();
    };
  }, [reload]);

  const toggleFav = async (id, e) => {
    e.preventDefault();
    e.stopPropagation();
    const next = new Set(favs);
    next.has(id) ? next.delete(id) : next.add(id);
    setFavs(next);
    try {
      await api.updateUserPrefs({ favorites: Array.from(next) });
      emit("favorites:changed");
    } catch {
      /* optimistic */
    }
  };

  if (!projects.length) return null;
  const favorites = projects.filter((p) => favs.has(p.id));
  const others = projects.filter((p) => !favs.has(p.id));

  const row = (p) => (
    <NavLink
      key={p.id}
      to={`/projects/${p.id}`}
      onClick={onClick}
      data-testid={`sidebar-project-${p.id}`}
      className={({ isActive }) =>
        `group flex items-center gap-2 pl-6 pr-3 py-1.5 text-xs border-l-2 transition-colors ${
          isActive
            ? "border-emerald-600 text-gray-900 dark:text-gray-100 bg-gray-50 dark:bg-gray-800"
            : "border-transparent text-gray-600 dark:text-gray-300 hover:text-gray-900 hover:bg-gray-50 dark:hover:bg-gray-800"
        }`
      }
    >
      <button
        onClick={(e) => toggleFav(p.id, e)}
        className="shrink-0 opacity-40 hover:opacity-100"
        title={favs.has(p.id) ? "Remove from favorites" : "Add to favorites"}
        data-testid={`fav-toggle-${p.id}`}
      >
        <Star
          size={12}
          className={favs.has(p.id) ? "fill-amber-400 text-amber-500 opacity-100" : ""}
        />
      </button>
      <span className="truncate font-medium">{p.name}</span>
    </NavLink>
  );

  return (
    <>
      {favorites.length > 0 && (
        <>
          <div className="px-4 mt-4 text-[10px] uppercase tracking-[0.25em] text-gray-400 flex items-center gap-1">
            <Star size={10} className="fill-amber-400 text-amber-500" />
            Favorites
          </div>
          <div className="mt-1">{favorites.map(row)}</div>
        </>
      )}
      <div className="px-4 mt-4 text-[10px] uppercase tracking-[0.25em] text-gray-400">
        All projects ({others.length})
      </div>
      <div className="mt-1 max-h-[40vh] overflow-y-auto">{others.map(row)}</div>
    </>
  );
};

const NavBody = ({ onClick }) => {
  const { isAdmin } = useAuth();
  return (
    <>
      <div className="px-4 mb-2 text-[10px] uppercase tracking-[0.25em] text-gray-400">
        Navigation
      </div>
      <NavItem to="/dashboard" icon={LayoutDashboard} label="Dashboard" testid="nav-dashboard" onClick={onClick} />
      <NavItem to="/projects" icon={FolderKanban} label="Projects" testid="nav-projects" onClick={onClick} />
      <NavItem to="/settings" icon={Settings} label="Settings" testid="nav-settings" onClick={onClick} />
      <NavItem to="/billing" icon={CreditCard} label="Plan & billing" testid="nav-billing" onClick={onClick} />
      <ProjectsList onClick={onClick} />
      <div className="px-4 mt-6 mb-2 text-[10px] uppercase tracking-[0.25em] text-gray-400">
        Customer Service
      </div>
      <NavItem to="/support/tickets" icon={LifeBuoy} label="Support" testid="nav-support" onClick={onClick} />
      {isAdmin && (
        <NavItem
          to="/support/analytics"
          icon={BarChart3}
          label="Customer analytics"
          testid="nav-customer-analytics"
          onClick={onClick}
        />
      )}
      <div className="px-4 mt-6 mb-2 text-[10px] uppercase tracking-[0.25em] text-gray-400">
        Documentation
      </div>
      <NavItem to="/cicd" icon={GitBranch} label="CI/CD & API" testid="nav-cicd" onClick={onClick} />
      <NavItem to="/changelog" icon={BookOpen} label="Release notes" testid="nav-changelog" onClick={onClick} />
      <div className="px-4 mt-8 text-[10px] uppercase tracking-[0.25em] text-gray-400">
        Status
      </div>
      <div className="px-4 mt-2 text-xs text-gray-500 font-mono">
        <BrowserStatusDot />
      </div>
    </>
  );
};

export default function AppLayout({ children }) {
  const location = useLocation();
  const navigate = useNavigate();
  const { user, logout } = useAuth();
  const [navOpen, setNavOpen] = useState(false);
  const [latestVersion, setLatestVersion] = useState(null);
  const [subscription, setSubscription] = useState(null);
  const [seenVersion, setSeenVersion] = useState(
    () => localStorage.getItem("qassist.changelog_seen") || "",
  );

  useEffect(() => {
    api
      .getChangelog()
      .then((d) => {
        const v = d?.versions?.[0]?.version;
        if (v) setLatestVersion(v);
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    api
      .getBillingSubscription()
      .then((sub) => setSubscription(sub || null))
      .catch(() => setSubscription({ plan: "free", commercial_license: false }));
  }, []);

  // When the user visits the changelog page, mark the current latest as seen
  // so the "new" dot on the version badge clears.
  useEffect(() => {
    if (location.pathname === "/changelog" && latestVersion && latestVersion !== seenVersion) {
      localStorage.setItem("qassist.changelog_seen", latestVersion);
      setSeenVersion(latestVersion);
    }
  }, [location.pathname, latestVersion, seenVersion]);

  const hasNew = latestVersion && latestVersion !== seenVersion;
  const currentPlanLabel = planSubtitle(subscription);

  const initials = (user?.name || user?.email || "U")
    .split(/[\s@._-]+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((s) => s[0]?.toUpperCase())
    .join("") || "U";

  return (
    <div className="min-h-screen bg-white dark:bg-gray-950">
      <CommandPalette />
      <header
        className="sticky top-0 z-40 flex items-center justify-between px-4 sm:px-6 py-3 bg-white dark:bg-gray-950 border-b border-gray-200 dark:border-gray-800"
        data-testid="app-header"
      >
        <div className="flex items-center gap-3">
          {/* Mobile hamburger */}
          <Sheet open={navOpen} onOpenChange={setNavOpen}>
            <SheetTrigger asChild>
              <button
                className="md:hidden p-1 -ml-1 hover:bg-gray-100"
                aria-label="Open navigation"
                data-testid="open-nav-btn"
              >
                <Menu size={20} />
              </button>
            </SheetTrigger>
            <SheetContent side="left" className="p-0 w-64">
              <div className="px-4 py-4 border-b border-gray-200 flex items-center justify-between">
                <Brand planLabel={currentPlanLabel} />
                <button
                  onClick={() => setNavOpen(false)}
                  className="p-1 hover:bg-gray-100"
                  aria-label="Close"
                >
                  <X size={18} />
                </button>
              </div>
              <div className="py-4">
                <NavBody onClick={() => setNavOpen(false)} />
              </div>
            </SheetContent>
          </Sheet>
          <Brand planLabel={currentPlanLabel} />
        </div>
        <div className="flex items-center gap-1.5 sm:gap-3 text-xs text-gray-500 dark:text-gray-400 font-mono min-w-0">
          <OrgSwitcher />
          <div className="hidden min-[380px]:block">
            <CreditsStatusPill />
          </div>
          <div className="hidden lg:block">
            <BrowserStatusPill />
          </div>
          <button
            type="button"
            onClick={() => window.dispatchEvent(new Event("greenlight:open-command-palette"))}
            className="hidden sm:inline-flex items-center gap-1.5 px-2 py-1 border border-gray-200 dark:border-gray-700 hover:border-gray-300 hover:bg-gray-50 dark:hover:bg-gray-800 transition-colors"
            title="Open command palette"
            data-testid="command-palette-hint"
          >
            <Search size={13} />
            <span className="hidden lg:inline">Ctrl K</span>
          </button>
          <ThemeToggle />
          <Link
            to="/changelog"
            className="hidden md:inline-flex relative items-center gap-1 px-2 py-1 border border-transparent hover:border-gray-300 dark:border-gray-600 hover:bg-gray-50 transition-colors"
            title={
              hasNew
                ? `What's new in v${latestVersion}`
                : "Release notes"
            }
            data-testid="app-version-link"
          >
            <span>v{latestVersion || "1.0"}</span>
            {hasNew && (
              <span
                className="absolute -top-0.5 -right-0.5 w-2 h-2 rounded-full bg-amber-500 ring-2 ring-white dark:ring-gray-950"
                data-testid="version-new-dot"
              />
            )}
          </Link>
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <button
                className="w-8 h-8 rounded-full bg-gradient-to-br from-emerald-500 to-emerald-700 text-white flex items-center justify-center text-xs font-semibold focus:outline-none focus:ring-2 focus:ring-emerald-400"
                data-testid="user-menu-trigger"
                aria-label="Account menu"
              >
                {initials}
              </button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="w-60">
              <div className="px-3 py-2 text-xs">
                <div className="font-semibold truncate">
                  {user?.name || user?.email || "Account"}
                </div>
                <div className="text-[11px] font-mono text-gray-500 truncate">
                  {user?.email}
                  {user?.role === "admin" && (
                    <span className="ml-1 text-emerald-600">· admin</span>
                  )}
                </div>
              </div>
              <DropdownMenuSeparator />
              <DropdownMenuItem
                onClick={() => navigate("/support/tickets")}
                data-testid="user-menu-support"
              >
                <LifeBuoy size={13} className="mr-2" /> Support
              </DropdownMenuItem>
              <DropdownMenuItem
                onClick={() => navigate("/settings")}
                data-testid="user-menu-settings"
              >
                <Settings size={13} className="mr-2" /> Settings
              </DropdownMenuItem>
              <DropdownMenuSeparator />
              <DropdownMenuItem
                onClick={() => {
                  logout();
                  navigate("/");
                }}
                className="text-red-600"
                data-testid="user-menu-logout"
              >
                <LogOut size={13} className="mr-2" /> Sign out
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      </header>
      <ResumeOnboardingBanner />
      <div className="flex">
        <aside
          className="hidden md:block w-56 shrink-0 border-r border-gray-200 dark:border-gray-800 min-h-[calc(100vh-57px)] sticky top-[57px] py-4 bg-white dark:bg-gray-950"
          data-testid="sidebar"
        >
          <NavBody />
        </aside>
        <main
          className="flex-1 min-w-0 min-h-[calc(100vh-57px)] fade-in"
          key={location.pathname}
          data-testid="main-content"
        >
          {children ?? <Outlet />}
        </main>
      </div>
    </div>
  );
}
