import { z } from "zod";

export const loginSchema = z.object({
  email: z.string().min(1, "Email is required").email("Enter a valid email"),
  password: z.string().min(6, "Password must be at least 6 characters"),
});

export const registerSchema = loginSchema.extend({
  name: z.string().min(1, "Name is required").max(128, "Name is too long"),
});

export const projectSchema = z.object({
  name: z.string().min(1, "Project name is required"),
  url: z
    .string()
    .url("Must be a valid URL starting with http:// or https://")
    .or(z.literal("")),
  description: z.string().max(500, "Description too long").optional(),
});

export const settingsSchema = z.object({
  openrouter_key: z.string().optional(),
  model: z.string().optional(),
});
