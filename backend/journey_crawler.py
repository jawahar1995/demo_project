"""Multi-surface journey crawler.



The single-page inventory in plan_orchestrator never gets past the

front door of an SPA. For real apps the interesting test surfaces sit

*behind* a sign-up / sign-in flow. This module starts at the project's

entry URL and walks the canonical journey:



    Marketing (entry) → Sign up → Sign in → Dashboard → ...



…by detecting "journey links" (anchors / buttons whose visible text

matches signup, signin, get-started, continue, dashboard) and visiting

each in a fresh Playwright context. Each visited URL becomes one

`Surface` — a small inventory the orchestrator hands the LLM as

multi-page context so it can write cases that span the whole flow.



Why heuristic-based and not LLM-based path selection? Because we want

this phase deterministic and free. The LLM gets the multi-surface

inventory in step 2 (page understanding) and from there does its job —

plan areas + cases. Cheap routing layer, smart authoring layer.



Public API:



    surfaces = await discover_journey_surfaces(start_url)

    # → [

    #     Surface(role="entry",   url=..., highlights=[...], snapshot=...),

    #     Surface(role="signup",  url=..., highlights=[...], snapshot=...),

    #     Surface(role="signin",  url=..., highlights=[...], snapshot=...),

    #     Surface(role="feature", url=..., highlights=[...], snapshot=...),

    #   ]

"""

from __future__ import annotations



import logging

import re

from dataclasses import dataclass, field

from typing import Any, Dict, List, Optional, Sequence, Tuple

from urllib.parse import urljoin, urlparse



logger = logging.getLogger("greenlight.journey")





# ---- journey-link catalogue ------------------------------------------



# Each entry: (role, regex on visible text). Order matters — the first

# matching role wins. Roles are surfaced to the orchestrator's prompts

# so the LLM knows whether a surface is a signup, signin, dashboard,

# etc.

_LINK_PATTERNS: List[Tuple[str, re.Pattern]] = [

    ("signup",    re.compile(r"\b(sign[\s-]?up|create\s+account|get\s+started|register|join(\s+now)?|try\s+free|start\s+free|free\s+trial)\b", re.IGNORECASE)),

    ("signin",    re.compile(r"\b(sign[\s-]?in|log[\s-]?in|login|continue\s+with\s+email|my\s+account)\b", re.IGNORECASE)),

    ("dashboard", re.compile(r"\b(dashboard|home|overview|app|console|projects|workspace)\b", re.IGNORECASE)),

    ("settings",  re.compile(r"\b(settings|preferences|account|profile|team)\b", re.IGNORECASE)),

    ("pricing",   re.compile(r"\b(pricing|plans|upgrade|billing)\b", re.IGNORECASE)),

    ("docs",      re.compile(r"\b(docs|documentation|guide|help|api)\b", re.IGNORECASE)),

]



# Fallback URL guessing — tried when fewer than 2 surfaces were found

# via link/button detection. Common SaaS route patterns.

_GUESS_ROUTES: List[Tuple[str, str]] = [

    ("signup", "/signup"),

    ("signup", "/register"),

    ("signup", "/get-started"),

    ("signin", "/signin"),

    ("signin", "/login"),

    ("dashboard", "/dashboard"),

    ("dashboard", "/app"),

]





def _role_to_button_pattern(role: str):

    """Convert a journey role to a Playwright get_by_role name pattern."""

    import re as _re

    mapping = {

        "signup": _re.compile(r"sign up|get started|create account|register|try free|start free|join", _re.IGNORECASE),

        "signin": _re.compile(r"sign in|log in|login|continue", _re.IGNORECASE),

        "dashboard": _re.compile(r"dashboard|home|overview|app", _re.IGNORECASE),

        "settings": _re.compile(r"settings|preferences|account|profile", _re.IGNORECASE),

        "pricing": _re.compile(r"pricing|plans|upgrade|billing", _re.IGNORECASE),

        "docs": _re.compile(r"docs|documentation|guide|help", _re.IGNORECASE),

    }

    return mapping.get(role, _re.compile(r".*"))

# nav links doesn't turn into a 5-minute discover phase. Order of

# preference comes from _LINK_PATTERNS — first hits win.

DEFAULT_MAX_SURFACES = 5





# ---- Surface dataclass ----------------------------------------------





@dataclass

class Surface:

    role: str                         # "entry" | "signup" | "signin" | "dashboard" | "settings" | "pricing" | "docs" | "feature"

    url: str

    title: str = ""

    meta_description: str = ""

    highlights: List[str] = field(default_factory=list)  # human-readable observations

    forms: int = 0

    inputs: int = 0

    buttons: int = 0

    links: int = 0

    headings: int = 0

    form_signatures: List[str] = field(default_factory=list)

    accessible_from: Optional[str] = None  # the role of the surface we navigated FROM

    snapshot: str = ""                # condensed text for downstream LLM prompts

    semantic_inventory: List[Dict[str, str]] = field(default_factory=list)  # a11y tree {role, name} pairs

    visible_text: str = ""            # visible text content for assertion generation

    screenshot_b64: str = ""          # compact JPEG screenshot of the surface

    api_endpoints: List[Dict[str, Any]] = field(default_factory=list)  # intercepted XHR/fetch calls



    def to_dict(self) -> Dict[str, Any]:

        return {

            "role": self.role,

            "url": self.url,

            "title": self.title,

            "meta_description": self.meta_description,

            "highlights": self.highlights,

            "forms": self.forms,

            "inputs": self.inputs,

            "buttons": self.buttons,

            "links": self.links,

            "headings": self.headings,

            "form_signatures": self.form_signatures,

            "accessible_from": self.accessible_from,

            "snapshot": self.snapshot,

            "semantic_inventory": self.semantic_inventory[:100],

            "visible_text": self.visible_text[:2000],

            "screenshot_b64": self.screenshot_b64,

            "api_endpoints": self.api_endpoints[:50],

        }





# ---- main entry point -----------------------------------------------





async def discover_journey_surfaces(

    start_url: str,

    *,

    db=None,

    project: Optional[Dict[str, Any]] = None,

    max_surfaces: int = DEFAULT_MAX_SURFACES,

    timeout_per_page_ms: int = 15000,

) -> List[Surface]:

    """Walk the user journey starting at `start_url`. Returns a list of

    `Surface` — one per visited page — including the entry page itself.



    Pipeline:

      1. Boot Playwright, render start_url, build the entry Surface.

      2. Scan the rendered DOM (static + click-and-wait) for journey

         links and visit each in priority order.

      3. **(Opt-in) Auto-signup pass.** When project.auto_discovery_signup

         is True AND a signup surface was found, fill + submit the

         signup form with generated credentials, capture cookie state,

         persist creds to project.env_vars, and crawl up to 4 more

         **authenticated** surfaces so the LLM can plan post-auth tests.



    Same-origin only — we never follow off-site links so the AI doesn't

    end up writing cases against twitter.com.

    """

    from playwright.async_api import async_playwright

    from browser_bootstrap import launch_chromium, is_headless



    if not start_url:

        return []



    surfaces: List[Surface] = []

    seen_urls: set[str] = set()

    origin = _origin_of(start_url)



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



            # 1. Entry surface

            entry = await _visit_and_inventory(

                page, start_url, role="entry",

                timeout_ms=timeout_per_page_ms,

            )

            if entry:

                surfaces.append(entry)

                seen_urls.add(_normalise_url(entry.url))



                # 2. Detect candidate journey links from the rendered DOM.

                candidates = await _detect_journey_links(page, origin)

                logger.info(

                    "Journey crawl found %d candidate links from %s",

                    len(candidates), start_url,

                )



                # 3. Visit candidates in priority order. We visit by

                # role rather than DOM order — signup before dashboard

                # before docs. Stop when we hit max_surfaces.

                # Candidates with url="::click::" are button-based SPA

                # navigation triggers — we click the button and

                # inventory whatever page we land on.

                for role, target_url in _prioritise(candidates):

                    if len(surfaces) >= max_surfaces:

                        break

                    if target_url == "::click::":

                        # Button-based navigation: find and click the

                        # button on the current page, wait for

                        # navigation, then inventory the new URL.

                        try:

                            btn_text_pat = _role_to_button_pattern(role)

                            btn = page.get_by_role("button", name=btn_text_pat)

                            if await btn.count() > 0:

                                await btn.first.click(timeout=5000)

                                await page.wait_for_timeout(1500)

                                try:

                                    await page.wait_for_load_state("networkidle", timeout=5000)

                                except Exception:

                                    pass

                                actual_url = page.url

                                norm = _normalise_url(actual_url)

                                if norm in seen_urls:

                                    continue

                                seen_urls.add(norm)

                                surf = await _visit_and_inventory(

                                    page, actual_url, role=role,

                                    accessible_from="entry",

                                    timeout_ms=timeout_per_page_ms,

                                )

                                if surf:

                                    surfaces.append(surf)

                        except Exception as e:

                            logger.warning("Button click for role %s failed: %s", role, e)

                        continue

                    norm = _normalise_url(target_url)

                    if norm in seen_urls:

                        continue

                    if _origin_of(target_url) != origin:

                        continue

                    seen_urls.add(norm)

                    surf = await _visit_and_inventory(

                        page, target_url, role=role,

                        accessible_from="entry",

                        timeout_ms=timeout_per_page_ms,

                    )

                    if surf:

                        surfaces.append(surf)



                # If we found fewer than 2 surfaces, try common route

                # patterns — many SaaS apps use predictable URL paths.

                if len(surfaces) < 2:

                    for guess_role, guess_path in _GUESS_ROUTES:

                        if len(surfaces) >= max_surfaces:

                            break

                        guess_url = urljoin(start_url, guess_path)

                        norm = _normalise_url(guess_url)

                        if norm in seen_urls:

                            continue

                        seen_urls.add(norm)

                        try:

                            surf = await _visit_and_inventory(

                                page, guess_url, role=guess_role,

                                accessible_from="entry",

                                timeout_ms=timeout_per_page_ms,

                            )

                            if surf:

                                surfaces.append(surf)

                        except Exception:

                            continue



                # 4. Auto-signup pass (opt-in via project flag). Walks

                # the signup form, submits it with generated creds,

                # then crawls authenticated surfaces using the

                # resulting session.

                signup_surface = next(

                    (s for s in surfaces if s.role == "signup"), None

                )

                signin_surface = next(

                    (s for s in surfaces if s.role == "signin"), None

                )

                # Check for SSO-only auth BEFORE attempting auto-signup.

                # If the project uses Google/GitHub/SAML and has no form

                # credentials, the crawler cannot drive the signin flow

                # and auto-signup would fail silently with a confusing

                # "no email field" error. Surface this clearly.

                auth_type = (

                    project.get("auth_type") or ""

                ).lower() if project else ""

                sso_blocked = bool(

                    auth_type in ("sso", "google", "github",

                                  "saml", "oidc")

                    or project.get("sso_provider")

                ) if project else False

                signup_result: dict = {"status": "not_attempted"}

                if sso_blocked and not (

                    project.get("auth_username") or ""

                ).strip():

                    logger.info(

                        "Auto-signup: SSO auth without form creds"

                        " — skipping post-auth crawl"

                    )

                    signup_result = {

                        "status": "skipped",

                        "reason": "SSO auth configured without form credentials",

                        "suggestion": "Set auth_username/auth_password in Project Settings to enable post-login test discovery.",

                    }

                elif (

                    signup_surface

                    and project

                    and project.get("auto_discovery_signup")

                ):

                    auth_result = await _attempt_auto_signup(

                        page, signup_surface, project,

                        signin_surface_url=signin_surface.url if signin_surface else None,

                    )

                    logger.info(

                        "Auto-signup attempt: %s",

                        auth_result.get("status"),

                    )

                    signup_result = auth_result

                    if auth_result.get("status") == "ok":

                        # Persist generated credentials so the runner

                        # (and downstream regenerate calls) reuse them

                        # instead of creating a new account every time.

                        if db is not None:

                            await _persist_signup_credentials(

                                db, project, auth_result,

                            )

                        # Ensure we're on a post-auth page before crawling.

                        cur_url = page.url.lower()

                        if any(w in cur_url for w in ['login', 'signup', 'register', 'sign-in', 'sign-up']):

                            try:

                                await page.goto(f'{origin}/dashboard', timeout=10000, wait_until='domcontentloaded')

                                try:

                                    await page.wait_for_load_state('networkidle', timeout=4000)

                                except Exception:

                                    pass

                            except Exception:

                                pass

                        # Crawl post-auth surfaces.

                        post_auth = await _crawl_authenticated_surfaces(

                            page, origin,

                            seen_urls=seen_urls,

                            max_surfaces=max(0, max_surfaces - len(surfaces)),

                            timeout_ms=timeout_per_page_ms,

                        )

                        surfaces.extend(post_auth)

                elif not signup_surface and project and project.get("auto_discovery_signup"):

                    signup_result = {

                        "status": "no_signup_form",

                        "reason": "No signup form detected on the page",

                        "suggestion": "Configure auth credentials in Project Settings or set auth_username/auth_password.",

                    }



            await ctx.close()

        finally:

            try:

                await browser.close()

            except Exception:

                pass





    return surfaces, signup_result





async def _capture_a11y_and_text(page) -> Tuple[List[Dict[str, str]], str]:

    """Capture a11y tree {role, name} pairs and visible text content.

    Shared by _visit_and_inventory and _crawl_authenticated_surfaces."""

    semantic_items: List[Dict[str, str]] = []

    visible_text = ""

    try:

        raw = await page.evaluate("""

            () => {

                const visible = [];

                document.querySelectorAll('h1,h2,h3,h4,button,a,label,p,li,td,th,span.alert,[role="alert"],[role="status"]').forEach(el => {

                    const t = (el.textContent || '').trim();

                    if (t && t.length < 120 && !visible.includes(t)) {

                        visible.push(t);

                    }

                });

                return visible.join('\\n');

            }

        """)

        if raw:

            visible_text = raw[:3000]

    except Exception:

        pass

    try:

        a11y = await page.accessibility.snapshot(interesting_only=True)

        if a11y:

            seen: set = set()

            def _walk(node: dict):

                role = (node.get("role") or "").strip().lower()

                name = (node.get("name") or "").strip()

                if role and name:

                    key = f"{role}|{name}"

                    if key not in seen:

                        seen.add(key)

                        semantic_items.append({"role": role, "name": name[:80]})

                for child in (node.get("children") or []):

                    if isinstance(child, dict):

                        _walk(child)

            _walk(a11y)

    except Exception:

        pass

    return semantic_items[:100], visible_text





# ---- visit + inventory one URL ---------------------------------------





async def _intercept_api_calls(page) -> List[Dict[str, Any]]:
    """Capture all XHR/fetch calls the page made since navigation.

    Called after page.goto + networkidle so SPAs have fired their API
    calls. Returns deduplicated list of {method, url, status, content_type,
    response_sample} dicts, grouped by unique (method, path_prefix).
    """
    endpoints: List[Dict[str, Any]] = []
    seen: set = set()
    try:
        entries = await page.evaluate("""() => {
            const entries = performance.getEntriesByType('resource');
            const seen = new Set();
            const results = [];
            for (const e of entries) {
                if (e.initiatorType !== 'fetch' && e.initiatorType !== 'xmlhttprequest') continue;
                let norm = e.name.split('?')[0];
                norm = norm.replace(/[0-9]+/g, '{id}');
                if (!seen.has(norm)) {
                    seen.add(norm);
                    results.push({
                        url: e.name,
                        norm_url: norm,
                        duration_ms: Math.round(e.duration),
                        transfer_size: e.transferSize || 0,
                    });
                }
            }
            return results.slice(0, 100);
        }""")
        if entries:
            for entry in entries:
                key = entry.get("norm_url") or entry.get("url")
                if key not in seen:
                    seen.add(key)
                    endpoints.append({
                        "url": entry.get("url"),
                        "norm_url": entry.get("norm_url", ""),
                        "method": "GET",
                        "status": 0,
                        "duration_ms": entry.get("duration_ms", 0),
                        "transfer_size": entry.get("transfer_size", 0),
                    })
        return sorted(endpoints, key=lambda e: (e.get("norm_url") or ""))
    except Exception:
        return []


async def _visit_and_inventory(

    page,

    url: str,

    *,

    role: str,

    accessible_from: Optional[str] = None,

    timeout_ms: int = 15000,

) -> Optional[Surface]:

    """Navigate `page` to `url` and pull a small Surface inventory. We

    reuse a single page across visits because chromium boot is the

    expensive bit — page.goto reset state per URL is cheap."""

    try:

        await page.goto(url, timeout=timeout_ms, wait_until="domcontentloaded")

        try:

            await page.wait_for_load_state("networkidle", timeout=4000)

        except Exception:

            pass

        html = await page.content()

        actual_url = page.url  # captured AFTER any redirects

    except Exception as e:

        logger.warning("Could not visit %s: %s", url, e)

        return None



    # Intercept API calls the SPA made during hydration

    api_endpoints = await _intercept_api_calls(page)



    from plan_orchestrator import _inventory_from_html

    bag = _inventory_from_html(html, actual_url)

    a11y_items, visible_text = await _capture_a11y_and_text(page)



    # Capture a compact JPEG screenshot so the frontend can show

    # a visual thumbnail of each surface the crawler visited.

    screenshot_b64 = ""

    try:

        raw = await page.screenshot(type="jpeg", quality=35, full_page=False)

        screenshot_b64 = __import__("base64").b64encode(raw).decode("ascii")

    except Exception:

        pass



    return Surface(

        role=role,

        url=actual_url,

        title=bag["title"],

        meta_description=bag["meta_description"],

        highlights=bag["highlights"],

        forms=bag["forms"],

        inputs=bag["inputs"],

        buttons=bag["buttons"],

        links=bag["links"],

        headings=bag["headings"],

        form_signatures=bag["form_signatures"],

        accessible_from=accessible_from,

        snapshot=bag.get("snapshot", "")[:3000],

        semantic_inventory=a11y_items[:100],

        visible_text=visible_text,

        screenshot_b64=screenshot_b64,

        api_endpoints=api_endpoints,

    )





# ---- journey-link detection -----------------------------------------





async def _detect_journey_links(page, origin: str) -> List[Tuple[str, str]]:

    """Run a small JS query against the live page to find anchor/button

    elements whose visible text matches a journey role. Returns a list

    of (role, absolute URL).



    Two passes:

      1. **Static scan** — anchors with hrefs that match a role

         pattern. Cheap and catches most marketing sites.

      2. **Click-and-wait scan** — for SPAs that hide journey links

         behind a hamburger / "Menu" / user-avatar dropdown, we click

         each likely menu-trigger and re-scan the DOM for newly-

         visible journey links. Capped to 4 click candidates per page

         so we don't explore the entire button tree.



    Both passes feed into the same dedup set so the caller doesn't

    have to know whether a link came from static HTML or post-click."""

    found: Dict[Tuple[str, str], None] = {}



    # ---- pass 1: static scan ----------------------------------------

    static_links = await _scan_journey_anchors(page)

    for (role, abs_url) in _filter_journey_links(static_links, origin):

        found[(role, _normalise_url(abs_url))] = None



    # ---- pass 2: click-and-wait -------------------------------------

    # If the static pass already found a signup AND a signin, the page

    # likely doesn't have a hidden menu and we can skip the click work

    # to save 1-2 s. Otherwise probe up to 4 menu-trigger candidates.

    static_roles = {role for (role, _) in found.keys()}

    if not ({"signup", "signin"} <= static_roles):

        click_candidates = await _scan_menu_triggers(page)

        for handle in click_candidates[:4]:

            try:

                await handle.click(timeout=1500)

                # Wait briefly for the menu / dropdown to render. Using

                # networkidle is risky here (some menus open without

                # any network) — instead just give the page a slice of

                # CPU time and re-scan.

                await page.wait_for_timeout(450)

                # Re-scan after the click — the menu may now expose

                # journey links that weren't in the DOM before.

                post_click = await _scan_journey_anchors(page)

                for (role, abs_url) in _filter_journey_links(post_click, origin):

                    found[(role, _normalise_url(abs_url))] = None

                # Try to close the menu so subsequent clicks don't

                # stack overlay layers. Pressing Escape works for most

                # accessible dropdowns; falls back silently if not.

                try:

                    await page.keyboard.press("Escape")

                    await page.wait_for_timeout(200)

                except Exception:

                    pass

            except Exception:

                # A click that throws is fine — we just move on. Common

                # cases: the trigger was off-screen, an overlay is

                # blocking it, or it triggered a navigation we don't

                # want.

                continue



    return [(role, url) for (role, url) in found.keys()]





async def _scan_journey_anchors(page) -> List[Dict[str, Any]]:

    """Lift every <a> and <button> whose text/attributes match journey

    roles. Captures visible text, href, title, aria-label, and

    data-testid so the pattern matcher has more signal to work with."""

    return await page.evaluate(

        """

        () => {

            const out = [];

            document.querySelectorAll('a').forEach(el => {

                const text = (el.textContent || '').trim();

                if (!text || text.length > 60) return;

                const href = el.getAttribute('href') || '';

                if (href && (href.startsWith('#') || href.startsWith('javascript:'))) return;

                out.push({

                    text,

                    href,

                    title: (el.getAttribute('title') || '').trim(),

                    ariaLabel: (el.getAttribute('aria-label') || '').trim(),

                    testId: (el.getAttribute('data-testid') || '').trim(),

                });

            });

            // Also scan <button> elements — many SPAs use buttons as nav triggers

            document.querySelectorAll('button').forEach(el => {

                const text = (el.textContent || '').trim();

                if (!text || text.length > 40) return;

                out.push({

                    text,

                    href: '',

                    title: (el.getAttribute('title') || '').trim(),

                    ariaLabel: (el.getAttribute('aria-label') || '').trim(),

                    testId: (el.getAttribute('data-testid') || '').trim(),

                });

            });

            return out;

        }

        """

    )





async def _scan_menu_triggers(page):

    """Find buttons that LOOK like dropdown / menu triggers. Heuristics:

      • aria-haspopup=true / aria-expanded attribute present

      • role=button with a menu-shaped label (Menu / hamburger glyph)

      • <button> whose text matches Menu / Sign in (when no anchor)

      • Avatar-like elements (data-testid='user-menu', aria-label='User menu')



    Returns a list of Locator handles the caller can click."""

    handles = await page.evaluate_handle(

        """

        () => {

            const out = [];

            const triggers = document.querySelectorAll(

                '[aria-haspopup="true"], [aria-haspopup="menu"], '

                + '[aria-expanded], [data-testid*="menu" i], '

                + 'button[aria-label*="menu" i], button[aria-label*="user" i], '

                + '[role="menubutton"]'

            );

            triggers.forEach(el => out.push(el));

            // Also catch buttons whose text is exactly "Menu" or matches

            // a journey role (Sign in / Sign up appearing inside a

            // <button> that opens a modal).

            document.querySelectorAll('button').forEach(b => {

                const txt = (b.textContent || '').trim().toLowerCase();

                if (!txt || txt.length > 30) return;

                if (txt === 'menu' || txt.includes('sign in') ||

                    txt.includes('sign up') || txt.includes('log in') ||

                    txt.includes('get started')) {

                    out.push(b);

                }

            });

            return out;

        }

        """

    )

    # Convert the JS handle to a list of Playwright element handles we

    # can call .click() on. element_handles() returns the underlying

    # array; we cap the count caller-side.

    try:

        as_array = await handles.get_properties()

        return [v.as_element() async for v in _iter_handle_props(as_array)]

    except Exception:

        # Fallback path — if get_properties() doesn't behave, do a

        # second round trip with locator(:has-text(...)) which is

        # slower but reliable.

        try:

            return await page.locator(

                'button[aria-haspopup], button[aria-expanded], '

                'button:has-text("Menu"), button:has-text("Sign in"), '

                'button:has-text("Sign up"), button:has-text("Log in"), '

                'button:has-text("Get started")'

            ).element_handles()

        except Exception:

            return []





async def _iter_handle_props(props_map):

    """Async iterator over a JSHandle properties map — yields each

    property value. Implemented as an async generator so the caller

    can `async for v in _iter_handle_props(...)`."""

    for k, v in props_map.items():

        # JSHandle's properties map gives string keys for array

        # indices; non-numeric keys (like 'length') aren't elements.

        if k.isdigit():

            yield v





def _filter_journey_links(

    raw_links: List[Dict[str, Any]], origin: str

) -> List[Tuple[str, str]]:

    """Apply the role-pattern catalogue to raw scan output. Matches on

    visible text, title, aria-label, and data-testid. For <button>

    elements without an href, the button itself is returned as a

    candidate surface (the crawler will click it to navigate)."""

    out: List[Tuple[str, str]] = []

    for entry in raw_links or []:

        text = (entry.get("text") or "").strip()

        href = (entry.get("href") or "").strip()

        title = (entry.get("title") or "").strip()

        aria_label = (entry.get("ariaLabel") or "").strip()

        test_id = (entry.get("testId") or "").strip()

        searchable = "; ".join(filter(None, [text, title, aria_label, test_id]))

        if not searchable:

            continue

        for role, pat in _LINK_PATTERNS:

            if pat.search(searchable):

                if href:

                    abs_url = urljoin(origin, href)

                    out.append((role, abs_url))

                else:

                    # Button without href (SPA navigation). Signal the

                    # caller to click it, then inventory the resulting page.

                    out.append((role, "::click::"))

                break

    return out





def _prioritise(

    candidates: Sequence[Tuple[str, str]],

) -> List[Tuple[str, str]]:

    """Walk roles in the catalogue order so we always visit

    signup-then-signin-then-dashboard rather than whatever the page

    happened to render first."""

    rank = {role: i for i, (role, _) in enumerate(_LINK_PATTERNS)}

    return sorted(candidates, key=lambda c: rank.get(c[0], 999))





# ---- url helpers ----------------------------------------------------





def _origin_of(url: str) -> str:

    p = urlparse(url)

    if not p.scheme or not p.netloc:

        return ""

    return f"{p.scheme}://{p.netloc}"





def _normalise_url(url: str) -> str:

    """Normalise URLs for de-duping. Drops trailing slash, fragment,

    and lowercases the host."""

    p = urlparse(url)

    path = (p.path or "/").rstrip("/") or "/"

    netloc = (p.netloc or "").lower()

    scheme = (p.scheme or "").lower()

    return f"{scheme}://{netloc}{path}"





# ---- auto-signup + post-auth crawl ---------------------------------





async def _attempt_auto_signup(

    page,

    signup_surface: Surface,

    project: Dict[str, Any],

    *,

    signin_surface_url: Optional[str] = None,

) -> Dict[str, Any]:

    """Try to establish a logged-in session for the journey crawler,

    so post-auth surfaces become discoverable.



    Three paths in priority order:



      1. **BYO creds** — if SIGNUP_EMAIL / SIGNUP_PASSWORD already

         exist in project.env_vars, skip signup and log straight in

         using the project's existing signin surface (or auth_login_url).

         Cheapest, safest, idempotent across regenerations.



      2. **Dev bypass URL** — if project.dev_signup_bypass_url is

         set, POST {email, password} to it. Designed for staging

         endpoints that seed a test user without captcha/OTP. The

         response is ignored as long as the status is 2xx; we then

         drive the signin surface to establish the cookie state.



      3. **Form-fill fallback** — original behaviour: navigate to

         the signup surface, generate fresh creds, fill + submit

         the form, wait for an auth-success signal.



    All paths converge on the same return shape so the caller's

    persistence + post-auth crawl logic doesn't care which one ran.

    """

    import secrets

    import time as _time



    # ---- decide which path -----------------------------------------

    existing_email, existing_password = _existing_signup_creds(project)

    bypass_url = (project.get("dev_signup_bypass_url") or "").strip()



    if existing_email and existing_password:

        logger.info("Auto-signup: using existing SIGNUP_EMAIL/PASSWORD env vars")

        result = await _signin_with_creds(

            page, project, existing_email, existing_password,

            signin_surface_url=signin_surface_url,

        )

        if result.get("status") == "ok":

            return {**result, "via": "byo_creds"}

        # If signin with stored creds failed, clear the stale env vars

        # so the next run doesn't hit the same invalid credentials.

        logger.warning(

            "Auto-signup: stored creds didn't sign in (%s) — clearing stale env vars, trying fresh signup",

            result.get("reason"),

        )

        _clear_stale_signup_env_vars(project)



    # --- generate fresh creds --------------------------------------

    ts = int(_time.time())

    suffix = secrets.token_hex(2)

    email = f"qa.gl.{ts}.{suffix}@gmail.com"

    password = f"Pw-{secrets.token_urlsafe(8)}!Qa1"

    full_name = f"QA Test {suffix.upper()}"



    if bypass_url:

        logger.info("Auto-signup: using dev_signup_bypass_url path")

        seeded = await _seed_via_bypass_url(bypass_url, email, password, full_name)

        if seeded.get("status") == "ok":

            # Now sign in with the seeded creds to establish session.

            result = await _signin_with_creds(

                page, project, email, password,

                signin_surface_url=signin_surface_url,

            )

            if result.get("status") == "ok":

                return {

                    **result,

                    "email": email,

                    "password": password,

                    "full_name": full_name,

                    "via": "bypass_url",

                }

            return {

                "status": "failed",

                "reason": f"bypass-URL seeded user but signin failed: {result.get('reason')}",

            }

        # Fall through to form-fill if bypass URL itself failed.

        logger.warning(

            "Auto-signup: bypass URL failed (%s) — trying form-fill",

            seeded.get("reason"),

        )



    try:

        # 1. Navigate to the signup surface

        signup_url = signup_surface.url

        await page.goto(signup_url, timeout=15000, wait_until="domcontentloaded")

        try:

            await page.wait_for_load_state("networkidle", timeout=4000)

        except Exception:

            pass

        # If the page shows a "Sign in" button but no "Create account"

        # submit text, try the ?mode=register variant (common SPA pattern).

        sign_in_btn = page.locator("button:has-text('Sign in')").first

        create_acct_btn = page.locator("button:has-text('Create account')").first

        if await sign_in_btn.count() > 0 and await create_acct_btn.count() == 0:

            alt_url = signup_url.split('?')[0] + '?mode=register'

            await page.goto(alt_url, timeout=15000, wait_until="domcontentloaded")

            try:

                await page.wait_for_load_state("networkidle", timeout=4000)

            except Exception:

                pass



        # 2. Find + fill email

        email_field = await _find_input(

            page,

            ["email", "e-mail", "email address", "username"],

            input_types=["email", "text"],

        )

        if not email_field:

            return {"status": "failed", "reason": "no email field found"}

        await email_field.fill(email)



        # 3. Find + fill password (and confirm if present)

        password_fields = await page.locator("input[type='password']").all()

        if not password_fields:

            return {"status": "failed", "reason": "no password field found"}

        for pf in password_fields[:2]:

            try:

                await pf.fill(password)

            except Exception:

                pass



        # 4. Optional name field

        name_field = await _find_input(

            page,

            ["name", "full name", "first name", "your name"],

            input_types=["text"],

        )

        if name_field:

            try:

                await name_field.fill(full_name)

            except Exception:

                pass



        # 5. Tick any "I agree" / "Terms" checkboxes — many apps

        # require this for signup to succeed.

        try:

            checkboxes = await page.locator(

                "input[type='checkbox']:not(:checked)"

            ).all()

            for cb in checkboxes[:2]:

                try:

                    await cb.check(timeout=800)

                except Exception:

                    pass

        except Exception:

            pass



        # 6. Submit — try button by text first (more accessible),

        # then form-submit fallback.

        submitted = False

        for label_pat in [

            r"^(create account|sign up|register|join now|continue|get started|submit)$"

        ]:

            try:

                btn = page.get_by_role("button", name=__import__("re").compile(label_pat, __import__("re").IGNORECASE))

                if await btn.count() > 0:

                    await btn.first.click(timeout=3000)

                    submitted = True

                    break

            except Exception:

                continue

        if not submitted:

            try:

                await page.locator("button[type='submit']").first.click(timeout=3000)

                submitted = True

            except Exception:

                pass

        if not submitted:

            return {"status": "failed", "reason": "no submit button matched"}



        # 7. Wait for an auth-success signal. We race three signals

        # because apps differ — URL change is the most common,

        # 'sign out' link is the most reliable, h1='Dashboard' is the

        # weakest. First-to-fire wins.

        original_url = page.url

        deadline = _time.monotonic() + 15.0

        success = False

        while _time.monotonic() < deadline:

            try:

                cur = page.url

                if cur and cur != original_url and "login" not in cur.lower():

                    success = True

                    break

                signed_in = await page.evaluate(

                    """

                    () => {

                        const txt = (document.body.innerText || '').toLowerCase();

                        return /sign\\s*out|log\\s*out|logout|welcome,/.test(txt);

                    }

                    """

                )

                if signed_in:

                    success = True

                    break

            except Exception:

                pass

            await page.wait_for_timeout(400)



        if not success:

            # Check for MFA / email-verification gate BEFORE reporting

            # a generic failure. Many apps redirect to a "check your

            # email" or "enter the code we sent" page that isn't an

            # error — it's just a step the crawler can't automate.

            mfa_status = await _detect_verification_gate(page)

            if mfa_status:

                return {

                    "status": "verification_required",

                    "reason": mfa_status,

                    "suggestion": (

                        "This app requires email verification or MFA after signup. "

                        "Set SIGNUP_EMAIL / SIGNUP_PASSWORD env vars manually "

                        "(to a pre-verified account) or configure a dev_signup_bypass_url "

                        "so the crawler can skip the verification step."

                    ),

                }

            # Look for an explicit error so the caller can surface it.

            err = await _read_visible_error(page)

            return {

                "status": "failed",

                "reason": err or "submit didn't lead to a post-auth surface",

            }



        return {

            "status": "ok",

            "email": email,

            "password": password,

            "full_name": full_name,

            "final_url": page.url,

        }

    except Exception as e:

        return {"status": "failed", "reason": f"auto-signup error: {e}"}





def _existing_signup_creds(project: Dict[str, Any]) -> Tuple[Optional[str], Optional[str]]:

    """Find usable signup credentials on the project, in priority order:



      1. **`project.auth_username` + `project.auth_password`** when

         `auth_type == "form"`. This is the canonical place for

         user-provided credentials — entered through Project

         Settings → Authentication. The runner already uses these

         for live test runs, so reusing them for discovery means

         signups + tests share one account.



      2. **`SIGNUP_EMAIL` + `SIGNUP_PASSWORD` env_vars**. Set

         automatically by a previous auto-signup attempt. If the

         user later wants to swap accounts, they edit env_vars or

         flip auth_type and the next discovery picks up the new

         creds.



    Returns (email, password) — either may be None when not found.

    Passwords are decrypted on the way out."""

    from crypto_service import decrypt_secret



    # Priority 1 — project.auth_* (form auth)

    auth_type = (project.get("auth_type") or "").lower()

    if auth_type == "form":

        username = (project.get("auth_username") or "").strip()

        stored_pw = project.get("auth_password") or ""

        if username and stored_pw:

            try:

                pw = decrypt_secret(stored_pw)

            except Exception:

                pw = None

            if pw:

                return (username, pw)



    # Priority 2 — env_vars

    env_vars = project.get("env_vars") or []

    email_raw: Optional[str] = None

    password_raw: Optional[str] = None

    password_secret = False

    for ev in env_vars:

        if not isinstance(ev, dict):

            continue

        if (ev.get("status") or "active") != "active":

            continue

        key = (ev.get("key") or "").upper()

        val = ev.get("value") or ""

        if key in ("SIGNUP_EMAIL", "TEST_USER_EMAIL", "QA_EMAIL",

                    "TEST_EMAIL"):

            email_raw = val

        elif "@" in val and not email_raw:

            # Heuristic: any active env var whose value looks like

            # an email is likely a test account email.

            email_raw = val

        if key in ("SIGNUP_PASSWORD", "TEST_USER_PASSWORD",

                    "QA_PASSWORD", "TEST_PASSWORD"):

            password_raw = ev.get("value") or ""

            password_secret = bool(ev.get("secret"))

    if password_raw and password_secret:

        try:

            password_raw = decrypt_secret(password_raw)

        except Exception:

            password_raw = None

    return (

        email_raw or None,

        password_raw or None,

    )





def _clear_stale_signup_env_vars(project: Dict[str, Any]) -> None:

    """Remove stale SIGNUP_EMAIL/SIGNUP_PASSWORD env vars from the project

    dict so the next auto-signup attempt generates fresh credentials."""

    env_vars = project.get("env_vars")

    if not isinstance(env_vars, list):

        return

    stale_keys = {"SIGNUP_EMAIL", "SIGNUP_PASSWORD"}

    kept = [

        ev for ev in env_vars

        if isinstance(ev, dict) and ev.get("key") not in stale_keys

    ]

    if len(kept) < len(env_vars):

        project["env_vars"] = kept

        logger.info("Cleared stale SIGNUP_EMAIL/SIGNUP_PASSWORD env vars")





async def _seed_via_bypass_url(

    bypass_url: str, email: str, password: str, full_name: str,

) -> Dict[str, Any]:

    """POST {email, password, full_name} to a dev seeding endpoint.

    Returns ok/failed; the calling code separately drives the signin

    surface afterwards to actually establish the session.



    Designed for staging deployments that expose `/api/test/seed-user`

    behind a feature flag. Captcha / OTP / SSO bypass — never use on

    production."""

    import httpx



    try:

        async with httpx.AsyncClient(timeout=15.0) as client:

            resp = await client.post(

                bypass_url,

                json={

                    "email": email,

                    "password": password,

                    "name": full_name,

                    "full_name": full_name,

                },

                headers={"User-Agent": "Mozilla/5.0 Greenlight"},

            )

            if 200 <= resp.status_code < 300:

                return {"status": "ok"}

            return {

                "status": "failed",

                "reason": f"bypass URL returned HTTP {resp.status_code}: {resp.text[:200]}",

            }

    except Exception as e:

        return {"status": "failed", "reason": f"bypass URL request error: {e}"}





async def _signin_with_creds(

    page,

    project: Dict[str, Any],

    email: str,

    password: str,

    *,

    signin_surface_url: Optional[str] = None,

) -> Dict[str, Any]:

    """Drive the signin form with provided credentials. Looks for the

    signin surface in this priority:

      1. signin_surface_url (discovered during crawl — most reliable)

      2. project.auth_login_url (explicit)

      3. /signin / /login / /sign-in appended to the project's origin



    Returns the same shape as _attempt_auto_signup so callers don't

    have to branch."""

    import time as _time

    from urllib.parse import urlparse



    candidates: List[str] = []

    if signin_surface_url:

        candidates.append(signin_surface_url)

    explicit = (project.get("auth_login_url") or "").strip()

    if explicit and explicit not in candidates:

        candidates.append(explicit)



    project_url = (project.get("url") or "").strip()

    if project_url:

        parsed = urlparse(project_url)

        origin = f"{parsed.scheme}://{parsed.netloc}"

        candidates.extend([

            f"{origin}/signin", f"{origin}/login",

            f"{origin}/sign-in", f"{origin}/auth/login",

            f"{origin}/auth/signin",

            f"{origin}/account/sign_in", f"{origin}/users/sign_in",

            f"{origin}/sign_in",

        ])



    last_error = "no signin URL candidates"

    for url in candidates:

        try:

            await page.goto(url, timeout=15000, wait_until="domcontentloaded")

            try:

                await page.wait_for_load_state("networkidle", timeout=4000)

            except Exception:

                pass



            email_field = await _find_input(

                page, ["email", "username", "e-mail"], input_types=["email", "text"],

            )

            if not email_field:

                last_error = f"no email field at {url}"

                continue

            await email_field.fill(email)



            password_loc = page.locator("input[type='password']").first

            if await password_loc.count() == 0:

                last_error = f"no password field at {url}"

                continue

            await password_loc.fill(password)



            # Submit

            submitted = False

            for label_pat in [r"^(sign in|log in|continue|submit)$"]:

                try:

                    btn = page.get_by_role(

                        "button",

                        name=__import__("re").compile(label_pat, __import__("re").IGNORECASE),

                    )

                    if await btn.count() > 0:

                        await btn.first.click(timeout=3000)

                        submitted = True

                        break

                except Exception:

                    continue

            if not submitted:

                try:

                    await page.locator("button[type='submit']").first.click(timeout=3000)

                    submitted = True

                except Exception:

                    pass

            if not submitted:

                last_error = f"no submit button at {url}"

                continue



            # Wait for auth-success signal.

            # Must see EITHER a URL change away from login OR

            # a post-auth body indicator — not both-at-login.

            original_url = url

            deadline = _time.monotonic() + 15.0

            while _time.monotonic() < deadline:

                try:

                    cur_url = (page.url or "").lower()

                    on_auth_page = any(

                        w in cur_url

                        for w in ("login", "signin", "sign-in", "signup", "sign-up", "register", "auth")

                    )

                    if page.url and page.url != original_url and not on_auth_page:

                        return {

                            "status": "ok",

                            "email": email,

                            "password": password,

                            "final_url": page.url,

                            "login_url": url,

                        }

                    signed_in_text = await page.evaluate(

                        """() => {

                            const t = (document.body.innerText || '').toLowerCase();

                            return /sign\\s*out|log\\s*out|logout/.test(t) &&

                                   !/sign\\s*in\\s*with/i.test(t);

                        }"""

                    )

                    if signed_in_text:

                        return {

                            "status": "ok",

                            "email": email,

                            "password": password,

                            "final_url": page.url,

                            "login_url": url,

                        }

                except Exception:

                    pass

                await page.wait_for_timeout(400)

            err = await _read_visible_error(page)

            last_error = err or f"signin at {url} didn't complete"

        except Exception as e:

            last_error = f"signin error at {url}: {e}"

            continue



    return {"status": "failed", "reason": last_error}





async def _find_input(page, label_keywords: List[str], input_types: List[str]):

    """Best-effort search for an <input> matching the given accessible

    name keywords or type. Returns a Locator on first match or None."""

    # Try get_by_label first — fastest + most accessible-friendly

    for kw in label_keywords:

        try:

            loc = page.get_by_label(kw, exact=False)

            if await loc.count() > 0:

                return loc.first

        except Exception:

            continue

    # Fallback: input[type=...] with a hint in name/placeholder

    for t in input_types:

        try:

            loc = page.locator(f"input[type='{t}']")

            if await loc.count() > 0:

                return loc.first

        except Exception:

            continue

    return None





async def _read_visible_error(page) -> Optional[str]:

    """Hunt for a visible error / alert message on the page after a

    failed signup submit. Returns the first short error string we

    find, or None."""

    try:

        return await page.evaluate(

            """

            () => {

                const cands = document.querySelectorAll(

                    '[role="alert"], .error, .form-error, [data-testid*="error"]'

                );

                for (const c of cands) {

                    const t = (c.textContent || '').trim();

                    if (t && t.length > 3 && t.length < 200) return t;

                }

                return null;

            }

            """

        )

    except Exception:

        return None



async def _detect_verification_gate(page) -> Optional[str]:

    """Check whether the current page is a post-signup verification /

    MFA gate rather than an error. Returns a human-readable label

    if detected, or None.



    Detects three common patterns:

      1. Email verification — "check your email", "verify your",

         "we sent", "confirmation link"

      2. OTP / SMS / authenticator — "enter the code", "6-digit",

         "verification code", "authenticator"

      3. MFA setup prompt — "set up two-factor", "enable 2fa",

         "scan this QR"



    This is NOT an error — it means the signup itself worked and the

    app is waiting on a human to complete an out-of-band step. The

    crawler cannot automate this, so we surface it to the user."""

    try:

        result = await page.evaluate(

            """

            () => {

                const body = (

                    document.body && document.body.innerText

                    || ''

                ).toLowerCase();

                // Pattern 1: email verification

                if (/check\s+your\s+email|verify\s+your\s+email|

                     we\s+(just\s+)?sent|confirmation\s+(link|email)|

                     click\s+the\s+link|activate\s+your\s+account/x.test(body)) {

                    const h1 = document.querySelector('h1,h2,h3');

                    return (

                        h1 && h1.textContent.trim()

                    ) || 'Email verification required';

                }

                // Pattern 2: OTP / SMS / authenticator code

                if (/enter\s+(the\s+)?(code|verification\s+code)|\d[- ]?digit\s+code|

                     authenticator\s+app|enter\s+otp|sms\s+code|

                     security\s+code|two[- ]factor\s+code/x.test(body)) {

                    const h1 = document.querySelector('h1,h2,h3');

                    return (

                        h1 && h1.textContent.trim()

                    ) || 'MFA / verification code required';

                }

                // Pattern 3: MFA setup prompt

                if (/set\s+up\s+(two|2)[- ]factor|enable\s+(two|2)[- ]?fa|

                     scan\s+(this\s+)?qr|setup\s+key/x.test(body)) {

                    return 'MFA setup required';

                }

                return null;

            }

            """

        )

        return result or None

    except Exception:

        return None







async def _persist_signup_credentials(db, project: Dict[str, Any], auth: Dict[str, Any]) -> None:

    """Save freshly-generated signup credentials in TWO places so

    discovery and the runner share one account:



      1. **project.env_vars** as `SIGNUP_EMAIL` (plaintext) +

         `SIGNUP_PASSWORD` (Fernet-encrypted). Used by step

         substitution at runtime (`{{env.SIGNUP_EMAIL}}`).

      2. **project.auth_username / auth_password / auth_type=form**

         (encrypted) + `auth_login_url` derived from where the

         signin redirected. This is where the runner reads

         credentials for the form-login pre-flight before each

         test execution. If we don't write these too, the AI

         generates great post-auth tests… that the runner then

         can't actually log in for.



    Idempotent: never overwrites a user-supplied value. If

    project.auth_username is already set, the user wins and we

    only add to env_vars. Same logic for env_vars themselves."""

    from crypto_service import encrypt_secret



    project_id = project.get("id")

    if not project_id or not auth.get("email"):

        return



    # ---- (1) env_vars additions ------------------------------------

    existing = list(project.get("env_vars") or [])

    existing_keys = {e.get("key") for e in existing if isinstance(e, dict)}

    additions = []

    if "SIGNUP_EMAIL" not in existing_keys:

        additions.append({

            "key": "SIGNUP_EMAIL",

            "value": auth["email"],

            "secret": False,

            "description": "Generated by auto-signup discovery",

            "status": "active",

            "source": "ai",

            "rationale": "captured from successful signup during plan generation",

        })

    if "SIGNUP_PASSWORD" not in existing_keys:

        additions.append({

            "key": "SIGNUP_PASSWORD",

            "value": encrypt_secret(auth.get("password") or ""),

            "secret": True,

            "description": "Generated by auto-signup discovery",

            "status": "active",

            "source": "ai",

            "rationale": "captured from successful signup during plan generation",

        })



    # ---- (2) project.auth_* fields ---------------------------------

    auth_updates: Dict[str, Any] = {}

    auth_type_now = (project.get("auth_type") or "").lower()

    has_user_auth = bool(

        (project.get("auth_username") or "").strip()

        and (project.get("auth_password") or "").strip()

    )

    if not has_user_auth:

        # User hasn't configured login creds — fill them in for them

        # so the test runner has something to sign in with.

        auth_updates.update({

            "auth_type": "form" if auth_type_now != "bearer" else auth_type_now,

            "auth_username": auth["email"],

            "auth_password": encrypt_secret(auth.get("password") or ""),

        })

        # Save the selectors discovery successfully used so the runner

        # does not have to re-scan the form from scratch.

        for k in ("login_url", "username_selector", "password_selector", "submit_selector", "success_indicator"):

            v = auth.get(k)

            if v:

                auth_updates[f"auth_{k}"] = v



        # If we know where the signin landed, store that as the login

        # URL so the runner navigates there directly.

        final_url = (auth.get("final_url") or "").strip()

        if final_url and not (project.get("auth_login_url") or "").strip():

            from urllib.parse import urlparse

            p = urlparse(final_url)

            # Heuristic: '/dashboard' / '/home' is post-login; assume

            # signin lives at '<origin>/signin' or '/login'. The

            # _signin_with_creds helper tries both, so pick the most

            # common one.

            if p.scheme and p.netloc:

                auth_updates["auth_login_url"] = f"{p.scheme}://{p.netloc}/signin"



    # ---- Mongo write -----------------------------------------------

    update_doc: Dict[str, Any] = {}

    if auth_updates:

        update_doc["$set"] = auth_updates

    if additions:

        update_doc["$push"] = {"env_vars": {"$each": additions}}

    if not update_doc:

        return

    try:

        await db.projects.update_one({"id": project_id}, update_doc)

    except Exception:

        pass





_AUTH_ROLE_PRIORITY = {

    "dashboard": 0, "settings": 1, "feature": 2, "docs": 3, "pricing": 4,

}



def _prioritise_authenticated_links(links: List[str]) -> List[str]:

    """Sort links by journey-role priority so high-value surfaces

    (settings, projects, admin) are visited before generic pages."""

    def _rank(url: str) -> int:

        for role, pat in _LINK_PATTERNS:

            if pat.search(url):

                return _AUTH_ROLE_PRIORITY.get(role, 10)

        return 5

    return sorted(links, key=_rank)





async def _crawl_authenticated_surfaces(

    page,

    origin: str,

    *,

    seen_urls: set[str],

    max_surfaces: int,

    timeout_ms: int = 15000,

    max_depth: int = 3,

) -> List[Surface]:

    """BFS crawl of the signed-in app. Replaces the old shallow crawl

    that only walked one hop off the dashboard.



    Strategy:

      1. Inventory the current page (post-auth landing — typically

         /dashboard) as the depth-0 surface.

      2. Enqueue every same-origin link found on it.

      3. Pop links FIFO, deduplicating by URL pattern (collapse

         /projects/123 + /projects/456 → /projects/:id) so we don't

         spend the surface budget on row permutations.

      4. Tag depth-1 surfaces (those reachable from the dashboard

         directly) with `auth.<role>` if they match a journey role,

         else with a numbered `auth.area.N` to make them easy for

         the LLM to talk about. Deeper surfaces inherit `auth.deep.N`.

      5. Stop when surface budget OR depth budget hits the cap.



    Pattern dedup: any URL segment that looks like an id (purely

    numeric, hex hash, UUID, slug-with-many-hyphens) gets replaced

    with `:id` for fingerprinting. The first surface we encounter

    keeps its actual URL; subsequent matches are skipped.

    """

    if max_surfaces <= 0:

        return []



    surfaces: List[Surface] = []



    # --- depth 0: the post-auth landing surface ---------------------

    try:

        html = await page.content()

        actual_url = page.url

        from plan_orchestrator import _inventory_from_html

        bag = _inventory_from_html(html, actual_url)

        a11y_items, visible = await _capture_a11y_and_text(page)

        screenshot_b64 = ""

        try:

            raw = await page.screenshot(type="jpeg", quality=35, full_page=False)

            screenshot_b64 = __import__("base64").b64encode(raw).decode("ascii")

        except Exception:

            pass

        surfaces.append(Surface(

            role="auth.dashboard",

            url=actual_url,

            title=bag["title"],

            meta_description=bag["meta_description"],

            highlights=bag["highlights"],

            forms=bag["forms"],

            inputs=bag["inputs"],

            buttons=bag["buttons"],

            links=bag["links"],

            headings=bag["headings"],

            form_signatures=bag["form_signatures"],

            accessible_from="signup",

            snapshot=bag.get("snapshot", "")[:3000],

            semantic_inventory=a11y_items[:100],

            visible_text=visible,

            screenshot_b64=screenshot_b64,

        api_endpoints=api_endpoints,

        ))

        seen_urls.add(_normalise_url(actual_url))

    except Exception as e:

        logger.warning("Could not inventory post-auth landing: %s", e)

        return surfaces



    seen_patterns: set[str] = set()

    seen_patterns.add(_url_pattern(actual_url))



    # BFS queue: tuples of (url, depth, parent_role)

    queue: List[Tuple[str, int, str]] = []



    # Seed the queue with all same-origin links from the landing page.

    # Sort by journey-role priority so high-value surfaces (settings,

    # projects, admin) are visited before generic pages.

    landing_links = await _scan_all_same_origin_links(page, origin)

    prioritized = _prioritise_authenticated_links(landing_links)

    for href in prioritized[:max_surfaces * 3]:

        if href != "::click::":

            queue.append((href, 1, "auth.dashboard"))



    # If the landing page has few links (welcome/onboarding pages),

    # try common post-auth routes as a fallback.

    url_hrefs = [h for h in prioritized if h != "::click::"]

    if len(url_hrefs) < 3:

        for guess_path in ["/dashboard", "/app", "/projects", "/settings", "/profile"]:

            guess_url = urljoin(origin, guess_path)

            norm = _normalise_url(guess_url)

            if norm not in seen_urls:

                queue.append((guess_url, 1, "auth.dashboard"))

                seen_urls.add(norm)

                break  # one fallback is enough to open the door



    # --- BFS ---------------------------------------------------------

    deep_counter = 0

    area_counter = 0

    while queue and len(surfaces) < max_surfaces:

        url, depth, parent = queue.pop(0)

        if url == "::click::":

            continue  # skip — button clicks handled by entry-page crawl only

        if depth > max_depth:

            continue

        norm = _normalise_url(url)

        pattern = _url_pattern(url)

        if norm in seen_urls or pattern in seen_patterns:

            continue

        seen_urls.add(norm)

        seen_patterns.add(pattern)



        # Pick a friendly role label. If the URL or accessible name

        # matches a known journey role, use that; otherwise tag by

        # depth so the LLM can reason about position in the tree.

        role_label = _infer_role_label(url, depth, deep_counter, area_counter)

        if depth == 1:

            area_counter += 1

        else:

            deep_counter += 1



        surf = await _visit_and_inventory(

            page, url, role=role_label, accessible_from=parent,

            timeout_ms=timeout_ms,

        )

        if not surf:

            continue

        surfaces.append(surf)



        # Enqueue this surface's outbound same-origin links — only

        # if we still have depth + budget left.

        if len(surfaces) < max_surfaces and depth < max_depth:

            try:

                next_links = await _scan_all_same_origin_links(page, origin)

                for href in next_links:

                    queue.append((href, depth + 1, surf.role))

            except Exception:

                continue





    return surfaces





async def _scan_all_same_origin_links(page, origin: str) -> List[str]:

    """Collect every same-origin <a href> on the current page plus

    <button> elements that look like navigation triggers. Returns

    URLs for <a> tags and '::click::' sentinels for buttons (the

    caller must click them, not navigate to a URL)."""

    raw = await page.evaluate(

        """

        () => {

            const out = [];

            document.querySelectorAll('a[href]').forEach(el => {

                const href = el.getAttribute('href') || '';

                if (!href || href.startsWith('#') || href.startsWith('javascript:') ||

                    href.startsWith('mailto:') || href.startsWith('tel:')) return;

                const text = (el.textContent || '').trim();

                out.push({ type: 'link', href, text: text.slice(0, 60) });

            });

            // Also scan buttons that look like navigation (have text content,

            // not just icons, inside a nav/header/sidebar region).

            document.querySelectorAll('nav button, header button, aside button, [role="navigation"] button').forEach(el => {

                const text = (el.textContent || '').trim();

                if (text && text.length >= 2 && text.length <= 40) {

                    out.push({ type: 'button', text, href: '' });

                }

            });

            return out;

        }

        """

    )

    out: List[str] = []

    for entry in raw or []:

        if entry.get("type") == "button":

            out.append("::click::")

        else:

            href = entry.get("href") or ""

            if href:

                abs_url = urljoin(origin, href)

                if _origin_of(abs_url) == origin:

                    out.append(abs_url)

    return out





_ID_LIKE_RE = re.compile(

    r"^("

    r"[0-9]+"                                       # 123

    r"|[0-9a-fA-F]{8,}"                             # hex / hash

    r"|[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"  # UUID

    r"|[a-zA-Z0-9_-]*[0-9][a-zA-Z0-9_-]*"           # must contain at least one digit

    r")$"

)





def _url_pattern(url: str) -> str:

    """Collapse path segments that look like ids into ':id' for

    deduplication. /projects/123/edit + /projects/456/edit → both

    fingerprint as /projects/:id/edit, so the BFS visits one and

    skips the rest."""

    p = urlparse(url)

    parts = (p.path or "/").rstrip("/").split("/")

    out_parts = []

    for seg in parts:

        if not seg:

            out_parts.append("")

            continue

        if _ID_LIKE_RE.match(seg):

            out_parts.append(":id")

        else:

            out_parts.append(seg)

    return f"{(p.scheme or '').lower()}://{(p.netloc or '').lower()}{'/'.join(out_parts) or '/'}"





def _infer_role_label(url: str, depth: int, deep_counter: int, area_counter: int) -> str:

    """Pick a friendly role label for a post-auth surface."""

    p = urlparse(url)

    path = (p.path or "").lower()

    # Map common paths to recognisable journey roles.

    for needle, role in [

        ("dashboard", "auth.dashboard"),

        ("settings", "auth.settings"),

        ("profile", "auth.profile"),

        ("account", "auth.account"),

        ("billing", "auth.billing"),

        ("admin", "auth.admin"),

        ("users", "auth.users"),

        ("team", "auth.team"),

        ("support", "auth.support"),

        ("tickets", "auth.support"),

        ("feedback", "auth.support"),

    ]:

        if needle in path:

            return role

    if depth == 1:

        return f"auth.area.{area_counter + 1}"

    return f"auth.deep.{deep_counter + 1}"





__all__ = ["Surface", "discover_journey_surfaces"]

