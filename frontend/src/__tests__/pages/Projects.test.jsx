/** Phase 7.2 — Projects.jsx loading + error state tests.
 *
 * NB: react-router-dom v7 ships as pure ESM; Jest 27 (current Greenlight
 * config) doesn't transform it by default. Rather than monkey-patching
 * jest config, we mock the few hooks we actually use. The behaviour we
 * care about is Projects.jsx-internal — not router-routing.
 */
import React from "react";
import { render, screen, fireEvent, waitFor, act } from "@testing-library/react";

// ── Router mock — minimal in-memory URLSearchParams substitute. ────────
// Jest only allows out-of-scope vars in a mock factory if prefixed `mock`.
let mockSearch = "";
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
      useSearchParams: () => {
        // Re-renderable search-params: state inside the hook, no
        // route navigation. Tests mutate `mockSearch` to set the
        // initial value, then setParams updates the React state.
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

// API + auxiliary mocks.
jest.mock("../../lib/api", () => ({
  api: {
    listProjects: jest.fn(),
    deleteProject: jest.fn(),
    createProject: jest.fn(),
    request: jest.fn().mockResolvedValue([]),
  },
}));
jest.mock("../../lib/events", () => ({ emit: jest.fn() }));
jest.mock("sonner", () => ({ toast: { error: jest.fn(), success: jest.fn() } }));

import { api } from "../../lib/api";
import Projects from "../../pages/Projects";

function renderProjects(initialSearch = "") {
  mockSearch = initialSearch.replace(/^\?/, "");
  return render(<Projects />);
}

describe("Projects page — Phase 7.2 states", () => {
  beforeEach(() => {
    api.listProjects.mockReset();
    api.request.mockResolvedValue([]);
    mockSearch = "";
  });

  it("renders skeleton cards while the request is in flight", async () => {
    api.listProjects.mockImplementation(() => new Promise(() => {}));
    renderProjects();
    const skeletons = await screen.findAllByTestId("project-skeleton");
    expect(skeletons.length).toBeGreaterThanOrEqual(4);
  });

  it("renders the retry panel on a 500 response and refires on click", async () => {
    const err = Object.assign(new Error("boom"), {
      response: { status: 500, data: { detail: "kaboom" } },
    });
    api.listProjects.mockRejectedValueOnce(err).mockResolvedValueOnce([]);
    renderProjects();

    const retry = await screen.findByTestId("error-retry");
    expect(retry).toBeInTheDocument();
    // Critical: NOT the false-empty state.
    expect(screen.queryByTestId("no-projects-empty")).not.toBeInTheDocument();

    await act(async () => {
      fireEvent.click(retry);
    });
    await waitFor(() => expect(api.listProjects).toHaveBeenCalledTimes(2));
  });

  it("filters the grid by name when the user types in the search input", async () => {
    api.listProjects.mockResolvedValue([
      { id: "proj_a", name: "Alpha", url: "https://a.test", case_count: 1, last_execution: null },
      { id: "proj_b", name: "Beta", url: "https://b.test", case_count: 2, last_execution: null },
      { id: "proj_c", name: "Charlie", url: "https://c.test", case_count: 3, last_execution: null },
    ]);
    renderProjects();
    const cards = await screen.findAllByTestId("project-card");
    expect(cards).toHaveLength(3);

    const search = await screen.findByTestId("projects-search-input");
    await act(async () => {
      fireEvent.change(search, { target: { value: "bet" } });
    });
    await waitFor(() => {
      expect(screen.queryAllByTestId("project-card")).toHaveLength(1);
    });
    expect(screen.getByTestId("projects-count-label").textContent).toMatch(/1 of 3/);
  });

  it("renders the genuine empty state when the backend returns []", async () => {
    api.listProjects.mockResolvedValue([]);
    renderProjects();
    expect(await screen.findByTestId("no-projects-empty")).toBeInTheDocument();
  });

  it("renders a 'no matches' message when the filter eliminates everything", async () => {
    api.listProjects.mockResolvedValue([
      { id: "proj_a", name: "Alpha", url: "https://a.test", case_count: 1, last_execution: null },
    ]);
    renderProjects();
    const search = await screen.findByTestId("projects-search-input");
    await act(async () => {
      fireEvent.change(search, { target: { value: "no-such-thing" } });
    });
    expect(await screen.findByTestId("projects-no-match")).toBeInTheDocument();
    expect(screen.queryByTestId("no-projects-empty")).not.toBeInTheDocument();
  });

  it("honors ?q= URL state on first load", async () => {
    api.listProjects.mockResolvedValue([
      { id: "proj_a", name: "Alpha", url: "https://a.test", case_count: 1, last_execution: null },
      { id: "proj_b", name: "Beta",  url: "https://b.test", case_count: 2, last_execution: null },
    ]);
    renderProjects("?q=alph");
    await waitFor(() => {
      expect(screen.queryAllByTestId("project-card")).toHaveLength(1);
    });
    expect(screen.getByTestId("projects-search-input")).toHaveValue("alph");
  });

  it("maps create-project credentials to executable auth fields", async () => {
    api.listProjects.mockResolvedValue([]);
    api.createProject.mockResolvedValue({ id: "proj_new" });
    renderProjects();

    fireEvent.click(await screen.findByTestId("empty-create-project-btn"));
    fireEvent.change(await screen.findByTestId("project-name-input"), {
      target: { value: "Auth app" },
    });
    fireEvent.change(screen.getByTestId("project-url-input"), {
      target: { value: "https://auth.test" },
    });
    fireEvent.change(screen.getByTestId("project-auth-input"), {
      target: { value: "qa@example.com" },
    });
    fireEvent.change(screen.getByTestId("project-auth-password-input"), {
      target: { value: "secret" },
    });
    fireEvent.click(screen.getByTestId("submit-project-btn"));

    await waitFor(() => {
      expect(api.createProject).toHaveBeenCalledWith(
        expect.objectContaining({
          auth_type: "form",
          auth_username: "qa@example.com",
          auth_password: "secret",
        }),
      );
    });
  });
});
