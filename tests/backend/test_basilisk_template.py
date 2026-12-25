"""The registry and the installer are built on the CPython template pinned by sha256 in scripts/basilisk_template.py,
in a release and in CI alike."""

import hashlib
import importlib.util
import os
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



def test_both_builds_name_their_entry_relative_to_the_checkout(monkeypatch):
    """basilisk reads its types from every file under the first directory named "src" on the entry's path: an
    absolute path in a checkout below another "src" would change the .did and the wasm with where the checkout is."""
    icp = yaml.safe_load((ROOT / "icp.yaml").read_text())
    commands = {
        c["name"]: c["build"]["steps"][0]["commands"]
        for c in icp["canisters"]
        if "build" in c
    }
    assert " src/realm_installer/main.py" in commands["realm_installer"][0]

    sys.path.insert(0, str(ROOT / "scripts"))
    import pack_registry_backend as packer

    seen = []
    monkeypatch.setattr(
        packer.subprocess, "run", lambda cmd, **kw: seen.append((cmd, kw["cwd"]))
    )
    monkeypatch.setattr(packer, "select_build_variant", lambda variant: None)
    monkeypatch.setattr(packer, "verify_build_variant", lambda wasm, variant: None)
    packer.pack("production")
    ((cmd, cwd),) = seen
    assert cmd[-1] == "src/realm_registry_backend/main.py" and cwd == packer.ROOT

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


def test_the_same_wasm_gives_the_same_wasm_gz(tmp_path):
    """A gzip header records a file name and a time unless told not to; the release's carry neither."""
    sys.path.insert(0, str(ROOT / "scripts"))
    import pack_registry_backend as packer

    wasm = tmp_path / "canister.wasm"
    wasm.write_bytes(b"\0asm" + bytes(range(256)) * 64)
    first = packer.release_gzip(wasm).read_bytes()
    os.utime(wasm, (1, 1))
    assert packer.release_gzip(wasm).read_bytes() == first
    flags, mtime = first[3], int.from_bytes(first[4:8], "little")
    assert (flags & 0x08, mtime) == (0, 0)  # no FNAME field, no time
    gzips = [
        line.split("#")[0].split()
        for path in sorted((ROOT / ".github" / "workflows").glob("*.yml"))
        for line in path.read_text().splitlines()
        if line.strip().startswith("gzip ")
    ]
    assert gzips and all(
        cmd[1].startswith("-") and "n" in cmd[1] for cmd in gzips
    ), gzips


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
