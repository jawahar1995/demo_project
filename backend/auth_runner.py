"""Authenticated login + crawl helpers used by the verify-login endpoint and the
auth-aware discovery pipeline.

Two auth modes are supported:
  - "form" : Playwright fills in a login form (auto-detected selectors with
             override support) and waits for a success indicator.
  - "bearer": A token is injected as an HTTP header on every request via
             playwright route interception (works for SPAs that read a header
             on bootstrap).

`auth_success_indicator` accepts:
  - empty / None         → assume url change
  - "url:/dashboard"     → final URL must contain '/dashboard'
  - "text:Welcome"       → page must contain 'Welcome'
  - default plain string → text contains
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse, urljoin

logger = logging.getLogger(__name__)


_USERNAME_SELECTORS = [
    "input[type='email']",
    "input[name*='email' i]",
    "input[id*='email' i]",
    "input[name*='user' i]",
    "input[id*='user' i]",
    "input[name*='login' i]",
    "input[type='text']:visible",
]
_PASSWORD_SELECTORS = ["input[type='password']"]
_SUBMIT_SELECTORS = [
    "button[type='submit']",
    "input[type='submit']",
    "button:has-text('Sign in')",
    "button:has-text('Log in')",
    "button:has-text('Login')",
    "button:has-text('Continue')",
    "button:has-text('Submit')",
]


async def _first_locator(page, selectors: List[str]):
    for sel in selectors:
        try:
            loc = page.locator(sel).first
            count = await loc.count()
            if count:
                return loc
        except Exception:
            continue
    return None


def _parse_indicator(raw: Optional[str]) -> Tuple[str, str]:
    """Return (kind, value). kind ∈ {'url','text','none'}."""
    if not raw or not raw.strip():
        return ("none", "")
    raw = raw.strip()
    if raw.lower().startswith("url:"):
        return ("url", raw[4:].strip())
    if raw.lower().startswith("text:"):
        return ("text", raw[5:].strip())
    return ("text", raw)


async def perform_form_login(page, project: Dict[str, Any], decrypted_password: str) -> Dict[str, Any]:
    """Run a form login on the given playwright page. Returns
    {ok, message, final_url}.

    Tries multiple candidate login URLs - same strategy discovery's
    _signin_with_creds uses - so the runner is not blocked if the
    project's primary login URL is a landing page without a form."""
    from urllib.parse import urlparse

    explicit = (project.get("auth_login_url") or "").strip()
    project_url = (project.get("url") or "").strip()
    candidates: List[str] = []
    if explicit:
        candidates.append(explicit)

    if project_url:
        parsed = urlparse(project_url)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        candidates.extend([
            f"{origin}/signin", f"{origin}/login",
            f"{origin}/sign-in", f"{origin}/auth/login",
            f"{origin}/auth/signin",
            f"{origin}/account/sign_in", f"{origin}/users/sign_in",
            f"{origin}/sign_in", f"{origin}/signup",
            f"{origin}/register",
        ])
        if project_url not in candidates:
            candidates.append(project_url)

    last_error = "no login URL candidates"
    for login_url in candidates:
        try:
            await page.goto(login_url, wait_until="domcontentloaded", timeout=30000)
        except Exception as e:
            last_error = f"Could not load {login_url}: {str(e)[:200]}"
            continue

        user_sel = (project.get("auth_username_selector") or "").strip()
        user_input = page.locator(user_sel).first if user_sel else await _first_locator(
            page, _USERNAME_SELECTORS
        )
        if not user_input or not await user_input.count():
            last_error = f"no email field at {login_url}"
            continue

        pw_sel = (project.get("auth_password_selector") or "").strip()
        pw_input = page.locator(pw_sel).first if pw_sel else await _first_locator(
            page, _PASSWORD_SELECTORS
        )
        if not pw_input or not await pw_input.count():
            last_error = f"no password field at {login_url}"
            continue

        submit_sel = (project.get("auth_submit_selector") or "").strip()
        submit_btn = page.locator(submit_sel).first if submit_sel else await _first_locator(
            page, _SUBMIT_SELECTORS
        )
        if not submit_btn or not await submit_btn.count():
            last_error = f"no submit button at {login_url}"
            continue

        try:
            await user_input.fill(project.get("auth_username") or "")
            await pw_input.fill(decrypted_password or "")
            try:
                await submit_btn.click(timeout=5000)
            except Exception:
                await submit_btn.click(force=True)
            await page.wait_for_load_state("networkidle", timeout=15000)
        except Exception as e:
            last_error = f"login interaction failed at {login_url}: {str(e)[:240]}"
            continue

        indicator_kind, indicator_value = _parse_indicator(project.get("auth_success_indicator"))
        final_url = page.url
        body_text = ""
        try:
            body_text = await page.inner_text("body", timeout=5000)
        except Exception:
            pass
        if indicator_kind == "url":
            if indicator_value not in final_url:
                last_error = f"login did not reach expected URL (got {final_url})"
                continue
        elif indicator_kind == "text":
            if indicator_value.lower() not in (body_text or "").lower():
                last_error = f"success text '{indicator_value}' not found on post-login page"
                continue
        else:
            if final_url.rstrip("/") == login_url.rstrip("/"):
                if await page.locator("input[type='password']").count() > 0:
                    last_error = f"still on login page after submit at {login_url}"
                    continue

        return {"ok": True, "message": "Login successful", "final_url": final_url}

    return {"ok": False, "message": last_error}


async def attach_bearer_header(context, project: Dict[str, Any], decrypted_token: str) -> None:
    """Install a route handler that adds an Authorization bearer header on every
    request inside the project's domain. Call before navigating."""
    if not decrypted_token:
        return
    header_name = (project.get("auth_bearer_header") or "Authorization").strip() or "Authorization"
    value = decrypted_token if decrypted_token.lower().startswith(("bearer ", "token "))         else f"Bearer {decrypted_token}"
    try:
        await context.set_extra_http_headers({header_name: value})
    except Exception as e:
        logger.warning("Failed to set bearer header: %s", e)


async def perform_login_if_configured(context, page, project: Dict[str, Any]) -> Dict[str, Any]:
    """Top-level entrypoint used by the test runner before each execution.
    Returns {ok, message, final_url}.
    """
    from crypto_service import decrypt_secret

    auth_type = (project.get("auth_type") or "none").lower()
    if auth_type == "none" or not auth_type:
        return {"ok": True, "message": "No auth configured", "final_url": None}
    if auth_type == "bearer":
        token = decrypt_secret(project.get("auth_bearer_token"))
        if not token:
            return {"ok": False, "message": "Bearer token not configured"}
        await attach_bearer_header(context, project, token)
        return {"ok": True, "message": "Bearer header attached", "final_url": None}
    if auth_type == "form":
        if not project.get("auth_username"):
            return {"ok": False, "message": "Auth username not configured"}
        password = decrypt_secret(project.get("auth_password"))
        if not password:
            return {"ok": False, "message": "Auth password not configured"}
        return await perform_form_login(page, project, password)
    return {"ok": False, "message": f"Unknown auth_type: {auth_type}"}


# ---------- Crawl & cluster ----------
async def crawl_post_login(page, start_url: str, max_pages: int = 25, max_depth: int = 2) -> List[Dict[str, Any]]:
    """BFS-crawl internal links from `start_url`. Returns list of
    {url, title, text_snippet, forms[]}.

    Same-origin only (host equality, ignore port). Strips fragments. Each
    crawled page also captures the structure of any forms it has so the
    AI can generate realistic test data later.
    """
    base_host = urlparse(start_url).netloc
    visited: set = set()
    queue: List[Tuple[str, int]] = [(start_url, 0)]
    pages: List[Dict[str, Any]] = []

    while queue and len(pages) < max_pages:
        url, depth = queue.pop(0)
        if url in visited:
            continue
        visited.add(url)
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=20000)
            try:
                await page.wait_for_load_state("networkidle", timeout=8000)
            except Exception:
                pass
        except Exception as e:
            logger.warning("crawl: failed %s — %s", url, str(e)[:100])
            continue
        try:
            title = (await page.title()) or ""
        except Exception:
            title = ""
        try:
            body = (await page.inner_text("body", timeout=4000)) or ""
        except Exception:
            body = ""
        snippet = " ".join(body.split())[:600]
        forms = await extract_forms_on_page(page)
        pages.append({
            "url": page.url,
            "title": title.strip(),
            "text_snippet": snippet,
            "forms": forms,
        })

        if depth >= max_depth:
            continue
        # Collect links
        try:
            hrefs = await page.eval_on_selector_all(
                "a[href]",
                "els => els.map(e => e.getAttribute('href')).filter(Boolean).slice(0,150)",
            )
        except Exception:
            hrefs = []
        for h in hrefs:
            try:
                absolute = urljoin(page.url, h.split("#")[0])
                pu = urlparse(absolute)
                if not pu.scheme.startswith("http"):
                    continue
                if pu.netloc != base_host:
                    continue
                if absolute not in visited and len(pages) + len(queue) < max_pages * 2:
                    queue.append((absolute, depth + 1))
            except Exception:
                continue
    return pages


async def extract_forms_on_page(page) -> List[Dict[str, Any]]:
    """Snapshot every <form> on the page along with its inputs.

    Each input row: {name, type, placeholder, label, required, pattern,
    minlength, maxlength, min, max, options[]}. Used downstream by the AI
    test-data generator.
    """
    js = """
() => {
  const forms = Array.from(document.querySelectorAll('form'));
  return forms.slice(0, 6).map(f => {
    const inputs = Array.from(f.querySelectorAll('input,select,textarea')).slice(0, 30).map(el => {
      const tag = el.tagName.toLowerCase();
      const type = (el.type || tag).toLowerCase();
      let label = '';
      const id = el.id;
      if (id) {
        const lbl = document.querySelector(`label[for='${id}']`);
        if (lbl) label = (lbl.innerText || '').trim();
      }
      if (!label && el.parentElement) {
        const parentLbl = el.parentElement.closest('label');
        if (parentLbl) label = (parentLbl.innerText || '').trim();
      }
      const opts = (tag === 'select') ? Array.from(el.options).slice(0,12).map(o => o.value).filter(Boolean) : [];
      return {
        name: el.getAttribute('name') || el.id || '',
        type,
        placeholder: el.getAttribute('placeholder') || '',
        label: (label || '').slice(0, 80),
        required: !!el.required,
        pattern: el.getAttribute('pattern') || '',
        minlength: el.getAttribute('minlength') || '',
        maxlength: el.getAttribute('maxlength') || '',
        min: el.getAttribute('min') || '',
        max: el.getAttribute('max') || '',
        options: opts,
      };
    });
    if (inputs.length === 0) return null;
    const submitBtn = f.querySelector('button[type=submit], input[type=submit]');
    return {
      action: f.getAttribute('action') || '',
      method: (f.getAttribute('method') || 'POST').toUpperCase(),
      submit_text: submitBtn ? (submitBtn.innerText || submitBtn.value || '').trim().slice(0,40) : '',
      inputs,
    };
  }).filter(Boolean);
}
"""
    try:
        return await page.evaluate(js)
    except Exception:
        return []


def cluster_pages_into_modules(pages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Cluster crawled pages by URL path prefix.

    Strategy: take the first non-empty path segment as the module key. Pages
    with empty path (root) become their own 'Home' module. Returns:
        [{prefix, page_count, sample_titles[], pages: [...]}]
    """
    buckets: Dict[str, List[Dict[str, Any]]] = {}
    for p in pages:
        try:
            path = urlparse(p["url"]).path or "/"
        except Exception:
            path = "/"
        segs = [s for s in path.split("/") if s]
        key = segs[0] if segs else "home"
        buckets.setdefault(key, []).append(p)

    out = []
    for prefix, group in buckets.items():
        titles = []
        for g in group[:8]:
            t = g.get("title") or g.get("url")
            if t and t not in titles:
                titles.append(t)
        out.append({
            "prefix": prefix,
            "page_count": len(group),
            "sample_titles": titles,
            "pages": group,
        })
    out.sort(key=lambda x: x["page_count"], reverse=True)
    return out
