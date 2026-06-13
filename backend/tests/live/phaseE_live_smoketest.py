"""Phase E — LIVE sanity test with real Playwright browsers.

Not run by pytest. Prints the version string of each engine and loads a
simple HTML page in each, proving all three actually execute (not just
a label).

Run:
    cd /app && PLAYWRIGHT_BROWSERS_PATH=0 python -m backend.tests.live.phaseE_live_smoketest
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from playwright.async_api import async_playwright


async def check_engine(p, engine_name: str) -> dict:
    bt = getattr(p, engine_name)
    browser = await bt.launch(headless=True)
    context = await browser.new_context()
    page = await context.new_page()
    await page.set_content(f"<h1 id=x>Hello from {engine_name}</h1>")
    title = await page.locator("#x").text_content()
    # Capture a user-agent to prove it's actually that engine, not a relabel.
    ua = await page.evaluate("() => navigator.userAgent")
    await browser.close()
    return {
        "engine": engine_name,
        "version": browser.version,
        "title": title,
        "user_agent_fragment": ua[:100],
    }


async def main():
    async with async_playwright() as p:
        for eng in ("chromium", "firefox", "webkit"):
            out = await check_engine(p, eng)
            print(f"  {eng:10s} v{out['version']:12s}  UA: {out['user_agent_fragment']}")


if __name__ == "__main__":
    asyncio.run(main())
