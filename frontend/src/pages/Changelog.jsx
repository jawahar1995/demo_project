import React, { useEffect, useMemo, useState } from "react";
import { api } from "../lib/api";
import { RichInline } from "../components/RichInline";
import { BookOpen, Sparkles, Wrench, Palette, Star } from "lucide-react";

const KIND_META = {
  new: { label: "New", color: "text-emerald-700 dark:text-emerald-300 bg-emerald-50 dark:bg-emerald-950 border-emerald-200 dark:border-emerald-800", Icon: Sparkles },
  fix: { label: "Fix", color: "text-red-700 dark:text-red-300 bg-red-50 dark:bg-red-950 border-red-200 dark:border-red-800", Icon: Wrench },
  ux: { label: "UX", color: "text-purple-700 dark:text-purple-300 bg-purple-50 dark:bg-purple-950 border-purple-200 dark:border-purple-800", Icon: Palette },
  other: { label: "Note", color: "text-gray-700 dark:text-gray-300 bg-gray-50 dark:bg-gray-800 border-gray-200 dark:border-gray-600", Icon: Star },
};

export default function Changelog() {
  const [versions, setVersions] = useState([]);
  const [filter, setFilter] = useState("all");

  useEffect(() => {
    api
      .getChangelog()
      .then((d) => setVersions(d.versions || []))
      .catch(() => setVersions([]));
  }, []);

  const filtered = useMemo(() => {
    if (filter === "all") return versions;
    return versions
      .map((v) => ({
        ...v,
        entries: v.entries.filter((e) => e.kind === filter),
      }))
      .filter((v) => v.entries.length > 0);
  }, [versions, filter]);

  const latest = versions[0];

  return (
    <div className="px-4 sm:px-6 lg:px-8 py-6 sm:py-8 max-w-[900px] mx-auto dark:text-gray-100">
      <div className="mb-6">
        <div className="text-[10px] uppercase tracking-[0.25em] text-gray-500 dark:text-gray-400">
          Product
        </div>
        <h1 className="font-brand text-4xl sm:text-5xl font-bold mt-1 flex items-center gap-3">
          <BookOpen size={36} className="text-emerald-600" />
          Release notes
        </h1>
        <p className="mt-2 text-sm text-gray-600 dark:text-gray-300 max-w-2xl">
          What changed, when, and why. Filter by category — <i>New</i> for
          features, <i>Fix</i> for bug fixes, <i>UX</i> for polish.
        </p>
      </div>

      <div
        className="flex items-center gap-2 flex-wrap mb-6"
        data-testid="changelog-filter-bar"
      >
        {[
          { key: "all", label: "All" },
          { key: "new", label: "New features" },
          { key: "fix", label: "Fixes" },
          { key: "ux", label: "UX" },
        ].map((f) => (
          <button
            key={f.key}
            onClick={() => setFilter(f.key)}
            className={`px-3 py-1.5 text-xs font-mono uppercase tracking-wider border transition-colors ${
              filter === f.key
                ? "bg-gray-900 text-white border-gray-900"
                : "bg-white dark:bg-gray-700 text-gray-700 dark:text-gray-300 border-gray-300 dark:border-gray-600 hover:bg-gray-50 dark:hover:bg-gray-600"
            }`}
            data-testid={`changelog-filter-${f.key}`}
          >
            {f.label}
          </button>
        ))}
      </div>

      {latest && (
        <div
          className="border border-blue-200 dark:border-blue-800 bg-blue-50 dark:bg-blue-950 px-5 py-4 mb-8"
          data-testid="changelog-latest-banner"
        >
          <div className="text-[10px] uppercase tracking-[0.25em] text-blue-700 dark:text-blue-400">
            You are running
          </div>
          <div className="mt-1 font-heading text-xl font-bold text-gray-900">
            v{latest.version}
            {latest.date && (
              <span className="ml-3 text-xs font-mono text-gray-500 dark:text-gray-400">
                {latest.date}
              </span>
            )}
          </div>
        </div>
      )}

      <div className="space-y-8">
        {filtered.length === 0 && (
          <div className="border border-dashed border-gray-300 dark:border-gray-700 p-10 text-sm text-gray-500 dark:text-gray-400 font-mono text-center">
            No entries for this filter.
          </div>
        )}
        {filtered.map((v) => (
          <div
            key={v.version}
            className="border-l-2 border-gray-200 dark:border-gray-700 pl-5 pb-2"
            data-testid={`changelog-version-${v.version}`}
          >
            <div className="flex items-baseline gap-3 mb-3 -ml-[22px]">
              <div className="w-3 h-3 bg-emerald-600 border-2 border-white ring-2 ring-gray-200 rounded-full" />
              <h2 className="font-brand text-2xl font-bold">
                v{v.version}
              </h2>
              {v.date && (
                <span className="text-xs font-mono text-gray-500 dark:text-gray-400">
                  {v.date}
                </span>
              )}
            </div>
            <ul className="space-y-1.5">
              {v.entries.map((e, i) => {
                const meta = KIND_META[e.kind] || KIND_META.other;
                const Icon = meta.Icon;
                return (
                  <li
                    key={i}
                    className="flex items-start gap-2 text-sm"
                    data-testid={`changelog-entry-${v.version}-${i}`}
                  >
                    <span
                      className={`inline-flex items-center gap-1 text-[10px] font-mono uppercase tracking-wider border px-1.5 py-0.5 shrink-0 mt-0.5 ${meta.color}`}
                    >
                      <Icon size={10} />
                      {meta.label}
                    </span>
                    <span className="text-gray-800 dark:text-gray-200">
                      <RichInline text={e.text} />
                    </span>
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
      </div>
    </div>
  );
}
