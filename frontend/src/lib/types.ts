// Shared types for Greenlight data models.
// Incrementally adding types as we TS-migrate the frontend.

export interface GreenlightProject {
  id: string;
  name: string;
  url?: string;
  description?: string;
  auth_type?: string;
  active_plan_id?: string;
  favorite?: boolean;
  created_at?: string;
  updated_at?: string;
}

export interface GreenlightExecution {
  id: string;
  project_id: string;
  plan_id: string;
  status: "passed" | "failed" | "running" | "queued" | "stopped";
  passed: number;
  failed: number;
  skipped: number;
  total_cases: number;
  started_at?: string;
  finished_at?: string;
}

export interface GreenlightPlan {
  id: string;
  project_id: string;
  name: string;
  description?: string;
  modules: any[];
  ai_generated?: boolean;
}

export interface GreenlightUser {
  id: string;
  name?: string;
  email: string;
  role: "admin" | "user" | "editor" | "owner";
}

export interface ApiError {
  response?: {
    data?: {
      detail?: string;
      error?: string;
    };
  };
  message?: string;
}
