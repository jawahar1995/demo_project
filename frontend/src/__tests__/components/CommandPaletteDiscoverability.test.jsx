import React from "react";
import { render, screen, act } from "@testing-library/react";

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

jest.mock("../../lib/api", () => ({
  api: {
    getChangelog: jest.fn().mockResolvedValue({ versions: [{ version: "1.4.0" }] }),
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

import CommandPalette from "../../components/CommandPalette";

describe("Command palette discoverability", () => {
  beforeEach(() => {
    jest.clearAllMocks();
    mockLocation = { pathname: "/dashboard", search: "" };
    global.ResizeObserver = class {
      observe() {}
      unobserve() {}
      disconnect() {}
    };
    window.HTMLElement.prototype.scrollIntoView = jest.fn();
  });

  it("opens the command palette from the global header event", async () => {
    render(<CommandPalette />);

    act(() => {
      window.dispatchEvent(new Event("greenlight:open-command-palette"));
    });

    expect(await screen.findByTestId("command-palette-input")).toBeInTheDocument();
  });
});
