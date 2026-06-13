/**
 * Phase C (v1.41) — Lightweight Markdown editor.
 *
 * tiptap was the user's preferred choice but it pushes the bundle past
 * the 200 KB cap once you add @tiptap/starter-kit + react bindings, so
 * we ship a minimal textarea + toolbar that:
 *   - persists raw Markdown on every keystroke (autosave debounced by
 *     the parent)
 *   - has a "Preview" toggle that renders the markdown (small custom
 *     renderer — no react-markdown dep)
 *   - exposes Bold (Ctrl/Cmd+B), Italic (Ctrl/Cmd+I), bullet list, link
 *     toolbar buttons that wrap the current selection inline
 *
 * The renderer supports a deliberately small subset:
 *   **bold** _italic_ `code` [link](href) headings (#) bulleted lists
 *   inline newlines.
 * It HTML-escapes all user input first, then re-applies markdown
 * tokens — safe-by-default, no external sanitiser needed.
 */
import React, { useRef, useState } from "react";
import DOMPurify from "dompurify";
import { Bold, Italic, List, Link2, Eye, Pencil } from "lucide-react";

function escapeHtml(s) {
  return String(s || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

export function renderMarkdown(md) {
  if (!md) return "";
  let html = escapeHtml(md);
  // headings (#, ##, ###)
  html = html.replace(/^(#{1,3})\s+(.+)$/gm, (_m, h, t) => {
    const lvl = h.length;
    return `<h${lvl} class="font-bold mt-2">${t}</h${lvl}>`;
  });
  // bold / italic / inline code
  html = html
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/(^|[^_])_([^_]+)_(?!\w)/g, "$1<em>$2</em>")
    .replace(/`([^`]+)`/g, "<code class=\"bg-gray-100 dark:bg-gray-800 dark:text-gray-200 px-1\">$1</code>");
  // links [text](href) — only http(s) URLs
  html = html.replace(
    /\[([^\]]+)\]\((https?:\/\/[^)]+)\)/g,
    (_m, t, href) =>
      `<a href="${href}" target="_blank" rel="noopener noreferrer" class="text-emerald-700 underline">${t}</a>`,
  );
  // bullet lists
  html = html.replace(/(?:^|\n)((?:- .+\n?)+)/g, (_m, block) => {
    const items = block
      .trim()
      .split(/\n/)
      .map((l) => l.replace(/^- /, ""))
      .map((l) => `<li>${l}</li>`)
      .join("");
    return `\n<ul class="list-disc ml-5 my-1">${items}</ul>`;
  });
  // line breaks
  html = html.replace(/\n/g, "<br/>");
  return html;
}

export default function MarkdownEditor({
  value,
  onChange,
  placeholder = "Write something…",
  minRows = 4,
  testId,
}) {
  const [mode, setMode] = useState("write"); // 'write' | 'preview'
  const taRef = useRef(null);

  const wrapSelection = (before, after = before) => {
    const ta = taRef.current;
    if (!ta) return;
    const start = ta.selectionStart;
    const end = ta.selectionEnd;
    const v = value || "";
    const sel = v.slice(start, end) || "";
    const next = `${v.slice(0, start)}${before}${sel}${after}${v.slice(end)}`;
    onChange(next);
    requestAnimationFrame(() => {
      ta.focus();
      ta.selectionStart = start + before.length;
      ta.selectionEnd = end + before.length;
    });
  };

  const onKeyDown = (e) => {
    const cmd = e.ctrlKey || e.metaKey;
    if (cmd && e.key.toLowerCase() === "b") {
      e.preventDefault();
      wrapSelection("**");
    } else if (cmd && e.key.toLowerCase() === "i") {
      e.preventDefault();
      wrapSelection("_");
    } else if (cmd && e.key.toLowerCase() === "k") {
      e.preventDefault();
      wrapSelection("[", "](https://)");
    }
  };

  return (
    <div
      className="border border-gray-300 dark:border-gray-600 bg-white dark:bg-gray-700"
      data-testid={testId || "markdown-editor"}
    >
      <div className="flex items-center justify-between border-b border-gray-200 dark:border-gray-700 px-1 py-1">
        <div className="flex items-center gap-0.5">
          <ToolbarBtn label="Bold (Ctrl/Cmd+B)" onClick={() => wrapSelection("**")}><Bold size={12} /></ToolbarBtn>
          <ToolbarBtn label="Italic (Ctrl/Cmd+I)" onClick={() => wrapSelection("_")}><Italic size={12} /></ToolbarBtn>
          <ToolbarBtn label="Bulleted list" onClick={() => {
            const ta = taRef.current;
            if (!ta) return;
            const start = ta.selectionStart;
            const v = value || "";
            const before = v.slice(0, start);
            const linePrefix = before.endsWith("\n") || before === "" ? "" : "\n";
            const next = `${before}${linePrefix}- ${v.slice(start)}`;
            onChange(next);
          }}><List size={12} /></ToolbarBtn>
          <ToolbarBtn label="Link (Ctrl/Cmd+K)" onClick={() => wrapSelection("[", "](https://)")}><Link2 size={12} /></ToolbarBtn>
        </div>
        <div className="flex items-center gap-0.5">
          <ToolbarBtn
            label="Edit"
            onClick={() => setMode("write")}
            active={mode === "write"}
          ><Pencil size={12} /></ToolbarBtn>
          <ToolbarBtn
            label="Preview"
            onClick={() => setMode("preview")}
            active={mode === "preview"}
          ><Eye size={12} /></ToolbarBtn>
        </div>
      </div>
      {mode === "write" ? (
        <textarea
          ref={taRef}
          rows={minRows}
          value={value || ""}
          placeholder={placeholder}
          onChange={(e) => onChange(e.target.value)}
          onKeyDown={onKeyDown}
          className="w-full px-3 py-2 text-sm focus:outline-none resize-y font-mono leading-relaxed bg-transparent dark:text-gray-100 dark:placeholder-gray-500"
          spellCheck="true"
          data-testid={`${testId || "markdown-editor"}-textarea`}
        />
      ) : (
        <div
          className="px-3 py-2 text-sm prose prose-sm max-w-none min-h-[80px] dark:text-gray-100"
          data-testid={`${testId || "markdown-editor"}-preview`}
          // renderMarkdown HTML-escapes its input first AND only emits a
          // hardcoded subset of tags (h1/h2/h3, strong, em, code, a, li).
          // We additionally run DOMPurify here as defense-in-depth so a
          // future contributor extending the renderer with a careless
          // pattern can't accidentally widen the XSS surface.
          dangerouslySetInnerHTML={{
            __html: DOMPurify.sanitize(
              renderMarkdown(value) || `<span class="text-gray-400">${escapeHtml(placeholder)}</span>`,
              {
                ALLOWED_TAGS: ["h1", "h2", "h3", "strong", "em", "code", "a", "ul", "ol", "li", "p", "br", "span"],
                ALLOWED_ATTR: ["href", "target", "rel", "class"],
                ALLOW_DATA_ATTR: false,
              },
            ),
          }}
        />
      )}
    </div>
  );
}

function ToolbarBtn({ children, label, onClick, active }) {
  return (
    <button
      type="button"
      onClick={onClick}
      title={label}
      className={`px-1.5 py-1 text-gray-600 dark:text-gray-300 hover:bg-gray-100 dark:hover:bg-gray-600 ${active ? "bg-gray-100 dark:bg-gray-600 text-gray-900 dark:text-gray-100" : ""}`}
    >
      {children}
    </button>
  );
}
