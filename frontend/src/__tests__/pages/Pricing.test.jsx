import React from "react";
import { render, screen, waitFor } from "@testing-library/react";

jest.mock(
  "react-router-dom",
  () => {
    const React = require("react");
    return {
      Link: ({ to, children, ...rest }) =>
        React.createElement("a", { href: typeof to === "string" ? to : "#", ...rest }, children),
      useSearchParams: () => [new URLSearchParams(""), jest.fn()],
    };
  },
  { virtual: true },
);

jest.mock("../../components/MarketingChrome", () => ({
  MarketingTopNav: () => <nav data-testid="marketing-top-nav" />,
  MarketingFooter: () => <footer data-testid="marketing-footer" />,
}));
jest.mock("../../components/BillingQuantityPicker", () => () => <div data-testid="billing-quantity-picker" />);
jest.mock("../../lib/AuthContext", () => ({
  useAuth: () => ({
    isAuthed: false,
    loading: false,
    refreshSession: jest.fn(),
  }),
}));
jest.mock("../../lib/analytics", () => ({ track: jest.fn() }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn(), message: jest.fn() } }));
jest.mock("../../lib/api", () => ({
  api: {
    getBillingConfig: jest.fn(),
    createBillingCheckoutSession: jest.fn(),
    joinWaitlist: jest.fn(),
  },
}));

import { api } from "../../lib/api";
import Pricing from "../../pages/Pricing";

describe("Pricing page", () => {
  beforeEach(() => {
    jest.clearAllMocks();
  });

  it("shows the free self-host plan as a first-class option", async () => {
    api.getBillingConfig.mockResolvedValue({ enabled: false });
    render(<Pricing />);

    expect(await screen.findByTestId("pricing-free-card")).toBeInTheDocument();
    expect(screen.getByText("Free self-host")).toBeInTheDocument();
    expect(screen.getByText("$0")).toBeInTheDocument();
    expect(screen.getByTestId("pricing-faq")).toBeInTheDocument();
  });

  it("does not show a stale hardcoded PRO price when config fails", async () => {
    api.getBillingConfig.mockRejectedValue(new Error("network down"));
    render(<Pricing />);

    expect(await screen.findByText("Price unavailable")).toBeInTheDocument();
    expect(screen.getByText("Pricing config could not be loaded. Try again before subscribing.")).toBeInTheDocument();
    expect(screen.queryByText(/A\$399/)).not.toBeInTheDocument();
  });

  it("uses live billing config when available", async () => {
    api.getBillingConfig.mockResolvedValue({
      enabled: true,
      price_label: "Greenlight PRO",
      unit_price_label: "$29 / seat / month",
    });
    render(<Pricing />);

    expect(await screen.findByText("$29 / seat / month")).toBeInTheDocument();
    await waitFor(() => expect(api.getBillingConfig).toHaveBeenCalledTimes(1));
  });
});
