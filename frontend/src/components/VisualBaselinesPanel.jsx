import React, { useEffect, useState } from "react";
import { api } from "../lib/api";
import { ImageIcon } from "lucide-react";

/**
 * Project-level visual baseline inventory (Wave 1.1).
 */
export default function VisualBaselinesPanel({ projectId }) {
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (!projectId) return undefined;
    let cancelled = false;
    (async () => {
      setLoading(true);
      try {
        const r = await api.get(`/projects/${projectId}/visual-baselines`);
        if (!cancelled) setItems(r.data?.baselines || []);
      } catch {
        if (!cancelled) setItems([]);
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [projectId]);

  if (!projectId) return null;
  if (loading) {
    return (
      <p className="text-[11px] text-gray-500" data-testid="visual-baselines-loading">
        Loading visual baselines…
      </p>
    );
  }
  if (!items.length) {
    return (
      <p className="text-[11px] text-gray-500" data-testid="visual-baselines-empty">
        No stored baselines yet. Add an <code className="font-mono">assert_visual_diff</code>{" "}
        step, then accept a passing screenshot as the baseline.
      </p>
    );
  }

  return (
    <ul className="space-y-1.5" data-testid="visual-baselines-list">
      {items.map((b) => (
        <li
          key={b.name}
          className="flex items-center justify-between gap-2 text-[12px] border border-gray-200 dark:border-gray-700 px-2 py-1.5"
        >
          <span className="flex items-center gap-1.5 font-mono min-w-0 truncate">
            <ImageIcon size={12} className="shrink-0 opacity-60" />
            {b.name}
          </span>
          <span className="text-[10px] text-gray-500 shrink-0">
            {b.has_diff ? "pending diff" : b.has_current ? "current capture" : "baseline"}
          </span>
        </li>
      ))}
    </ul>
  );
}