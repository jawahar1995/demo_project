"""Heuristic visual-alignment checks.

These run inside Playwright (in-page DOM evaluation) and answer the
question 'does the page LOOK broken?' without needing a per-pixel
baseline. Three checks today:

  * `check_no_overlap(page, targets)` — verifies that the bounding
    boxes of N "important" elements do not intersect. Catches the
    classic regression where a CSS change drops a button on top of
    another button.
  * `check_in_viewport(page, target)` — verifies the element is
    visible without scrolling. Catches the case where a primary CTA
    moves below the fold on a particular viewport size.
  * `check_no_text_overflow(page, target)` — verifies that text fits
    inside its container (`scrollWidth <= clientWidth + tolerance`).
    Catches truncated or escaping copy.

All three use the same underlying Playwright trick: run a small JS
snippet via `page.evaluate(...)` that returns booleans / measurements,
keeping the runtime overhead in the low tens of ms per check.

Targets are accepted in two forms:
  - CSS selector string: passed straight to `document.querySelector`.
  - Semantic target dict ({role, name, ...}): resolved via the runner's
    semantic_locator first, then handed to JS as a CSS selector.

Each check returns a dict suitable to be inlined into the step_result:

    {
      "ok": True | False,
      "name": "no_overlap",
      "details": { "elements": [...], "overlaps": [...] },
      "message": "Sign in and Sign up buttons overlap by 18px"
    }

The composite `assert_visual_layout(page, targets)` runs all three on
every supplied target and returns one combined result.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence


# A small tolerance (in CSS pixels) — sub-pixel rounding causes
# spurious overlap reports on certain devices. Empirically, 1px is
# tight enough to catch real bugs and loose enough to avoid noise.
OVERLAP_TOLERANCE_PX = 1


async def _bbox(page, selector: str) -> Optional[Dict[str, float]]:
    """Return getBoundingClientRect for a selector, or None if missing
    / not in DOM. Defensive — never raises so a missing element just
    fails the check politely."""
    try:
        rect = await page.evaluate(
            """
            (sel) => {
                const el = document.querySelector(sel);
                if (!el) return null;
                const r = el.getBoundingClientRect();
                return {
                    x: r.x, y: r.y,
                    width: r.width, height: r.height,
                    right: r.right, bottom: r.bottom,
                    scrollWidth: el.scrollWidth,
                    clientWidth: el.clientWidth,
                    scrollHeight: el.scrollHeight,
                    clientHeight: el.clientHeight,
                };
            }
            """,
            selector,
        )
    except Exception:
        return None
    return rect


async def _viewport(page) -> Dict[str, int]:
    try:
        return await page.evaluate(
            "() => ({ w: window.innerWidth, h: window.innerHeight })"
        )
    except Exception:
        return {"w": 1280, "h": 720}


def _intersects(a: Dict[str, float], b: Dict[str, float], tol: int = OVERLAP_TOLERANCE_PX) -> bool:
    if not a or not b:
        return False
    return not (
        a["right"] - tol <= b["x"]
        or b["right"] - tol <= a["x"]
        or a["bottom"] - tol <= b["y"]
        or b["bottom"] - tol <= a["y"]
    )


# ---- the three checks -------------------------------------------------


async def check_no_overlap(page, targets: Sequence[str]) -> Dict[str, Any]:
    """Pairwise overlap check. Returns ok=False at first overlap so
    the result is small even on busy pages."""
    rects = []
    for sel in targets:
        bb = await _bbox(page, sel)
        rects.append({"selector": sel, "rect": bb})

    overlaps = []
    for i in range(len(rects)):
        for j in range(i + 1, len(rects)):
            ra = rects[i]["rect"]
            rb = rects[j]["rect"]
            if ra and rb and _intersects(ra, rb):
                overlaps.append({
                    "a": rects[i]["selector"],
                    "b": rects[j]["selector"],
                    "rect_a": _round_rect(ra),
                    "rect_b": _round_rect(rb),
                })

    if overlaps:
        first = overlaps[0]
        return {
            "ok": False,
            "name": "no_overlap",
            "details": {"overlaps": overlaps},
            "message": (
                f"Visual overlap: {first['a']} and {first['b']} share "
                f"the same screen area."
            ),
        }
    return {
        "ok": True,
        "name": "no_overlap",
        "details": {"elements": [r["selector"] for r in rects if r["rect"]]},
        "message": (
            f"No overlap between {len(rects)} target element(s)."
        ),
    }


async def check_in_viewport(page, target: str) -> Dict[str, Any]:
    """Verify the element is visible without scrolling — top in the
    viewport, bottom not past the bottom edge."""
    bb = await _bbox(page, target)
    vp = await _viewport(page)
    if not bb:
        return {
            "ok": False,
            "name": "in_viewport",
            "details": {"selector": target},
            "message": f"Could not locate element '{target}'.",
        }
    in_vp = (
        bb["y"] >= 0
        and bb["x"] >= 0
        and bb["bottom"] <= vp["h"]
        and bb["right"] <= vp["w"]
    )
    if in_vp:
        return {
            "ok": True,
            "name": "in_viewport",
            "details": {"selector": target, "rect": _round_rect(bb)},
            "message": f"'{target}' is fully in the viewport.",
        }
    return {
        "ok": False,
        "name": "in_viewport",
        "details": {
            "selector": target,
            "rect": _round_rect(bb),
            "viewport": vp,
        },
        "message": (
            f"'{target}' is outside the viewport "
            f"(y={int(bb['y'])}, bottom={int(bb['bottom'])}, "
            f"viewport height={vp['h']})."
        ),
    }


async def check_no_text_overflow(page, target: str) -> Dict[str, Any]:
    """Element should not need to scroll horizontally to show its
    text. scrollWidth > clientWidth means the content overflowed and
    is hidden / clipped."""
    bb = await _bbox(page, target)
    if not bb:
        return {
            "ok": False,
            "name": "no_text_overflow",
            "details": {"selector": target},
            "message": f"Could not locate '{target}'.",
        }
    if bb["scrollWidth"] <= bb["clientWidth"] + OVERLAP_TOLERANCE_PX:
        return {
            "ok": True,
            "name": "no_text_overflow",
            "details": {
                "selector": target,
                "scrollWidth": bb["scrollWidth"],
                "clientWidth": bb["clientWidth"],
            },
            "message": f"'{target}' content fits within its container.",
        }
    return {
        "ok": False,
        "name": "no_text_overflow",
        "details": {
            "selector": target,
            "scrollWidth": bb["scrollWidth"],
            "clientWidth": bb["clientWidth"],
            "overflow_px": bb["scrollWidth"] - bb["clientWidth"],
        },
        "message": (
            f"'{target}' overflows by "
            f"{int(bb['scrollWidth'] - bb['clientWidth'])}px — "
            f"text is being clipped."
        ),
    }


# ---- composite -------------------------------------------------------


async def assert_visual_layout(
    page,
    targets: Sequence[str],
    *,
    primary: Optional[str] = None,
) -> Dict[str, Any]:
    """Run all three heuristic checks against `targets`.

      * `no_overlap` runs across the whole list.
      * `in_viewport` runs against `primary` (if given) — the canonical
        CTA that must be reachable without scrolling.
      * `no_text_overflow` runs against every target.

    Returns a single composite result with `ok=False` if ANY sub-check
    failed plus a list of per-check details so the UI can render them
    individually.
    """
    sub_results = []

    if len(targets) >= 2:
        sub_results.append(await check_no_overlap(page, list(targets)))
    if primary:
        sub_results.append(await check_in_viewport(page, primary))
    for t in targets:
        sub_results.append(await check_no_text_overflow(page, t))

    failures = [r for r in sub_results if not r.get("ok")]
    return {
        "ok": not failures,
        "name": "visual_layout",
        "details": {"sub_checks": sub_results},
        "message": (
            f"All {len(sub_results)} layout check(s) passed."
            if not failures
            else f"{len(failures)} of {len(sub_results)} layout check(s) failed: "
            + "; ".join(f.get("message", f.get("name")) for f in failures[:3])
        ),
    }


# ---- helpers ---------------------------------------------------------


def _round_rect(r: Dict[str, float]) -> Dict[str, int]:
    """Trim sub-pixel noise from a rect so report payloads stay clean."""
    return {
        "x": round(r["x"]),
        "y": round(r["y"]),
        "width": round(r["width"]),
        "height": round(r["height"]),
    }


# ---- semantic-target adapter ----------------------------------------


async def resolve_target_to_selector(page, target: Any) -> Optional[str]:
    """Accept either a CSS selector string or a {role, name, intent}
    dict and return a CSS selector usable in document.querySelector.

    Semantic targets resolve via the existing semantic_locator → that
    yields a Playwright Locator; we materialise its first match's
    `outerHTML` and derive a stable CSS path on the spot. For
    accessibility-tree matches without a stable selector (uncommon) we
    fall back to a synthesised text= match which Playwright's
    `page.evaluate` understands via `document.evaluate` XPath.
    """
    if isinstance(target, str):
        return target
    if not isinstance(target, dict):
        return None

    from semantic_locator import resolve_to_locator

    try:
        loc = await resolve_to_locator(page, target)
        if loc is None:
            return None
        # Ask the page for a unique CSS selector for this element. The
        # snippet tries [data-testid], then id, then a structural
        # nth-child path — same heuristic Chrome DevTools uses.
        css = await loc.first.evaluate(
            """
            (el) => {
                if (!el) return null;
                if (el.dataset && el.dataset.testid)
                    return `[data-testid="${el.dataset.testid}"]`;
                if (el.id) return `#${CSS.escape(el.id)}`;
                const parts = [];
                let n = el;
                while (n && n.nodeType === 1 && n.tagName !== 'HTML') {
                    let part = n.tagName.toLowerCase();
                    const sib = Array.from(n.parentNode ? n.parentNode.children : [])
                        .filter(c => c.tagName === n.tagName);
                    if (sib.length > 1) {
                        const idx = sib.indexOf(n) + 1;
                        part += `:nth-of-type(${idx})`;
                    }
                    parts.unshift(part);
                    n = n.parentElement;
                    if (parts.length > 8) break;
                }
                return parts.join(' > ');
            }
            """
        )
        return css
    except Exception:
        return None


# P1 — Visual regression (pixel-level screenshot comparison).
# Compares the current page screenshot to a stored baseline and flags
# differences above a configurable threshold. Uses Pillow (already in
# requirements.txt) for per-pixel diff computation.

async def check_visual_diff(
    page,
    baseline_path: str,
    *,
    threshold: float = 0.005,
    diff_path: Optional[str] = None,
    current_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Compare current page screenshot to a baseline image.

    Args:
        page: Playwright Page
        baseline_path: Absolute path to the baseline .png file
        threshold: Fraction of different pixels allowed (0.0 = exact match)
        diff_path: If provided, writes a red-highlighted diff image here

    Returns:
        {
          "ok": bool,
          "name": "visual_diff",
          "total_pixels": int,
          "diff_pixels": int,
          "diff_ratio": float,
          "threshold": float,
          "message": str
        }
    """
    import io
    from pathlib import Path
    from PIL import Image
    import base64

    baseline_file = Path(baseline_path)
    if not baseline_file.exists():
        return {
            "ok": False,
            "name": "visual_diff",
            "total_pixels": 0,
            "diff_pixels": 0,
            "diff_ratio": 1.0,
            "threshold": threshold,
            "message": f"Baseline image not found: {baseline_path}",
        }

    screenshot_bytes = await page.screenshot(type="png", full_page=False)
    if current_path:
        try:
            Path(current_path).parent.mkdir(parents=True, exist_ok=True)
            Path(current_path).write_bytes(screenshot_bytes)
        except OSError:
            pass
    current = Image.open(io.BytesIO(screenshot_bytes)).convert("RGB")
    baseline = Image.open(str(baseline_file)).convert("RGB")

    if current.size != baseline.size:
        return {
            "ok": False,
            "name": "visual_diff",
            "total_pixels": current.size[0] * current.size[1],
            "diff_pixels": -1,
            "diff_ratio": 1.0,
            "threshold": threshold,
            "message": (
                f"Size mismatch: current {current.size[0]}x{current.size[1]} "
                f"vs baseline {baseline.size[0]}x{baseline.size[1]}"
            ),
        }

    diff_pixels = 0
    total = current.size[0] * current.size[1]
    diff_img = None

    if diff_path:
        diff_img = Image.new("RGB", current.size, (255, 255, 255))
        diff_pixels = 0

    px_current = current.load()
    px_baseline = baseline.load()
    if diff_img:
        px_diff = diff_img.load()

    for y in range(current.size[1]):
        for x in range(current.size[0]):
            cr, cg, cb = px_current[x, y]
            br, bg, bb = px_baseline[x, y]
            delta = abs(cr - br) + abs(cg - bg) + abs(cb - bb)
            if delta > 30:
                diff_pixels += 1
                if diff_img:
                    px_diff[x, y] = (255, 0, 0)
            elif diff_img:
                px_diff[x, y] = px_current[x, y]

    if diff_img and diff_path:
        diff_img.save(diff_path, "PNG")

    diff_ratio = diff_pixels / total if total else 0
    ok = diff_ratio <= threshold

    return {
        "ok": ok,
        "name": "visual_diff",
        "total_pixels": total,
        "diff_pixels": diff_pixels,
        "diff_ratio": round(diff_ratio, 6),
        "threshold": threshold,
        "message": (
            f"Visual diff: {diff_pixels} pixels differ ({diff_ratio:.2%}) "
            f"— {'OK' if ok else 'FAILED'} (threshold {threshold:.2%})"
        ),
    }


__all__ = [
    "check_no_overlap",
    "check_in_viewport",
    "check_no_text_overflow",
    "assert_visual_layout",
    "resolve_target_to_selector",
    "check_visual_diff",
]
