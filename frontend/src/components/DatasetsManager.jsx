import React, { useEffect, useRef, useState } from "react";
import { Trash2, Upload, FileSpreadsheet, Plus, Pencil, X, Save } from "lucide-react";
import { toast } from "sonner";
import { formatApiErrorDetail } from "../lib/utils";
import { api } from "../lib/api";
import { Button } from "./ui/button";
import { Input } from "./ui/input";

/**
 * Project-level dataset library.
 *
 * Datasets are named tables of test data ('valid_users',
 * 'invalid_emails', 'payment_cards') that any case in the project can
 * opt into via `case.dataset_refs: ["valid_users"]`. The runner
 * expands a referenced dataset into one runtime case per row.
 *
 * The MVP UI focuses on the lifecycle that pays off the most:
 *   1. Import a CSV / XLSX → instant dataset.
 *   2. View what's in there (read-only here; editing rows happens in
 *      the spreadsheet you originally imported).
 *   3. Delete when no longer needed.
 *
 * v1.1.0 adds in-app create + row editing (non-secret datasets) via a
 * simple grid — saved through the single-dataset upsert route so other
 * datasets (incl. secret ones with masked rows) are never rewritten.
 */
export default function DatasetsManager({ projectId }) {
  const [datasets, setDatasets] = useState([]);
  const [loading, setLoading] = useState(false);
  const [importing, setImporting] = useState(false);
  const [editing, setEditing] = useState(null); // {name, description, columns[], rows[][], isNew}
  const fileInputRef = useRef(null);

  const load = async () => {
    if (!projectId) return;
    setLoading(true);
    try {
      const d = await api.listDatasets(projectId);
      setDatasets(d.datasets || []);
    } catch (e) {
      toast.error(formatApiErrorDetail(e.response?.data?.detail) || "Failed to load datasets");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId]);

  const handleFile = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setImporting(true);
    try {
      const res = await api.importDataset(projectId, file);
      toast.success(
        `Imported "${res.imported}" — ${res.rows} rows · ${res.columns?.length || 0} columns`,
      );
      await load();
    } catch (err) {
      toast.error(formatApiErrorDetail(err.response?.data?.detail) || "Import failed");
    } finally {
      setImporting(false);
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  };

  const remove = async (name) => {
    if (!confirm(`Delete dataset "${name}"?`)) return;
    try {
      const d = await api.deleteDataset(projectId, name);
      setDatasets(d.datasets || []);
    } catch (e) {
      toast.error(formatApiErrorDetail(e.response?.data?.detail) || "Delete failed");
    }
  };

  const startCreate = () =>
    setEditing({
      name: "", description: "", isNew: true,
      columns: ["email", "password"],
      rows: [["", ""]],
    });

  const startEdit = (d) => {
    const columns = d.rows?.length ? Object.keys(d.rows[0]) : ["col_1"];
    setEditing({
      name: d.name,
      description: d.description || "",
      isNew: false,
      columns,
      rows: (d.rows || []).map((r) => columns.map((c) => String(r[c] ?? ""))),
    });
  };

  const saveEditing = async () => {
    const ed = editing;
    if (!ed) return;
    const name = ed.name.trim().toLowerCase();
    if (!/^[a-z][a-z0-9_]{1,40}$/.test(name)) {
      toast.error("Name must be snake_case (a–z, 0–9, _; start with a letter)");
      return;
    }
    const columns = ed.columns.map((c) => c.trim()).filter(Boolean);
    if (!columns.length) { toast.error("Add at least one column"); return; }
    const rows = ed.rows
      .map((r) => Object.fromEntries(columns.map((c, i) => [c, r[i] ?? ""])))
      .filter((r) => Object.values(r).some((v) => String(v).trim() !== ""));
    if (!rows.length) { toast.error("Add at least one non-empty row"); return; }
    try {
      const d = await api.upsertDataset(projectId, name, {
        description: ed.description, rows,
      });
      setDatasets(d.datasets || []);
      setEditing(null);
      toast.success(`Saved "${name}" — ${rows.length} rows`);
    } catch (e) {
      toast.error(formatApiErrorDetail(e.response?.data?.detail) || "Save failed");
    }
  };

  return (
    <div className="space-y-6" data-testid="datasets-manager">
      <div>
        <h3 className="font-heading text-lg font-bold">Test data library</h3>
        <p className="text-sm text-gray-600 dark:text-gray-300 mt-1">
          Reusable tables of test data. Any case can opt in via{" "}
          <code className="font-mono text-[12px] bg-gray-100 dark:bg-gray-800 dark:text-gray-200 px-1">
            dataset_refs: ["valid_users"]
          </code>{" "}
          — the runner generates one execution per row. CSV and XLSX
          uploads are turned into datasets automatically (the column
          headers become variable names).
        </p>
      </div>

      {/* Import */}
      <section className="border border-gray-200 dark:border-gray-700 bg-gray-50 dark:bg-gray-900 p-3">
        <div className="flex items-center justify-between gap-3">
          <div className="text-sm">
            <div className="font-heading font-bold">Import a CSV or XLSX</div>
            <div className="text-gray-600 dark:text-gray-300 text-[12px]">
              Headers in row 1 become variable names. Each subsequent
              row becomes one test data row.
            </div>
          </div>
          <Button
            size="sm"
            onClick={() => fileInputRef.current?.click()}
            disabled={importing}
            className="gap-2"
            data-testid="datasets-import-btn"
          >
            <Upload size={12} />
            {importing ? "Importing…" : "Choose file"}
          </Button>
          <input
            ref={fileInputRef}
            type="file"
            accept=".csv,.xlsx,.xls,.xlsm"
            className="hidden"
            onChange={handleFile}
          />
        </div>
        <div className="mt-2 pt-2 border-t border-gray-200 dark:border-gray-700 flex items-center justify-between">
          <div className="text-[12px] text-gray-600 dark:text-gray-300">
            …or build a small table right here.
          </div>
          <Button size="sm" variant="outline" onClick={startCreate} className="gap-1.5" data-testid="dataset-create-btn">
            <Plus size={12} /> New dataset
          </Button>
        </div>
      </section>

      {/* v1.1.0 — inline grid editor */}
      {editing && (
        <section className="border-2 border-emerald-300 dark:border-emerald-700 bg-white dark:bg-gray-800 p-3 space-y-3" data-testid="dataset-editor">
          <div className="flex items-center gap-2 flex-wrap">
            <Input
              value={editing.name}
              disabled={!editing.isNew}
              onChange={(e) => setEditing({ ...editing, name: e.target.value })}
              placeholder="dataset_name (snake_case)"
              className="w-56 h-8 font-mono text-xs"
              data-testid="dataset-editor-name"
            />
            <Input
              value={editing.description}
              onChange={(e) => setEditing({ ...editing, description: e.target.value })}
              placeholder="Description (optional)"
              className="flex-1 min-w-[160px] h-8 text-xs"
            />
          </div>
          <div className="overflow-x-auto">
            <table className="text-[11px] font-mono">
              <thead>
                <tr>
                  {editing.columns.map((c, ci) => (
                    <th key={ci} className="pr-1 pb-1">
                      <div className="flex items-center gap-1">
                        <Input
                          value={c}
                          onChange={(e) => {
                            const columns = [...editing.columns];
                            columns[ci] = e.target.value;
                            setEditing({ ...editing, columns });
                          }}
                          placeholder={`col_${ci + 1}`}
                          className="w-32 h-7 text-[11px] font-mono font-semibold"
                        />
                        {editing.columns.length > 1 && (
                          <button
                            type="button"
                            className="text-gray-300 hover:text-red-500"
                            onClick={() => setEditing({
                              ...editing,
                              columns: editing.columns.filter((_, i) => i !== ci),
                              rows: editing.rows.map((r) => r.filter((_, i) => i !== ci)),
                            })}
                            aria-label="Remove column"
                          >
                            <X size={11} />
                          </button>
                        )}
                      </div>
                    </th>
                  ))}
                  <th className="pb-1">
                    <Button
                      size="sm" variant="ghost" className="h-7 px-1.5"
                      onClick={() => setEditing({
                        ...editing,
                        columns: [...editing.columns, ""],
                        rows: editing.rows.map((r) => [...r, ""]),
                      })}
                    >
                      <Plus size={11} /> col
                    </Button>
                  </th>
                </tr>
              </thead>
              <tbody>
                {editing.rows.map((row, ri) => (
                  <tr key={ri}>
                    {row.map((v, ci) => (
                      <td key={ci} className="pr-1 pb-1">
                        <Input
                          value={v}
                          onChange={(e) => {
                            const rows = editing.rows.map((r) => [...r]);
                            rows[ri][ci] = e.target.value;
                            setEditing({ ...editing, rows });
                          }}
                          className="w-32 h-7 text-[11px] font-mono"
                        />
                      </td>
                    ))}
                    <td className="pb-1">
                      <button
                        type="button"
                        className="text-gray-300 hover:text-red-500 px-1"
                        onClick={() => setEditing({
                          ...editing,
                          rows: editing.rows.length > 1
                            ? editing.rows.filter((_, i) => i !== ri)
                            : editing.rows,
                        })}
                        aria-label="Remove row"
                      >
                        <X size={11} />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <Button
              size="sm" variant="ghost" className="h-7 px-1.5 mt-1"
              onClick={() => setEditing({
                ...editing,
                rows: [...editing.rows, editing.columns.map(() => "")],
              })}
              data-testid="dataset-editor-add-row"
            >
              <Plus size={11} /> row
            </Button>
          </div>
          <div className="flex items-center gap-2">
            <Button size="sm" onClick={saveEditing} className="bg-emerald-600 hover:bg-emerald-700 gap-1.5" data-testid="dataset-editor-save">
              <Save size={12} /> Save dataset
            </Button>
            <Button size="sm" variant="ghost" onClick={() => setEditing(null)}>Cancel</Button>
          </div>
        </section>
      )}

      {/* List */}
      <section data-testid="datasets-list">
        {datasets.length === 0 ? (
          <div className="text-xs text-gray-500 italic">
            {loading ? "Loading…" : "No datasets yet."}
          </div>
        ) : (
          <ul className="space-y-2">
            {datasets.map((d) => (
              <li
                key={d.name}
                className="border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 p-3"
                data-testid={`dataset-${d.name}`}
              >
                <div className="flex items-start gap-2">
                  <FileSpreadsheet
                    size={14}
                    className="text-emerald-600 mt-0.5"
                  />
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center gap-2 flex-wrap">
                      <code className="font-mono font-bold text-[13px]">
                        {d.name}
                      </code>
                      <span className="text-[10px] uppercase tracking-wider font-mono text-gray-500 dark:text-gray-400">
                        {d.row_count} rows
                      </span>
                      {d.secret && (
                        <span className="text-[10px] uppercase tracking-wider px-1.5 py-0.5 bg-amber-50 text-amber-700 border border-amber-200">
                          secret
                        </span>
                      )}
                      <span className="text-[10px] uppercase tracking-wider text-gray-400 dark:text-gray-500">
                        via {d.source}
                      </span>
                    </div>
                    {d.description && (
                      <div className="text-[12px] text-gray-600 dark:text-gray-300 mt-1">
                        {d.description}
                      </div>
                    )}
                    {d.rows?.length > 0 && (
                      <div className="mt-2 overflow-x-auto">
                        <table className="text-[11px] font-mono border border-gray-200 dark:border-gray-700">
                          <thead className="bg-gray-50 dark:bg-gray-900">
                            <tr>
                              {Object.keys(d.rows[0]).map((k) => (
                                <th
                                  key={k}
                                  className="px-2 py-1 text-left border-r border-gray-200 dark:border-gray-700"
                                >
                                  {k}
                                </th>
                              ))}
                            </tr>
                          </thead>
                          <tbody>
                            {d.rows.slice(0, 4).map((r, i) => (
                              <tr key={i} className="border-t border-gray-100 dark:border-gray-800">
                                {Object.keys(d.rows[0]).map((k) => (
                                  <td
                                    key={k}
                                    className="px-2 py-1 border-r border-gray-100 dark:border-gray-800 truncate max-w-[160px] dark:text-gray-300"
                                  >
                                    {String(r[k] ?? "")}
                                  </td>
                                ))}
                              </tr>
                            ))}
                          </tbody>
                        </table>
                        {d.row_count > 4 && (
                          <div className="text-[10px] text-gray-500 dark:text-gray-400 mt-1">
                            …and {d.row_count - 4} more rows
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                  {!d.secret && (
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() => startEdit(d)}
                      className="text-gray-400 hover:text-emerald-600"
                      data-testid={`dataset-edit-${d.name}`}
                      title="Edit rows in-app"
                    >
                      <Pencil size={14} />
                    </Button>
                  )}
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={() => remove(d.name)}
                    className="text-gray-400 hover:text-red-600"
                    data-testid={`dataset-delete-${d.name}`}
                  >
                    <Trash2 size={14} />
                  </Button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
