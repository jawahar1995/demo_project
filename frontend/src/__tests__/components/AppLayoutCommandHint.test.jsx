import React from "react";
import { render, screen, fireEvent, act } from "@testing-library/react";
import { api } from "../../lib/api";

const mockNavigate = jest.fn();
let mockLocation = { pathname: "/dashboard", search: "" };

jest.mock(
  "react-router-dom",
  () => {
    const React = require("react");
    const A = ({ to, children, className, end, ...rest }) =>
      React.createElement(
        "a",
        {
          href: typeof to === "string" ? to : "#",
          className: typeof className === "function" ? className({ isActive: false }) : className,
          ...rest,
        },
        children,
      );
    return {
      Link: A,
      NavLink: A,
      Outlet: () => null,
      useLocation: () => mockLocation,
      useNavigate: () => mockNavigate,
    };
  },
  { virtual: true },
);

jest.mock("../../components/CommandPalette", () => () => null);
jest.mock("../../lib/api", () => ({
  api: {
    getChangelog: jest.fn().mockResolvedValue({ versions: [{ version: "1.4.0" }] }),
    getBillingSubscription: jest.fn().mockResolvedValue({ plan: "pro", commercial_license: true, plan_display: "Greenlight PRO" }),
    listProjects: jest.fn().mockResolvedValue([]),
    getUserPrefs: jest.fn().mockResolvedValue({ favorites: [] }),
    updateUserPrefs: jest.fn().mockResolvedValue({ ok: true }),
  },
}));
jest.mock("../../lib/AuthContext", () => ({
  useAuth: () => ({
    user: { name: "Ada Lovelace", email: "ada@example.com", role: "user" },
    isAdmin: false,
    logout: jest.fn(),
  }),
}));
jest.mock("../../components/BrowserStatusPill", () => ({
  BrowserStatusPill: () => <span data-testid="browser-status-pill" />,
  BrowserStatusDot: () => <span data-testid="browser-status-dot" />,
}));
jest.mock("../../components/CreditsStatusPill", () => ({
  CreditsStatusPill: () => <span data-testid="credits-status-pill" />,
}));
jest.mock("../../components/OrgSwitcher", () => () => <span data-testid="org-switcher" />);
jest.mock("../../components/ThemeToggle", () => () => <button data-testid="theme-toggle">Theme</button>);
jest.mock("../../components/ResumeOnboardingBanner", () => () => null);
jest.mock("../../components/ui/sheet", () => ({
  Sheet: ({ children }) => <>{children}</>,
  SheetContent: ({ children }) => <div>{children}</div>,
  SheetTrigger: ({ children }) => <>{children}</>,
}));
jest.mock("../../components/ui/dropdown-menu", () => ({
  DropdownMenu: ({ children }) => <>{children}</>,
  DropdownMenuTrigger: ({ children }) => <>{children}</>,
  DropdownMenuContent: ({ children }) => <div>{children}</div>,
  DropdownMenuItem: ({ children, onClick, ...props }) => (
    <button type="button" onClick={onClick} {...props}>
      {children}
    </button>
  ),
  DropdownMenuSeparator: () => <hr />,
}));

import AppLayout from "../../components/AppLayout";

describe("AppLayout command palette hint", () => {
  beforeEach(() => {
    jest.clearAllMocks();
    api.getChangelog.mockResolvedValue({ versions: [{ version: "1.4.0" }] });
    api.getBillingSubscription.mockResolvedValue({ plan: "pro", commercial_license: true, plan_display: "Greenlight PRO" });
    api.listProjects.mockResolvedValue([]);
    api.getUserPrefs.mockResolvedValue({ favorites: [] });
    api.updateUserPrefs.mockResolvedValue({ ok: true });
    mockLocation = { pathname: "/dashboard", search: "" };
  });

  it("dispatches the command-palette open event from the header hint", async () => {
    const spy = jest.spyOn(window, "dispatchEvent");
    await act(async () => {
      render(<AppLayout />);
      await Promise.resolve();
    });

    fireEvent.click(screen.getByTestId("command-palette-hint"));

    expect(spy).toHaveBeenCalledWith(expect.objectContaining({ type: "greenlight:open-command-palette" }));
    spy.mockRestore();
  });

  it("shows the current plan as a clickable brand subtitle", async () => {
    await act(async () => {
      render(<AppLayout />);
      await Promise.resolve();
    });

    const link = screen.getAllByTestId("brand-billing-link")[0];
    expect(link).toHaveAttribute("href", "/billing");
    expect(screen.getAllByText("Greenlight PRO").length).toBeGreaterThan(0);
  });
});
