"""UI audit — full-page screenshots of every route in light + dark.

Usage (backend venv, with backend on :8001 and frontend on :3000):
    python scripts/ui_audit.py [--base http://localhost:3000] [--out DIR]

Logs in with ADMIN_EMAIL/ADMIN_PASSWORD from backend/.env, discovers a
project + execution for the detail pages, and writes
<out>/<theme>/<page>.png for human review. Not part of any test lane.
"""
import argparse
import os
import sys
from pathlib import Path

from dotenv import dotenv_values
from playwright.sync_api import sync_playwright

REPO = Path(__file__).resolve().parents[1]

PUBLIC_PAGES = [
    ("landing", "/"),
    ("pricing", "/pricing"),
    ("demo", "/demo"),
    ("login", "/login"),
    ("cicd", "/cicd"),
    ("changelog", "/changelog"),
    ("architecture", "/architecture"),
    ("privacy", "/privacy"),
]

AUTHED_PAGES = [
    ("dashboard", "/dashboard"),
    ("projects", "/projects"),
    ("settings", "/settings"),
    ("billing", "/billing"),
    ("onboarding", "/onboarding"),
    ("support-tickets", "/support/tickets"),
    ("support-feedback", "/support/feedback"),
    ("support-help", "/support/help"),
    ("support-conversations", "/support/conversations"),
    ("support-notifications", "/support/notifications"),
    ("support-analytics", "/support/analytics"),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:3000")
    ap.add_argument("--out", default=str(REPO / "test_reports" / "ui-audit"))
    args = ap.parse_args()

    env = dotenv_values(REPO / "backend" / ".env")
    email = env.get("ADMIN_EMAIL")
    password = env.get("ADMIN_PASSWORD")
    if not email or not password:
        sys.exit("ADMIN_EMAIL/ADMIN_PASSWORD not found in backend/.env")

    out_root = Path(args.out)
    errors: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch()

        def shoot(page, name, theme):
            d = out_root / theme
            d.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(d / f"{name}.png"), full_page=True)

        for theme in ("light", "dark"):
            ctx = browser.new_context(viewport={"width": 1280, "height": 800})
            if theme == "dark":
                ctx.add_init_script(
                    "try{localStorage.setItem('theme','dark');"
                    "document.documentElement.classList.add('dark')}catch(e){}"
                )
            page = ctx.new_page()
            page.on("pageerror", lambda e: errors.append(f"[{theme}] {e}"))

            for name, path in PUBLIC_PAGES:
                page.goto(args.base + path, wait_until="networkidle")
                page.wait_for_timeout(600)
                shoot(page, name, theme)

            # login (session cookie via same-origin fetch through dev proxy)
            page.goto(args.base + "/login", wait_until="networkidle")
            status = page.evaluate(
                """async ([email, password]) => {
                    const r = await fetch('/api/auth/login', {
                        method: 'POST',
                        headers: {'Content-Type': 'application/json'},
                        body: JSON.stringify({email, password}),
                        credentials: 'include',
                    });
                    return r.status;
                }""",
                [email, password],
            )
            if status != 200:
                print(f"!! login failed ({status}) — skipping authed pages for {theme}")
                ctx.close()
                continue

            # discover detail-page targets
            ids = page.evaluate(
                """async () => {
                    const pj = await (await fetch('/api/projects', {credentials:'include'})).json();
                    const projects = pj.projects || pj || [];
                    const out = {project_id: null, execution_id: null};
                    for (const pr of projects) {
                        const ex = await (await fetch(`/api/projects/${pr.id}/executions?limit=1`,
                            {credentials:'include'})).json();
                        const list = ex.executions || ex || [];
                        if (!out.project_id) out.project_id = pr.id;
                        if (list.length) {
                            out.project_id = pr.id;
                            out.execution_id = list[0].id;
                            break;
                        }
                    }
                    return out;
                }"""
            )
            pages = list(AUTHED_PAGES)
            if ids.get("project_id"):
                pages.insert(2, ("project-detail", f"/projects/{ids['project_id']}"))
                if ids.get("execution_id"):
                    pages.insert(3, (
                        "execution-detail",
                        f"/projects/{ids['project_id']}/executions/{ids['execution_id']}",
                    ))
            print(f"[{theme}] detail targets: {ids}")

            for name, path in pages:
                page.goto(args.base + path, wait_until="networkidle")
                page.wait_for_timeout(800)
                shoot(page, name, theme)

            ctx.close()
        browser.close()

    print(f"done -> {out_root}")
    if errors:
        print("PAGE ERRORS:")
        for e in dict.fromkeys(errors):
            print(" ", e)


if __name__ == "__main__":
    main()
