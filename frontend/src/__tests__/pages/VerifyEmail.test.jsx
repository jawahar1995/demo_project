import React from "react";
import { render, screen, waitFor } from "@testing-library/react";

const mockAuthVerifyEmail = jest.fn();
const mockRefreshSession = jest.fn();
let mockSearch = "token=verify_token_123";

jest.mock("react-router-dom", () => {
  const React = require("react");
  return {
    Link: ({ to, children, ...rest }) =>
      React.createElement("a", { href: typeof to === "string" ? to : "#", ...rest }, children),
    useSearchParams: () => [new URLSearchParams(mockSearch), jest.fn()],
  };
}, { virtual: true });

jest.mock("../../lib/api", () => ({
  api: {
    authVerifyEmail: (...args) => mockAuthVerifyEmail(...args),
    authResendVerification: jest.fn(),
  },
}));

jest.mock("../../lib/AuthContext", () => ({
  useAuth: () => ({ user: null, refreshSession: mockRefreshSession }),
}));

jest.mock("../../components/Brand", () => ({
  GreenlightWordmark: () => <div>Greenlight</div>,
}));

jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));

import VerifyEmail from "../../pages/VerifyEmail";

describe("VerifyEmail", () => {
  beforeEach(() => {
    mockSearch = "token=verify_token_123";
    jest.clearAllMocks();
  });

  test("verifies token from frontend email link", async () => {
    mockAuthVerifyEmail.mockResolvedValueOnce({ ok: true });

    render(<VerifyEmail />);

    expect(screen.getByText("Confirming email")).toBeInTheDocument();
    await waitFor(() =>
      expect(mockAuthVerifyEmail).toHaveBeenCalledWith("verify_token_123"),
    );
    await waitFor(() =>
      expect(screen.getByText("Email confirmed")).toBeInTheDocument(),
    );
    expect(mockRefreshSession).toHaveBeenCalled();
  });
});
