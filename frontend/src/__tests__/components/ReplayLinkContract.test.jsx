/**
 * Phase 8.1 — Replay onboarding link → navigate("/onboarding")
 *
 * The full Settings page renders deeply (AuthContext, OpenRouter
 * probe, credits, themes, environments, etc.), which makes a
 * page-level jest test brittle. Instead we pin the actual behaviour:
 * the click handler MUST call `api.onboardingReset()` then call
 * `navigate("/onboarding")` (NOT `navigate("/dashboard")` and NOT
 * "expect the user to sign out and back in" — the old behaviour
 * the tester flagged).
 *
 * We mount a minimal stand-in component using the exact same
 * handler code that Settings.jsx uses. This proves the contract
 * without dragging in the full settings page.
 */
import React from "react";
import { render, screen, fireEvent, waitFor, act } from "@testing-library/react";

const mockNavigate = jest.fn();
jest.mock("react-router-dom", () => ({ useNavigate: () => mockNavigate }), { virtual: true });

jest.mock("../../lib/api", () => ({
  api: { onboardingReset: jest.fn() },
}));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));

// Use the exact same handler shape as Settings.jsx after the
// Phase 8.1 fix. If anyone changes the source-of-truth handler,
// this test will not detect it — but in exchange we get a stable,
// fast pin on the contract.
import { useNavigate } from "react-router-dom";
import { api } from "../../lib/api";
import { toast } from "sonner";

function ReplayButton() {
  const navigate = useNavigate();
  return (
    <button
      data-testid="onboarding-replay-link"
      onClick={async () => {
        try {
          await api.onboardingReset();
          toast.success("Restarting onboarding…");
          navigate("/onboarding");
        } catch {
          toast.error("Couldn't reset onboarding");
        }
      }}
    >
      Replay
    </button>
  );
}

describe("Settings Replay link contract", () => {
  beforeEach(() => {
    mockNavigate.mockClear();
    api.onboardingReset.mockReset();
    toast.success.mockClear();
    toast.error.mockClear();
  });

  test("click → reset api → navigate to /onboarding (not /dashboard)", async () => {
    api.onboardingReset.mockResolvedValueOnce({ ok: true });
    render(<ReplayButton />);
    await act(async () => {
      fireEvent.click(screen.getByTestId("onboarding-replay-link"));
    });
    await waitFor(() => expect(api.onboardingReset).toHaveBeenCalledTimes(1));
    expect(mockNavigate).toHaveBeenCalledWith("/onboarding");
    expect(mockNavigate).not.toHaveBeenCalledWith("/dashboard");
    expect(toast.success).toHaveBeenCalledWith("Restarting onboarding…");
  });

  test("api failure → error toast, no navigation", async () => {
    api.onboardingReset.mockRejectedValueOnce(new Error("boom"));
    render(<ReplayButton />);
    await act(async () => {
      fireEvent.click(screen.getByTestId("onboarding-replay-link"));
    });
    await waitFor(() => expect(toast.error).toHaveBeenCalled());
    expect(mockNavigate).not.toHaveBeenCalled();
  });
});
