import React from "react";
import { render, screen } from "@testing-library/react";

jest.mock(
  "react-router-dom",
  () => {
    const React = require("react");
    return {
      Link: ({ to, children, ...rest }) =>
        React.createElement("a", { href: typeof to === "string" ? to : "#", ...rest }, children),
      useLocation: () => ({ pathname: "/projects/proj_1/executions/exec_1", search: "" }),
      useNavigate: () => jest.fn(),
      useParams: () => ({ projectId: "proj_1", executionId: "exec_1" }),
    };
  },
  { virtual: true },
);

jest.mock("../../lib/api", () => ({
  api: {
    getExecution: jest.fn(),
    screenshotUrl: jest.fn(() => "/shot.png"),
    pdfReportUrl: jest.fn(() => "/report.pdf"),
    executionExportUrl: jest.fn(() => "/export"),
    reconcileExecution: jest.fn(),
    request: jest.fn(),
  },
}));

jest.mock("../../hooks/useExecutionStream", () => ({
  __esModule: true,
  default: () => ({ events: [{ seq: 1, type: "execution_started" }], status: "idle" }),
}));

jest.mock("../../components/StatusBadge", () => ({
  StatusBadge: ({ status }) => <span data-testid="status-badge">{status}</span>,
}));
jest.mock("../../components/ConnectionPill", () => () => <span data-testid="connection-pill" />);
jest.mock("../../components/ExecutionTimelineV2", () => (props) => (
  <div data-testid="timeline-v2" data-live-count={(props.liveEvents || []).length} />
));
jest.mock("../../components/LiveBrowserViewer", () => () => null);
jest.mock("../../components/ExecutionAccessibilitySummary", () => () => null);
jest.mock("../../components/VisualBaselinesPanel", () => () => null);
jest.mock("../../components/AgentSummaryCard", () => () => null);
jest.mock("../../components/ExecutionLlmUsage", () => ({
  ExecutionLlmUsage: () => <div data-testid="mock-exec-llm-usage" />,
}));
jest.mock("../../components/AIFixDialog", () => ({
  AIFixDialog: () => null,
}));
jest.mock("sonner", () => ({
  toast: { success: jest.fn(), error: jest.fn() },
}));

import { api } from "../../lib/api";
import ExecutionDetail from "../../pages/ExecutionDetail";

const failedCase = {
  id: "run_1",
  case_id: "case_1",
  case_name: "Checkout",
  status: "failed",
  step_results: [
    {
      index: 1,
      status: "failed",
      action: "click",
      error: "Button not found",
      screenshot: "failed.png",
      context: { network: [] },
    },
  ],
};

function exec(overrides = {}) {
  return {
    id: "exec_1",
    status: "failed",
    started_at: "2026-06-12T00:00:00Z",
    finished_at: "2026-06-12T00:01:00Z",
    total_cases: 1,
    completed_cases: 1,
    passed: 0,
    failed: 1,
    skipped: 0,
    case_runs: [failedCase],
    ...overrides,
  };
}

function renderExecution(execution) {
  api.getExecution.mockResolvedValue(execution);
  return render(<ExecutionDetail />);
}

describe("ExecutionDetail triage", () => {
  beforeEach(() => {
    jest.clearAllMocks();
  });

  it("uses the first-failure hero instead of a duplicate failed summary banner", async () => {
    renderExecution(exec());

    expect(await screen.findByTestId("failing-step-hero")).toBeInTheDocument();
    expect(screen.getByText("Button not found")).toBeInTheDocument();
    expect(screen.queryByTestId("exec-failure-banner-summary")).not.toBeInTheDocument();
  });

  it("prioritizes zombie reconciliation over first-failure details", async () => {
    renderExecution(
      exec({
        status: "failed",
        case_runs: [
          { id: "run_stuck", case_id: "case_stuck", case_name: "Stuck", status: "running" },
          failedCase,
        ],
      }),
    );

    expect(await screen.findByTestId("exec-zombie-cases-banner")).toBeInTheDocument();
    expect(screen.queryByTestId("failing-step-hero")).not.toBeInTheDocument();
  });

  it("renders shared test data from the execution prop", async () => {
    renderExecution(
      exec({
        shared_context_ui: {
          signup_email: {
            value: "qa@example.com",
            sensitive: false,
            preview: "qa@example.com",
          },
        },
      }),
    );

    expect(await screen.findByTestId("shared-test-data-card")).toBeInTheDocument();
    expect(screen.getByTestId("shared-var-signup_email")).toHaveTextContent("qa@example.com");
  });

  it("disables final report downloads while execution is running and shares live events with the timeline", async () => {
    renderExecution(exec({ status: "running", case_runs: [] }));

    expect(await screen.findByTestId("download-report-btn")).toBeDisabled();
    expect(screen.getByTestId("timeline-v2")).toHaveAttribute("data-live-count", "1");
  });

  it("keeps AI usage collapsed by default on the execution report", async () => {
    renderExecution(exec());

    const disclosure = await screen.findByTestId("exec-ai-usage-disclosure");
    expect(disclosure).not.toHaveAttribute("open");
    expect(screen.getByText("AI usage for this execution")).toBeInTheDocument();
  });
});
