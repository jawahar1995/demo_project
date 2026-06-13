/**
 * Phase 8 — OnboardingWizard state machine tests.
 *
 * NB: react-router-dom v7 is ESM-only and Jest 27 doesn't transform it.
 * We mock the hooks we actually use (useNavigate, useSearchParams) so
 * the behaviour under test stays wizard-internal.
 *
 * Covered behaviours:
 *   1. Starts on Step 1, fires `onboarding_started`.
 *   2. Step 1 → Step 2: HEAD probe ok, project created, advances.
 *   3. Skip link calls `api.onboardingSkip` + navigates to /dashboard
 *      + emits `onboarding_skipped`.
 *   4. demo-mode (`?demo=1`) auto-jumps to Step 3 with prefill.
 *   5. Step 3 textarea is present and Generate is gated on projectId.
 */
import React from "react";
import { render, screen, fireEvent, waitFor, act } from "@testing-library/react";

let mockSearch = "";
const mockNavigate = jest.fn();
jest.mock(
  "react-router-dom",
  () => {
    const React = require("react");
    return {
      Link: ({ to, children, ...rest }) =>
        React.createElement(
          "a",
          { href: typeof to === "string" ? to : "#", ...rest },
          children,
        ),
      useNavigate: () => mockNavigate,
      useSearchParams: () => {
        const [search, setSearch] = React.useState(mockSearch);
        const params = new URLSearchParams(search);
        const setParams = (sp) => {
          const next = typeof sp === "string" ? sp : sp.toString();
          mockSearch = next;
          setSearch(next);
        };
        return [params, setParams];
      },
    };
  },
  { virtual: true },
);

jest.mock("../../lib/api", () => ({
  api: {
    createProject: jest.fn(),
    updateProject: jest.fn(),
    urlProbe: jest.fn(),
    nlGeneratePlan: jest.fn(),
    onboardingStartFirstRun: jest.fn(),
    onboardingSkip: jest.fn(),
    getOnboardingState: jest.fn().mockResolvedValue({ step: 0, status: null }),
    patchOnboardingState: jest.fn().mockResolvedValue({ ok: true }),
  },
}));
jest.mock("../../lib/analytics", () => ({ track: jest.fn() }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));

// HEAD probe in Step 1 uses fetch().
global.fetch = jest.fn().mockResolvedValue({ ok: true, type: "opaque" });

import OnboardingWizard from "../../pages/OnboardingWizard";
import { api } from "../../lib/api";
import { track } from "../../lib/analytics";

function renderWizard(search = "") {
  mockSearch = search.replace(/^\?/, "");
  return render(<OnboardingWizard />);
}

describe("OnboardingWizard", () => {
  beforeEach(() => {
    jest.clearAllMocks();
    global.fetch.mockResolvedValue({ ok: true, type: "opaque" });
    mockNavigate.mockClear();
    api.urlProbe.mockResolvedValue({ ok: true });
    api.getOnboardingState.mockResolvedValue({ step: 0, status: null });
    api.patchOnboardingState.mockResolvedValue({ ok: true });
  });

  test("starts on Step 1 and emits onboarding_started", () => {
    renderWizard();
    expect(screen.getByTestId("onboarding-step-1")).toBeInTheDocument();
    expect(track).toHaveBeenCalledWith(
      "onboarding_started",
      expect.objectContaining({ variant: "standard" }),
    );
  });

  test("Step 1 → Step 2: probe ok, project created, advances", async () => {
    api.createProject.mockResolvedValueOnce({ id: "proj_1", name: "My first project" });

    renderWizard();
    fireEvent.change(screen.getByTestId("onboarding-step-1-url"), {
      target: { value: "https://example.com" },
    });
    await act(async () => {
      fireEvent.click(screen.getByTestId("onboarding-step-1-continue"));
    });
    await waitFor(() =>
      expect(screen.getByTestId("onboarding-step-2")).toBeInTheDocument(),
    );
    expect(api.createProject).toHaveBeenCalledTimes(1);
    expect(api.createProject.mock.calls[0][0].url).toBe("https://example.com");
    expect(track).toHaveBeenCalledWith(
      "onboarding_step_advanced",
      expect.objectContaining({ from_step: 1, to_step: 2 }),
    );
  });

  test("skip calls api.onboardingSkip + navigates to /dashboard", async () => {
    api.onboardingSkip.mockResolvedValueOnce({ ok: true });
    renderWizard();
    await act(async () => {
      fireEvent.click(screen.getByTestId("onboarding-skip-link"));
    });
    await waitFor(() => expect(api.onboardingSkip).toHaveBeenCalled());
    expect(mockNavigate).toHaveBeenCalledWith("/dashboard", { replace: true });
    expect(track).toHaveBeenCalledWith(
      "onboarding_skipped",
      expect.objectContaining({ at_step: 1 }),
    );
  });

  test("demo-mode (?demo=1) creates project and jumps to Step 3", async () => {
    api.createProject.mockResolvedValueOnce({ id: "proj_demo", name: "Demo app (stub)" });
    api.updateProject.mockResolvedValueOnce({ ok: true });
    renderWizard("?demo=1");
    await waitFor(() =>
      expect(screen.getByTestId("onboarding-step-3")).toBeInTheDocument(),
    );
    expect(track).toHaveBeenCalledWith(
      "onboarding_started",
      expect.objectContaining({ variant: "demo" }),
    );
    expect(api.createProject).toHaveBeenCalledWith(
      expect.objectContaining({
        url: expect.stringContaining("/demo-stub/"),
        notes: "greenlight-demo-stub",
      }),
    );
    expect(api.updateProject).toHaveBeenCalledWith(
      "proj_demo",
      expect.objectContaining({ auth_type: "form", auth_username: "demo" }),
    );
  });

  test("standard onboarding seeds Step 3 with target-specific flows, not demo copy", async () => {
    api.createProject.mockResolvedValueOnce({ id: "proj_1", name: "My first project" });

    renderWizard();
    fireEvent.change(screen.getByTestId("onboarding-step-1-url"), {
      target: { value: "https://greenlightyourapp.com" },
    });
    await act(async () => {
      fireEvent.click(screen.getByTestId("onboarding-step-1-continue"));
    });
    await waitFor(() =>
      expect(screen.getByTestId("onboarding-step-2")).toBeInTheDocument(),
    );
    await act(async () => {
      fireEvent.click(screen.getByTestId("onboarding-step-2-continue"));
    });

    const textarea = await screen.findByTestId("onboarding-step-3-textarea");
    expect(textarea.value).toContain("greenlightyourapp.com");
    expect(textarea.value).toContain("sign-up or sign-in");
    expect(textarea.value).not.toContain("demo-secret");
    expect(textarea.value).not.toContain("/demo-stub");
  });

  test("Step 3: Generate enabled after demo bootstrap", async () => {
    api.createProject.mockResolvedValueOnce({ id: "proj_demo", name: "Demo app (stub)" });
    api.updateProject.mockResolvedValueOnce({ ok: true });
    renderWizard("?demo=1");
    await waitFor(() =>
      expect(screen.getByTestId("onboarding-step-3-generate")).not.toBeDisabled(),
    );
  });

  test("Step 1 demo card creates project and advances to Step 3", async () => {
    api.createProject.mockResolvedValueOnce({ id: "proj_demo2", name: "Demo app (stub)" });
    api.updateProject.mockResolvedValueOnce({ ok: true });
    renderWizard();
    await act(async () => {
      fireEvent.click(screen.getByTestId("onboarding-step-1-demo-start"));
    });
    await waitFor(() =>
      expect(screen.getByTestId("onboarding-step-3")).toBeInTheDocument(),
    );
    expect(track).toHaveBeenCalledWith(
      "onboarding_demo_stub_chosen",
      expect.objectContaining({ location: "wizard_step_1" }),
    );
  });

  // ─── Chunk C1 — wizard step persistence ────────────────────
  test("hydrates from saved in_progress state and lands on the saved step", async () => {
    api.getOnboardingState.mockResolvedValueOnce({
      step: 2,
      status: "in_progress",
    });
    renderWizard();
    // Banner reads "Step 2 of 4" once hydration kicks in.
    await waitFor(() =>
      expect(screen.getByTestId("onboarding-step-2")).toBeInTheDocument(),
    );
    // And the wizard PATCHed `in_progress` to lock in the resumed step.
    await waitFor(() =>
      expect(api.patchOnboardingState).toHaveBeenCalledWith(
        expect.objectContaining({ status: "in_progress" }),
      ),
    );
  });

  test("Skip click PATCHes status=skipped", async () => {
    api.onboardingSkip.mockResolvedValueOnce({ ok: true });
    api.patchOnboardingState.mockResolvedValue({ ok: true });
    renderWizard();
    await act(async () => {
      fireEvent.click(screen.getByTestId("onboarding-skip-link"));
    });
    await waitFor(() =>
      expect(api.patchOnboardingState).toHaveBeenCalledWith(
        expect.objectContaining({ status: "skipped" }),
      ),
    );
  });

  // ─── Chunk C1 bug fix — resume deep-link ─────────────────────
  test("?resume=3 lands on Step 3 immediately (no Step 1 flicker)", async () => {
    api.getOnboardingState.mockResolvedValue({ step: 3, status: "in_progress" });
    await act(async () => {
      renderWizard("?resume=3");
    });
    // Step 3 is the first thing rendered — no flash of Step 1.
    expect(screen.getByTestId("onboarding-step-3-textarea")).toBeInTheDocument();
    expect(screen.queryByTestId("onboarding-step-1")).toBeNull();
  });

  test("?resume=N does NOT race-PATCH step=1 during mount hydration", async () => {
    // The hydration GET resolves on the next microtask; meanwhile the
    // persist effect MUST be gated so it doesn't fire with the initial
    // step before hydration lands. Use a slow resolver to widen the race
    // window so a regression would reliably trip the assertion.
    let resolveGet;
    api.getOnboardingState.mockReturnValueOnce(
      new Promise((res) => { resolveGet = res; }),
    );
    await act(async () => {
      renderWizard("?resume=3");
    });
    // Hydration is still in-flight; the persist effect must NOT have
    // fired step=1.
    const calls = api.patchOnboardingState.mock.calls.map((c) => c[0]);
    expect(calls.some((c) => c && c.step === 1)).toBe(false);
    // Resolve the GET — even after hydration lands, the resume step
    // must win and no `step:1` PATCH should ever fire.
    await act(async () => {
      resolveGet({ step: 3, status: "in_progress" });
    });
    const callsAfter = api.patchOnboardingState.mock.calls.map((c) => c[0]);
    expect(callsAfter.some((c) => c && c.step === 1)).toBe(false);
    // Sanity: the resume-step persist eventually fires with step=3.
    await waitFor(() => {
      const seen = api.patchOnboardingState.mock.calls.map((c) => c[0]);
      expect(seen.some((c) => c && c.step === 3)).toBe(true);
    });
  });

  test("?demo=1 wins over ?resume=N (demo path unchanged)", async () => {
    api.createProject.mockResolvedValueOnce({ id: "proj_demo", name: "Demo app (stub)" });
    api.updateProject.mockResolvedValueOnce({ ok: true });
    api.getOnboardingState.mockResolvedValue({ step: 2, status: "in_progress" });
    await act(async () => {
      renderWizard("?demo=1&resume=2");
    });
    await waitFor(() =>
      expect(screen.getByTestId("onboarding-step-3-textarea")).toBeInTheDocument(),
    );
    expect(api.getOnboardingState).not.toHaveBeenCalled();
  });
});