#!/usr/bin/env python3
"""Build the realm registry backend wasm, production or test.

    python3 scripts/pack_registry_backend.py [--variant production|test] [--gzip]
    python3 scripts/pack_registry_backend.py --check <file.wasm[.gz]> --variant production|test

basilisk packs the whole ``src/realm_registry_backend`` tree, so test-only code left in that tree would ship to
production even if no setting could reach it. The two variants therefore live in ``scripts/build_variants/``,
outside the packed tree, and exactly one is copied over ``src/realm_registry_backend/core/build_variant.py`` before
packing; production is copied back afterwards, whatever happened. Production is the default; a test build has to be
asked for. The finished wasm is byte-scanned for the test-only symbols, so the variant is checked against the
artifact rather than assumed from the flag. Same design as realms-gos ``scripts/pack_realm_backend.py``.

Prints the path of the wasm (``--gzip``: of the ``.wasm.gz`` next to it). ``--check`` builds nothing: it scans a wasm
that exists already, such as a release asset after it was copied, for the variant it should be.
"""

import argparse
import gzip
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CANISTER = "realm_registry_backend"
SRC = ROOT / "src" / CANISTER
WASM = ROOT / ".basilisk" / CANISTER / f"{CANISTER}.wasm"
VARIANTS = ("production", "test")
DEFAULT_VARIANT = "production"
VARIANTS_DIR = ROOT / "scripts" / "build_variants"
ACTIVE_VARIANT = SRC / "core" / "build_variant.py"
# Defined only in scripts/build_variants/test.py: a wasm that contains them is a test build.
TEST_ONLY_SYMBOLS = (b"GAAS_REGISTRY_TEST_BUILD", b"REGISTRY_MAINNET_NETWORKS")


def select_build_variant(variant):
    """Copy the chosen variant over the module the canister imports."""
    shutil.copyfile(VARIANTS_DIR / f"{variant}.py", ACTIVE_VARIANT)


def verify_build_variant(wasm, variant):
    """Fail unless the wasm holds the test-only symbols exactly when it is the test variant.

    Both directions are checked: a scan that could only ever pass would prove nothing.
    """
    code = Path(wasm).read_bytes()
    if code[:2] == b"\x1f\x8b":  # a release asset: the gzipped wasm
        code = gzip.decompress(code)
    found = [s.decode() for s in TEST_ONLY_SYMBOLS if s in code]
    expected = [s.decode() for s in TEST_ONLY_SYMBOLS] if variant == "test" else []
    if found != expected:
        sys.exit(
            f"a {variant} wasm must contain the test-only symbols {expected}, but contains {found}"
        )


def pack(variant=DEFAULT_VARIANT):
    if variant not in VARIANTS:
        sys.exit(f"unknown variant {variant!r}; one of {VARIANTS}")
    # PYTHONHASHSEED=0: basilisk orders the method metadata it embeds by Python's hash seed, so the same tree gives the
    # same wasm only under one seed.
    env = dict(
        os.environ,
        CANISTER_CANDID_PATH=str(SRC / f"{CANISTER}.did"),
        PYTHONHASHSEED="0",
    )
    try:
        select_build_variant(variant)
        # The entry relative to the checkout, as icp.yaml gives the installer's: basilisk reads its types from every
        # file under the first directory named "src" on the entry's path, so an absolute path in a checkout that has
        # a "src" above it (…/src/gos-as-a-service/src/…) would put other files in the .did and the wasm.
        subprocess.run(
            [sys.executable, "-m", "basilisk", CANISTER, f"src/{CANISTER}/main.py"],
            cwd=ROOT,
            env=env,
            check=True,
        )
    finally:
        select_build_variant(DEFAULT_VARIANT)
    verify_build_variant(WASM, variant)
    return WASM


def release_gzip(wasm):
    """What a release publishes: the wasm gzipped next to it, with no file name or time in the gzip header, so that
    the same wasm always gives the same .wasm.gz."""
    gz = wasm.with_suffix(".wasm.gz")
    with open(wasm, "rb") as plain, open(gz, "wb") as raw, gzip.GzipFile(
        filename="", mode="wb", compresslevel=9, fileobj=raw, mtime=0
    ) as packed:
        shutil.copyfileobj(plain, packed)
    return gz


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--variant", choices=VARIANTS, default=DEFAULT_VARIANT)
    parser.add_argument(
        "--check",
        metavar="WASM",
        help="build nothing; check that WASM (.wasm or .wasm.gz) is the --variant build",
    )
    parser.add_argument(
        "--gzip",
        action="store_true",
        help="also write the .wasm.gz a release publishes",
    )
    args = parser.parse_args()
    if args.check:
        verify_build_variant(args.check, args.variant)
        print(f"{args.check}: {args.variant} registry")
        sys.exit(0)
    wasm = pack(args.variant)
    print(release_gzip(wasm) if args.gzip else wasm)
