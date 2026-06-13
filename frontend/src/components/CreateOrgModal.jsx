/**
 * Phase 9.2 — CreateOrgModal
 * Chunk C1 — adds duplicate-name pre-flight: debounced GET against
 * `/api/orgs/check-name` warns the user when they already own an org
 * by the same name, and surfaces the slug we'd actually mint.
 */
import React, { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { Building2, Loader2, AlertTriangle } from "lucide-react";
import { api } from "../lib/api";
import { formatApiErrorDetail } from "../lib/utils";
import { useOrg } from "../lib/OrgContext";

const DEBOUNCE_MS = 300;

export default function CreateOrgModal({ open, onClose, onCreated }) {
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [check, setCheck] = useState(null); // null | {available, suggested_slug, existing_count}
  const [checking, setChecking] = useState(false);
  const debounceRef = useRef(null);
  const { refreshOrgs, switchOrg } = useOrg();

  // Reset state every time the modal opens.
  useEffect(() => {
    if (open) {
      setName("");
      setCheck(null);
      setChecking(false);
    }
  }, [open]);

  // Chunk C1 — debounced name availability lookup.
  useEffect(() => {
    if (debounceRef.current) clearTimeout(debounceRef.current);
    const trimmed = name.trim();
    if (!trimmed) {
      setCheck(null);
      setChecking(false);
      return;
    }
    setChecking(true);
    debounceRef.current = setTimeout(async () => {
      try {
        const r = await api.checkOrgName(trimmed);
        setCheck(r);
      } catch {
        // Network blip — fail-open: don't block the user.
        setCheck(null);
      } finally {
        setChecking(false);
      }
    }, DEBOUNCE_MS);
    return () => {
      if (debounceRef.current) clearTimeout(debounceRef.current);
    };
  }, [name]);

  if (!open) return null;

  const trimmed = name.trim();
  const lengthOk = trimmed.length >= 1 && trimmed.length <= 120;
  const duplicate = !!(check && check.available === false);
  const valid = lengthOk && !duplicate;

  const submit = async (e) => {
    e.preventDefault();
    if (!valid || busy) return;
    setBusy(true);
    try {
      const org = await api.createOrg({ name: trimmed });
      toast.success(`Created "${org.name}"`);
      await refreshOrgs();
      await switchOrg(org.id);
      setName("");
      onClose && onClose();
      onCreated && onCreated(org);
    } catch (err) {
      toast.error(
        formatApiErrorDetail(err.response?.data?.detail) || err.message || "Could not create org",
      );
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4"
      data-testid="create-org-modal"
      role="dialog"
      aria-modal="true"
    >
      <div className="w-full max-w-md bg-white dark:bg-gray-900 border border-gray-200 dark:border-gray-700 shadow-xl">
        <div className="px-5 py-4 border-b border-gray-200 dark:border-gray-700 flex items-center gap-2">
          <Building2 size={16} className="text-emerald-600" />
          <h2 className="font-heading text-lg font-bold">Create new organization</h2>
        </div>
        <form onSubmit={submit} className="px-5 py-5 space-y-4">
          <div>
            <label className="block text-xs font-mono uppercase tracking-[0.2em] text-gray-500 mb-1">
              Organization name
            </label>
            <input
              type="text"
              autoFocus
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Acme Engineering"
              maxLength={120}
              className={`w-full border px-3 py-2 bg-white dark:bg-gray-800 text-sm focus:outline-none ${
                duplicate
                  ? "border-amber-400 focus:border-amber-500"
                  : "border-gray-300 dark:border-gray-700 focus:border-emerald-500"
              }`}
              data-testid="create-org-name"
              aria-invalid={duplicate || undefined}
              aria-describedby={duplicate ? "create-org-name-warning" : undefined}
            />
            {/* Slug preview — visible whenever the API returned a suggestion. */}
            {check?.suggested_slug && (
              <p
                className="text-[11px] text-gray-500 mt-1 font-mono"
                data-testid="create-org-slug-preview"
              >
                URL slug: <span className="text-gray-700 dark:text-gray-300">{check.suggested_slug}</span>
              </p>
            )}
            {!check?.suggested_slug && (
              <p className="text-[11px] text-gray-500 mt-1">
                Slug is auto-generated from the name. Owners can rename later.
              </p>
            )}
            {/* Chunk C1 — duplicate-name inline warning. */}
            {duplicate && (
              <div
                id="create-org-name-warning"
                className="mt-2 flex items-start gap-2 text-xs text-amber-800 dark:text-amber-300 bg-amber-50 dark:bg-amber-900/20 border border-amber-200 dark:border-amber-800 p-2"
                data-testid="create-org-duplicate-warning"
                role="alert"
              >
                <AlertTriangle size={13} className="shrink-0 mt-0.5" />
                <span>
                  You already have an org called <strong>"{trimmed}"</strong>. Pick
                  a different name to avoid confusion.
                </span>
              </div>
            )}
            {checking && !duplicate && (
              <p className="text-[11px] text-gray-400 mt-1 font-mono" data-testid="create-org-checking">
                Checking availability…
              </p>
            )}
          </div>
          <div className="flex items-center justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={onClose}
              disabled={busy}
              className="px-3 py-1.5 text-sm border border-gray-300 dark:border-gray-700 hover:bg-gray-50 dark:hover:bg-gray-800"
              data-testid="create-org-cancel"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={!valid || busy}
              className="px-4 py-1.5 text-sm bg-emerald-600 text-white hover:bg-emerald-700 disabled:opacity-50 inline-flex items-center gap-1.5"
              data-testid="create-org-submit"
            >
              {busy && <Loader2 size={13} className="animate-spin" />}
              Create
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
