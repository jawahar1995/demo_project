"""Marketing landing JPEGs — thin wrapper around capture_readme_screens.py."""
import asyncio
import sys

from capture_readme_screens import main as _capture_all


async def main():
    code = await _capture_all()
    if code != 0:
        sys.exit(code)


if __name__ == "__main__":
    asyncio.run(main())
