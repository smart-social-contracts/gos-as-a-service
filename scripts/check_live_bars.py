#!/usr/bin/env python3
"""Open the live portals in a browser and check that each shows the bars of its own environment and no other.

    pip install playwright        # uses the installed Google Chrome, no browser download
    python3 scripts/check_live_bars.py [--alpha]

Every portal must show the Alpha bar, staging the staging bar below it, the demo the demo bar. The portals and their environments
come from the sheets (casals*.json), so a live portal whose /canister_ids.js no longer agrees with its sheet fails too.
A portal older than the Alpha bar is right without it; ``--alpha`` insists on it.

Exit 0 when all is right, 1 for a wrong or missing bar, 2 when a portal could not be opened.
"""

import argparse
import asyncio
import json
import sys
from pathlib import Path

from playwright.async_api import Error, async_playwright

ROOT = Path(__file__).resolve().parent.parent
SHEETS = ("casals.json", "casals.staging.json", "casals.demo.json")
# environment -> the bars its portal shows, from the top
EXPECTED = {"production": ["alpha"], "staging": ["alpha", "staging"], "demo": ["alpha", "demo"]}
# `.staging-notice` and `.demo-data-banner` are the bars of portals older than the Alpha bar.
READ = """() => [...document.querySelectorAll('.environment-bar, .staging-notice, .demo-data-banner')].map(
  (el) => el.dataset.bar || (el.matches('.demo-data-banner') ? 'demo' : 'staging'))"""


def portals() -> dict:
    """{portal address: environment}, from the sheets."""
    found = {}
    for name in SHEETS:
        for env in json.loads((ROOT / name).read_text())["environments"].values():
            if env.get("gos_environment") in EXPECTED:
                found[env["portal_url"]] = env["gos_environment"]
    missing = set(EXPECTED) - set(found.values())
    if missing:
        raise SystemExit(f"no sheet declares the portal of: {', '.join(sorted(missing))}")
    return found


async def look(browser, url: str) -> list:
    """The bars on the page, in a visitor's fresh session."""
    context = await browser.new_context(locale="en-US")
    try:
        page = await context.new_page()
        await page.goto(url, wait_until="domcontentloaded", timeout=20_000)
        # The bar is rendered together with the page's shell.
        await page.wait_for_selector(".app-shell", timeout=20_000)
        return await page.evaluate(READ)
    finally:
        await context.close()


async def check(browser, url: str, environment: str, alpha: bool) -> int:
    for attempt in (1, 2):
        try:
            bars = await look(browser, url)
            break
        except Error as e:
            if attempt == 2:
                print(f"UNREACHED  {url} ({environment}): {str(e).splitlines()[0]}")
                return 2
    expected = EXPECTED[environment]
    right = bars == expected or (not alpha and bars == expected[1:])
    print(f"{'ok        ' if right else 'WRONG     '} {url} ({environment}): bars: {', '.join(bars) or 'none'}")
    return 0 if right else 1


async def run(alpha: bool) -> int:
    async with async_playwright() as p:
        browser = await p.chromium.launch(channel="chrome")
        try:
            results = await asyncio.gather(*(check(browser, u, e, alpha) for u, e in portals().items()))
        finally:
            await browser.close()
    return 1 if 1 in results else max(results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--alpha", action="store_true", help="insist on the Alpha bar")
    sys.exit(asyncio.run(run(parser.parse_args().alpha)))
