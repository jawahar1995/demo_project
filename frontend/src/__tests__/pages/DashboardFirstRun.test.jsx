import React from "react";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";

jest.mock(
  "react-router-dom",
  () => {
    const React = require("react");
    return {
      Link: ({ to, children, ...rest }) =>
        React.createElement("a", { href: typeof to === "string" ? to : "#", ...rest }, children),
    };
  },
  { virtual: true },
);

jest.mock("../../lib/AuthContext", () => ({
  useAuth: () => ({ isAdmin: false }),
}));
jest.mock("../../components/OpenIssuesPill", () => () => <div data-testid="open-issues-pill" />);
jest.mock("../../components/OldestOpenTickets", () => ({
  OldestOpenTickets: () => <div data-testid="oldest-open-tickets" />,
}));
jest.mock("../../components/StatusBadge", () => ({
  StatusBadge: ({ status }) => <span data-testid="status-badge">{status}</span>,
}));
jest.mock("recharts", () => ({
  ResponsiveContainer: ({ children }) => <div>{children}</div>,
  BarChart: ({ children }) => <div>{children}</div>,
  Bar: () => null,
  XAxis: () => null,
  YAxis: () => null,
  Tooltip: () => null,
  CartesianGrid: () => null,
  Legend: () => null,
}));
jest.mock("../../lib/api", () => ({
  api: {
    dashboardSummary: jest.fn(),
    listProjects: jest.fn(),
    executionExportUrl: jest.fn(() => "/export.xlsx"),
  },
}));

import { api } from "../../lib/api";
import Dashboard from "../../pages/Dashboard";

function mockDashboard({ projects = [], summary = {} } = {}) {
  api.listProjects.mockResolvedValue(projects);
  api.dashboardSummary.mockResolvedValue({
    projects_count: projects.length,
    executions_count: 0,
    recent_passed: 0,
    recent_failed: 0,
    timeline: [],
    recent_executions: [],
    ...summary,
  });
}

describe("Dashboard first-green-run checklist", () => {
  beforeEach(() => {
    jest.clearAllMocks();
    localStorage.clear();
  });

  it("appears for users without a passing execution", async () => {
    mockDashboard();
    render(<Dashboard />);

    expect(await screen.findByTestId("first-green-run-checklist")).toBeInTheDocument();
    expect(screen.getByText("First green run")).toBeInTheDocument();
    expect(screen.getByText("Create or import a project")).toBeInTheDocument();
    expect(screen.queryByTestId("subscription-panel")).not.toBeInTheDocument();
  });

  it("can be dismissed and persists the dismissal", async () => {
    mockDashboard();
    render(<Dashboard />);

    const checklist = await screen.findByTestId("first-green-run-checklist");
    expect(checklist).toBeInTheDocument();

    fireEvent.click(screen.getByTestId("first-green-run-dismiss"));

    await waitFor(() => {
      expect(screen.queryByTestId("first-green-run-checklist")).not.toBeInTheDocument();
    });
    expect(localStorage.getItem("greenlight.first_run_checklist.dismissed")).toBe("1");
  });

  it("does not appear once there is a green run", async () => {
    mockDashboard({
      summary: {
        executions_count: 1,
        recent_passed: 1,
        recent_executions: [
          { id: "exec_1", project_id: "proj_1", status: "passed", passed: 1, failed: 0 },
        ],
      },
    });
    render(<Dashboard />);

    await waitFor(() => expect(api.dashboardSummary).toHaveBeenCalled());
    expect(screen.queryByTestId("first-green-run-checklist")).not.toBeInTheDocument();
  });
});
