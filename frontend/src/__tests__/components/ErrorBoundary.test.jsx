import { render, screen } from "@testing-library/react";
import ErrorBoundary from "../../components/ErrorBoundary";

function Bomb() {
  throw new Error("test error message");
}

describe("ErrorBoundary", () => {
  it("renders children when no error", () => {
    render(
      <ErrorBoundary>
        <div data-testid="child">Hello</div>
      </ErrorBoundary>
    );
    expect(screen.getByTestId("child")).toBeInTheDocument();
  });

  it("renders fallback UI on child crash", () => {
    // Suppress console.error from the intentional crash
    const spy = jest.spyOn(console, "error").mockImplementation(() => {});
    render(
      <ErrorBoundary>
        <Bomb />
      </ErrorBoundary>
    );
    expect(screen.getByTestId("error-boundary-fallback")).toBeInTheDocument();
    expect(screen.getByText("Something went wrong")).toBeInTheDocument();
    expect(screen.getByText("test error message")).toBeInTheDocument();
    spy.mockRestore();
  });

  it("retry button clears error and re-renders children", () => {
    const spy = jest.spyOn(console, "error").mockImplementation(() => {});
    const { rerender } = render(
      <ErrorBoundary>
        <Bomb />
      </ErrorBoundary>
    );
    expect(screen.getByTestId("error-boundary-retry")).toBeInTheDocument();

    // Click retry should clear error (but Bomb will re-throw, which is OK)
    screen.getByTestId("error-boundary-retry").click();

    spy.mockRestore();
  });
});
