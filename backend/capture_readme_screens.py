"""Capture README + marketing screenshots (Wave 1-8).

Run from repo root or backend/:
  cd backend && python capture_readme_screens.py

Env (optional):
  SCREENSHOT_BASE_URL   — default FRONTEND_PUBLIC_URL or http://localhost:3000
  SCREENSHOT_PROJECT_ID — seed project for execution timeline (default proj_780c84eb521b)
  ADMIN_EMAIL / ADMIN_PASSWORD — from backend/.env

Outputs:
  docs/screenshots/01-landing.png … 07-demo-hub.png
  docs/phase10_polished_timeline.jpeg, docs/phase10_classic_with_banner.jpeg (JPEG copies)
  frontend/public/screens/{dashboard,executions,cicd}.jpg
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

BACKEND = Path(__file__).resolve().parent
REPO = BACKEND.parent
load_dotenv(BACKEND / ".env")

BASE = (
    os.environ.get("SCREENSHOT_BASE_URL", "").strip()
    or os.environ.get("FRONTEND_PUBLIC_URL", "").strip()
    or "http://localhost:3000"
).rstrip("/")
DOCS = REPO / "docs" / "screenshots"
PUBLIC = REPO / "frontend" / "public" / "screens"
DOCS_ROOT = REPO / "docs"
PROJECT_ID = os.environ.get("SCREENSHOT_PROJECT_ID", "proj_780c84eb521b").strip()
EMAIL = os.environ.get("ADMIN_EMAIL", "")
PASSWORD = os.environ.get("ADMIN_PASSWORD", "")


def _execution_href_from_mongo(project_id: str) -> str | None:
    """Fallback when the UI has no execution rows yet."""
    mongo = os.environ.get("MONGO_URL", "").strip()
    db_name = os.environ.get("DB_NAME", "").strip()
    if not mongo or not db_name:
        return None
    try:
        from pymongo import MongoClient

        cli = MongoClient(mongo, serverSelectionTimeoutMS=8000)
        db = cli[db_name]
        q = {"project_id": project_id} if project_id else {}
        doc = db.executions.find_one(q, sort=[("started_at", -1)])
        cli.close()
        if not doc or not doc.get("id"):
            return None
        pid = doc.get("project_id") or project_id
        return f"/projects/{pid}/executions/{doc['id']}"
    except Exception as exc:
        print(f"mongo fallback skipped: {exc}", file=sys.stderr)
        return None


def _png_to_jpeg(png_path: Path, jpeg_path: Path, quality: int = 88) -> None:
    try:
        from PIL import Image
    except ImportError:
        print(f"skip JPEG {jpeg_path.name} (Pillow not installed)")
        return
    img = Image.open(png_path).convert("RGB")
    img.save(jpeg_path, "JPEG", quality=quality, optimize=True)
    print(f"wrote {jpeg_path.relative_to(REPO)}")


async def _settle(page, timeout_ms: int = 25000) -> None:
    """Wait out route-chunk Suspense fallbacks and data spinners — a
    marketing shot of 'Loading…' is worse than no shot. Best-effort:
    waits until the body stops saying Loading, then a short beat."""
    try:
        await page.wait_for_function(
            "() => { const t = document.body.innerText;"
            " return !t.includes('Loading…') && !t.includes('Loading...'); }",
            timeout=timeout_ms,
        )
    except Exception:
        pass
    await page.wait_for_timeout(1000)


async def main() -> int:
    if not PASSWORD:
        print("ADMIN_PASSWORD missing — set in backend/.env", file=sys.stderr)
        return 1

    try:
        from playwright.async_api import async_playwright
    except ImportError:
        print("playwright not installed", file=sys.stderr)
        return 1

    DOCS.mkdir(parents=True, exist_ok=True)
    PUBLIC.mkdir(parents=True, exist_ok=True)

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        ctx = await browser.new_context(
            viewport={"width": 1440, "height": 900},
            device_scale_factor=1,
        )
        page = await ctx.new_page()

        # 01 — Landing (logged out)
        await page.goto(f"{BASE}/", wait_until="domcontentloaded", timeout=60000)
        await page.wait_for_timeout(1200)
        await page.screenshot(path=str(DOCS / "01-landing.png"), full_page=False)
        print("wrote 01-landing.png")

        # 06 — Demo stub login (no auth)
        await page.goto(f"{BASE}/demo-stub/login.html", wait_until="domcontentloaded", timeout=60000)
        try:
            await page.wait_for_selector("[data-testid='demo-login-card']", timeout=15000)
        except Exception:
            await page.wait_for_timeout(1500)
        await page.screenshot(path=str(DOCS / "06-demo-stub-login.png"), full_page=False)
        print("wrote 06-demo-stub-login.png")
        await page.click("[data-testid='demo-login-submit']")
        await page.wait_for_url("**/demo-stub/app.html**", timeout=15000)
        await page.wait_for_timeout(800)
        await page.screenshot(path=str(DOCS / "06b-demo-stub-app.png"), full_page=False)
        print("wrote 06b-demo-stub-app.png")

        # 07 — Demo hub (/demo)
        await page.goto(f"{BASE}/demo", wait_until="domcontentloaded", timeout=60000)
        await page.wait_for_timeout(1200)
        await page.screenshot(path=str(DOCS / "07-demo-hub.png"), full_page=False)
        print("wrote 07-demo-hub.png")

        # 02 — Login
        await page.goto(f"{BASE}/login", wait_until="domcontentloaded", timeout=60000)
        try:
            await page.wait_for_selector("[data-testid='login-card']", timeout=20000)
        except Exception:
            await page.wait_for_timeout(3000)
        await page.screenshot(path=str(DOCS / "02-login.png"), full_page=False)
        print("wrote 02-login.png")

        # Authenticate
        await page.fill("[data-testid='login-email']", EMAIL)
        await page.fill("[data-testid='login-password']", PASSWORD)
        await page.click("[data-testid='login-submit']")
        await page.wait_for_url("**/dashboard**", timeout=30000)
        # Marketing shots must not show loading skeletons or the
        # "Welcome back" toast: wait for real data (a project link) and
        # for sonner's ~4s auto-dismiss before shooting.
        try:
            await page.wait_for_selector("a[href^='/projects/']", timeout=20000)
        except Exception:
            pass
        await page.wait_for_timeout(5000)

        # 03 — Dashboard
        await page.screenshot(path=str(DOCS / "03-dashboard.png"), full_page=False)
        await page.screenshot(path=str(PUBLIC / "dashboard.jpg"), quality=82, type="jpeg")
        print("wrote 03-dashboard.png + public/screens/dashboard.jpg")

        # Resolve a project + execution (seed id may not exist on fresh DB)
        project_id = PROJECT_ID
        proj_link = page.locator("a[href^='/projects/']").first
        if await proj_link.count():
            href = await proj_link.get_attribute("href") or ""
            parts = href.strip("/").split("/")
            if len(parts) >= 2 and parts[0] == "projects":
                project_id = parts[1]

        await page.goto(
            f"{BASE}/projects/{project_id}",
            wait_until="domcontentloaded",
            timeout=60000,
        )
        try:
            await page.wait_for_selector("[data-testid='tab-executions']", timeout=25000)
        except Exception:
            pass
        await _settle(page)
        tab = page.locator("[data-testid='tab-executions']")
        if await tab.count():
            await tab.click()
            await _settle(page)
        await page.screenshot(path=str(PUBLIC / "executions.jpg"), quality=82, type="jpeg")
        print("wrote public/screens/executions.jpg")

        exec_link = page.locator("[data-testid^='exec-row-'] a[href*='/executions/']").first
        if not await exec_link.count():
            exec_link = page.locator("a[href*='/executions/']").first
        exec_href = await exec_link.get_attribute("href") if await exec_link.count() else None
        if not exec_href:
            exec_href = _execution_href_from_mongo(project_id) or _execution_href_from_mongo("")
        if not exec_href:
            print("no execution row — skipping timeline shots")
        else:
            if exec_href.startswith("/"):
                exec_url = f"{BASE}{exec_href}"
            else:
                exec_url = exec_href

            # 04 — Timeline V2 (default)
            await page.goto(exec_url, wait_until="domcontentloaded", timeout=60000)
            try:
                await page.wait_for_selector("[data-testid='execution-timeline-v2']", timeout=25000)
            except Exception:
                await page.wait_for_timeout(3000)
            await page.wait_for_timeout(2000)
            await page.screenshot(path=str(DOCS / "04-execution-timeline-v2.png"), full_page=False)
            print("wrote 04-execution-timeline-v2.png")
            _png_to_jpeg(
                DOCS / "04-execution-timeline-v2.png",
                DOCS_ROOT / "phase10_polished_timeline.jpeg",
            )

            # 05 — Classic view (?classic=1)
            sep = "&" if "?" in exec_url else "?"
            classic_url = f"{exec_url}{sep}classic=1"
            await page.goto(classic_url, wait_until="domcontentloaded", timeout=60000)
            await page.wait_for_timeout(2000)
            await page.screenshot(path=str(DOCS / "05-execution-classic.png"), full_page=False)
            print("wrote 05-execution-classic.png")
            _png_to_jpeg(
                DOCS / "05-execution-classic.png",
                DOCS_ROOT / "phase10_classic_with_banner.jpeg",
            )

        # CI/CD marketing shot
        await page.goto(f"{BASE}/cicd", wait_until="domcontentloaded", timeout=60000)
        try:
            await page.wait_for_selector("[data-testid='ci-tab-gitlab']", timeout=25000)
        except Exception:
            pass
        await _settle(page)
        tab = page.locator("[data-testid='ci-tab-gitlab']")
        if await tab.count():
            await tab.click()
            await page.wait_for_timeout(500)
        section = page.locator("[data-testid='ci-pipeline-section']")
        if await section.count():
            await section.scroll_into_view_if_needed()
            await page.wait_for_timeout(400)
        await page.screenshot(path=str(PUBLIC / "cicd.jpg"), quality=82, type="jpeg")
        print("wrote public/screens/cicd.jpg")

        await browser.close()

    print(f"done — base URL {BASE}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))