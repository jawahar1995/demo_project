/**
 * Phase 9.2 — OrgSwitcher + CreateOrgModal + AcceptInvite UI tests.
 *
 * Uses an inline mock of `../../lib/api` so we don't need a running
 * backend. Covers the contract surface the user-facing flows depend
 * on, not the styling.
 */
import { render, screen, fireEvent, act, waitFor } from "@testing-library/react";

// react-router-dom v7 is ESM; mock the surface AcceptInvite + OrgSwitcher need
let mockSearch = "token=tk_demo";
let mockNavigateCalls = [];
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
      MemoryRouter: ({ children }) => React.createElement(React.Fragment, null, children),
      useSearchParams: () => {
        const params = new URLSearchParams(mockSearch);
        return [params, () => {}];
      },
      useNavigate: () => (to) => mockNavigateCalls.push(to),
    };
  },
  { virtual: true },
);

// ---- shared api mock ------------------------------------------------
jest.mock("../../lib/api", () => {
  const fns = {
    listMyOrgs: jest.fn(),
    setActiveOrg: jest.fn(),
    createOrg: jest.fn(),
    checkOrgName: jest.fn().mockResolvedValue({
      available: true,
      suggested_slug: "default-slug",
      existing_count: 0,
    }),
    deleteOrg: jest.fn(),
    leaveOrg: jest.fn(),
    listOrgMembers: jest.fn(),
    updateOrgMember: jest.fn(),
    removeOrgMember: jest.fn(),
    listOrgInvites: jest.fn(),
    createOrgInvite: jest.fn(),
    revokeOrgInvite: jest.fn(),
    getInviteByToken: jest.fn(),
    acceptInvite: jest.fn(),
    listMyPendingInvites: jest.fn().mockResolvedValue([]),
  };
  return { api: fns, default: { api: fns } };
});

jest.mock("../../lib/AuthContext", () => ({
  useAuth: () => ({
    isAuthed: true,
    user: { id: "u_test", email: "alice@example.com" },
    loading: false,
  }),
}));

jest.mock("../../lib/analytics", () => ({ track: jest.fn() }));

jest.mock("sonner", () => ({
  toast: { success: jest.fn(), error: jest.fn() },
}));

import { api } from "../../lib/api";
import { OrgProvider } from "../../lib/OrgContext";
import OrgSwitcher from "../../components/OrgSwitcher";
import CreateOrgModal from "../../components/CreateOrgModal";
import AcceptInvite from "../../pages/AcceptInvite";

const TWO_ORGS = [
  { org_id: "org_personal", name: "Personal — alice", role: "owner", kind: "personal" },
  { org_id: "org_acme",     name: "Acme",             role: "editor", kind: "org" },
];

const Wrapped = ({ children }) => (
  <OrgProvider>{children}</OrgProvider>
);

describe("Phase 9.2 — OrgSwitcher", () => {
  beforeEach(() => {
    jest.clearAllMocks();
    api.listMyOrgs.mockResolvedValue(TWO_ORGS);
    api.listMyPendingInvites.mockResolvedValue([]);
  });

  it("renders the trigger with the active org's name", async () => {
    render(<Wrapped><OrgSwitcher /></Wrapped>);
    const trigger = await screen.findByTestId("org-switcher-trigger");
    expect(trigger).toBeInTheDocument();
    // Default active: first owner org → "Personal — alice"
    expect(await screen.findByTestId("org-switcher-current")).toHaveTextContent(/Personal/);
  });

  it("fetches the user's orgs on mount", async () => {
    render(<Wrapped><OrgSwitcher /></Wrapped>);
    await waitFor(() => expect(api.listMyOrgs).toHaveBeenCalled());
  });

  it("polls the pending-invite stash and renders nothing when empty", async () => {
    api.listMyPendingInvites.mockResolvedValueOnce([]);
    render(<Wrapped><OrgSwitcher /></Wrapped>);
    await waitFor(() => expect(api.listMyPendingInvites).toHaveBeenCalled());
    expect(screen.queryByTestId("org-switcher-pending-invites")).toBeNull();
  });
});

describe("Phase 9.2 — CreateOrgModal", () => {
  beforeEach(() => {
    jest.clearAllMocks();
    api.listMyOrgs.mockResolvedValue(TWO_ORGS);
    api.checkOrgName.mockResolvedValue({
      available: true,
      suggested_slug: "acme-engineering",
      existing_count: 0,
    });
  });

  it("disables submit when name is empty", async () => {
    render(<Wrapped><CreateOrgModal open onClose={() => {}} /></Wrapped>);
    const submit = await screen.findByTestId("create-org-submit");
    expect(submit).toBeDisabled();
  });

  it("calls createOrg with trimmed name on submit", async () => {
    api.createOrg.mockResolvedValue({ id: "org_new", name: "New", slug: "new", kind: "org", role: "owner" });
    api.setActiveOrg.mockResolvedValue({ ok: true });
    render(<Wrapped><CreateOrgModal open onClose={() => {}} /></Wrapped>);
    const nameInput = await screen.findByTestId("create-org-name");
    act(() => fireEvent.change(nameInput, { target: { value: "  Acme Engineering  " } }));
    // Wait through the debounced check so submit is enabled.
    await waitFor(() => expect(api.checkOrgName).toHaveBeenCalled(), { timeout: 1000 });
    const submit = await screen.findByTestId("create-org-submit");
    await waitFor(() => expect(submit).not.toBeDisabled());
    await act(async () => {
      fireEvent.click(submit);
    });
    await waitFor(() =>
      expect(api.createOrg).toHaveBeenCalledWith({ name: "Acme Engineering" }),
    );
  });

  // Chunk C1 — duplicate-name warning.
  it("shows duplicate warning + disables submit when name is taken", async () => {
    api.checkOrgName.mockResolvedValueOnce({
      available: false,
      suggested_slug: "acme-2",
      existing_count: 1,
    });
    render(<Wrapped><CreateOrgModal open onClose={() => {}} /></Wrapped>);
    const nameInput = await screen.findByTestId("create-org-name");
    act(() => fireEvent.change(nameInput, { target: { value: "Acme" } }));
    const warning = await screen.findByTestId(
      "create-org-duplicate-warning",
      {},
      { timeout: 1500 },
    );
    expect(warning).toHaveTextContent(/already have an org/i);
    const submit = await screen.findByTestId("create-org-submit");
    expect(submit).toBeDisabled();
  });

  it("renders the suggested slug preview", async () => {
    api.checkOrgName.mockResolvedValueOnce({
      available: true,
      suggested_slug: "acme-engineering-99",
      existing_count: 0,
    });
    render(<Wrapped><CreateOrgModal open onClose={() => {}} /></Wrapped>);
    const nameInput = await screen.findByTestId("create-org-name");
    act(() => fireEvent.change(nameInput, { target: { value: "Acme Engineering" } }));
    const preview = await screen.findByTestId(
      "create-org-slug-preview",
      {},
      { timeout: 1500 },
    );
    expect(preview).toHaveTextContent(/acme-engineering-99/);
  });
});

describe("Phase 9.2 — AcceptInvite page", () => {
  beforeEach(() => {
    jest.clearAllMocks();
    api.listMyOrgs.mockResolvedValue(TWO_ORGS);
    mockSearch = "token=tk_demo";
  });

  it("shows the org name + role pulled from the invite token", async () => {
    api.getInviteByToken.mockResolvedValue({
      email: "alice@example.com",
      org_name: "Acme",
      role: "editor",
      invited_by_email: "owner@acme.test",
      status: "pending",
    });
    render(
      <Wrapped>
        <AcceptInvite />
      </Wrapped>,
    );
    expect(await screen.findByTestId("accept-invite-page")).toBeInTheDocument();
    expect(await screen.findByTestId("accept-invite-button")).toBeInTheDocument();
    // Org name appears
    expect(screen.getByText(/Acme/)).toBeInTheDocument();
  });

  it("renders error when invite has been revoked", async () => {
    mockSearch = "token=tk_revoked";
    api.getInviteByToken.mockResolvedValue({
      email: "alice@example.com",
      org_name: "Acme",
      role: "editor",
      status: "revoked",
    });
    render(
      <Wrapped>
        <AcceptInvite />
      </Wrapped>,
    );
    expect(await screen.findByTestId("accept-invite-error")).toBeInTheDocument();
  });

  it("renders error when invite lookup fails (404)", async () => {
    mockSearch = "token=bogus";
    api.getInviteByToken.mockRejectedValue({
      response: { status: 404, data: { detail: "Invite not found" } },
      message: "Invite not found",
    });
    render(
      <Wrapped>
        <AcceptInvite />
      </Wrapped>,
    );
    expect(await screen.findByTestId("accept-invite-error")).toBeInTheDocument();
  });
});
