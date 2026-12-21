#!/usr/bin/env python3
"""Tests for registry runtime test-mode flags."""

import json

import pytest

from core.models import RegistryConfig
from core.runtime_flags import (
    apply_test_flags,
    default_assistant_experimental_notice,
    default_disable_card_billing,
    get_runtime_flags_payload,
    is_assistant_experimental_notice_enabled,
    is_card_billing_disabled,
    set_canister_config_from_json,
)


pytestmark = pytest.mark.usefixtures("registry_test_build")  # these tests are of the test build (AGENTS.md, "Build variants")


def _clear_card_billing_flag():
    for key in (
        "flag:test_mode_disable_card_billing",
        "flag:test_mode_assistant_experimental_notice",
        "flag:network",
        "env:portal_url",
        "env:casals_frontend",
    ):
        cfg = RegistryConfig[key]
        if cfg:
            cfg.delete()


def test_set_and_read_flags():
    apply_test_flags(
        {
            "test_mode": True,
            "ii_bypass": False,
            "user_self_registration": True,
        },
        network="staging",
    )
    payload = get_runtime_flags_payload()
    assert payload["success"] is True
    assert payload["network"] == "staging"
    assert payload["test_mode"] is True
    assert payload["test_mode_ii_bypass"] is False
    assert payload["test_mode_user_self_registration"] is True


def test_set_canister_config_json_wrapper():
    result = set_canister_config_from_json(
        json.dumps(
            {
                "network": "test",
                "test_flags": {"test_mode": True, "ii_bypass": True},
            }
        )
    )
    assert result["success"] is True
    payload = get_runtime_flags_payload()
    assert payload["network"] == "test"
    assert payload["test_mode_ii_bypass"] is True


def test_rejects_test_flags_on_mainnet():
    try:
        apply_test_flags({"test_mode": True}, network="ic")
        assert False, "expected ValueError"
    except ValueError as exc:
        assert "mainnet" in str(exc).lower()


def test_billing_and_notice_flags_can_be_enabled_on_ic():
    """They are ordinary flags, so the test-flag guard leaves them alone."""
    _clear_card_billing_flag()
    apply_test_flags(
        {"disable_card_billing": True, "assistant_experimental_notice": True},
        network="ic",
    )
    payload = get_runtime_flags_payload()
    assert payload["test_mode_disable_card_billing"] is True
    assert payload["test_mode_assistant_experimental_notice"] is True

    with pytest.raises(ValueError):
        apply_test_flags({"disable_card_billing": True, "ii_bypass": True})
    _clear_card_billing_flag()


def test_disable_card_billing_has_no_network_default():
    """No network name switches charging off: the environment's casals.json
    test_flags do. Unset means live everywhere."""
    _clear_card_billing_flag()
    for net in ("staging", "demo", "test", "local", "ic", ""):
        assert default_disable_card_billing(net) is False

    apply_test_flags({"test_mode": True}, network="local")
    payload = get_runtime_flags_payload()
    assert payload["test_mode_disable_card_billing"] is False
    assert is_card_billing_disabled() is False


def test_disable_card_billing_explicit_override():
    _clear_card_billing_flag()
    apply_test_flags({"test_mode": True, "disable_card_billing": False}, network="staging")
    payload = get_runtime_flags_payload()
    assert payload["test_mode_disable_card_billing"] is False
    assert is_card_billing_disabled() is False

    apply_test_flags({"disable_card_billing": True}, network="test")
    payload = get_runtime_flags_payload()
    assert payload["test_mode_disable_card_billing"] is True
    assert is_card_billing_disabled() is True


def test_disable_card_billing_ignores_the_portal_host():
    _clear_card_billing_flag()
    from core.env_config import apply_env_config

    apply_env_config({"portal_url": "https://staging.gos.earth"})
    assert default_disable_card_billing("") is False


def test_set_canister_config_json_persists_disable_card_billing():
    _clear_card_billing_flag()
    result = set_canister_config_from_json(
        json.dumps(
            {
                "network": "staging",
                "test_flags": {
                    "test_mode": True,
                    "disable_card_billing": True,
                },
            }
        )
    )
    assert result["success"] is True
    payload = get_runtime_flags_payload()
    assert payload["network"] == "staging"
    assert payload["test_mode_disable_card_billing"] is True


def test_assistant_experimental_notice_has_no_network_default():
    _clear_card_billing_flag()
    for net in ("staging", "demo", "test", "local", "ic", ""):
        assert default_assistant_experimental_notice(net) is False

    apply_test_flags({"test_mode": True}, network="local")
    payload = get_runtime_flags_payload()
    assert payload["test_mode_assistant_experimental_notice"] is False
    assert is_assistant_experimental_notice_enabled() is False


def test_assistant_experimental_notice_explicit_override():
    _clear_card_billing_flag()
    apply_test_flags(
        {"test_mode": True, "assistant_experimental_notice": False},
        network="staging",
    )
    payload = get_runtime_flags_payload()
    assert payload["test_mode_assistant_experimental_notice"] is False
    assert is_assistant_experimental_notice_enabled() is False

    apply_test_flags({"assistant_experimental_notice": True}, network="test")
    payload = get_runtime_flags_payload()
    assert payload["test_mode_assistant_experimental_notice"] is True
    assert is_assistant_experimental_notice_enabled() is True


def test_set_canister_config_json_persists_assistant_experimental_notice():
    _clear_card_billing_flag()
    result = set_canister_config_from_json(
        json.dumps(
            {
                "network": "staging",
                "test_flags": {
                    "test_mode": True,
                    "assistant_experimental_notice": True,
                },
            }
        )
    )
    assert result["success"] is True
    payload = get_runtime_flags_payload()
    assert payload["network"] == "staging"
    assert payload["test_mode_assistant_experimental_notice"] is True


def test_set_canister_config_json_persists_casals_frontend():
    _clear_card_billing_flag()
    result = set_canister_config_from_json(
        json.dumps({"casals_frontend_canister_id": "nfs6d-saaaa-aaaae-qkjya-cai"})
    )
    assert result["success"] is True
    payload = get_runtime_flags_payload()
    assert payload["casals_frontend_canister_id"] == "nfs6d-saaaa-aaaae-qkjya-cai"


if __name__ == "__main__":
    test_set_and_read_flags()
    test_set_canister_config_json_wrapper()
    test_rejects_test_flags_on_mainnet()
    test_disable_card_billing_has_no_network_default()
    test_disable_card_billing_explicit_override()
    test_disable_card_billing_ignores_the_portal_host()
    test_set_canister_config_json_persists_disable_card_billing()
    test_assistant_experimental_notice_has_no_network_default()
    test_assistant_experimental_notice_explicit_override()
    test_set_canister_config_json_persists_assistant_experimental_notice()
    test_set_canister_config_json_persists_casals_frontend()
    print("registry runtime_flags tests passed")
