#!/usr/bin/env python3
"""Check that a built portal (realm_registry_frontend dist) is the build variant it should be.

    python3 scripts/check_portal_variant.py <dist_dir> production|test

The portal's test-only code is behind the compile-time constant ``__GAAS_TEST_BUILD__`` (AGENTS.md, "Build
variants"). Two sentinels sit inside that code, each where it reaches the bundle exactly when the code it stands
for does:

- ``GAAS_PORTAL_TEST_BUILD_AUTH``: read by ``_createTestIdentity`` (``src/lib/auth.js``), the one entry to every
  deterministic-identity login;
- ``GAAS_PORTAL_TEST_FLAGS_PANEL``: an attribute of the test-flags panel's dialog (``TestFlagsModal.svelte``).

A production dist must hold neither; a test dist must hold both. Both directions matter: absence proves the gating
worked only if the same build makes the sentinels appear when it should.

The same holds for the page's Content-Security-Policy (``dist/.ic-assets.json5``): a test build reaches this machine's
replica over http and names localhost; a production build names none.
"""

import argparse
import sys
from pathlib import Path

SENTINELS = (b"GAAS_PORTAL_TEST_BUILD_AUTH", b"GAAS_PORTAL_TEST_FLAGS_PANEL")
VARIANTS = ("production", "test")
TEXT_SUFFIXES = {
    ".js",
    ".mjs",
    ".cjs",
    ".html",
    ".css",
    ".json",
    ".map",
    ".txt",
    ".svg",
}


def found_sentinels(dist):
    """The sentinels that occur in any text file of *dist*."""
    found = set()
    for path in sorted(Path(dist).rglob("*")):
        if path.is_file() and path.suffix.lower() in TEXT_SUFFIXES:
            data = path.read_bytes()
            found.update(s for s in SENTINELS if s in data)
    return [s.decode() for s in SENTINELS if s in found]


def names_localhost(dist):
    """Whether the Content-Security-Policy in *dist*'s .ic-assets.json5 names localhost; None without that file."""
    assets = Path(dist) / ".ic-assets.json5"
    if not assets.is_file():
        return None
    policies = [
        line
        for line in assets.read_text().splitlines()
        if '"Content-Security-Policy"' in line
    ]
    return any("localhost" in policy or "127.0.0.1" in policy for policy in policies)


def check(dist, variant):
    """None when *dist* is the *variant*; else why not."""
    dist = Path(dist)
    if variant not in VARIANTS:
        return f"unknown variant {variant!r}; one of {VARIANTS}"
    if not (dist / "index.html").is_file():
        return f"{dist}: no index.html, not a built portal"
    found = found_sentinels(dist)
    expected = [s.decode() for s in SENTINELS] if variant == "test" else []
    if found != expected:
        return f"a {variant} portal must contain the test-only sentinels {expected}, but contains {found}"
    local = names_localhost(dist)
    if local is None:
        return f"{dist}: no .ic-assets.json5, so no Content-Security-Policy"
    if local != (variant == "test"):
        return f"a {variant} portal's Content-Security-Policy must {'' if variant == 'test' else 'not '}name localhost"
    return None


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("dist")
    parser.add_argument("variant", choices=VARIANTS)
    args = parser.parse_args()
    error = check(args.dist, args.variant)
    if error:
        sys.exit(error)
    print(f"{args.dist}: {args.variant} portal")
