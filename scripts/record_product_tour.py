"""Product tour recorder — generates /app/frontend/public/tour.{webm,mp4}.

Produces a ~55-second scripted walkthrough of Greenlight's core value loop
(landing → sign up → create a project → discover → run → Teams alert setup)
with on-screen captions, using Playwright's built-in video recording.

Run manually whenever the UI drifts far enough that the video looks stale:

    python scripts/record_product_tour.py

The script drives a visible browser against REACT_APP_BACKEND_URL (the live
preview deployment), records the session as .webm at 1280×720, then
transcodes to .mp4 (h.264 + faststart) for Safari/iOS compatibility. Both
files land in frontend/public/ so they ship with the build.

Captions are injected via a CSS overlay (not a real HTML element on the
page) so the recording stays clean even if we redesign the app later.

Env vars (loaded from backend/.env via python-dotenv if present):
  REACT_APP_BACKEND_URL  — target host (default: live preview URL)
  ADMIN_EMAIL            — required, login email for the scripted walkthrough
  ADMIN_PASSWORD         — required, login password (DO NOT commit a real one)
"""
from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
import sys
from pathlib import Path

from playwright.async_api import async_playwright

# Pick up ADMIN_EMAIL / ADMIN_PASSWORD / REACT_APP_BACKEND_URL from
# backend/.env when running locally (no-op if dotenv or the file is missing).
try:
    from dotenv import load_dotenv  # type: ignore[import-not-found]
    _BACKEND_ENV = Path(__file__).resolve().parent.parent / "backend" / ".env"
    if _BACKEND_ENV.exists():
        load_dotenv(_BACKEND_ENV, override=False)
except Exception:
    pass

BACKEND_URL = os.environ.get(
    "REACT_APP_BACKEND_URL",
    "http://localhost:3000",
).rstrip("/")

OUT_DIR = Path(__file__).resolve().parent.parent / "frontend" / "public"
VIDEO_DIR = Path(__file__).resolve().parent / "_tour_out"
VIDEO_DIR.mkdir(parents=True, exist_ok=True)

# Admin creds for the scripted walkthrough. MUST be supplied via env so
# real credentials never get committed to source.
ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD")
if not ADMIN_EMAIL or not ADMIN_PASSWORD:
    sys.exit(
        "ERROR: ADMIN_EMAIL and ADMIN_PASSWORD must be set in the environment "
        "(or in backend/.env). See backend/.env.example."
    )

CAPTION_CSS = """
#gl-tour-caption {
  position: fixed;
  left: 50%;
  bottom: 60px;
  transform: translateX(-50%);
  background: rgba(5, 150, 105, 0.95);
  color: white;
  padding: 14px 26px;
  font: 600 20px/1.25 ui-sans-serif, system-ui, -apple-system, Segoe UI, sans-serif;
  letter-spacing: 0.01em;
  border-radius: 0;
  box-shadow: 0 8px 32px rgba(0,0,0,0.25);
  max-width: 900px;
  text-align: center;
  z-index: 2147483647;
  pointer-events: none;
  transition: opacity 350ms ease;
  opacity: 0;
}
#gl-tour-caption.visible { opacity: 1; }
#gl-tour-counter {
  position: fixed;
  right: 24px;
  top: 24px;
  background: rgba(0,0,0,0.75);
  color: #10b981;
  padding: 6px 12px;
  font: 700 12px ui-monospace, SFMono-Regular, monospace;
  letter-spacing: 0.2em;
  z-index: 2147483647;
  pointer-events: none;
}
"""


async def install_caption_ui(page):
    await page.add_style_tag(content=CAPTION_CSS)
    await page.evaluate(
        """() => {
          if (document.getElementById('gl-tour-caption')) return;
          const d = document.createElement('div');
          d.id = 'gl-tour-caption';
          document.body.appendChild(d);
          const c = document.createElement('div');
          c.id = 'gl-tour-counter';
          c.textContent = 'GREENLIGHT · PRODUCT TOUR';
          document.body.appendChild(c);
        }"""
    )


async def caption(page, text: str, hold_ms: int = 2400):
    """Show a caption, hold it, then hide."""
    await install_caption_ui(page)
    await page.evaluate(
        """([t]) => {
          const el = document.getElementById('gl-tour-caption');
          if (!el) return;
          el.textContent = t;
          el.classList.add('visible');
        }""",
        [text],
    )
    await page.wait_for_timeout(hold_ms)


async def hide_caption(page):
    await page.evaluate(
        """() => {
          const el = document.getElementById('gl-tour-caption');
          if (el) el.classList.remove('visible');
        }"""
    )


async def record():
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(
            viewport={"width": 1280, "height": 720},
            record_video_dir=str(VIDEO_DIR),
            record_video_size={"width": 1280, "height": 720},
        )
        page = await context.new_page()

        try:
            # -- 0:00 Landing hero (~4s) --------------------------------
            await page.goto(f"{BACKEND_URL}/", wait_until="load")
            await page.wait_for_timeout(500)
            await caption(
                page,
                "Greenlight — AI-authored QA, in about 10 minutes.",
                2200,
            )
            await hide_caption(page)
            await page.wait_for_timeout(300)

            # -- 0:04 Architecture preview (~5s) ------------------------
            await page.goto(f"{BACKEND_URL}/architecture", wait_until="load")
            await page.wait_for_timeout(500)
            await caption(page, "Four principles · six feature families · one platform.", 2400)
            # scroll down to show the ASCII diagram briefly
            await page.evaluate("window.scrollTo({ top: 700, behavior: 'smooth' })")
            await page.wait_for_timeout(1500)
            await hide_caption(page)

            # -- 0:09 Log in as admin (~5s) -----------------------------
            await page.goto(f"{BACKEND_URL}/login", wait_until="load")
            await page.wait_for_timeout(500)
            await caption(page, "Sign in — or spin up a free account.", 1800)
            await page.fill('input[type="email"]', ADMIN_EMAIL)
            await page.fill('input[type="password"]', ADMIN_PASSWORD)
            await hide_caption(page)
            await page.wait_for_timeout(200)
            await page.click('button[type="submit"]')
            await page.wait_for_url("**/dashboard*", timeout=15000)
            await page.wait_for_timeout(600)

            # -- 0:14 Dashboard tour (~5s) ------------------------------
            await caption(
                page, "Every project, every release — one pane of glass.", 2400
            )
            await page.wait_for_timeout(1800)
            await hide_caption(page)

            # -- 0:19 Into a project → discover/plan (~10s) -------------
            # Click first project card if present, else stay on dashboard
            try:
                first_project = page.locator('[data-testid^="project-card-"]').first
                if await first_project.count():
                    await first_project.click()
                    await page.wait_for_timeout(1500)
                    await caption(
                        page,
                        "Paste a URL. The AI crawls. A test plan appears.",
                        2800,
                    )
                    await page.wait_for_timeout(2800)
                    await hide_caption(page)
            except Exception:
                pass

            # -- 0:29 CI/CD wizard + greenlightyourapp.com docs (~8s) ---
            await page.goto(f"{BACKEND_URL}/cicd", wait_until="load")
            await page.wait_for_timeout(700)
            await caption(
                page, "One-click CI snippets — GitHub, GitLab, CircleCI, Azure.", 2600
            )
            await page.evaluate("window.scrollTo({ top: 600, behavior: 'smooth' })")
            await page.wait_for_timeout(2000)
            await hide_caption(page)

            # -- 0:37 Connect a chat channel (~9s) ----------------------
            await page.evaluate(
                "document.querySelector('[data-testid=\"chat-setup-section\"]')?.scrollIntoView({behavior:'smooth', block:'start'})"
            )
            await page.wait_for_timeout(1200)
            await caption(
                page,
                "Slack · Microsoft Teams · Discord — alerts in under a minute.",
                3000,
            )
            # Flip through the tabs to show all three
            for tab_id in ("chat-tab-slack", "chat-tab-teams", "chat-tab-discord"):
                loc = page.locator(f'[data-testid="{tab_id}"]')
                if await loc.count():
                    await loc.click()
                    await page.wait_for_timeout(900)
            await hide_caption(page)

            # -- 0:46 Support / customer service (~4s) ------------------
            await page.goto(f"{BACKEND_URL}/support/help", wait_until="load")
            await page.wait_for_timeout(600)
            await caption(
                page,
                "Even support tickets pipe into your team's chat.",
                2200,
            )
            await page.wait_for_timeout(1700)
            await hide_caption(page)

            # -- 0:50 Close on CTA (~5s) --------------------------------
            await page.goto(f"{BACKEND_URL}/", wait_until="load")
            await page.wait_for_timeout(800)
            await caption(
                page, "Your green-light score is one paste away.", 3200
            )
            await page.wait_for_timeout(1200)
            # -- ~0:55 end
        finally:
            await context.close()
            await browser.close()

    # Find the webm file Playwright wrote
    webm_files = sorted(VIDEO_DIR.glob("*.webm"), key=lambda p: p.stat().st_mtime)
    if not webm_files:
        raise SystemExit("No recording produced")
    latest = webm_files[-1]

    dst_webm = OUT_DIR / "tour.webm"
    shutil.copy2(latest, dst_webm)
    print(f"Wrote {dst_webm} ({dst_webm.stat().st_size // 1024} KB)")

    # Transcode to h.264 mp4 for Safari/iOS. ~1.5 Mbps is plenty for 720p UI.
    dst_mp4 = OUT_DIR / "tour.mp4"
    cmd = [
        "ffmpeg", "-y", "-i", str(latest),
        "-c:v", "libx264", "-profile:v", "high", "-pix_fmt", "yuv420p",
        "-preset", "medium", "-crf", "23",
        "-movflags", "+faststart",
        "-an",  # silent tour — drop any audio track
        str(dst_mp4),
    ]
    print("Transcoding →", dst_mp4)
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print(f"Wrote {dst_mp4} ({dst_mp4.stat().st_size // 1024} KB)")

    # Also drop a poster frame so <video poster=…> has something to show
    # before the user clicks play.
    dst_poster = OUT_DIR / "tour-poster.jpg"
    subprocess.run(
        ["ffmpeg", "-y", "-i", str(latest), "-ss", "0.5", "-vframes", "1",
         "-q:v", "3", str(dst_poster)],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    print(f"Wrote {dst_poster}")

    # Clean up the Playwright staging dir so we don't commit raw .webms
    shutil.rmtree(VIDEO_DIR, ignore_errors=True)


if __name__ == "__main__":
    try:
        asyncio.run(record())
    except KeyboardInterrupt:
        sys.exit(130)
