#!/usr/bin/env python3
"""Open the live portals in a browser and check that each shows the bar of its own environment and no other.

    pip install playwright        # uses the installed Google Chrome, no browser download
    python3 scripts/check_live_notices.py [--alpha]

Staging must show "Staging: test environment", the demo "Demo with simulated data", production neither. The portals and
their environments come from the sheets (casals*.json), so a live portal whose /canister_ids.js no longer agrees with
its sheet fails too. ``--alpha`` also asks for the Alpha box, which every home page shows to a visitor who is not signed
in (a registry controller can take it away: realm_registry_backend/core/alpha_notice.py).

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
# environment -> the bars its portal shows
EXPECTED = {"production": [], "staging": ["staging"], "demo": ["demo"]}
READ = """() => {
  const bars = [];
  for (const el of document.querySelectorAll('.staging-notice, .demo-data-banner')) {
    if (el.matches('.demo-data-banner')) bars.push('demo');
    else bars.push(/^Staging:/.test(el.innerText.trim()) ? 'staging' : 'unknown environment');
  }
  return bars;
}"""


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


async def look(browser, url: str, alpha: bool):
    """(the bars on the page, whether the Alpha box is there), in a visitor's fresh English session."""
    context = await browser.new_context(locale="en-US")
    try:
        page = await context.new_page()
        await page.goto(url, wait_until="domcontentloaded", timeout=20_000)
        # The bars are rendered together with the page's shell.
        await page.wait_for_selector(".app-shell", timeout=20_000)
        bars, box = await page.evaluate(READ), False
        if alpha:
            try:
                await page.wait_for_selector("aside.alpha-notice", timeout=15_000)
                box = True
            except Error:
                pass
        return bars, box
    finally:
        await context.close()


async def check(browser, url: str, environment: str, alpha: bool) -> int:
    for attempt in (1, 2):
        try:
            bars, box = await look(browser, url, alpha)
            break
        except Error as e:
            problem = str(e).splitlines()[0]
            if attempt == 2:
                print(f"UNREACHED  {url} ({environment}): {problem}")
                return 2
    right = bars == EXPECTED[environment] and (box or not alpha)
    seen = f"bars: {', '.join(bars) or 'none'}" + (f"; Alpha box: {'yes' if box else 'no'}" if alpha else "")
    print(f"{'ok        ' if right else 'WRONG     '} {url} ({environment}): {seen}")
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
    parser.add_argument("--alpha", action="store_true", help="also ask for the Alpha box on every home page")
    sys.exit(asyncio.run(run(parser.parse_args().alpha)))
