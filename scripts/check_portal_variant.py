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
