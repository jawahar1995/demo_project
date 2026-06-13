/**
 * Chunk C1 — ResumeOnboardingBanner.
 *
 * Pins: the banner renders only when status="in_progress", deep-
 * links to the wizard at the saved step, and hides on the wizard
 * route itself.
 */
import React from "react";
import { render, screen, waitFor, act, fireEvent } from "@testing-library/react";

let mockPathname = "/dashboard";
const mockNavigate = jest.fn();
jest.mock(
  "react-router-dom",
  () => ({
    useNavigate: () => mockNavigate,
    useLocation: () => ({ pathname: mockPathname, search: "", hash: "" }),
    // The banner renders a <Link> to the demo stub; without this the
    // mock returned undefined for it and every render-path test blew
    // up with "Element type is invalid".
    Link: ({ to, children, ...rest }) =>
      require("react").createElement(
        "a",
        { href: typeof to === "string" ? to : "#", ...rest },
        children,
      ),
  }),
  { virtual: true },
);

jest.mock("../../lib/api", () => ({
  api: {
    getOnboardingState: jest.fn(),
  },
}));

import { api } from "../../lib/api";
import ResumeOnboardingBanner from "../../components/ResumeOnboardingBanner";

describe("ResumeOnboardingBanner", () => {
  beforeEach(() => {
    jest.clearAllMocks();
    mockPathname = "/dashboard";
    sessionStorage.clear();
  });

  test("renders banner with saved step when status=in_progress", async () => {
    api.getOnboardingState.mockResolvedValueOnce({
      step: 3,
      status: "in_progress",
    });
    await act(async () => {
      render(<ResumeOnboardingBanner />);
    });
    await waitFor(() =>
      expect(screen.getByTestId("resume-onboarding-banner")).toBeInTheDocument(),
    );
    expect(screen.getByTestId("resume-onboarding-banner")).toHaveTextContent(
      /Step 3 of 4/,
    );
  });

  test("hides when status is null", async () => {
    api.getOnboardingState.mockResolvedValueOnce({ step: 0, status: null });
    await act(async () => {
      render(<ResumeOnboardingBanner />);
    });
    await waitFor(() => expect(api.getOnboardingState).toHaveBeenCalled());
    expect(screen.queryByTestId("resume-onboarding-banner")).toBeNull();
  });

  test("hides on /onboarding route without calling the API", async () => {
    mockPathname = "/onboarding";
    await act(async () => {
      render(<ResumeOnboardingBanner />);
    });
    expect(api.getOnboardingState).not.toHaveBeenCalled();
    expect(screen.queryByTestId("resume-onboarding-banner")).toBeNull();
  });

  test("Resume CTA navigates to /onboarding with the saved step", async () => {
    api.getOnboardingState.mockResolvedValueOnce({
      step: 2,
      status: "in_progress",
    });
    await act(async () => {
      render(<ResumeOnboardingBanner />);
    });
    const cta = await screen.findByTestId("resume-onboarding-cta");
    await act(async () => {
      fireEvent.click(cta);
    });
    expect(mockNavigate).toHaveBeenCalledWith("/onboarding?resume=2");
  });

  test("Dismiss hides the banner for the session", async () => {
    api.getOnboardingState.mockResolvedValueOnce({
      step: 2,
      status: "in_progress",
    });
    await act(async () => {
      render(<ResumeOnboardingBanner />);
    });
    const dismiss = await screen.findByTestId("resume-onboarding-dismiss");
    await act(async () => {
      fireEvent.click(dismiss);
    });
    await waitFor(() =>
      expect(screen.queryByTestId("resume-onboarding-banner")).toBeNull(),
    );
    expect(sessionStorage.getItem("greenlight.resume_onboarding_dismissed")).toBe("1");
  });
});
