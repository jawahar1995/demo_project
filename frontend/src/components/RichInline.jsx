import React from "react";
import { Link } from "react-router-dom";

// Tiny, trust-bounded inline-markdown renderer.
// Supports the *exact* subset we use in trusted content (FAQ answers and
// CHANGELOG entries written by us): **bold**, `code`, and [text](url) links.
//
// Why not dangerouslySetInnerHTML? It's safe for our trusted strings, but
// using a real parser means a future contributor can't accidentally widen
// the surface (e.g. by templating user input into one of these strings)
// and have it become an XSS vector.
//
// The parser is a left-to-right token scan — no regex backtracking, no HTML
// pass-through. Anything that isn't one of the recognised constructs is
// rendered as plain text.

const PATTERNS = [
  // ordering matters: link first because [text](url) contains text-with-spaces
  {
    re: /\[([^\]]+)\]\(([^)]+)\)/,
    render: (m, key) => {
      const href = m[2];
      // Internal app/marketing links use react-router; external open in new tab.
      const isExternal = /^https?:\/\//.test(href);
      if (isExternal) {
        return (
          <a
            key={key}
            href={href}
            target="_blank"
            rel="noreferrer"
            className="text-emerald-700 dark:text-emerald-400 font-semibold hover:underline"
          >
            {m[1]}
          </a>
        );
      }
      return (
        <Link
          key={key}
          to={href}
          className="text-emerald-700 dark:text-emerald-400 font-semibold hover:underline"
        >
          {m[1]}
        </Link>
      );
    },
  },
  {
    re: /\*\*([^*]+)\*\*/,
    render: (m, key) => <b key={key}>{m[1]}</b>,
  },
  {
    re: /`([^`]+)`/,
    render: (m, key) => (
      <code
        key={key}
        className="font-mono text-[12px] bg-gray-100 dark:bg-gray-800 border border-gray-200 dark:border-gray-700 px-1 dark:text-gray-100"
      >
        {m[1]}
      </code>
    ),
  },
];

export function RichInline({ text }) {
  if (!text) return null;
  const nodes = [];
  let cursor = 0;
  let keyCounter = 0;

  while (cursor < text.length) {
    // Find the earliest matching pattern from the current cursor.
    let earliest = null;
    for (const p of PATTERNS) {
      const m = p.re.exec(text.slice(cursor));
      if (!m) continue;
      if (earliest === null || m.index < earliest.m.index) {
        earliest = { p, m };
      }
    }

    if (!earliest) {
      nodes.push(text.slice(cursor));
      break;
    }

    if (earliest.m.index > 0) {
      nodes.push(text.slice(cursor, cursor + earliest.m.index));
    }
    nodes.push(earliest.p.render(earliest.m, `ri-${keyCounter++}`));
    cursor += earliest.m.index + earliest.m[0].length;
  }

  return <>{nodes}</>;
}
