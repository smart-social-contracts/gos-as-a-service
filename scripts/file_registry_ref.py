#!/usr/bin/env python3
"""The file-registry release the release's sheet (casals.json) installs, for CI to test the registry against that
version. Exits 1 when casals.json names none, or more than one."""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = re.compile(r"release:smart-social-contracts/file-registry@(v[0-9][^:]*):")


def sheet_refs(root: Path = ROOT) -> dict[str, set[str]]:
    refs = {}
    for sheet in sorted(root.glob("casals*.json")):
        found = set(SOURCE.findall(sheet.read_text(encoding="utf-8")))
        if found:
            refs[sheet.name] = found
    return refs


def file_registry_ref(root: Path = ROOT) -> str:
    versions = sheet_refs(root).get("casals.json", set())
    if len(versions) != 1:
        raise SystemExit(f"casals.json names file-registry {sorted(versions) or 'nowhere'}: expected one version")
    return next(iter(versions))


if __name__ == "__main__":
    print(file_registry_ref())
