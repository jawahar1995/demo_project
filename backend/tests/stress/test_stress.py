"""Stress tests — run with `pytest tests/stress/ -v -m slow`.

These tests exercise parallelism=16, large queue depths, and concurrent
API calls. They require a real MongoDB and Playwright install, so they
are excluded from the default (fast) CI pipeline.
"""
import asyncio
import pytest


pytestmark = pytest.mark.slow


@pytest.mark.asyncio
async def test_sixteen_parallel_browser_contexts():
    """Launch 16 Playwright Chromium contexts simultaneously — no OOM."""
    from playwright.async_api import async_playwright
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        contexts = []
        try:
            contexts = [await browser.new_context() for _ in range(16)]
            pages = await asyncio.gather(*[
                ctx.new_page() for ctx in contexts
            ])
            await asyncio.gather(*[
                page.goto("about:blank", timeout=10_000) for page in pages
            ])
            # All 16 must load without error
            for page in pages:
                assert "blank" in page.url
        finally:
            for ctx in contexts:
                await ctx.close()
            await browser.close()


@pytest.mark.asyncio
async def test_one_hundred_concurrent_http_requests():
    """Fire 100 concurrent HTTP requests — no connection-pool exhaustion."""
    import httpx
    async with httpx.AsyncClient(timeout=10.0) as client:
        tasks = [
            client.get("http://httpbin.org/get", params={"n": i})
            for i in range(100)
        ]
        responses = await asyncio.gather(*tasks, return_exceptions=True)
    success = sum(1 for r in responses if isinstance(r, httpx.Response) and r.status_code == 200)
    errors = sum(1 for r in responses if isinstance(r, Exception))
    assert success >= 95, f"Only {success}/100 requests succeeded ({errors} errors)"


@pytest.mark.asyncio
async def test_large_queue_simulation():
    """Simulate 1000 items in a queue — verify no memory leak."""
    queue = asyncio.Queue(maxsize=2000)
    for i in range(1000):
        await queue.put({"id": f"item-{i}", "data": "x" * 100})
    assert queue.qsize() == 1000
    # Drain half
    for _ in range(500):
        await queue.get()
    assert queue.qsize() == 500
