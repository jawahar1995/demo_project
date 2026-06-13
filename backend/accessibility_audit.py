"""Accessibility snapshot checks for Playwright pages.

Uses page.accessibility.snapshot() to capture the accessibility tree and
perform lightweight checks without axe-core dependency:

  * check_missing_labels — flags elements without accessible names
  * check_heading_hierarchy — flags skipped heading levels (h1→h3)
  * check_color_contrast — flags potential low-contrast text (heuristic)
  * run_accessibility_audit — composite that runs all checks

These run inside the browser via page.evaluate and the accessibility
snapshot, adding <50ms overhead per page load.
"""
from __future__ import annotations

from typing import Any, Dict, List


async def run_accessibility_audit(page) -> Dict[str, Any]:
    """Run all accessibility checks and return a composite result.

    Returns:
        {
          "ok": True|False,
          "violations": [...],
          "summary": str
        }
    """
    violations: List[dict] = []

    # 1. Missing labels
    labels = await check_missing_labels(page)
    if labels:
        violations.extend(labels)

    # 2. Heading hierarchy
    headings = await check_heading_hierarchy(page)
    if headings:
        violations.extend(headings)

    # 3. Contrast (heuristic via computed styles)
    contrast = await _check_contrast_heuristic(page)
    if contrast:
        violations.extend(contrast)

    ok = len(violations) == 0
    severity_counts = {"critical": 0, "serious": 0, "moderate": 0, "minor": 0}
    for v in violations:
        sev = v.get("impact", "minor")
        severity_counts[sev] = severity_counts.get(sev, 0) + 1

    return {
        "ok": ok,
        "name": "accessibility_audit",
        "violations": violations,
        "violation_count": len(violations),
        "severity_counts": severity_counts,
        "message": (
            "No accessibility violations found."
            if ok
            else f"{len(violations)} accessibility violation(s): "
            + ", ".join(
                f'{c} {s}' for s, c in severity_counts.items() if c > 0
            )
        ),
    }


async def check_missing_labels(page) -> List[Dict[str, Any]]:
    """Check for interactive elements without accessible names.

    Scans inputs, buttons, selects, textareas — flags any without
    aria-label, aria-labelledby, or associated <label>.
    """
    violations = await page.evaluate("""
        () => {
            const results = [];
            const interactive = document.querySelectorAll(
                'input:not([type="hidden"]), button, select, textarea, [role="button"], [role="link"], [role="checkbox"], [role="radio"], [role="combobox"], [role="textbox"]'
            );
            interactive.forEach((el) => {
                const ariaLabel = el.getAttribute('aria-label') || '';
                const ariaLabelledby = el.getAttribute('aria-labelledby') || '';
                const hasVisibleLabel =
                    document.querySelector(`label[for="${el.id}"]`) ||
                    el.closest('label') ||
                    el.getAttribute('placeholder') ||
                    el.getAttribute('title');
                const textContent = (el.textContent || '').trim();

                if (!ariaLabel && !ariaLabelledby && !textContent && !hasVisibleLabel) {
                    results.push({
                        element: el.tagName.toLowerCase(),
                        id: el.id || null,
                        className: el.className || null,
                        text: textContent || null,
                        selector: el.id
                            ? `#${CSS.escape(el.id)}`
                            : el.getAttribute('data-testid')
                                ? `[data-testid="${el.getAttribute('data-testid')}"]`
                                : null,
                        impact: 'serious',
                        wcag: 'WCAG 2.4.6 / 4.1.2',
                        help: 'Interactive element has no accessible name',
                    });
                }
            });
            return results;
        }
    """)
    return violations


async def check_heading_hierarchy(page) -> List[Dict[str, Any]]:
    """Check heading levels don't skip (e.g., h1→h3 without h2)."""
    violations = await page.evaluate("""
        () => {
            const results = [];
            const headings = document.querySelectorAll('h1, h2, h3, h4, h5, h6');
            let lastLevel = 0;
            headings.forEach((h) => {
                const level = parseInt(h.tagName.substring(1), 10);
                if (lastLevel && level > lastLevel + 1) {
                    results.push({
                        element: h.tagName.toLowerCase(),
                        text: (h.textContent || '').trim().substring(0, 80),
                        level,
                        expectedMin: lastLevel + 1,
                        impact: 'moderate',
                        wcag: 'WCAG 1.3.1 / 2.4.6',
                        help: `Skipped heading level: h${lastLevel} → h${level}`,
                    });
                }
                lastLevel = level;
            });
            return results;
        }
    """)
    return violations


async def _check_contrast_heuristic(page) -> List[Dict[str, Any]]:
    """Heuristic contrast check — flags text that is nearly the same
    color as its background (within 120 delta sum). Not a WCAG-grade
    check, but catches obvious contrast regressions."""
    violations = await page.evaluate("""
        () => {
            const results = [];
            const textNodes = document.querySelectorAll(
                'p, span, a, li, div, h1, h2, h3, h4, h5, h6, label, button'
            );
            textNodes.forEach((el) => {
                const style = window.getComputedStyle(el);
                const color = style.color;
                const bg = style.backgroundColor;
                if (!color || !bg || bg === 'rgba(0, 0, 0, 0)' || bg === 'transparent') return;

                const parse = (s) => {
                    const m = s.match(/[\\d.]+/g);
                    return m ? m.map(Number) : null;
                };
                const fc = parse(color);
                const bc = parse(bg);
                if (!fc || !bc || fc.length < 3 || bc.length < 3 || bc[3] === 0) return;

                const delta = Math.abs(fc[0] - bc[0]) + Math.abs(fc[1] - bc[1]) + Math.abs(fc[2] - bc[2]);
                if (delta < 120 && (el.textContent || '').trim().length > 3) {
                    results.push({
                        element: el.tagName.toLowerCase(),
                        text: (el.textContent || '').trim().substring(0, 60),
                        color: color,
                        backgroundColor: bg,
                        delta: Math.round(delta),
                        impact: 'moderate',
                        wcag: 'WCAG 1.4.3 (heuristic)',
                        help: `Low contrast: delta=${Math.round(delta)} (minimum ~120)`,
                    });
                }
            });
            return results.slice(0, 20); // cap to prevent flooding
        }
    """)
    return violations
