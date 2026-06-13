import {
  isDemoStubUrl,
  getDemoStubLoginUrl,
  getDemoWizardPath,
  DEMO_STUB_CREDENTIALS,
} from "../../lib/demo";

describe("demo helpers", () => {
  test("isDemoStubUrl detects stub paths", () => {
    expect(isDemoStubUrl("http://localhost:3000/demo-stub/login.html")).toBe(true);
    expect(isDemoStubUrl("https://example.com/app")).toBe(false);
  });

  test("getDemoWizardPath", () => {
    expect(getDemoWizardPath()).toBe("/onboarding?demo=1");
  });

  test("credentials are stable", () => {
    expect(DEMO_STUB_CREDENTIALS.username).toBe("demo");
    expect(DEMO_STUB_CREDENTIALS.password).toBe("demo-secret");
  });

  test("getDemoStubLoginUrl relative when no window", () => {
    expect(getDemoStubLoginUrl()).toContain("/demo-stub/login.html");
  });
});