import React from "react";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";

let mockIsAdmin = false;

jest.mock("../../lib/AuthContext", () => ({
  useAuth: () => ({ isAdmin: mockIsAdmin }),
}));

jest.mock("../../lib/api", () => ({
  api: {
    listApiTokens: jest.fn(),
    createApiToken: jest.fn(),
    revokeApiToken: jest.fn(),
  },
}));

jest.mock("sonner", () => ({
  toast: { success: jest.fn(), error: jest.fn() },
}));

import { api } from "../../lib/api";
import { toast } from "sonner";
import ApiTokensManager from "../../components/ApiTokensManager";

describe("ApiTokensManager", () => {
  beforeEach(() => {
    mockIsAdmin = false;
    jest.clearAllMocks();
    api.listApiTokens.mockResolvedValue([]);
  });

  it("hides the admin scope for non-admin users", async () => {
    render(<ApiTokensManager />);
    fireEvent.click(await screen.findByTestId("create-api-token-btn"));

    expect(screen.getByText("read")).toBeInTheDocument();
    expect(screen.getByText("write")).toBeInTheDocument();
    expect(screen.queryByText("admin")).not.toBeInTheDocument();
  });

  it("shows backend token creation errors", async () => {
    api.createApiToken.mockRejectedValue({
      response: { data: { detail: "Missing or invalid CSRF token" } },
    });
    render(<ApiTokensManager />);
    fireEvent.click(await screen.findByTestId("create-api-token-btn"));
    fireEvent.change(screen.getByTestId("api-token-name"), {
      target: { value: "ci" },
    });
    fireEvent.click(screen.getByText("Create token"));

    await waitFor(() => {
      expect(toast.error).toHaveBeenCalledWith("Missing or invalid CSRF token");
    });
  });
});
