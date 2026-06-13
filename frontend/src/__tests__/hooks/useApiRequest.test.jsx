/**
 * Phase 7.3 — `useApiRequest` hook acceptance tests.
 *
 * Sanity-checks the state machine that's now powering /projects,
 * /dashboard, and (next phase) /projects/:id. Three angles:
 *
 *   1. Happy path: fetcher resolves → `loading: false`, data set.
 *   2. Error path: fetcher rejects → `error: { status, message }`,
 *      data falls back to `initialData`.
 *   3. Retry: calling `retry()` re-fires the fetcher.
 *
 * The hook is React-only (no axios import), so we don't need to mock
 * any HTTP layer here.
 */
import React from "react";
import { render, screen, act, waitFor, fireEvent } from "@testing-library/react";
import useApiRequest from "../../hooks/useApiRequest";

function Probe({ fetcher, opts }) {
  const { data, loading, error, retry } = useApiRequest(fetcher, opts);
  return (
    <div>
      <div data-testid="loading">{loading ? "yes" : "no"}</div>
      <div data-testid="error">{error ? `${error.status}|${error.message}` : "none"}</div>
      <div data-testid="data">{data === null ? "null" : JSON.stringify(data)}</div>
      <button data-testid="retry-btn" onClick={retry}>retry</button>
    </div>
  );
}

describe("useApiRequest", () => {
  test("resolves: loading flips to false and data is exposed", async () => {
    const fetcher = jest.fn().mockResolvedValue([{ id: "p1" }, { id: "p2" }]);
    render(<Probe fetcher={fetcher} opts={{ initialData: [] }} />);

    expect(screen.getByTestId("loading").textContent).toBe("yes");
    await waitFor(() =>
      expect(screen.getByTestId("loading").textContent).toBe("no"),
    );
    expect(screen.getByTestId("data").textContent).toBe(
      JSON.stringify([{ id: "p1" }, { id: "p2" }]),
    );
    expect(screen.getByTestId("error").textContent).toBe("none");
    expect(fetcher).toHaveBeenCalledTimes(1);
  });

  test("rejects: error is normalized, data falls back to initialData", async () => {
    const fetcher = jest.fn().mockRejectedValue({
      response: { status: 500, data: { detail: "boom" } },
    });
    render(<Probe fetcher={fetcher} opts={{ initialData: [] }} />);

    await waitFor(() =>
      expect(screen.getByTestId("loading").textContent).toBe("no"),
    );
    expect(screen.getByTestId("error").textContent).toBe("500|boom");
    expect(screen.getByTestId("data").textContent).toBe("[]");
  });

  test("retry: re-fires the fetcher and clears error on success", async () => {
    let callCount = 0;
    const fetcher = jest.fn().mockImplementation(() => {
      callCount += 1;
      if (callCount === 1) {
        return Promise.reject({ response: { status: 503, data: { detail: "down" } } });
      }
      return Promise.resolve({ ok: true });
    });
    render(<Probe fetcher={fetcher} opts={{ initialData: null }} />);

    await waitFor(() =>
      expect(screen.getByTestId("error").textContent).toBe("503|down"),
    );

    await act(async () => {
      fireEvent.click(screen.getByTestId("retry-btn"));
    });
    await waitFor(() =>
      expect(screen.getByTestId("error").textContent).toBe("none"),
    );
    expect(screen.getByTestId("data").textContent).toBe('{"ok":true}');
    expect(fetcher).toHaveBeenCalledTimes(2);
  });

  test("scrubs bearer tokens from error messages", async () => {
    const fetcher = jest.fn().mockRejectedValue({
      response: { status: 401, data: { detail: "Bearer abc.def.ghi expired" } },
    });
    render(<Probe fetcher={fetcher} opts={{ initialData: null }} />);
    await waitFor(() =>
      expect(screen.getByTestId("error").textContent).toContain("Bearer <redacted>"),
    );
    expect(screen.getByTestId("error").textContent).not.toContain("abc.def.ghi");
  });

  test("re-fetches when deps change", async () => {
    const fetcher = jest.fn().mockResolvedValue("ok");
    const { rerender } = render(<Probe fetcher={fetcher} opts={{ deps: ["a"] }} />);
    await waitFor(() => expect(fetcher).toHaveBeenCalledTimes(1));

    rerender(<Probe fetcher={fetcher} opts={{ deps: ["b"] }} />);
    await waitFor(() => expect(fetcher).toHaveBeenCalledTimes(2));
  });
});
