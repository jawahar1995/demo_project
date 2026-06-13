"""Page inventory helpers — HTML fetching, parsing, and snapshot condensing."""
from __future__ import annotations

import re
from typing import Dict, Any, List

# ---- inventory ---------------------------------------------------------

_INVENTORY_TAGS = ("form", "input", "textarea", "select", "button", "a", "h1", "h2", "h3")


async def _fetch_html_static(url: str) -> str:
    """httpx-only fetch. Fast and cheap; doesn't run JS."""
    import httpx

    try:
        async with httpx.AsyncClient(
            timeout=20.0, follow_redirects=True
        ) as client:
            r = await client.get(
                url, headers={"User-Agent": "Mozilla/5.0 Greenlight"}
            )
            return r.text or ""
    except Exception as e:
        return f"<!-- fetch error: {e} -->"


async def _fetch_html_via_playwright(url: str) -> str:
    """Render the URL with Playwright + chromium so SPAs (React /
    Vue / Angular) execute their JS before we look at the DOM. Used as
    a fallback when the static fetch returned almost no interactive
    elements. Costs ~3–5 s on first call (chromium boot) and ~1 s
    after that since the browser_bootstrap module caches the binary
    location."""
    from playwright.async_api import async_playwright
    from browser_bootstrap import launch_chromium, is_headless

    async with async_playwright() as p:
        browser = await launch_chromium(
            p, headless=is_headless(),
            args=["--no-sandbox", "--disable-dev-shm-usage"],
        )
        try:
            ctx = await browser.new_context(
                user_agent="Mozilla/5.0 Greenlight"
            )
            page = await ctx.new_page()
            try:
                await page.goto(url, timeout=20000, wait_until="domcontentloaded")
                # Give SPA frameworks a moment to hydrate.
                try:
                    await page.wait_for_load_state(
                        "networkidle", timeout=5000
                    )
                except Exception:
                    pass
                return await page.content()
            finally:
                await ctx.close()
        finally:
            try:
                await browser.close()
            except Exception:
                pass


async def inventory_page(url: str) -> Dict[str, Any]:
    """Walk the page once and return a structural inventory.

    Pure data — no LLM. Two consumers:
      * The next-phase prompts (LLM doesn't have to count things).
      * The UI's "What I see on the page" panel — which renders the
        `highlights` list as human-readable observations (e.g.
        "Sign-in form (email + password)", "Primary CTA: Sign in")
        instead of bare counts. Counts are still kept for the chip row.

    Robustness:
      1. httpx GET (cheap, fast — covers static sites).
      2. If the body has near-zero interactive elements, the URL is
         almost certainly an SPA shell (React / Vue / Angular). Fall
         back to a Playwright fetch that lets the JS run and returns
         the rendered DOM.
    """
    inv: Dict[str, Any] = {
        "url": url,
        "title": "",
        "meta_description": "",
        "forms": 0,
        "inputs": 0,
        "buttons": 0,
        "links": 0,
        "headings": 0,
        "input_types": {},
        "form_signatures": [],
        "journey_hint": None,
        "highlights": [],
        "snapshot": "",
        "rendered_via": "httpx",
    }
    if not url:
        return inv

    html = await _fetch_html_static(url)
    interactive = _count_interactive(html)
    if interactive < 4:
        try:
            html = await _fetch_html_via_playwright(url)
            inv["rendered_via"] = "playwright"
        except Exception as e:
            inv["snapshot"] = f"[SPA fallback failed: {e}; using static HTML only]"

    parsed = _inventory_from_html(html, url)
    inv.update(parsed)
    return inv


def _count_interactive(html: str) -> int:
    """Cheap structural check — used by SPA detection. Avoids the
    full BeautifulSoup walk."""
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html or "", "html.parser")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    return (
        len(soup.find_all(["button", "form", "input"]))
        + len(soup.find_all("a"))
    )


def _inventory_from_html(html: str, url: str) -> Dict[str, Any]:
    """Pure HTML → inventory transform. Reused by:
      * `inventory_page` for the orchestrator's entry-page surface.
      * `journey_crawler._visit_and_inventory` for each downstream
        surface in a multi-page journey.

    Returns the same shape `inventory_page` exposes, minus
    `rendered_via` (caller fills that in)."""
    from bs4 import BeautifulSoup

    bag: Dict[str, Any] = {
        "title": "",
        "meta_description": "",
        "forms": 0,
        "inputs": 0,
        "buttons": 0,
        "links": 0,
        "headings": 0,
        "input_types": {},
        "form_signatures": [],
        "journey_hint": None,
        "highlights": [],
        "snapshot": "",
    }

    soup = BeautifulSoup(html or "", "html.parser")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()

    if soup.title and soup.title.string:
        bag["title"] = soup.title.string.strip()
    md = soup.find("meta", attrs={"name": "description"})
    if md and md.get("content"):
        bag["meta_description"] = md["content"]

    bag["forms"] = len(soup.find_all("form"))
    bag["buttons"] = len(soup.find_all("button"))
    bag["links"] = len(soup.find_all("a"))
    bag["headings"] = len(soup.find_all(["h1", "h2", "h3"]))

    # Per-input-type histogram
    type_counts: Dict[str, int] = {}
    for el in soup.find_all(["input", "textarea", "select"]):
        t = (el.get("type") or el.name or "text").lower()
        type_counts[t] = type_counts.get(t, 0) + 1
        bag["inputs"] += 1
    bag["input_types"] = type_counts

    # Form signatures (cheap journey hints)
    from journey_labeller import _inputs_to_signature  # type: ignore

    for f in soup.find_all("form"):
        inputs_meta = []
        for el in f.find_all(["input", "textarea", "select"]):
            inputs_meta.append({
                "type": el.get("type") or el.name,
                "name": el.get("name") or "",
                "label": "",
                "id": el.get("id") or "",
                "placeholder": el.get("placeholder") or "",
            })
        sig = _inputs_to_signature(inputs_meta)
        for s in sig:
            if s not in bag["form_signatures"]:
                bag["form_signatures"].append(s)

    # Cheap journey hint
    haystack = " ".join([
        (url or "").lower(),
        (bag["title"] or "").lower(),
        (bag["meta_description"] or "").lower(),
    ])
    for hint, kw in [
        ("signin", r"\b(sign[- ]?in|log[- ]?in|login)\b"),
        ("signup", r"\b(sign[- ]?up|register|create account)\b"),
        ("checkout", r"\b(checkout|cart|payment|billing)\b"),
        ("settings", r"\b(settings|preferences|profile|account)\b"),
        ("dashboard", r"\b(dashboard|overview)\b"),
        ("search", r"\b(search|results)\b"),
    ]:
        if re.search(kw, haystack, re.IGNORECASE):
            bag["journey_hint"] = hint
            break

    # Condensed text snapshot for downstream LLM prompts. We build this
    # from the already-parsed soup rather than re-fetching the URL —
    # works the same for both single-page inventory and the journey
    # crawler's per-surface inventory.
    bag["snapshot"] = _condense_snapshot(soup)[:4000]

    # --- highlights: human-readable observations for the UI ---
    highlights: List[str] = []

    for f in soup.find_all("form")[:5]:
        labels = []
        for el in f.find_all(["input", "textarea", "select"])[:8]:
            t = (el.get("type") or el.name or "text").lower()
            nm = (
                el.get("name")
                or el.get("id")
                or el.get("placeholder")
                or t
            )
            if t == "password":
                labels.append("password")
            elif t == "email":
                labels.append("email")
            elif t in ("submit", "hidden"):
                continue
            else:
                labels.append(_friendly_field_name(nm))
        if labels:
            seen, dedup = set(), []
            for l in labels:
                if l not in seen:
                    seen.add(l)
                    dedup.append(l)
            kind = _form_kind(dedup)
            highlights.append(f"{kind} ({' + '.join(dedup[:5])})")

    cta_text = ""
    for b in soup.find_all("button"):
        txt = b.get_text(strip=True)
        if txt and len(txt) <= 24:
            cta_text = txt
            break
    if not cta_text:
        for a in soup.find_all("a"):
            txt = a.get_text(strip=True)
            cls = " ".join(a.get("class") or [])
            if txt and ("btn" in cls.lower() or "button" in cls.lower()):
                cta_text = txt
                break
    if cta_text:
        highlights.append(f"Primary action: {cta_text}")

    for a in soup.find_all("a"):
        txt = a.get_text(strip=True).lower()
        if txt in ("forgot password", "forgot password?", "sign up", "create account",
                   "log in", "sign in", "continue", "help", "contact"):
            highlights.append(f"Link: {a.get_text(strip=True)}")
            if len(highlights) > 8:
                break

    bag["highlights"] = highlights[:10]
    return bag


def _condense_snapshot(soup) -> str:
    """Compact text dump of the page — title, headings, buttons, links,
    inputs, forms — suitable for feeding into an LLM prompt. Same shape
    as `ai_service.fetch_page_snapshot` returned, just sourced from a
    pre-parsed soup so we don't double-fetch."""
    title = soup.title.string.strip() if soup.title and soup.title.string else ""
    md = soup.find("meta", attrs={"name": "description"})
    meta_desc = (md["content"] if md and md.get("content") else "")

    headings = [h.get_text(strip=True) for h in soup.find_all(["h1", "h2", "h3"])][:30]
    links = []
    for a in soup.find_all("a", href=True)[:40]:
        txt = a.get_text(strip=True)
        if txt:
            links.append(f"{txt} -> {a['href']}")
    buttons = [b.get_text(strip=True) for b in soup.find_all(["button"])][:30]
    inputs = []
    for i in soup.find_all(["input", "textarea", "select"])[:30]:
        kind = i.get("type") or i.name
        nm = i.get("name") or i.get("id") or i.get("placeholder") or ""
        inputs.append(f"{kind}:{nm}")
    forms = []
    for f in soup.find_all("form")[:10]:
        forms.append(f"action={f.get('action', '')} method={f.get('method', 'get')}")

    return (
        f"TITLE: {title}\n"
        f"DESCRIPTION: {meta_desc}\n\n"
        f"HEADINGS:\n- " + "\n- ".join(headings) + "\n\n"
        f"BUTTONS:\n- " + "\n- ".join(buttons) + "\n\n"
        f"LINKS:\n- " + "\n- ".join(links) + "\n\n"
        f"INPUTS:\n- " + "\n- ".join(inputs) + "\n\n"
        f"FORMS:\n- " + "\n- ".join(forms)
    )


def _friendly_field_name(raw: str) -> str:
    """Turn 'first_name' / 'firstName' / 'fname' into 'First name'.
    Used for the 'Sign-up form (first name + email + password)' style
    descriptions in the highlights list."""
    if not raw:
        return "field"
    s = re.sub(r"[_\-]+", " ", raw)
    s = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", s)  # camelCase split
    s = s.strip().lower()
    # Common abbreviation expansions for nicer output.
    abbrev = {
        "fname": "first name", "lname": "last name",
        "ph": "phone", "tel": "phone", "addr": "address",
        "pwd": "password", "pw": "password",
        "uid": "user id", "username": "username",
    }
    return abbrev.get(s, s)


def _form_kind(field_names: List[str]) -> str:
    """Guess a friendly form name from its inputs. The point isn't
    perfect classification — just a label that's nicer than 'Form'."""
    s = set(f.lower() for f in field_names)
    if {"email", "password"}.issubset(s):
        if "name" in s or "first name" in s or "username" in s:
            return "Sign-up form"
        return "Sign-in form"
    if "password" in s and ("email" in s or "username" in s):
        return "Sign-in form"
    if {"card", "cvv"} & s or {"card number", "cvv"} & s:
        return "Payment form"
    if "search" in s or "query" in s or "q" in s:
        return "Search box"
    if "comment" in s or "message" in s:
        return "Comment / message form"
    return "Form"


# ---- LLM phase 2: page understanding ----------------------------------
