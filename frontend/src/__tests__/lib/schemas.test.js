import { loginSchema, registerSchema, projectSchema } from "../../lib/schemas";

describe("loginSchema", () => {
  it("passes valid input", () => {
    const result = loginSchema.safeParse({
      email: "user@example.com",
      password: "secret123",
    });
    expect(result.success).toBe(true);
  });

  it("rejects empty email", () => {
    const result = loginSchema.safeParse({ email: "", password: "secret" });
    expect(result.success).toBe(false);
    expect(result.error.issues[0].path).toContain("email");
  });

  it("rejects invalid email", () => {
    const result = loginSchema.safeParse({
      email: "not-an-email",
      password: "secret123",
    });
    expect(result.success).toBe(false);
  });

  it("rejects short password", () => {
    const result = loginSchema.safeParse({
      email: "a@b.com",
      password: "12345",
    });
    expect(result.success).toBe(false);
    expect(result.error.issues[0].path).toContain("password");
  });
});

describe("registerSchema", () => {
  it("rejects empty name", () => {
    const result = registerSchema.safeParse({
      email: "user@example.com",
      password: "secret123",
      name: "",
    });
    expect(result.success).toBe(false);
    expect(result.error.issues[0].path).toContain("name");
  });

  it("passes valid registration", () => {
    const result = registerSchema.safeParse({
      email: "user@example.com",
      password: "secret123",
      name: "Jane Doe",
    });
    expect(result.success).toBe(true);
  });
});

describe("projectSchema", () => {
  it("passes valid project", () => {
    const result = projectSchema.safeParse({
      name: "My Project",
      url: "https://example.com",
      description: "A test project",
    });
    expect(result.success).toBe(true);
  });

  it("rejects missing name", () => {
    const result = projectSchema.safeParse({ name: "", url: "https://a.com" });
    expect(result.success).toBe(false);
  });

  it("rejects invalid URL", () => {
    const result = projectSchema.safeParse({
      name: "Test",
      url: "not-a-url",
    });
    expect(result.success).toBe(false);
  });

  it("allows empty URL", () => {
    const result = projectSchema.safeParse({ name: "Test", url: "" });
    expect(result.success).toBe(true);
  });
});
