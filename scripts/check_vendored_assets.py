#!/usr/bin/env python3
"""The portal's vendored files are the ones src/realm_registry_frontend/vendored-assets.json records: same sha256.
No downloads; exits 1 and names each file that differs or is missing."""

import hashlib
import json
import sys
from pathlib import Path

FRONTEND = Path(__file__).resolve().parents[1] / "src" / "realm_registry_frontend"


def problems(frontend: Path = FRONTEND) -> list[str]:
    record = json.loads((frontend / "vendored-assets.json").read_text(encoding="utf-8"))
    out = []
    for asset in record["assets"]:
        path = frontend / asset["path"]
        if not path.is_file():
            out.append(f"{asset['path']}: missing")
            continue
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest != asset["sha256"]:
            out.append(f"{asset['path']}: sha256 {digest}, the record says {asset['sha256']} ({asset['name']} {asset['version']})")
    return out


if __name__ == "__main__":
    found = problems()
    for line in found:
        print(line)
    if found:
        sys.exit(1)
    print("vendored files match vendored-assets.json")
