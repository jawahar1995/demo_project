jest.mock(
  "react-router-dom",
  () => ({
    useNavigate: () => jest.fn(),
    useSearchParams: () => [new URLSearchParams(""), jest.fn()],
  }),
  { virtual: true },
);

import { visibleGlobalSettingsNav } from "../../pages/Settings";

describe("Settings global navigation", () => {
  it("hides infrastructure options for non-admin users", () => {
    const ids = visibleGlobalSettingsNav(false).map((item) => item.id);
    expect(ids).not.toContain("storage");
    expect(ids).not.toContain("workers");
  });

  it("shows infrastructure options for admin users", () => {
    const ids = visibleGlobalSettingsNav(true).map((item) => item.id);
    expect(ids).toContain("storage");
    expect(ids).toContain("workers");
  });
});
