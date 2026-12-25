"""Tests for realm_installer descriptor configure helpers."""

import json
import os
import re
import sys

import _cdk as basilisk
import pytest

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(_REPO_ROOT, "src/realm_installer"))

from installer_config import (
    InstallerConfig,
    apply_installer_config,
    configured_file_registry_id,
    configured_gos_environment,
    configured_marketplace_id,
    configured_nft_canister_id,
    configured_shared_tokens,
    installer_config_payload,
)

mock_ic = basilisk.ic

def _reset_installer_config():
    cfg = InstallerConfig["singleton"]
    if cfg:
        cfg.delete()
    list(InstallerConfig.instances())


def test_unconfigured_file_registry_is_empty_for_every_network():
    """No baked-in ids: they are re-minted per environment rebuild."""
    _reset_installer_config()
    for network in ("test", "demo", "staging", ""):
        assert configured_file_registry_id(network) == ""


def test_gos_environment_is_a_name_not_a_canister_id():
    _reset_installer_config()
    apply_installer_config({"gos_environment": "Staging"})
    assert configured_gos_environment() == "staging"
    assert installer_config_payload()["gos_environment"] == "staging"


def test_unconfigured_marketplace_is_empty_for_every_network():
    _reset_installer_config()
    for network in ("test", "demo", "staging", ""):
        assert configured_marketplace_id(network) == ""


def test_configure_applies_present_keys_verbatim():
    """The sheet is the only caller: "" clears, an absent key leaves the value alone."""
    _reset_installer_config()
    apply_installer_config({"file_registry_id": "fr-1", "marketplace_id": "mp-1"})
    apply_installer_config({"marketplace_id": "", "portal_url": "https://p"})
    payload = installer_config_payload()
    assert payload["file_registry_id"] == "fr-1"
    assert payload["marketplace_id"] == ""
    assert payload["portal_url"] == "https://p"


def test_shared_tokens_and_nft_come_from_configure_only():
    """No per-network table in the canister: unset means none."""
    _reset_installer_config()
    assert configured_nft_canister_id() == ""
    assert configured_shared_tokens() == {}
    tokens = {
        "RLM": {"ledger": "rlm-ledger", "indexer": "rlm-ledger", "decimals": 8},
        "ckBTC": {"ledger": "btc-ledger", "indexer": "btc-index", "decimals": 8},
    }
    apply_installer_config({"nft_canister_id": "nft-1", "shared_tokens": tokens})
    assert configured_nft_canister_id() == "nft-1"
    assert configured_shared_tokens() == tokens
    payload = installer_config_payload()
    assert payload["nft_canister_id"] == "nft-1"
    assert payload["shared_tokens"] == tokens  # equals_args in the sheet reads this back
    apply_installer_config({"shared_tokens": {}})
    assert configured_shared_tokens() == {}


def test_shared_tokens_must_be_an_object():
    _reset_installer_config()
    with pytest.raises(ValueError):
        apply_installer_config({"shared_tokens": ["RLM"]})


def test_configure_overrides_file_registry_id():
    _reset_installer_config()
    apply_installer_config({"file_registry_id": "custom-fr-id"})
    assert configured_file_registry_id("test") == "custom-fr-id"
    payload = installer_config_payload()
    assert payload["file_registry_id"] == "custom-fr-id"


def test_configure_overrides_marketplace_id():
    _reset_installer_config()
    apply_installer_config({"marketplace_id": "custom-mp"})
    assert configured_marketplace_id("test") == "custom-mp"
    payload = installer_config_payload()
    assert payload["marketplace_id"] == "custom-mp"


def test_configure_maps_registry_backend_id():
    _reset_installer_config()
    apply_installer_config(
        {
            "registry_backend_id": "registry-principal-1",
            "casals_canister_id": "casals-1",
            "casals_section": "MySection",
            "portal_url": "https://portal.example",
            "cycle_threshold_cycles": 3_000_000_000_000,
        }
    )
    payload = installer_config_payload()
    assert payload["registry_backend_id"] == "registry-principal-1"
    assert payload["casals_canister_id"] == "casals-1"
    assert payload["casals_section"] == "MySection"
    assert payload["portal_url"] == "https://portal.example"
    assert payload["cycle_threshold_cycles"] == 3_000_000_000_000


def test_configure_ignores_retired_baton_keys():
    """v2: the baton is a stand_template member; the installer has no baton knobs."""
    _reset_installer_config()
    apply_installer_config({"create_stand_baton": True, "baton_wasm_key": "orchestration-baton@1.3.0"})
    payload = installer_config_payload()
    assert "create_stand_baton" not in payload
    assert "baton_wasm_key" not in payload


def test_portal_url_to_origin_strips_path():
    from installer_config import portal_url_to_origin

    assert portal_url_to_origin("https://test.gos.earth/r/my-realm") == "https://test.gos.earth"
    assert portal_url_to_origin("https://test.gos.earth/") == "https://test.gos.earth"
    assert portal_url_to_origin("") == ""


def test_the_configured_portal_comes_before_the_manifests():
    from installer_config import configured_portal_base

    _reset_installer_config()
    named = {"federation": {"portal_url": "https://elsewhere.example/r/quiet-cove"}}
    assert configured_portal_base(named) == "https://elsewhere.example"  # nothing configured
    apply_installer_config({"portal_url": "https://test.gos.earth/"})
    assert configured_portal_base(named) == "https://test.gos.earth"
    _reset_installer_config()


def test_apply_installer_config_from_json():
    _reset_installer_config()
    from installer_config import apply_installer_config_from_json

    out = apply_installer_config_from_json(json.dumps({"file_registry_id": "configured-fr"}))
    assert out["success"] is True
    assert out["file_registry_id"] == "configured-fr"
    assert configured_file_registry_id("test") == "configured-fr"


def test_require_casals_for_destroy_empty_raises():
    _reset_installer_config()
    from installer_config import CASALS_DESTROY_REQUIRED, require_casals_for_destroy

    with pytest.raises(RuntimeError, match=re.escape(CASALS_DESTROY_REQUIRED)):
        require_casals_for_destroy("")


def test_require_casals_for_destroy_missing_raises():
    _reset_installer_config()
    from installer_config import CASALS_DESTROY_REQUIRED, require_casals_for_destroy

    with pytest.raises(RuntimeError, match=re.escape(CASALS_DESTROY_REQUIRED)):
        require_casals_for_destroy()


def test_require_casals_for_destroy_explicit_id():
    _reset_installer_config()
    from installer_config import require_casals_for_destroy

    assert require_casals_for_destroy("casals-explicit") == "casals-explicit"


def test_require_casals_for_destroy_uses_stored_config():
    _reset_installer_config()
    from installer_config import require_casals_for_destroy

    apply_installer_config({"casals_canister_id": "stored-casals-id"})
    assert require_casals_for_destroy() == "stored-casals-id"
