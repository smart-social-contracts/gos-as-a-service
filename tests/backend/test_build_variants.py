"""The registry's two builds, production and test (AGENTS.md, "Build variants").

The checked-in ``core/build_variant.py`` is the production variant: importing the registry code plainly is the
production build. The ``registry_test_build`` fixture (tests/conftest.py) swaps in the test variant.
"""

import json
import os
import subprocess
import sys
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
        "dfx.json",
        ".github/workflows/release.yml",
        ".github/workflows/ci.yml",
    ):
        assert (
            plain not in (ROOT / rel).read_text()
        ), f"{rel} builds the registry without the packer"


def test_release_publishes_both_registry_wasms():
    release = (ROOT / ".github" / "workflows" / "release.yml").read_text()
    for asset in (
        "realm_registry_backend.wasm.gz",
        "realm_registry_backend-test.wasm.gz",
    ):
        assert release.count(asset) >= 3, f"{asset}: built, checksummed and attached"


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


def _dist(tmp_path, *sentinels):
    dist = tmp_path / "dist"
    (dist / "_app" / "immutable").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html>")
    for i, s in enumerate(sentinels):
        (dist / "_app" / "immutable" / f"chunk{i}.js").write_bytes(b"x=" + s + b";")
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


def test_release_publishes_both_portal_bundles():
    release = (ROOT / ".github" / "workflows" / "release.yml").read_text()
    for asset in (
        "realm_registry_frontend.tar.gz",
        "realm_registry_frontend-test.tar.gz",
        "realm_registry_frontend.manifest.json",
        "realm_registry_frontend-test.manifest.json",
    ):
        assert release.count(asset) >= 3, f"{asset}: built, checksummed and attached"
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
