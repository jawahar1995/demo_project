import React from "react";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";

const mockNavigate = jest.fn();
const mockLogin = jest.fn();
const mockRegister = jest.fn();

jest.mock("react-router-dom", () => {
    const React = require("react");
    return {
        Link: ({ to, children, ...rest }) =>
            React.createElement("a", { href: typeof to === "string" ? to : "#", ...rest }, children),
        useNavigate: () => mockNavigate,
        useLocation: () => ({ state: null }),
        useSearchParams: () => [new URLSearchParams(""), jest.fn()],
    };
}, { virtual: true });

jest.mock("../../lib/AuthContext", () => ({
    useAuth: () => ({ login: mockLogin, register: mockRegister }),
}));

jest.mock("../../lib/api", () => ({
    api: {
        authSsoProviders: jest.fn().mockResolvedValue({
            google: { configured: false },
            github: { configured: false },
        }),
    },
}));

jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
jest.mock("@hookform/resolvers/zod", () => ({
    zodResolver: () => async (values) => ({ values, errors: {} }),
}));
jest.mock("../../lib/schemas", () => ({
    loginSchema: {},
    registerSchema: {},
}));

import Login from "../../pages/Login";

describe("Login", () => {
    beforeEach(() => {
        jest.clearAllMocks();
    });

    test("renders blocked login errors inline", async () => {
        mockLogin.mockRejectedValueOnce({
            response: { data: { detail: "Confirm your email before signing in." } },
        });

        render(<Login />);
        fireEvent.change(screen.getByTestId("login-email"), {
            target: { value: "unverified@example.com" },
        });
        fireEvent.change(screen.getByTestId("login-password"), {
            target: { value: "password123" },
        });
        fireEvent.click(screen.getByTestId("login-submit"));

        await waitFor(() =>
            expect(screen.getByTestId("login-submit-error")).toHaveTextContent(
                "Confirm your email before signing in.",
            ),
        );
    });

    test("does not surface provider message as delivery error after successful signup email", async () => {
        mockRegister.mockResolvedValueOnce({
            email_verification: { sent: true, message: "resend_id_123" },
        });

        render(<Login />);
        fireEvent.click(screen.getByTestId("go-register"));
        fireEvent.change(screen.getByTestId("login-name"), {
            target: { value: "New User" },
        });
        fireEvent.change(screen.getByTestId("login-email"), {
            target: { value: "new@example.com" },
        });
        fireEvent.change(screen.getByTestId("login-password"), {
            target: { value: "password123" },
        });
        fireEvent.click(screen.getByTestId("login-submit"));

        await waitFor(() => expect(mockNavigate).toHaveBeenCalled());
        const target = mockNavigate.mock.calls[0][0];
        expect(target).toContain("/verify-email?");
        expect(target).toContain("sent=1");
        expect(target).toContain("delivery_error=");
        expect(decodeURIComponent(target)).not.toContain("resend_id_123");
    });
});