"""Tests for apply_env_inheritance manifest stamping."""

import pytest

from installer_sim import empty
from realm_registry_backend.core.env_config import (
    apply_env_config,
    apply_env_inheritance,
    is_can_test_mode,
)
from realm_registry_backend.core.models import RegistryConfig
from realm_registry_backend.core.runtime_flags import apply_test_flags


pytestmark = pytest.mark.usefixtures("registry_test_build")  # these tests are of the test build (AGENTS.md, "Build variants")


@pytest.fixture(autouse=True)
def _clear_registry_config():
    empty(RegistryConfig)


def test_can_test_mode_true_does_not_invent_test_flags():
    """can_test_mode only means "test mode is permitted here", not "it is on".

    Staging runs with can_test_mode true and every test flag false, so inferring
    test_mode/ii_bypass from can_test_mode would silently auto-log-in every
    visitor there as the deterministic test identity.
    """
    apply_env_config({"can_test_mode": True})
    assert is_can_test_mode() is True

    manifest = apply_env_inheritance({})
    assert manifest["can_test_mode"] is True
    assert manifest["test_flags"] == {}


def test_can_test_mode_true_copies_runtime_flags():
    apply_env_config({"can_test_mode": True})
    apply_test_flags(
        {"test_mode": True, "ii_bypass": True, "demo_data": True},
        network="staging",
    )

    manifest = apply_env_inheritance({"network": "staging"})
    assert manifest["network"] == "staging"
    assert manifest["test_flags"]["test_mode"] is True
    assert manifest["test_flags"]["ii_bypass"] is True
    assert manifest["test_flags"]["demo_data"] is True


def test_can_test_mode_true_rewrites_ic_network():
    apply_env_config({"can_test_mode": True, "portal_url": "https://test.gos.earth"})
    apply_test_flags({"test_mode": True, "ii_bypass": True}, network="test")

    manifest = apply_env_inheritance({"network": "ic"})
    assert manifest["network"] != "ic"
    assert manifest["network"] == "test"


def test_can_test_mode_true_takes_the_configured_network_not_the_host():
    """The registry's network comes from casals.json via configure; a portal host
    is never sniffed for one, and an unconfigured registry yields "" (the realm
    then treats it as production and refuses test flags — fail closed)."""
    apply_env_config({"can_test_mode": True, "portal_url": "https://test.gos.earth"})

    manifest = apply_env_inheritance({"network": ""})
    assert manifest["network"] == ""

    apply_test_flags({"test_mode": True}, network="local")
    manifest = apply_env_inheritance({"network": ""})
    assert manifest["network"] == "local"


def test_can_test_mode_false_strips_test_flags():
    apply_env_config({"can_test_mode": False})

    manifest = apply_env_inheritance(
        {"network": "staging", "test_flags": {"test_mode": True, "ii_bypass": True}}
    )
    assert manifest["can_test_mode"] is False
    assert manifest["test_flags"] == {}


def test_overlay_merges_incoming_test_flags():
    apply_env_config({"can_test_mode": True})
    apply_test_flags({"test_mode": True, "ii_bypass": True}, network="staging")

    manifest = apply_env_inheritance(
        {"network": "staging", "test_flags": {"demo_data": True}}
    )
    assert manifest["test_flags"]["test_mode"] is True
    assert manifest["test_flags"]["ii_bypass"] is True
    assert manifest["test_flags"]["demo_data"] is True

