"""Tests for realm_installer descriptor configure helpers."""

import json
import re

import pytest

from installer_config import (
    CASALS_DESTROY_REQUIRED,
    InstallerConfig,
    apply_installer_config,
    apply_installer_config_from_json,
    configured_file_registry_id,
    configured_gos_environment,
    configured_marketplace_id,
    configured_nft_canister_id,
    configured_portal_base,
    configured_shared_tokens,
    configured_subnet_types,
    get_config,
    installer_config_payload,
    portal_url_to_origin,
    require_casals_for_destroy,
)
from installer_sim import empty


@pytest.fixture(autouse=True)
def _no_installer_config():
    empty(InstallerConfig)
    yield
    empty(InstallerConfig)


@pytest.mark.parametrize("network", ["test", "demo", "staging", ""])
def test_unconfigured_canisters_are_empty_for_every_network(network):
    """No baked-in ids: they are re-minted per environment rebuild."""
    assert configured_file_registry_id(network) == ""
    assert configured_marketplace_id(network) == ""


def test_gos_environment_is_a_name_not_a_canister_id():
    apply_installer_config({"gos_environment": "Staging"})
    assert configured_gos_environment() == "staging"
    assert installer_config_payload()["gos_environment"] == "staging"


def test_configure_applies_present_keys_verbatim():
    """The sheet is the only caller: "" clears, an absent key leaves the value alone."""
    apply_installer_config({"file_registry_id": "fr-1", "marketplace_id": "mp-1"})
    apply_installer_config({"marketplace_id": "", "portal_url": "https://p"})
    payload = installer_config_payload()
    assert payload["file_registry_id"] == "fr-1"
    assert payload["marketplace_id"] == ""
    assert payload["portal_url"] == "https://p"


def test_shared_tokens_and_nft_come_from_configure_only():
    """No per-network table in the canister: unset means none."""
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
    with pytest.raises(ValueError):
        apply_installer_config({"shared_tokens": ["RLM"]})


def test_a_setting_stored_unreadable_counts_as_none():
    get_config().shared_tokens_json = "not json"
    get_config().allowed_subnet_types_json = "not json"
    assert configured_shared_tokens() == {}
    assert configured_subnet_types() == []


@pytest.mark.parametrize("key,configured", [
    ("file_registry_id", configured_file_registry_id), ("marketplace_id", configured_marketplace_id),
])
def test_configure_overrides_a_canister_id(key, configured):
    apply_installer_config({key: "custom-id"})
    assert configured("test") == "custom-id"
    assert installer_config_payload()[key] == "custom-id"


def test_configure_maps_registry_backend_id():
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
    apply_installer_config({"create_stand_baton": True, "baton_wasm_key": "orchestration-baton@1.3.0"})
    payload = installer_config_payload()
    assert "create_stand_baton" not in payload
    assert "baton_wasm_key" not in payload


@pytest.mark.parametrize("url,origin", [
    ("https://test.gos.earth/r/my-realm", "https://test.gos.earth"),
    ("https://test.gos.earth/", "https://test.gos.earth"),
    ("test.gos.earth/", "test.gos.earth"),
    ("", ""),
])
def test_portal_url_to_origin_strips_path(url, origin):
    assert portal_url_to_origin(url) == origin


def test_the_configured_portal_comes_before_the_manifests():
    named = {"federation": {"portal_url": "https://elsewhere.example/r/quiet-cove"}}
    assert configured_portal_base(named) == "https://elsewhere.example"  # nothing configured
    apply_installer_config({"portal_url": "https://test.gos.earth/"})
    assert configured_portal_base(named) == "https://test.gos.earth"


def test_apply_installer_config_from_json():
    out = apply_installer_config_from_json(json.dumps({"file_registry_id": "configured-fr"}))
    assert out["success"] is True
    assert out["file_registry_id"] == "configured-fr"
    assert configured_file_registry_id("test") == "configured-fr"


def test_a_destroy_needs_a_casals_named_or_configured():
    for args in ([""], []):
        with pytest.raises(RuntimeError, match=re.escape(CASALS_DESTROY_REQUIRED)):
            require_casals_for_destroy(*args)
    assert require_casals_for_destroy("casals-explicit") == "casals-explicit"
    apply_installer_config({"casals_canister_id": "stored-casals-id"})
    assert require_casals_for_destroy() == "stored-casals-id"
