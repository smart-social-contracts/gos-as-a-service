"""CI tests the registry against the file-registry release casals.json installs, and checks the vendored portal
files against their record."""

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_ci_checks_out_the_file_registry_casals_json_installs():
    ci = (ROOT / ".github/workflows/ci.yml").read_text()
    assert "ref: ${{ steps.file_registry.outputs.ref }}" in ci
    assert "python3 scripts/file_registry_ref.py" in ci
    ref = _load("file_registry_ref").file_registry_ref()
    assert ref == "v0.1.2"
    assert f"file-registry@{ref}:" in (ROOT / "casals.json").read_text()


def test_the_vendored_portal_files_match_their_record(tmp_path):
    check = _load("check_vendored_assets")
    assert check.problems() == []
    assert "python3 scripts/check_vendored_assets.py" in (ROOT / ".github/workflows/ci.yml").read_text()
    record = json.loads((ROOT / "src/realm_registry_frontend/vendored-assets.json").read_text())
    copy = tmp_path / "fe"
    for asset in record["assets"]:
        target = copy / asset["path"]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((ROOT / "src/realm_registry_frontend" / asset["path"]).read_bytes())
    (copy / "vendored-assets.json").write_text(json.dumps(record))
    (copy / record["assets"][0]["path"]).write_bytes(b"changed")
    assert len(check.problems(copy)) == 1
