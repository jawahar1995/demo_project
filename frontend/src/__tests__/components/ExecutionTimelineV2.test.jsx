/**
 * Phase 10.2 — ExecutionTimelineV2 component tests.
 *
 * Covers the 4 things the brief calls out:
 *   1. Event-to-card mapping — each SSE event type renders the right
 *      sub-card with the right testid.
 *   2. Filter-chip placeholder — 10.3 ships the chips; today we just
 *      smoke-test the helper that will drive them (`dedupeAndSort`).
 *   3. Sticky-toolbar render — basic — verifies the root `<ol>` has
 *      `data-testid="execution-timeline-v2"` (the sticky toolbar lives
 *      on the parent page in 10.3; here we anchor the contract).
 *   (A 4th block covered the classic-view toggle + deprecation banner —
 *   removed with the classic view itself; see CHANGELOG Unreleased.)
 */
import React from "react";
import { render, screen, waitFor, act, fireEvent } from "@testing-library/react";

// ---- mock react-router-dom (ESM) ------------------------------------
let mockSearch = "";
let mockNavigateCalls = [];
jest.mock(
  "react-router-dom",
  () => {
    const R = require("react");
    return {
      Link: ({ to, children, ...rest }) =>
        R.createElement("a", { href: typeof to === "string" ? to : "#", ...rest }, children),
      useLocation: () => ({ pathname: "/projects/p/executions/e", search: mockSearch }),
      useNavigate: () => (to) => mockNavigateCalls.push(to),
      useParams: () => ({ projectId: "p", executionId: "e" }),
    };
  },
  { virtual: true },
);

// ---- mock IntersectionObserver (jsdom doesn't have one) -------------
class _IO {
  constructor(_cb, _opts) {}
  observe() {}
  unobserve() {}
  disconnect() {}
}
beforeAll(() => {
  // useLazyImage falls back to visible=true when IO is undefined; for the
  // explicit lazy-load test we substitute a controllable IO that fires
  // intersecting=true on the next tick.
  if (!global.IntersectionObserver) global.IntersectionObserver = _IO;
});

// ---- mock the api module before importing the component --------------
jest.mock("../../lib/api", () => ({
  api: {
    getExecutionTimeline: jest.fn(),
    BACKEND_URL: "",
  },
  BACKEND_URL: "",
}));

// ---- mock the SSE hook (we don't want a real EventSource in jest) ---
jest.mock("../../hooks/useExecutionStream", () => ({
  __esModule: true,
  default: () => ({ events: [], status: "idle", lastSeq: 0 }),
  useExecutionStream: () => ({ events: [], status: "idle", lastSeq: 0 }),
}));

import { api } from "../../lib/api";
import ExecutionTimelineV2, { dedupeAndSort } from "../../components/ExecutionTimelineV2";

const NOW = "2026-05-30T09:00:00.000Z";

function ev(seq, type, payload = {}) {
  return { execution_id: "e", seq, type, ts: NOW, payload };
}

describe("dedupeAndSort", () => {
  test("dedupes by seq and sorts ascending", () => {
    const out = dedupeAndSort([
      ev(3, "narration"),
      ev(1, "case_started"),
      ev(2, "step_started"),
      ev(2, "step_started"), // duplicate seq -> first one wins
      ev(5, "case_finished"),
    ]);
    expect(out.map((e) => e.seq)).toEqual([1, 2, 3, 5]);
  });

  test("skips garbage rows without seq", () => {
    const out = dedupeAndSort([
      ev(1, "case_started"),
      null,
      { foo: "bar" },
      ev(2, "narration"),
    ]);
    expect(out).toHaveLength(2);
    expect(out[0].seq).toBe(1);
    expect(out[1].seq).toBe(2);
  });
});

describe("ExecutionTimelineV2 — event-to-card mapping", () => {
  beforeEach(() => {
    api.getExecutionTimeline.mockReset();
  });

  test("renders the right card type for each event", async () => {
    const events = [
      ev(1, "case_started", { case_run_id: "cr1", case_id: "c1", name: "Login flow", engine: "chromium" }),
      ev(2, "step_started", { case_run_id: "cr1", step_index: 1, action: "click", description: "click login" }),
      ev(3, "step_finished", { case_run_id: "cr1", step_index: 1, status: "passed", duration_ms: 420 }),
      ev(4, "heal_attempt", { case_run_id: "cr1", original_selector: "#a", new_selector: "[name='b']", success: true }),
      ev(5, "narration", { case_run_id: "cr1", text: "Looks healthy.", level: "info" }),
      ev(6, "case_finished", { case_run_id: "cr1", case_id: "c1", status: "passed", duration_ms: 1500 }),
      ev(7, "execution_finished", { passed: 1, failed: 0, skipped: 0, duration_ms: 1500 }),
    ];
    api.getExecutionTimeline.mockResolvedValueOnce({
      events, count: events.length, total_count: events.length, next_since: null, has_more: false,
    });

    await act(async () => {
      render(
        <ExecutionTimelineV2
          executionId="e"
          projectId="p"
          execution={{ id: "e", status: "passed", case_runs: [{ id: "cr1", case_id: "c1", case_name: "Login flow" }] }}
        />,
      );
    });

    // Wait for the loading state to clear
    await waitFor(() => expect(screen.queryByTestId("timeline-loading")).not.toBeInTheDocument());

    // One card per event type, anchored by data-testid
    expect(screen.getByTestId("execution-timeline-v2")).toBeInTheDocument();
    expect(screen.getByTestId("timeline-card-case-started-cr1")).toBeInTheDocument();
    expect(screen.getByTestId("timeline-card-step-started-cr1-1")).toBeInTheDocument();
    expect(screen.getByTestId("timeline-card-step-finished-cr1-1")).toBeInTheDocument();
    expect(screen.getByTestId("timeline-card-heal-attempt-cr1")).toBeInTheDocument();
    expect(screen.getByTestId("timeline-card-narration")).toBeInTheDocument();
    expect(screen.getByTestId("timeline-card-case-finished-cr1")).toBeInTheDocument();
    expect(screen.getByTestId("timeline-card-execution-finished")).toBeInTheDocument();
    // The right-rail case chip should pull the human name from execution.case_runs
    expect(screen.getAllByText(/Login flow/).length).toBeGreaterThan(0);
  });

  test("final ribbon derives counts from case runs when the finish payload is stale", async () => {
    const events = [
      ev(1, "case_started", { case_run_id: "cr1", case_id: "c1", name: "Happy path" }),
      ev(2, "case_finished", { case_run_id: "cr1", case_id: "c1", status: "passed" }),
      ev(3, "case_started", { case_run_id: "cr2", case_id: "c2", name: "Broken path" }),
      ev(4, "case_finished", { case_run_id: "cr2", case_id: "c2", status: "failed" }),
      ev(5, "case_started", { case_run_id: "cr3", case_id: "c3", name: "Conditional path" }),
      ev(6, "case_finished", { case_run_id: "cr3", case_id: "c3", status: "skipped" }),
      ev(7, "execution_finished", { passed: 0, failed: 0, skipped: 0, duration_ms: 2000 }),
    ];
    api.getExecutionTimeline.mockResolvedValueOnce({
      events, count: events.length, total_count: events.length, next_since: null, has_more: false,
    });

    await act(async () => {
      render(
        <ExecutionTimelineV2
          executionId="e"
          projectId="p"
          execution={{
            id: "e",
            status: "failed",
            case_runs: [
              { id: "cr1", case_id: "c1", case_name: "Happy path", status: "passed" },
              { id: "cr2", case_id: "c2", case_name: "Broken path", status: "failed" },
              { id: "cr3", case_id: "c3", case_name: "Conditional path", status: "skipped" },
            ],
          }}
        />,
      );
    });

    await waitFor(() => expect(screen.queryByTestId("timeline-loading")).not.toBeInTheDocument());

    expect(screen.getByTestId("timeline-card-execution-finished")).toBeInTheDocument();
    expect(screen.getByText("1 passed")).toBeInTheDocument();
    expect(screen.getByText("1 failed")).toBeInTheDocument();
    expect(screen.getByText("1 skipped")).toBeInTheDocument();
  });

  test("empty event list renders the empty state, not the timeline", async () => {
    api.getExecutionTimeline.mockResolvedValueOnce({
      events: [], count: 0, total_count: 0, next_since: null, has_more: false,
    });
    await act(async () => {
      render(
        <ExecutionTimelineV2
          executionId="e"
          projectId="p"
          execution={{ id: "e", status: "passed", case_runs: [] }}
        />,
      );
    });
    await waitFor(() => expect(screen.queryByTestId("timeline-loading")).not.toBeInTheDocument());
    expect(screen.getByTestId("timeline-empty")).toBeInTheDocument();
    expect(screen.queryByTestId("execution-timeline-v2")).not.toBeInTheDocument();
  });
});

// ---- Phase 10.3 — filter chips + sticky toolbar --------------------

describe("ExecutionTimelineV2 — Phase 10.3 filter chips", () => {
  beforeEach(() => {
    api.getExecutionTimeline.mockReset();
    mockSearch = "";
    mockNavigateCalls = [];
  });

  const renderWithEvents = async (extra = {}) => {
    const events = [
      ev(1, "case_started", { case_run_id: "cr1", case_id: "c1", name: "Login" }),
      ev(2, "step_finished", { case_run_id: "cr1", step_index: 1, status: "passed" }),
      ev(3, "narration", { case_run_id: "cr1", text: "All good." }),
      ev(4, "heal_attempt", { case_run_id: "cr1", original_selector: "#a", new_selector: "#b", success: true }),
      ev(5, "case_finished", { case_run_id: "cr1", case_id: "c1", status: "passed" }),
    ];
    api.getExecutionTimeline.mockResolvedValueOnce({
      events, count: events.length, total_count: events.length, next_since: null, has_more: false,
      _requestId: "req-abc-123",
    });
    await act(async () => {
      render(
        <ExecutionTimelineV2
          executionId="e"
          projectId="p"
          execution={{ id: "e", status: "passed", case_runs: [{ id: "cr1", case_id: "c1", case_name: "Login" }], ...extra }}
        />,
      );
    });
    await waitFor(() => expect(screen.queryByTestId("timeline-loading")).not.toBeInTheDocument());
  };

  test("all 6 filter chips render and start active", async () => {
    await renderWithEvents();
    for (const key of ["steps", "screenshots", "narration", "network", "visual", "heal"]) {
      const chip = screen.getByTestId(`timeline-filter-chip-${key}`);
      expect(chip).toHaveAttribute("aria-pressed", "true");
      expect(chip.className).toMatch(/timeline-filter-active/);
    }
  });

  test("toggling a chip writes the filter set to ?filters= URL param", async () => {
    await renderWithEvents();
    fireEvent.click(screen.getByTestId("timeline-filter-chip-narration"));
    const last = mockNavigateCalls[mockNavigateCalls.length - 1];
    expect(last).toMatch(/\?filters=/);
    // narration was removed; URL should contain all keys EXCEPT narration
    expect(last).not.toMatch(/narration/);
    expect(last).toMatch(/steps/);
    expect(last).toMatch(/heal/);
  });

  test("filter state round-trips through ?filters= on remount", async () => {
    mockSearch = "filters=steps,narration";
    const events = [
      ev(1, "step_finished", { case_run_id: "cr1", step_index: 1, status: "passed" }),
      ev(2, "narration", { case_run_id: "cr1", text: "Info." }),
      ev(3, "heal_attempt", { case_run_id: "cr1", original_selector: "#a", new_selector: "#b" }),
    ];
    api.getExecutionTimeline.mockResolvedValueOnce({
      events, count: 3, total_count: 3, next_since: null, has_more: false,
    });
    await act(async () => {
      render(
        <ExecutionTimelineV2
          executionId="e"
          projectId="p"
          execution={{ id: "e", status: "passed", case_runs: [] }}
        />,
      );
    });
    await waitFor(() => expect(screen.queryByTestId("timeline-loading")).not.toBeInTheDocument());
    // steps + narration should be on; heal is off (line-through styling)
    expect(screen.getByTestId("timeline-filter-chip-steps")).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByTestId("timeline-filter-chip-narration")).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByTestId("timeline-filter-chip-heal")).toHaveAttribute("aria-pressed", "false");
    // The heal-attempt card should be hidden when its chip is off
    expect(screen.queryByTestId("timeline-card-heal-attempt-cr1")).not.toBeInTheDocument();
    // The narration card is still visible
    expect(screen.getByTestId("timeline-card-narration")).toBeInTheDocument();
  });
});

// ---- Phase 10.3 — jump pills + request-id chip ---------------------

describe("ExecutionTimelineV2 — jump pills + request-id chip", () => {
  beforeEach(() => {
    api.getExecutionTimeline.mockReset();
    mockSearch = "";
    mockNavigateCalls = [];
  });

  test("jump-to-first-failure pill renders only when a failed step exists", async () => {
    api.getExecutionTimeline.mockResolvedValueOnce({
      events: [
        ev(1, "case_started", { case_run_id: "cr1", case_id: "c1", name: "Smoke" }),
        ev(2, "step_finished", { case_run_id: "cr1", step_index: 1, status: "failed", error: "boom" }),
      ],
      count: 2, total_count: 2, next_since: null, has_more: false,
    });
    await act(async () => {
      render(
        <ExecutionTimelineV2
          executionId="e"
          projectId="p"
          execution={{ id: "e", status: "failed", case_runs: [{ id: "cr1", case_id: "c1", case_name: "Smoke" }] }}
        />,
      );
    });
    await waitFor(() => expect(screen.queryByTestId("timeline-loading")).not.toBeInTheDocument());
    expect(screen.getByTestId("jump-to-first-failure")).toBeInTheDocument();
  });

  test("jump-to-first-failure pill is hidden when no failures exist", async () => {
    api.getExecutionTimeline.mockResolvedValueOnce({
      events: [ev(1, "step_finished", { case_run_id: "cr1", step_index: 1, status: "passed" })],
      count: 1, total_count: 1, next_since: null, has_more: false,
    });
    await act(async () => {
      render(
        <ExecutionTimelineV2
          executionId="e"
          projectId="p"
          execution={{ id: "e", status: "passed", case_runs: [] }}
        />,
      );
    });
    await waitFor(() => expect(screen.queryByTestId("timeline-loading")).not.toBeInTheDocument());
    expect(screen.queryByTestId("jump-to-first-failure")).not.toBeInTheDocument();
  });

  test("request-id chip renders from response header and copies on click", async () => {
    api.getExecutionTimeline.mockResolvedValueOnce({
      events: [ev(1, "case_started", { case_run_id: "cr1", case_id: "c1", name: "X" })],
      count: 1, total_count: 1, next_since: null, has_more: false,
      _requestId: "req-xyz-9876543210",
    });
    const writeText = jest.fn(() => Promise.resolve());
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText },
      configurable: true,
    });
    await act(async () => {
      render(
        <ExecutionTimelineV2
          executionId="e"
          projectId="p"
          execution={{ id: "e", status: "passed", case_runs: [] }}
        />,
      );
    });
    await waitFor(() => expect(screen.queryByTestId("timeline-loading")).not.toBeInTheDocument());
    const chip = screen.getByTestId("request-id-chip");
    expect(chip).toBeInTheDocument();
    await act(async () => {
      fireEvent.click(chip);
    });
    expect(writeText).toHaveBeenCalledWith("req-xyz-9876543210");
  });
});
