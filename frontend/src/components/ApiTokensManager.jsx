import React, { useEffect, useState } from "react";
import { api } from "../lib/api";
import { Button } from "./ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "./ui/dialog";
import { Input } from "./ui/input";
import { KeyRound, Plus, Copy, Check, Trash2, AlertTriangle } from "lucide-react";
import { toast } from "sonner";
import { useAuth } from "../lib/AuthContext";
import { formatApiErrorDetail } from "../lib/utils";

const USER_SCOPES = ["read", "write"];
const ADMIN_SCOPES = ["read", "write", "admin"];

export default function ApiTokensManager() {
  const { isAdmin } = useAuth();
  const availableScopes = isAdmin ? ADMIN_SCOPES : USER_SCOPES;
  const [tokens, setTokens] = useState([]);
  const [loading, setLoading] = useState(true);
  const [createOpen, setCreateOpen] = useState(false);
  const [name, setName] = useState("");
  const [scopes, setScopes] = useState(["read", "write"]);
  const [creating, setCreating] = useState(false);
  const [newlyMinted, setNewlyMinted] = useState(null);
  const [copied, setCopied] = useState(false);

  const load = async () => {
    setLoading(true);
    try {
      const rows = await api.listApiTokens();
      setTokens(rows || []);
    } catch (e) {
      toast.error(formatApiErrorDetail(e.response?.data?.detail) || "Could not load API tokens");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const toggleScope = (s) => {
    setScopes((cur) =>
      cur.includes(s) ? cur.filter((x) => x !== s) : [...cur, s],
    );
  };

  const onCreate = async () => {
    if (!name.trim()) {
      toast.error("Give the token a memorable name");
      return;
    }
    if (!scopes.length) {
      toast.error("Pick at least one scope");
      return;
    }
    setCreating(true);
    try {
      const requestedScopes = scopes.filter((s) => availableScopes.includes(s));
      const r = await api.createApiToken({ name: name.trim(), scopes: requestedScopes });
      setNewlyMinted(r);
      setCreateOpen(false);
      setName("");
      setScopes(["read", "write"]);
      await load();
    } catch (e) {
      toast.error(formatApiErrorDetail(e.response?.data?.detail) || "Could not create token");
    } finally {
      setCreating(false);
    }
  };

  const onRevoke = async (row) => {
    if (!window.confirm(`Revoke token "${row.name}"? This can't be undone.`)) return;
    try {
      await api.revokeApiToken(row.id);
      toast.success("Token revoked");
      await load();
    } catch (e) {
      toast.error(formatApiErrorDetail(e.response?.data?.detail) || "Could not revoke token");
    }
  };

  const copyToken = async () => {
    if (!newlyMinted?.token) return;
    try {
      await navigator.clipboard.writeText(newlyMinted.token);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
      toast.success("Token copied");
    } catch (e) {
      toast.error("Clipboard write failed - copy manually");
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between gap-4">
        <div>
          <h3 className="text-base font-semibold text-slate-900 dark:text-slate-100 flex items-center gap-2">
            <KeyRound className="w-4 h-4 text-emerald-600" /> Personal API Tokens
          </h3>
          <p className="text-sm text-slate-600 dark:text-slate-300">
            Issue scoped tokens for CI and scripts. The full token is shown once at creation.
          </p>
        </div>
        <Button
          onClick={() => setCreateOpen(true)}
          className="bg-emerald-600 hover:bg-emerald-700 shrink-0"
          data-testid="create-api-token-btn"
        >
          <Plus className="w-4 h-4 mr-1" /> New token
        </Button>
      </div>

      <div className="rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 overflow-x-auto">
        {loading ? (
          <div className="p-6 text-sm text-slate-500 dark:text-slate-400">Loading...</div>
        ) : tokens.length === 0 ? (
          <div className="p-6 text-sm text-slate-500 dark:text-slate-400">
            No API tokens yet. Click <strong>New token</strong> to create one.
          </div>
        ) : (
          <table className="w-full min-w-[680px] text-sm">
            <thead className="text-xs uppercase text-slate-500 dark:text-slate-400 border-b dark:border-slate-700">
              <tr>
                <th className="text-left px-3 py-2">Name</th>
                <th className="text-left px-3 py-2">Prefix</th>
                <th className="text-left px-3 py-2">Scopes</th>
                <th className="text-left px-3 py-2">Last used</th>
                <th className="text-left px-3 py-2">Status</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {tokens.map((t) => {
                const revoked = !!t.revoked_at;
                return (
                  <tr
                    key={t.id}
                    className="border-b last:border-b-0 dark:border-slate-700 hover:bg-slate-50 dark:hover:bg-slate-800"
                  >
                    <td className="px-3 py-2 font-medium text-slate-900 dark:text-slate-100">
                      {t.name}
                    </td>
                    <td className="px-3 py-2 font-mono text-xs text-slate-700 dark:text-slate-300">
                      {t.prefix}...
                    </td>
                    <td className="px-3 py-2 text-slate-700 dark:text-slate-300">
                      {(t.scopes || []).join(", ") || "-"}
                    </td>
                    <td className="px-3 py-2 text-slate-500 dark:text-slate-400 text-xs">
                      {t.last_used_at ? new Date(t.last_used_at).toLocaleString() : "never"}
                    </td>
                    <td className="px-3 py-2">
                      {revoked ? (
                        <span className="inline-block px-2 py-0.5 rounded-full text-xs bg-slate-100 dark:bg-slate-800 text-slate-500 dark:text-slate-400">
                          revoked
                        </span>
                      ) : (
                        <span className="inline-block px-2 py-0.5 rounded-full text-xs bg-emerald-50 dark:bg-emerald-950 text-emerald-700 dark:text-emerald-300">
                          active
                        </span>
                      )}
                    </td>
                    <td className="px-3 py-2 text-right">
                      {!revoked && (
                        <button
                          className="text-rose-600 hover:text-rose-800"
                          onClick={() => onRevoke(t)}
                          aria-label={`Revoke token ${t.name}`}
                        >
                          <Trash2 className="w-4 h-4" />
                        </button>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>

      <Dialog open={createOpen} onOpenChange={setCreateOpen}>
        <DialogContent className="sm:max-w-[460px]">
          <DialogHeader>
            <DialogTitle>New API token</DialogTitle>
            <DialogDescription>
              Use this token in <code>Authorization: Bearer ...</code> headers from CI scripts or local tools.
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-3">
            <div>
              <label className="text-xs font-medium text-slate-700 dark:text-slate-300">Name</label>
              <Input
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="e.g. github-actions-prod"
                maxLength={80}
                data-testid="api-token-name"
              />
            </div>
            <div>
              <label className="text-xs font-medium text-slate-700 dark:text-slate-300">
                Scopes
              </label>
              <div className="flex gap-2 mt-1">
                {availableScopes.map((s) => (
                  <button
                    key={s}
                    type="button"
                    onClick={() => toggleScope(s)}
                    className={
                      "px-3 py-1 rounded-full text-xs font-medium border " +
                      (scopes.includes(s)
                        ? "bg-emerald-600 text-white border-emerald-600"
                        : "bg-white dark:bg-slate-900 text-slate-700 dark:text-slate-200 border-slate-300 dark:border-slate-700 hover:bg-slate-50 dark:hover:bg-slate-800")
                    }
                  >
                    {s}
                  </button>
                ))}
              </div>
            </div>
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setCreateOpen(false)}>
              Cancel
            </Button>
            <Button
              onClick={onCreate}
              disabled={creating}
              className="bg-emerald-600 hover:bg-emerald-700"
            >
              {creating ? "Creating..." : "Create token"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog
        open={!!newlyMinted}
        onOpenChange={(v) => {
          if (!v) setNewlyMinted(null);
        }}
      >
        <DialogContent className="sm:max-w-[520px]">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <AlertTriangle className="w-4 h-4 text-amber-500" />
              Copy your token now
            </DialogTitle>
            <DialogDescription>
              <strong>This is the only time the full token will be shown.</strong>{" "}
              Store it in your CI secrets or a password manager - once you close this dialog, only the prefix is recoverable.
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-3">
            <textarea
              readOnly
              value={newlyMinted?.token || ""}
              rows={2}
              className="w-full px-3 py-2 text-xs font-mono border border-slate-200 dark:border-slate-700 rounded-md bg-slate-50 dark:bg-slate-900 text-slate-900 dark:text-slate-100 break-all"
              data-testid="api-token-revealed"
            />
            <div className="flex gap-2">
              <Button
                onClick={copyToken}
                className="bg-emerald-600 hover:bg-emerald-700"
              >
                {copied ? <Check className="w-4 h-4 mr-1" /> : <Copy className="w-4 h-4 mr-1" />}
                {copied ? "Copied!" : "Copy token"}
              </Button>
              <Button variant="outline" onClick={() => setNewlyMinted(null)}>
                Done
              </Button>
            </div>
            <div className="text-[12px] text-slate-500 dark:text-slate-400">
              Name: <strong>{newlyMinted?.name}</strong> | Scopes:{" "}
              <strong>{(newlyMinted?.scopes || []).join(", ")}</strong>
            </div>
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
}
