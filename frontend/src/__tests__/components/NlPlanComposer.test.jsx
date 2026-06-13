/**
 * Phase 7.4 — NlPlanComposer acceptance tests.
 *
 * Mocks the `api.nlGeneratePlan` two-mode call. Three angles:
 *
 *   1. typing → submit fires the API with `{description}` (preview mode).
 *   2. preview renders one card per generated case with step counts.
 *   3. deselect + commit posts exactly the filtered subset (commit mode).
 */
import React from "react";
import { render, screen, fireEvent, waitFor, act } from "@testing-library/react";

// Mock the api module BEFORE importing the component.
jest.mock("../../lib/api", () => ({
  api: {
    nlGeneratePlan: jest.fn(),
  },
}));
jest.mock("sonner", () => ({
  toast: { success: jest.fn(), error: jest.fn() },
}));

import NlPlanComposer from "../../components/NlPlanComposer";
import { api } from "../../lib/api";

const PREVIEW_TREE = {
  plan_name: "Demo plan",
  plan_description: "demo",
  modules: [
    {
      id: "mod_1",
      name: "Authentication",
      groups: [
        {
          id: "grp_1a",
          name: "Login",
          cases: [
            { id: "case_login_happy", name: "Valid login", steps: [{}, {}, {}], priority: "high" },
            { id: "case_login_invalid", name: "Invalid credentials", steps: [{}, {}], priority: "medium" },
          ],
        },
      ],
    },
    {
      id: "mod_2",
      name: "Billing",
      groups: [
        {
          id: "grp_2a",
          name: "Add card",
          cases: [{ id: "case_add_card", name: "Add valid card", steps: [{}, {}, {}, {}], priority: "high" }],
        },
      ],
    },
  ],
};

describe("NlPlanComposer", () => {
  beforeEach(() => {
    api.nlGeneratePlan.mockReset();
  });

  test("submit fires preview-mode API call with typed description", async () => {
    api.nlGeneratePlan.mockResolvedValueOnce(PREVIEW_TREE);
    render(<NlPlanComposer projectId="proj_1" />);

    const textarea = screen.getByTestId("nl-plan-textarea");
    fireEvent.change(textarea, {
      target: { value: "Sign up, log in, add a card, and place an order." },
    });
    fireEvent.click(screen.getByTestId("nl-plan-submit"));

    await waitFor(() => expect(api.nlGeneratePlan).toHaveBeenCalledTimes(1));
    expect(api.nlGeneratePlan).toHaveBeenCalledWith(
      "proj_1",
      { description: "Sign up, log in, add a card, and place an order." },
      expect.objectContaining({ signal: expect.any(Object) }),
    );

    // Preview surface eventually appears.
    await waitFor(() =>
      expect(screen.getByTestId("nl-plan-preview")).toBeInTheDocument(),
    );
  });

  test("validation: short description blocks submit", () => {
    render(<NlPlanComposer projectId="proj_1" />);
    fireEvent.change(screen.getByTestId("nl-plan-textarea"), {
      target: { value: "hi" },
    });
    expect(screen.getByTestId("nl-plan-submit")).toBeDisabled();
    expect(screen.getByTestId("nl-plan-validation-hint")).toBeInTheDocument();
  });

  test("preview renders all cases with step counts and default-selects them", async () => {
    api.nlGeneratePlan.mockResolvedValueOnce(PREVIEW_TREE);
    render(<NlPlanComposer projectId="proj_1" />);
    fireEvent.change(screen.getByTestId("nl-plan-textarea"), {
      target: { value: "Sign up and log in to the application." },
    });
    fireEvent.click(screen.getByTestId("nl-plan-submit"));
    await waitFor(() =>
      expect(screen.getByTestId("nl-plan-preview")).toBeInTheDocument(),
    );

    // All 3 cases rendered.
    expect(screen.getByTestId("nl-plan-preview-case-case_login_happy")).toBeInTheDocument();
    expect(screen.getByTestId("nl-plan-preview-case-case_login_invalid")).toBeInTheDocument();
    expect(screen.getByTestId("nl-plan-preview-case-case_add_card")).toBeInTheDocument();

    // Step counts shown in the card text.
    expect(screen.getByTestId("nl-plan-preview-case-case_login_happy").textContent).toMatch(/3 steps/);
    expect(screen.getByTestId("nl-plan-preview-case-case_add_card").textContent).toMatch(/4 steps/);

    // All checkboxes default-checked.
    expect(screen.getByTestId("nl-plan-preview-case-checkbox-case_login_happy")).toBeChecked();
    expect(screen.getByTestId("nl-plan-preview-case-checkbox-case_login_invalid")).toBeChecked();
    expect(screen.getByTestId("nl-plan-preview-case-checkbox-case_add_card")).toBeChecked();

    // Commit button shows the running total.
    expect(screen.getByTestId("nl-plan-commit").textContent).toMatch(/Add to plan \(3\)/);
  });

  test("deselect + commit posts the filtered subset to the API", async () => {
    api.nlGeneratePlan
      .mockResolvedValueOnce(PREVIEW_TREE)        // preview
      .mockResolvedValueOnce({                    // commit
        id: "plan_1",
        name: "Demo plan",
        modules: PREVIEW_TREE.modules,
      });
    const onPlanCommitted = jest.fn();
    render(<NlPlanComposer projectId="proj_1" onPlanCommitted={onPlanCommitted} />);

    fireEvent.change(screen.getByTestId("nl-plan-textarea"), {
      target: { value: "Sign up and log in to the application." },
    });
    fireEvent.click(screen.getByTestId("nl-plan-submit"));
    await waitFor(() =>
      expect(screen.getByTestId("nl-plan-preview")).toBeInTheDocument(),
    );

    // Deselect the "Invalid credentials" case.
    fireEvent.click(
      screen.getByTestId("nl-plan-preview-case-checkbox-case_login_invalid"),
    );
    expect(screen.getByTestId("nl-plan-commit").textContent).toMatch(/Add to plan \(2\)/);

    // Commit.
    await act(async () => {
      fireEvent.click(screen.getByTestId("nl-plan-commit"));
    });
    await waitFor(() => expect(api.nlGeneratePlan).toHaveBeenCalledTimes(2));

    const commitCall = api.nlGeneratePlan.mock.calls[1];
    expect(commitCall[0]).toBe("proj_1");
    expect(commitCall[1].commit).toBe(true);
    // Tree was pruned to 2 cases across 2 modules.
    const committedTree = commitCall[1].plan;
    const allCaseIds = committedTree.modules.flatMap((m) =>
      m.groups.flatMap((g) => g.cases.map((c) => c.id)),
    );
    expect(allCaseIds.sort()).toEqual(["case_add_card", "case_login_happy"]);
    expect(allCaseIds).not.toContain("case_login_invalid");

    // Callback fired with the saved plan.
    await waitFor(() => expect(onPlanCommitted).toHaveBeenCalled());
  });

  test("reset returns user from preview to empty state", async () => {
    api.nlGeneratePlan.mockResolvedValueOnce(PREVIEW_TREE);
    render(<NlPlanComposer projectId="proj_1" />);
    fireEvent.change(screen.getByTestId("nl-plan-textarea"), {
      target: { value: "Sign up and log in to the application." },
    });
    fireEvent.click(screen.getByTestId("nl-plan-submit"));
    await waitFor(() =>
      expect(screen.getByTestId("nl-plan-preview")).toBeInTheDocument(),
    );

    fireEvent.click(screen.getByTestId("nl-plan-reset"));
    expect(screen.queryByTestId("nl-plan-preview")).not.toBeInTheDocument();
    expect(screen.getByTestId("nl-plan-textarea")).toBeInTheDocument();
  });

  // ─── Chunk C2 — 429 rate-limit surfacing ────────────────────
  test("renders rate-limit banner with retry_after_seconds on 429", async () => {
    // Backend response shape: structured detail + Retry-After header.
    api.nlGeneratePlan.mockRejectedValueOnce({
      response: {
        status: 429,
        headers: { "retry-after": "42" },
        data: {
          detail: {
            error: "rate_limited",
            retry_after_seconds: 42,
            limit: 10,
            window_seconds: 60,
          },
        },
      },
    });
    render(<NlPlanComposer projectId="proj_1" />);
    fireEvent.change(screen.getByTestId("nl-plan-textarea"), {
      target: { value: "Probe the login flow and the billing page." },
    });
    await act(async () => {
      fireEvent.click(screen.getByTestId("nl-plan-submit"));
    });
    const banner = await screen.findByTestId("nl-plan-rate-limited");
    expect(banner).toBeInTheDocument();
    expect(
      screen.getByTestId("nl-plan-rate-limit-message"),
    ).toHaveTextContent(/42 seconds/i);
    // Dismiss returns the user to the empty state so they can retry
    // after the cooldown — we don't auto-retry.
    fireEvent.click(screen.getByTestId("nl-plan-rate-limit-dismiss"));
    expect(screen.queryByTestId("nl-plan-rate-limited")).not.toBeInTheDocument();
    expect(screen.getByTestId("nl-plan-textarea")).toBeInTheDocument();
  });

  test("falls back to Retry-After header when detail.retry_after_seconds is missing", async () => {
    api.nlGeneratePlan.mockRejectedValueOnce({
      response: {
        status: 429,
        headers: { "retry-after": "17" },
        data: { detail: { error: "rate_limited" } },
      },
    });
    render(<NlPlanComposer projectId="proj_1" />);
    fireEvent.change(screen.getByTestId("nl-plan-textarea"), {
      target: { value: "Run the signup flow against staging." },
    });
    await act(async () => {
      fireEvent.click(screen.getByTestId("nl-plan-submit"));
    });
    expect(
      await screen.findByTestId("nl-plan-rate-limit-message"),
    ).toHaveTextContent(/17 seconds/i);
  });
});
