"""The registry and the installer are built on the CPython template pinned by sha256 in scripts/basilisk_template.py,
in a release and in CI alike."""

import hashlib
import importlib.util
import pathlib
import re
import sys

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "basilisk_template", ROOT / "scripts" / "basilisk_template.py"
)
template = importlib.util.module_from_spec(spec)
spec.loader.exec_module(template)


def runs(workflow, job):
    doc = yaml.safe_load((ROOT / ".github" / "workflows" / workflow).read_text())
    return [s.get("run") or "" for s in doc["jobs"][job]["steps"]]


@pytest.mark.parametrize(
    "workflow, job, build",
    [
        ("release.yml", "build", "python -m basilisk realm_installer"),
        ("ci.yml", "integration", "icp deploy realm_registry_backend realm_installer"),
    ],
)
def test_every_backend_build_is_handed_the_pinned_template(workflow, job, build):
    steps = runs(workflow, job)
    pinned = next(i for i, r in enumerate(steps) if "scripts/basilisk_template.py" in r)
    built = next(i for i, r in enumerate(steps) if build in r)
    assert pinned < built and '[ -f "$BASILISK_TEMPLATE_WASM" ] ||' in steps[built]
    assert re.findall(r"ic-basilisk==([\d.]+)", "".join(steps)) == [
        template.BASILISK_VERSION
    ]


def test_every_backend_build_takes_one_hash_seed(monkeypatch):
    """basilisk orders the method metadata it embeds by Python's hash seed: one seed, one wasm per commit."""
    steps = runs("release.yml", "build")
    built = next(
        i for i, r in enumerate(steps) if "python -m basilisk realm_installer" in r
    )
    assert steps[built].index("export PYTHONHASHSEED=0") < steps[built].index(
        "python -m basilisk realm_installer"
    )
    icp = yaml.safe_load((ROOT / "icp.yaml").read_text())
    commands = {
        c["name"]: c["build"]["steps"][0]["commands"]
        for c in icp["canisters"]
        if "build" in c
    }
    assert commands["realm_installer"][0].startswith("PYTHONHASHSEED=0 ")
    assert (
        commands["realm_registry_backend"][0]
        == "python scripts/pack_registry_backend.py"
    )

    sys.path.insert(0, str(ROOT / "scripts"))
    import pack_registry_backend as packer

    seen = []
    monkeypatch.setenv("PYTHONHASHSEED", "random")
    monkeypatch.setattr(
        packer.subprocess, "run", lambda cmd, **kw: seen.append(kw["env"])
    )
    monkeypatch.setattr(packer, "select_build_variant", lambda variant: None)
    monkeypatch.setattr(packer, "verify_build_variant", lambda wasm, variant: None)
    packer.pack("test")
    assert [env["PYTHONHASHSEED"] for env in seen] == ["0"]


def test_ci_checks_that_the_build_emits_the_committed_did_files():
    dids = [
        "src/realm_registry_backend/realm_registry_backend.did",
        "src/realm_installer/realm_installer.did",
    ]
    steps = runs("ci.yml", "integration")
    built = next(
        i for i, r in enumerate(steps) if "icp deploy realm_registry_backend" in r
    )
    assert steps[built].index("rm " + " ".join(dids)) < steps[built].index("icp deploy")
    assert steps[built + 1] == "git diff --exit-code -- " + " ".join(dids)


@pytest.fixture
def cache(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    monkeypatch.setattr(
        template, "TEMPLATE_SHA256", hashlib.sha256(b"the template").hexdigest()
    )


def test_a_download_reaches_the_cache_only_when_it_matches(cache):
    def fetch(data):
        return lambda url, path: pathlib.Path(path).write_bytes(data)

    with pytest.raises(SystemExit, match="not the pinned"):
        template.ensure(fetch(b"another template"))
    assert not template.cache_path().exists()
    assert template.ensure(fetch(b"the template")).read_bytes() == b"the template"
    template.cache_path().write_bytes(b"changed in the cache")
    with pytest.raises(SystemExit, match="refusing to build on it"):
        template.ensure(fetch(b"the template"))
