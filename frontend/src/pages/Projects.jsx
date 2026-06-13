import React, { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../lib/api";
import { emit } from "../lib/events";
import useApiRequest from "../hooks/useApiRequest";
import { Plus, ExternalLink, Trash2, Search, PlayCircle } from "lucide-react";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogFooter,
} from "../components/ui/dialog";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "../components/ui/alert-dialog";
import { Input } from "../components/ui/input";
import { Textarea } from "../components/ui/textarea";
import { Label } from "../components/ui/label";
import { Button } from "../components/ui/button";
import { Skeleton } from "../components/ui/skeleton";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "../components/ui/select";
import QueryErrorBoundary from "../components/QueryErrorBoundary";
import { toast } from "sonner";
import { formatApiErrorDetail } from "../lib/utils";

export default function Projects() {
  // Phase 7.3 — migrated from local useProjectsRequest() to the shared
  // `useApiRequest` hook. Same skeleton / retry / error contract.
  const {
    data: projects,
    loading,
    error,
    retry: refetch,
  } = useApiRequest(() => api.listProjects(), { initialData: [] });
  const status = loading ? "loading" : error ? "error" : "success";
  // Slow-load surface: switch the skeleton subtitle to "Still loading…"
  // after 10 s so users don't think the page is frozen.
  const [slowLoad, setSlowLoad] = useState(false);
  useEffect(() => {
    if (!loading) {
      setSlowLoad(false);
      return undefined;
    }
    const t = setTimeout(() => setSlowLoad(true), 10000);
    return () => clearTimeout(t);
  }, [loading]);

  const [open, setOpen] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState(null);
  const [deleting, setDeleting] = useState(false);
  const [form, setForm] = useState({
    name: "",
    url: "",
    description: "",
    tech_stack: "",
    auth_creds: "",
    auth_login_url: "",
    auth_username: "",
    auth_password: "",
    notes: "",
    template_id: null,
  });
  const [creating, setCreating] = useState(false);
  const [templates, setTemplates] = useState([]);

  // ── Search + sort (UX #3) ──────────────────────────────────────────
  const [searchParams, setSearchParams] = useSearchParams();
  const q = searchParams.get("q") || "";
  const sort = searchParams.get("sort") || "recent";

  // Deep-link the create dialog (command palette "New project" → /projects?new=1)
  useEffect(() => {
    if (searchParams.get("new") === "1") {
      setOpen(true);
      const sp = new URLSearchParams(searchParams);
      sp.delete("new");
      setSearchParams(sp, { replace: true });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [searchParams]);

  const updateQuery = (next) => {
    const sp = new URLSearchParams(searchParams);
    Object.entries(next).forEach(([k, v]) => {
      if (v) sp.set(k, v);
      else sp.delete(k);
    });
    setSearchParams(sp, { replace: true });
  };

  const filtered = useMemo(() => {
    const needle = q.trim().toLowerCase();
    let out = projects;
    if (needle) {
      out = out.filter((p) => (p.name || "").toLowerCase().includes(needle));
    }
    if (sort === "name") {
      out = [...out].sort((a, b) => (a.name || "").localeCompare(b.name || ""));
    } else if (sort === "runs") {
      out = [...out].sort((a, b) => (b.case_count || 0) - (a.case_count || 0));
    }
    // 'recent' = default order from backend (created_at desc)
    return out;
  }, [projects, q, sort]);

  useEffect(() => {
    // Phase H-1 — fetch curated starter templates for the picker.
    api
      .request("GET", "/project-templates")
      .then((d) => setTemplates(d?.templates || d || []))
      .catch(() => setTemplates([]));
  }, []);

  const submit = async (e) => {
    e.preventDefault();
    if (!form.name.trim() || !form.url.trim()) {
      toast.error("Name and URL are required");
      return;
    }
    setCreating(true);
    try {
      const payload = {
        ...form,
        auth_type: form.auth_username.trim() || form.auth_password ? "form" : "none",
        auth_login_url: form.auth_login_url.trim(),
      };
      await api.createProject(payload);
      toast.success("Project created");
      setOpen(false);
      setForm({
        name: "",
        url: "",
        description: "",
        tech_stack: "",
        auth_creds: "",
        auth_login_url: "",
        auth_username: "",
        auth_password: "",
        notes: "",
        template_id: null,
      });
      refetch();
      emit("projects:changed");
    } catch (err) {
      toast.error(formatApiErrorDetail(err.response?.data?.detail) || "Failed to create project");
    } finally {
      setCreating(false);
    }
  };

  const confirmDelete = async () => {
    if (!deleteTarget) return;
    setDeleting(true);
    try {
      await api.deleteProject(deleteTarget.id);
      toast.success(`"${deleteTarget.name}" deleted`);
      setDeleteTarget(null);
      refetch();
      emit("projects:changed");
    } catch (err) {
      toast.error(formatApiErrorDetail(err.response?.data?.detail) || "Delete failed");
    } finally {
      setDeleting(false);
    }
  };

  return (
    <div className="px-4 sm:px-6 lg:px-8 py-6 sm:py-8 max-w-[1400px] mx-auto" data-testid="projects-page">
      <div className="flex items-end justify-between mb-6 flex-wrap gap-3">
        <div>
          <div className="text-[10px] uppercase tracking-[0.25em] text-gray-500 dark:text-gray-400">
            Workspace
          </div>
          <h1 className="font-heading text-3xl sm:text-4xl font-black tracking-tighter mt-1">
            Projects
          </h1>
          <p className="text-sm text-gray-600 dark:text-gray-300 mt-1">
            Each project's URL fuels AI test plan generation, execution & discovery.
          </p>
        </div>
        <Button
          onClick={() => setOpen(true)}
          data-testid="create-project-btn"
          className="bg-emerald-600 hover:bg-emerald-700 rounded-sm"
        >
          <Plus size={16} className="mr-2" />
          New project
        </Button>
      </div>

      {/* Search + sort toolbar — visible always (even on empty/error)
          so users can change their query and re-render without
          re-fetching when the result set is just filtered out. */}
      {status === "success" && projects.length > 0 && (
        <div className="flex items-center gap-3 mb-4 flex-wrap" data-testid="projects-toolbar">
          <div className="relative flex-1 min-w-[200px] max-w-md">
            <Search
              size={14}
              className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-400 pointer-events-none"
            />
            <Input
              value={q}
              onChange={(e) => updateQuery({ q: e.target.value })}
              placeholder="Search projects by name…"
              className="pl-9"
              data-testid="projects-search-input"
            />
          </div>
          <Select value={sort} onValueChange={(v) => updateQuery({ sort: v === "recent" ? null : v })}>
            <SelectTrigger className="w-[160px]" data-testid="projects-sort-select">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="recent" data-testid="projects-sort-recent">Recent</SelectItem>
              <SelectItem value="name" data-testid="projects-sort-name">Name A–Z</SelectItem>
              <SelectItem value="runs" data-testid="projects-sort-runs">Most cases</SelectItem>
            </SelectContent>
          </Select>
          <div
            className="text-xs text-gray-500 dark:text-gray-400 font-mono"
            data-testid="projects-count-label"
          >
            Showing {filtered.length} of {projects.length} projects
          </div>
        </div>
      )}

      <QueryErrorBoundary error={status === "error" ? error : null} onRetry={refetch}>
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {status === "loading" && (
            <>
              {Array.from({ length: 8 }).map((_, i) => (
                <div
                  key={`skel-${i}`}
                  data-testid="project-skeleton"
                  className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 p-5 flex flex-col"
                >
                  <Skeleton className="h-3 w-24 mb-3" />
                  <Skeleton className="h-6 w-3/4 mb-2" />
                  <Skeleton className="h-3 w-1/2 mb-4" />
                  <Skeleton className="h-3 w-full mb-1" />
                  <Skeleton className="h-3 w-5/6 mb-4" />
                  <div className="mt-auto flex items-center justify-between">
                    <Skeleton className="h-3 w-20" />
                    <Skeleton className="h-3 w-14" />
                  </div>
                </div>
              ))}
              {slowLoad && (
                <div
                  className="col-span-full text-center text-xs text-gray-500 font-mono"
                  data-testid="projects-slow-load"
                >
                  Still loading…
                </div>
              )}
            </>
          )}

          {status === "success" &&
            filtered.map((p) => (
              <div
                key={p.id}
                className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 p-5 hover:-translate-y-0.5 hover:shadow-sm hover:border-gray-300 dark:hover:border-gray-600 transition-all flex flex-col"
                data-testid="project-card"
                data-project-id={p.id}
              >
                <div className="flex items-start justify-between mb-2">
                  <div className="text-[10px] uppercase tracking-[0.25em] text-gray-400 dark:text-gray-500 font-mono">
                    {p.id.slice(0, 14)}
                  </div>
                  <button
                    onClick={() => setDeleteTarget(p)}
                    className="text-gray-400 hover:text-red-600"
                    data-testid={`delete-project-${p.id}`}
                    aria-label="Delete"
                  >
                    <Trash2 size={14} />
                  </button>
                </div>
                <Link to={`/projects/${p.id}`} className="block flex-1">
                  <h3 className="font-heading text-xl font-bold tracking-tight">{p.name}</h3>
                  <div className="mt-1 text-xs text-gray-500 dark:text-gray-400 font-mono break-all">
                    {p.url}
                  </div>
                  <p className="mt-3 text-sm text-gray-600 dark:text-gray-300 line-clamp-2">
                    {p.description || "No description"}
                  </p>
                </Link>
                <div className="mt-4 pt-4 border-t border-gray-100 dark:border-gray-700 flex items-center justify-between text-xs text-gray-500 dark:text-gray-400 font-mono">
                  <div>
                    {p.case_count || 0} cases
                    {p.last_execution ? ` · last: ${p.last_execution.status}` : " · no runs"}
                  </div>
                  <Link
                    to={`/projects/${p.id}`}
                    className="text-emerald-600 inline-flex items-center gap-1 hover:underline"
                  >
                    Open <ExternalLink size={12} />
                  </Link>
                </div>
              </div>
            ))}

          {/* Genuine empty — backend returned [] OR filter eliminated all matches. */}
          {status === "success" && projects.length === 0 && (
            <div
              className="col-span-full border border-dashed border-gray-300 dark:border-gray-700 p-12 text-center"
              data-testid="no-projects-empty"
            >
              <div className="text-sm text-gray-500 dark:text-gray-400 font-mono mb-3">
                No projects yet
              </div>
              <div className="flex flex-col sm:flex-row items-center justify-center gap-3">
                <Link
                  to="/onboarding?demo=1"
                  className="inline-flex items-center gap-2 px-4 py-2 bg-emerald-600 text-white text-sm font-medium hover:bg-emerald-700"
                  data-testid="empty-try-demo-btn"
                >
                  <PlayCircle size={16} /> Try the demo app
                </Link>
                <Button
                  onClick={() => setOpen(true)}
                  variant="outline"
                  className="rounded-sm"
                  data-testid="empty-create-project-btn"
                >
                  <Plus size={16} className="mr-2" /> Create your own project
                </Button>
              </div>
            </div>
          )}

          {status === "success" && projects.length > 0 && filtered.length === 0 && (
            <div
              className="col-span-full border border-dashed border-gray-300 dark:border-gray-700 p-8 text-center"
              data-testid="projects-no-match"
            >
              <div className="text-sm text-gray-500 dark:text-gray-400 font-mono">
                No projects match "{q}".
              </div>
              <button
                onClick={() => updateQuery({ q: null })}
                className="mt-2 text-xs text-emerald-600 hover:underline"
                data-testid="projects-clear-search"
              >
                Clear search
              </button>
            </div>
          )}
        </div>
      </QueryErrorBoundary>

      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent
          className="max-w-xl"
          data-testid="create-project-dialog"
        >
          <DialogHeader>
            <DialogTitle className="font-heading">New project</DialogTitle>
          </DialogHeader>
          <form onSubmit={submit} className="space-y-4">
            {/* Phase H-1 — Start from template */}
            {templates && templates.length > 0 && (
              <div data-testid="template-picker">
                <Label className="text-[10px] uppercase tracking-[0.25em] text-gray-500 dark:text-gray-400">
                  Start from template
                </Label>
                <div className="mt-2 grid grid-cols-2 gap-2">
                  {templates.map((t) => {
                    const selected = form.template_id === t.id;
                    return (
                      <button
                        key={t.id}
                        type="button"
                        onClick={() =>
                          setForm({
                            ...form,
                            template_id: selected ? null : t.id,
                            url: !form.url && !selected ? t.target_url_placeholder : form.url,
                          })
                        }
                        className={`text-left p-2 border ${selected ? "border-emerald-600 bg-emerald-50" : "border-gray-300 hover:bg-gray-50 dark:hover:bg-gray-800"}`}
                        data-testid={`template-card-${t.id}`}
                      >
                        <div className="flex items-start gap-2">
                          <span className="text-xl leading-none">{t.icon}</span>
                          <div className="flex-1 min-w-0">
                            <div className="text-sm font-semibold truncate">{t.name}</div>
                            <div className="text-[11px] text-gray-500 leading-snug line-clamp-2">{t.description}</div>
                            <div className="text-[10px] text-gray-400 font-mono mt-0.5">
                              {t.module_count}m · {t.case_count}c
                            </div>
                          </div>
                        </div>
                      </button>
                    );
                  })}
                </div>
                <button
                  type="button"
                  onClick={() => setForm({ ...form, template_id: null })}
                  className="mt-2 text-[11px] text-gray-500 hover:text-gray-900 underline underline-offset-2"
                  data-testid="template-clear"
                >
                  Start from scratch
                </button>
              </div>
            )}
            <div>
              <Label>Project name *</Label>
              <Input
                data-testid="project-name-input"
                value={form.name}
                onChange={(e) => setForm({ ...form, name: e.target.value })}
                placeholder="My SaaS App"
              />
            </div>
            <div>
              <Label>URL *</Label>
              <Input
                data-testid="project-url-input"
                value={form.url}
                onChange={(e) => setForm({ ...form, url: e.target.value })}
                placeholder="https://example.com"
              />
            </div>
            <div>
              <Label>Description</Label>
              <Textarea
                data-testid="project-description-input"
                value={form.description}
                onChange={(e) =>
                  setForm({ ...form, description: e.target.value })
                }
                rows={3}
                placeholder="What does this product do? Key flows?"
              />
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <Label>Tech stack</Label>
                <Input
                  data-testid="project-tech-input"
                  value={form.tech_stack}
                  onChange={(e) =>
                    setForm({ ...form, tech_stack: e.target.value })
                  }
                  placeholder="React, FastAPI"
                />
              </div>
              <div>
                <Label>Login URL</Label>
                <Input
                  data-testid="project-auth-login-url-input"
                  value={form.auth_login_url}
                  onChange={(e) =>
                    setForm({ ...form, auth_login_url: e.target.value })
                  }
                  placeholder="https://example.com/login"
                />
              </div>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <Label>Login username/email</Label>
                <Input
                  data-testid="project-auth-input"
                  value={form.auth_username}
                  onChange={(e) =>
                    setForm({ ...form, auth_username: e.target.value })
                  }
                  placeholder="user@test.com"
                />
              </div>
              <div>
                <Label>Login password</Label>
                <Input
                  data-testid="project-auth-password-input"
                  type="password"
                  value={form.auth_password}
                  onChange={(e) =>
                    setForm({ ...form, auth_password: e.target.value })
                  }
                  placeholder="Stored encrypted and used for form login"
                />
              </div>
            </div>
            <div>
              <p className="mt-1 text-[11px] text-gray-500 dark:text-gray-400">
                For selectors, MFA, bearer tokens, and auth verification, open Project Settings after creation.
              </p>
            </div>
            <div>
              <Label>Notes</Label>
              <Textarea
                data-testid="project-notes-input"
                value={form.notes}
                onChange={(e) => setForm({ ...form, notes: e.target.value })}
                rows={2}
                placeholder="Any other context for AI"
              />
            </div>
            <DialogFooter>
              <Button
                type="button"
                variant="outline"
                onClick={() => setOpen(false)}
                data-testid="cancel-project-btn"
              >
                Cancel
              </Button>
              <Button
                type="submit"
                disabled={creating}
                data-testid="submit-project-btn"
                className="bg-emerald-600 hover:bg-emerald-700"
              >
                {creating ? "Creating..." : "Create project"}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      <AlertDialog
        open={!!deleteTarget}
        onOpenChange={(v) => !v && setDeleteTarget(null)}
      >
        <AlertDialogContent data-testid="delete-project-dialog">
          <AlertDialogHeader>
            <AlertDialogTitle className="font-heading flex items-center gap-2">
              <Trash2 size={16} className="text-red-600" />
              Delete this project?
            </AlertDialogTitle>
            <AlertDialogDescription asChild>
              <div className="space-y-2 text-sm">
                <div>
                  You're about to permanently delete{" "}
                  <b className="text-gray-900">{deleteTarget?.name}</b>.
                </div>
                <div className="text-xs text-red-700 bg-red-50 border border-red-200 px-3 py-2">
                  This also removes all its plans, {deleteTarget?.case_count || 0} case
                  {deleteTarget?.case_count === 1 ? "" : "s"}, every execution history
                  record, datasets, and notification routes for this project.
                  <br />
                  <span className="font-mono text-[11px]">
                    This action cannot be undone.
                  </span>
                </div>
              </div>
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel disabled={deleting} data-testid="delete-project-cancel">
              Cancel
            </AlertDialogCancel>
            <AlertDialogAction
              onClick={confirmDelete}
              disabled={deleting}
              className="bg-red-600 hover:bg-red-700 text-white"
              data-testid="delete-project-confirm"
            >
              {deleting ? "Deleting..." : "Delete project"}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}
