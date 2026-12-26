"""Tests for registry runtime test-mode flags."""

import json

import pytest

from core import runtime_flags
from core.env_config import apply_env_config
from core.models import RegistryConfig
from core.runtime_flags import (
    apply_test_flags,
    default_disable_card_billing,
    get_runtime_flags_payload,
    set_canister_config_from_json,
)
from installer_sim import empty

pytestmark = pytest.mark.usefixtures("registry_test_build")  # these tests are of the test build (AGENTS.md, "Build variants")

# Two flags that are not test flags: each with its default and the function that reads it.
ORDINARY_FLAGS = pytest.mark.parametrize("flag,default,enabled", [
    ("disable_card_billing", default_disable_card_billing, runtime_flags.is_card_billing_disabled),
    (
        "assistant_experimental_notice",
        runtime_flags.default_assistant_experimental_notice,
        runtime_flags.is_assistant_experimental_notice_enabled,
    ),
])


@pytest.fixture(autouse=True)
def _no_settings():
    empty(RegistryConfig)
    yield
    empty(RegistryConfig)


def _payload():
    payload = get_runtime_flags_payload()
    assert payload["success"] is True
    return payload


def test_set_and_read_flags():
    apply_test_flags({"test_mode": True, "ii_bypass": False, "user_self_registration": True}, network="staging")
    payload = _payload()
    assert payload["network"] == "staging"
    assert payload["test_mode"] is True
    assert payload["test_mode_ii_bypass"] is False
    assert payload["test_mode_user_self_registration"] is True


def test_rejects_test_flags_on_mainnet():
    with pytest.raises(ValueError, match="(?i)mainnet"):
        apply_test_flags({"test_mode": True}, network="ic")


def test_billing_and_notice_flags_can_be_enabled_on_ic():
    """They are ordinary flags, so the test-flag guard leaves them alone."""
    apply_test_flags({"disable_card_billing": True, "assistant_experimental_notice": True}, network="ic")
    payload = _payload()
    assert payload["test_mode_disable_card_billing"] is True
    assert payload["test_mode_assistant_experimental_notice"] is True

    with pytest.raises(ValueError):
        apply_test_flags({"disable_card_billing": True, "ii_bypass": True})


@ORDINARY_FLAGS
def test_an_ordinary_flag_has_no_network_default(flag, default, enabled):
    """No network name switches charging off: the environment's casals.json
    test_flags do. Unset means live everywhere."""
    for net in ("staging", "demo", "test", "local", "ic", ""):
        assert default(net) is False

    apply_test_flags({"test_mode": True}, network="local")
    assert _payload()[f"test_mode_{flag}"] is False
    assert enabled() is False


@ORDINARY_FLAGS
def test_an_ordinary_flag_is_what_it_was_set_to(flag, default, enabled):
    apply_test_flags({"test_mode": True, flag: False}, network="staging")
    assert _payload()[f"test_mode_{flag}"] is False
    assert enabled() is False

    apply_test_flags({flag: True}, network="test")
    assert _payload()[f"test_mode_{flag}"] is True
    assert enabled() is True


def test_disable_card_billing_ignores_the_portal_host():
    apply_env_config({"portal_url": "https://staging.gos.earth"})
    assert default_disable_card_billing("") is False


@pytest.mark.parametrize("flag", ["ii_bypass", "disable_card_billing", "assistant_experimental_notice"])
def test_set_canister_config_json_keeps_the_network_and_the_flags(flag):
    config = {"network": "staging", "test_flags": {"test_mode": True, flag: True}}
    assert set_canister_config_from_json(json.dumps(config))["success"] is True
    payload = _payload()
    assert payload["network"] == "staging"
    assert payload[f"test_mode_{flag}"] is True


def test_set_canister_config_json_reads_flags_sent_as_text():
    config = {"network": "staging", "test_flags_json": json.dumps({"demo_data": True})}
    assert set_canister_config_from_json(json.dumps(config))["success"] is True
    assert _payload()["test_mode_demo_data"] is True


def test_set_canister_config_json_persists_casals_frontend():
    config = {"casals_frontend_canister_id": "nfs6d-saaaa-aaaae-qkjya-cai"}
    assert set_canister_config_from_json(json.dumps(config))["success"] is True
    assert _payload()["casals_frontend_canister_id"] == "nfs6d-saaaa-aaaae-qkjya-cai"
