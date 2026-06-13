/**
 * Chunk C1 — AIFixDialog root-cause section.
 *
 * Verifies the new "Root cause" header surfaces when the
 * regenerate-case API returns `proposed.root_cause`, and stays
 * hidden when the field is null/missing — the contract the route
 * publishes (see backend/tests/test_chunk_c1_fix_root_cause.py).
 */
import React from "react";
import { render, screen, fireEvent, waitFor, act } from "@testing-library/react";

jest.mock(
  "react-router-dom",
  () => {
    const React = require("react");
    return {
      useNavigate: () => jest.fn(),
      Link: ({ to, children, ...rest }) =>
        React.createElement(
          "a",
          { href: typeof to === "string" ? to : "#", ...rest },
          children,
        ),
    };
  },
  { virtual: true },
);

jest.mock("../../lib/api", () => ({
  api: {
    regenerateCase: jest.fn(),
    applyCase: jest.fn(),
    runSingleCase: jest.fn(),
  },
}));

jest.mock("sonner", () => ({
  toast: { success: jest.fn(), error: jest.fn() },
}));

import { api } from "../../lib/api";
import { AIFixDialog } from "../../components/AIFixDialog";

const FAILED_STEP = {
  index: 0,
  action: "click",
  params: {},
  selector: "text=Login",
  description: "Click Login",
  error: "Timeout 30000ms exceeded waiting for selector",
  context: {},
};

const CASE_RUN = { case_id: "case_abc", page_url: "https://example.com" };

const PROPOSED_BASE = {
  name: "Visit landing v2",
  description: "Re-verifies the landing page loads",
  priority: "medium",
  steps: [
    { action: "navigate", url: "https://example.com" },
    { action: "assert_url", contains: "/" },
  ],
};

async function openPreview() {
  // Click "Generate proposal" to reach the preview phase.
  await act(async () => {
    fireEvent.click(screen.getByTestId("ai-fix-regenerate-btn"));
  });
}

describe("AIFixDialog — Chunk C1 root cause", () => {
  beforeEach(() => {
    jest.clearAllMocks();
  });

  test("renders Root cause section when proposed.root_cause is present", async () => {
    api.regenerateCase.mockResolvedValueOnce({
      dry_run: true,
      proposed: {
        ...PROPOSED_BASE,
        root_cause: "Selector text=Login moved into a dropdown menu so the click missed.",
      },
    });

    render(
      <AIFixDialog
        open
        onOpenChange={() => {}}
        projectId="proj_1"
        caseRun={CASE_RUN}
        failedStep={FAILED_STEP}
      />,
    );
    await openPreview();

    const rc = await screen.findByTestId("fix-with-ai-root-cause");
    expect(rc).toHaveTextContent(/dropdown menu/i);
    expect(rc).toHaveTextContent(/Root cause/i);
  });

  test("hides the section when proposed.root_cause is null", async () => {
    api.regenerateCase.mockResolvedValueOnce({
      dry_run: true,
      proposed: { ...PROPOSED_BASE, root_cause: null },
    });

    render(
      <AIFixDialog
        open
        onOpenChange={() => {}}
        projectId="proj_1"
        caseRun={CASE_RUN}
        failedStep={FAILED_STEP}
      />,
    );
    await openPreview();

    // Reach the preview phase first.
    await waitFor(() =>
      expect(screen.getByTestId("proposed-step-0")).toBeInTheDocument(),
    );
    expect(screen.queryByTestId("fix-with-ai-root-cause")).toBeNull();
  });

  test("hides the section when root_cause field is missing entirely", async () => {
    api.regenerateCase.mockResolvedValueOnce({
      dry_run: true,
      proposed: { ...PROPOSED_BASE },
    });

    render(
      <AIFixDialog
        open
        onOpenChange={() => {}}
        projectId="proj_1"
        caseRun={CASE_RUN}
        failedStep={FAILED_STEP}
      />,
    );
    await openPreview();

    await waitFor(() =>
      expect(screen.getByTestId("proposed-step-0")).toBeInTheDocument(),
    );
    expect(screen.queryByTestId("fix-with-ai-root-cause")).toBeNull();
  });
});
