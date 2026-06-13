import { render, screen, fireEvent, act } from "@testing-library/react";
import ThemeToggle from "../../components/ThemeToggle";

describe("ThemeToggle", () => {
  beforeEach(() => {
    localStorage.clear();
    document.documentElement.classList.remove("dark");
  });

  it("renders without crashing", () => {
    render(<ThemeToggle />);
    expect(screen.getByTestId("theme-toggle")).toBeInTheDocument();
  });

  it("toggles dark class on click", () => {
    render(<ThemeToggle />);
    act(() => {
      fireEvent.click(screen.getByTestId("theme-toggle"));
    });
    expect(document.documentElement.classList.contains("dark")).toBe(true);

    act(() => {
      fireEvent.click(screen.getByTestId("theme-toggle"));
    });
    expect(document.documentElement.classList.contains("dark")).toBe(false);
  });

  it("persists preference to localStorage", () => {
    render(<ThemeToggle />);
    act(() => {
      fireEvent.click(screen.getByTestId("theme-toggle"));
    });
    expect(localStorage.getItem("theme")).toBe("dark");
  });
});
