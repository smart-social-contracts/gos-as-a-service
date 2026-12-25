"""The registry's two builds, production and test (AGENTS.md, "Build variants").

The checked-in ``core/build_variant.py`` is the production variant: importing the registry code plainly is the
production build. The ``registry_test_build`` fixture (tests/conftest.py) swaps in the test variant.
"""

import gzip
import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from core import build_variant
from core.env_config import (
    apply_env_config,
    apply_env_inheritance,
    get_env_config_payload,
    is_can_test_mode,
)
from core.models import RegistryConfig
from core.runtime_flags import (
    apply_test_flags,
    get_flag,
    get_runtime_flags_payload,
    is_card_billing_disabled,
    set_canister_config_from_json,
)

ROOT = Path(__file__).resolve().parents[2]
VARIANTS = ROOT / "scripts" / "build_variants"
sys.path.insert(0, str(ROOT / "scripts"))

import pack_registry_backend as packer  # noqa: E402

_KEYS = (
    "flag:network",
    "flag:test_mode",
    "flag:test_mode_ii_bypass",
    "flag:test_mode_user_self_registration",
    "flag:test_mode_skip_authentication",
    "flag:test_mode_disable_card_billing",
    "env:can_test_mode",
    "env:open_mode",
)


@pytest.fixture(autouse=True)
def _clean_rows():
    def clean():
        for key in _KEYS:
            row = RegistryConfig[key]
            if row:
                row.delete()

    clean()
    yield
    clean()


def _store(key, value):
    RegistryConfig(key=key, value=value)


# ── the files ──────────────────────────────────────────────────────────


def test_checked_in_variant_is_production():
    checked_in = ROOT / "src" / "realm_registry_backend" / "core" / "build_variant.py"
    assert checked_in.read_text() == (VARIANTS / "production.py").read_text(), (
        "core/build_variant.py must be scripts/build_variants/production.py: a pack that failed half way left "
        "another variant in place (restore it: cp scripts/build_variants/production.py "
        "src/realm_registry_backend/core/build_variant.py)"
    )
    assert build_variant.BUILD_VARIANT == "production"


def test_variants_define_the_same_functions():
    def public(path):
        ns = {}
        exec(compile(path.read_text(), str(path), "exec"), ns)
        return {k for k, v in ns.items() if callable(v) and not k.startswith("_")}

    assert (
        public(VARIANTS / "production.py")
        == public(VARIANTS / "test.py")
        == {
            "honours_test_settings",
            "test_flags_allowed",
        }
    )


def test_test_only_symbols_are_only_in_the_test_variant():
    """The packer's scan means something only if the production tree never spells the symbols."""
    for symbol in packer.TEST_ONLY_SYMBOLS:
        assert symbol in (VARIANTS / "test.py").read_bytes()
        for path in (ROOT / "src" / "realm_registry_backend").rglob("*.py"):
            assert (
                symbol not in path.read_bytes()
            ), f"{path} spells {symbol!r}: every build would look like a test one"


def test_no_plain_basilisk_build_of_the_registry():
    """Every from-source build goes through the packer, which picks and checks a variant."""
    plain = "basilisk realm_registry_backend"
    for rel in (
        "icp.yaml",
        ".github/workflows/release.yml",
        ".github/workflows/ci.yml",
    ):
        assert (
            plain not in (ROOT / rel).read_text()
        ), f"{rel} builds the registry without the packer"


RELEASE = ROOT / ".github" / "workflows" / "release.yml"
VARIANT_WASMS = (
    "realm_registry_backend.wasm.gz",
    "realm_registry_backend-test.wasm.gz",
)
VARIANT_BUNDLES = (
    "realm_registry_frontend.tar.gz",
    "realm_registry_frontend-test.tar.gz",
)
VARIANT_MANIFESTS = (
    "realm_registry_frontend.manifest.json",
    "realm_registry_frontend-test.manifest.json",
)


def published(asset, tag="$tag"):
    """The name *asset* is released under: ``realm_installer.did`` is ``realm-installer-<tag>.did``."""
    stem, _, ext = asset.partition(".")
    return f"{stem.replace('_', '-')}-{tag}.{ext}"


def _block_after(text, header):
    """The more-indented lines that follow *header* (a YAML block scalar), dedented."""
    lines = text.splitlines()
    start = next(i for i, line in enumerate(lines) if line.strip() == header)
    indent = len(lines[start]) - len(lines[start].lstrip())
    body = []
    for line in lines[start + 1 :]:
        if line.strip() and len(line) - len(line.lstrip()) <= indent:
            break
        body.append(line)
    return textwrap.dedent("\n".join(body)).splitlines()


def _checksum_loop(text):
    """The ``for f in …; do`` list of the step that writes checksums.txt (not the version-stamping loop)."""
    import re

    return re.search(r"> checksums\.txt\s+for f in (.*?); do", text, re.S)


def release_gaps(text):
    """Each variant asset of release.yml missing from a place it must be in, as (asset, place).

    Each place is read on its own, so an asset dropped from one is found even when it is named elsewhere:
    built (copied or bundled to the release root) and, under its published name, checksummed (the
    ``for f in`` list), hashed (the module list for a wasm, the bundle list for a portal) and attached (the
    ``files: |`` block).
    """
    import re

    text = text.replace("${{ github.ref_name }}", "$tag")
    attached = set(_block_after(text, "files: |"))
    uploaded = set(_block_after(text, "path: |"))  # what the build job hands the release job
    loop = _checksum_loop(text)
    checksummed = set(re.findall(r'"([^"]+)"', loop.group(1))) if loop else set()
    heredoc = text.split("<< 'PY'", 1)[1].split("\n          PY", 1)[0]
    heredoc = heredoc.replace("{tag}", "$tag")
    modules = set(re.findall(r'"([\w.$-]+\.wasm\.gz)"', heredoc))
    names = re.search(
        r"for name in \((.*?)\):", heredoc.split("# bundle hash", 1)[-1], re.S
    )
    bundled = (
        {f"{n}-$tag.tar.gz" for n in re.findall(r'"([\w.-]+)"', names.group(1))}
        if names
        else set()
    )
    built = set(re.findall(r"cp \S+ \./(\S+)", text))
    built |= set(re.findall(r'-o "\$GITHUB_WORKSPACE/([^"]+)"', text))
    built |= set(re.findall(r'--manifest "\$GITHUB_WORKSPACE/([^"]+)"', text))
    gaps = []
    for asset in VARIANT_WASMS + VARIANT_BUNDLES + VARIANT_MANIFESTS:
        if asset not in built:
            gaps.append((asset, "built"))
        if published(asset) not in checksummed:
            gaps.append((asset, "checksummed"))
        if published(asset) not in attached:
            gaps.append((asset, "attached"))
        if published(asset) not in uploaded:
            gaps.append((asset, "uploaded"))
    gaps += [(a, "module hash") for a in VARIANT_WASMS if published(a) not in modules]
    # Each registry asset is scanned as published, after the last copy into the release root: a dropped or
    # reordered pack would otherwise publish one variant under the other's name.
    last_copy = max(text.find(f"./{a}") for a in VARIANT_WASMS)
    for asset, variant in zip(VARIANT_WASMS, ("production", "test")):
        check = text.find(
            f"pack_registry_backend.py --check {asset} --variant {variant}"
        )
        if check < 0 or check < last_copy:
            gaps.append((asset, "checked as published"))
    gaps += [(a, "bundle hash") for a in VARIANT_BUNDLES if published(a) not in bundled]
    return gaps


def test_release_builds_hashes_and_attaches_every_variant_asset():
    assert release_gaps(RELEASE.read_text()) == []


def test_release_names_every_asset_with_its_version(tmp_path):
    """Run the two shell steps on stand-in files: what they leave is exactly what is attached."""
    text = RELEASE.read_text()
    rename = text.split("- name: Put the release version in the asset names", 1)[1]
    checksums = text.split("- name: Compute release asset checksums", 1)[1]
    attached = {
        line.replace("${{ github.ref_name }}", "v9.8.7")
        for line in _block_after(text, "files: |")
        if line
    }
    others = (
        "realm_registry_backend.did",
        "realm_installer.wasm.gz",
        "realm_installer.did",
        "file_registry_frontend.tar.gz",
    )
    for asset in VARIANT_WASMS + VARIANT_BUNDLES + others:
        data = asset.encode()
        (tmp_path / asset).write_bytes(
            gzip.compress(data) if asset.endswith(".gz") else data
        )
    for manifest in VARIANT_MANIFESTS:
        (tmp_path / manifest).write_text(json.dumps({"bundle_sha256": "b" * 64}))
    for step in (rename, checksums):
        subprocess.run(
            ["bash", "-e", "-c", "\n".join(_block_after(step, "run: |"))],
            cwd=tmp_path,
            check=True,
            env={"PATH": os.environ["PATH"], "GITHUB_REF_NAME": "v9.8.7"},
        )
    assert {p.name for p in tmp_path.iterdir()} == attached
    assert all("-v9.8.7." in name for name in attached - {"checksums.txt"})
    listed = (tmp_path / "checksums.txt").read_text()
    assert all(f"  {name}\n" in listed for name in attached - {"checksums.txt"})


@pytest.mark.parametrize("asset", VARIANT_WASMS + VARIANT_BUNDLES + VARIANT_MANIFESTS)
def test_release_guard_finds_an_asset_missing_from_files(asset):
    text = RELEASE.read_text()
    line = f"\n            {published(asset, '${{ github.ref_name }}')}\n"
    head, tail = text.split("files: |", 1)
    assert tail.count(line) == 1
    assert (asset, "attached") in release_gaps(
        head + "files: |" + tail.replace(line, "\n")
    )


@pytest.mark.parametrize("asset", VARIANT_WASMS + VARIANT_BUNDLES + VARIANT_MANIFESTS)
def test_release_guard_finds_an_asset_the_build_does_not_hand_over(asset):
    text = RELEASE.read_text()
    line = f"\n            {published(asset, '${{ github.ref_name }}')}\n"
    head, tail = text.split("path: |", 1)
    assert tail.count(line) == 2  # in what the build uploads, and in what the release attaches
    assert (asset, "uploaded") in release_gaps(
        head + "path: |" + tail.replace(line, "\n", 1)
    )


@pytest.mark.parametrize("asset", VARIANT_WASMS + VARIANT_BUNDLES + VARIANT_MANIFESTS)
def test_release_guard_finds_an_asset_missing_from_the_checksums(asset):
    text = RELEASE.read_text()
    loop = _checksum_loop(text)
    without = loop.group(1).replace(f'"{published(asset)}"', "")
    assert without != loop.group(1)
    mutated = text[: loop.start(1)] + without + text[loop.end(1) :]
    assert (asset, "checksummed") in release_gaps(mutated)


@pytest.mark.parametrize("asset", VARIANT_WASMS)
def test_release_guard_finds_a_wasm_not_checked_as_published(asset):
    import re

    text = RELEASE.read_text()
    check = re.compile(
        rf"\n[^\n]*pack_registry_backend\.py --check {re.escape(asset)} [^\n]*"
    )
    assert len(check.findall(text)) == 1
    assert (asset, "checked as published") in release_gaps(check.sub("", text))


def test_release_guard_finds_a_check_before_the_copy():
    text = RELEASE.read_text()
    checks = [
        l
        for l in text.splitlines(keepends=True)
        if "pack_registry_backend.py --check" in l
    ]
    assert len(checks) == 2
    moved = "".join(checks)
    mutated = text.replace(moved, "")
    first_pack = mutated.index("python scripts/pack_registry_backend.py --variant test")
    line_start = mutated.rindex("\n", 0, first_pack) + 1
    mutated = mutated[:line_start] + moved + mutated[line_start:]
    gaps = release_gaps(mutated)
    assert ("realm_registry_backend.wasm.gz", "checked as published") in gaps
    assert ("realm_registry_backend-test.wasm.gz", "checked as published") in gaps


def test_release_guard_finds_a_bundle_missing_from_the_bundle_hashes():
    text = RELEASE.read_text()
    names = '("realm-registry-frontend", "realm-registry-frontend-test")'
    assert text.count(names) == 1
    mutated = text.replace(names, '("realm-registry-frontend",)')
    assert ("realm_registry_frontend-test.tar.gz", "bundle hash") in release_gaps(
        mutated
    )


@pytest.mark.parametrize("asset", VARIANT_WASMS + VARIANT_BUNDLES + VARIANT_MANIFESTS)
def test_release_guard_finds_an_asset_never_built(asset):
    import re

    text = RELEASE.read_text()
    made = re.compile(
        rf'(cp \S+ \./{re.escape(asset)}|-o "\$GITHUB_WORKSPACE/{re.escape(asset)}"'
        rf'|--manifest "\$GITHUB_WORKSPACE/{re.escape(asset)}")'
    )
    assert len(made.findall(text)) == 1
    assert (asset, "built") in release_gaps(made.sub("true", text))


@pytest.mark.parametrize("asset", VARIANT_WASMS)
def test_release_guard_finds_a_wasm_missing_from_the_module_hashes(asset):
    text = RELEASE.read_text()
    line = f'              f"{published(asset, "{tag}")}",\n'
    assert text.count(line) == 1
    assert (asset, "module hash") in release_gaps(text.replace(line, ""))


# ── production build ───────────────────────────────────────────────────


@pytest.mark.parametrize(
    "network", ["local", "test", "demo", "staging", "", None, "ic"]
)
def test_production_refuses_test_flags_everywhere(network):
    with pytest.raises(ValueError, match="test build"):
        apply_test_flags({"test_mode": True}, network=network)
    assert RegistryConfig["flag:test_mode"] is None


def test_production_takes_the_ordinary_flags():
    apply_test_flags({"disable_card_billing": True, "test_mode": False}, network="ic")
    assert is_card_billing_disabled() is True


def test_production_reads_stored_test_flags_as_off():
    _store("flag:test_mode", "true")
    _store("flag:test_mode_ii_bypass", "true")
    _store("flag:test_mode_skip_authentication", "true")
    assert get_flag("test_mode") is False
    assert get_flag("test_mode_skip_authentication") is False
    payload = get_runtime_flags_payload()
    assert payload["build_variant"] == "production"
    assert payload["test_mode"] is False
    assert payload["test_mode_ii_bypass"] is False


def test_production_refuses_can_test_mode():
    for params in ({"can_test_mode": True}, {"open_mode": True}):
        with pytest.raises(ValueError, match="test build"):
            apply_env_config(dict(params, portal_url="https://x.example"))
    assert RegistryConfig["env:can_test_mode"] is None
    apply_env_config({"can_test_mode": False})
    assert is_can_test_mode() is False


def test_production_reads_stored_can_test_mode_as_off():
    _store("env:can_test_mode", "true")
    _store("env:open_mode", "true")
    assert is_can_test_mode() is False
    assert get_env_config_payload()["can_test_mode"] is False
    assert get_env_config_payload()["build_variant"] == "production"


def test_production_installs_realms_without_test_settings():
    _store("env:can_test_mode", "true")
    _store("flag:test_mode", "true")
    manifest = apply_env_inheritance(
        {"network": "local", "can_test_mode": True, "test_flags": {"ii_bypass": True}}
    )
    assert manifest["can_test_mode"] is False
    assert manifest["test_flags"] == {}


def test_production_set_canister_config_refuses_and_stores_nothing():
    with pytest.raises(ValueError, match="test build"):
        set_canister_config_from_json(
            json.dumps({"network": "local", "test_flags": {"ii_bypass": True}})
        )
    assert RegistryConfig["flag:test_mode_ii_bypass"] is None


# ── test build ─────────────────────────────────────────────────────────


@pytest.mark.parametrize("network", ["local", "test", "demo", "staging"])
def test_test_build_takes_test_flags_off_mainnet(registry_test_build, network):
    apply_test_flags({"test_mode": True, "ii_bypass": True}, network=network)
    payload = get_runtime_flags_payload()
    assert payload["build_variant"] == "test"
    assert payload["test_mode"] is True
    assert payload["test_mode_ii_bypass"] is True


def test_test_build_still_refuses_test_flags_on_mainnet(registry_test_build):
    with pytest.raises(ValueError, match="mainnet"):
        apply_test_flags({"test_mode": True}, network="ic")


def test_test_build_honours_can_test_mode(registry_test_build):
    apply_env_config({"can_test_mode": True})
    assert is_can_test_mode() is True
    apply_test_flags({"test_mode": True}, network="local")
    manifest = apply_env_inheritance(
        {"network": "local", "test_flags": {"ii_bypass": True}}
    )
    assert manifest["can_test_mode"] is True
    assert manifest["network"] == "local"
    assert manifest["test_flags"] == {"test_mode": True, "ii_bypass": True}


# ── the packer ─────────────────────────────────────────────────────────


def _wasm(tmp_path, *symbols):
    path = tmp_path / "x.wasm"
    path.write_bytes(b"\0asm" + b"padding".join(symbols) + b"\0")
    return path


def test_scan_passes_a_production_wasm_without_the_symbols(tmp_path):
    packer.verify_build_variant(_wasm(tmp_path), "production")


def test_scan_passes_a_test_wasm_with_every_symbol(tmp_path):
    packer.verify_build_variant(_wasm(tmp_path, *packer.TEST_ONLY_SYMBOLS), "test")


@pytest.mark.parametrize("variant", ["production", "test"])
def test_scan_fails_a_wasm_with_part_of_the_symbols(tmp_path, variant):
    with pytest.raises(SystemExit):
        packer.verify_build_variant(
            _wasm(tmp_path, packer.TEST_ONLY_SYMBOLS[0]), variant
        )


def test_scan_fails_a_production_wasm_with_the_symbols(tmp_path):
    with pytest.raises(SystemExit):
        packer.verify_build_variant(
            _wasm(tmp_path, *packer.TEST_ONLY_SYMBOLS), "production"
        )


def test_scan_fails_a_test_wasm_without_the_symbols(tmp_path):
    with pytest.raises(SystemExit):
        packer.verify_build_variant(_wasm(tmp_path), "test")


@pytest.mark.parametrize("variant", ["production", "test"])
def test_scan_reads_a_gzipped_release_asset(tmp_path, variant):
    import gzip

    symbols = packer.TEST_ONLY_SYMBOLS if variant == "test" else ()
    plain = _wasm(tmp_path, *symbols)
    asset = tmp_path / "asset.wasm.gz"
    asset.write_bytes(gzip.compress(plain.read_bytes()))
    packer.verify_build_variant(asset, variant)
    other = "production" if variant == "test" else "test"
    with pytest.raises(SystemExit):
        packer.verify_build_variant(asset, other)


def test_pack_puts_production_back_when_the_build_fails(tmp_path, monkeypatch):
    active = tmp_path / "build_variant.py"
    active.write_text((VARIANTS / "production.py").read_text())
    monkeypatch.setattr(packer, "ACTIVE_VARIANT", active)
    seen = []

    def failing_basilisk(*args, **kwargs):
        seen.append(active.read_text())
        raise subprocess.CalledProcessError(1, args[0])

    monkeypatch.setattr(packer.subprocess, "run", failing_basilisk)
    with pytest.raises(subprocess.CalledProcessError):
        packer.pack("test")
    assert seen == [(VARIANTS / "test.py").read_text()]
    assert active.read_text() == (VARIANTS / "production.py").read_text()


def test_pack_refuses_an_unknown_variant():
    with pytest.raises(SystemExit):
        packer.pack("staging")


def test_pack_defaults_to_production():
    assert packer.DEFAULT_VARIANT == "production"
    assert os.path.basename(str(packer.ACTIVE_VARIANT)) == "build_variant.py"


# ── the portal ─────────────────────────────────────────────────────────

import check_portal_variant as portal_check  # noqa: E402


def _dist(tmp_path, *sentinels, local=None):
    """A built portal holding *sentinels*; its CSP names localhost when *local* (by default, with every sentinel)."""
    dist = tmp_path / "dist"
    (dist / "_app" / "immutable").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html>")
    for i, s in enumerate(sentinels):
        (dist / "_app" / "immutable" / f"chunk{i}.js").write_bytes(b"x=" + s + b";")
    if local is None:
        local = set(sentinels) == set(portal_check.SENTINELS)
    connect = "'self' http://localhost:*" if local else "'self'"
    (dist / ".ic-assets.json5").write_text(
        f'[{{"headers": {{\n  "Content-Security-Policy": "default-src \'self\';connect-src {connect};"\n}}}}]'
    )
    return dist


def test_portal_check_passes_a_production_dist_without_the_sentinels(tmp_path):
    assert portal_check.check(_dist(tmp_path), "production") is None


def test_portal_check_passes_a_test_dist_with_every_sentinel(tmp_path):
    assert portal_check.check(_dist(tmp_path, *portal_check.SENTINELS), "test") is None


@pytest.mark.parametrize("variant", ["production", "test"])
def test_portal_check_fails_a_dist_with_part_of_the_sentinels(tmp_path, variant):
    for sentinel in portal_check.SENTINELS:
        dist = _dist(tmp_path / sentinel.decode(), sentinel)
        assert portal_check.check(dist, variant)


def test_portal_check_fails_the_wrong_variant(tmp_path):
    assert portal_check.check(_dist(tmp_path / "p"), "test")
    assert portal_check.check(
        _dist(tmp_path / "t", *portal_check.SENTINELS), "production"
    )


def test_portal_check_fails_a_csp_that_names_localhost_in_the_wrong_variant(tmp_path):
    assert "must not name localhost" in portal_check.check(
        _dist(tmp_path / "p", local=True), "production"
    )
    assert "must name localhost" in portal_check.check(
        _dist(tmp_path / "t", *portal_check.SENTINELS, local=False), "test"
    )


def test_portal_check_fails_a_dist_without_its_csp(tmp_path):
    dist = _dist(tmp_path)
    (dist / ".ic-assets.json5").unlink()
    assert "no .ic-assets.json5" in portal_check.check(dist, "production")


def test_portal_check_fails_without_a_built_portal(tmp_path):
    (tmp_path / "empty").mkdir()
    assert "index.html" in portal_check.check(tmp_path / "empty", "production")


def test_portal_sentinels_sit_where_the_check_says():
    frontend = ROOT / "src" / "realm_registry_frontend" / "src" / "lib"
    auth = (frontend / "auth.js").read_text()
    assert "globalThis.__GAAS_TEST_AUTH__ = TEST_BUILD_AUTH_SENTINEL" in auth
    assert (
        "'GAAS_PORTAL_TEST_BUILD_AUTH'" in (frontend / "test-identities.js").read_text()
    )
    panel = (frontend / "components" / "TestFlagsModal.svelte").read_text()
    assert 'data-build-variant="GAAS_PORTAL_TEST_FLAGS_PANEL"' in panel


def test_release_checks_each_portal_before_bundling_it():
    release = RELEASE.read_text()
    for variant in ("production", "test"):
        assert (
            f"check_portal_variant.py src/realm_registry_frontend/dist {variant}"
            in release
        )


def test_ci_checks_the_portal_both_ways():
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text()
    for variant in ("production", "test"):
        assert (
            f"check_portal_variant.py src/realm_registry_frontend/dist {variant}" in ci
        )
