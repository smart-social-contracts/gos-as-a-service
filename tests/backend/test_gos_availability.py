"""Which GOS a new realm may be deployed on: the registry admin's ``enabled_gos``, Realms GOS only until a controller
sets it. The wizard reads it from ``get_runtime_flags``; ``request_deployment`` refuses a GOS that is off.
"""

import json
import os
import sys

import pytest

from realm_registry_backend.api.credits import add_user_credits
from realm_registry_backend.core.env_config import (
    apply_env_config,
    get_enabled_gos,
    get_installer_id,
)
from realm_registry_backend.core.gos_availability import (
    deployment_gos,
    deployment_gos_error,
    parse_enabled_gos,
)
from realm_registry_backend.core.models import (
    CreditTransaction,
    DeploymentCreditHold,
    RegistryConfig,
    VersionInfo,
    UserCredits,
)

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(_REPO_ROOT, "src/realm_installer"))

import bootstrap  # noqa: E402  the installer's own reading of gos.implementation

FOUNDER = "founder-principal"
CONTROLLER = "controller-principal"
INSTALLER = "aaaaa-aa"
SETTING = "env:enabled_gos"


@pytest.fixture
def platform(registry):
    """The registry's real main.py with no GOS setting stored and FOUNDER able to pay for a realm. What the test
    changes is put back afterwards."""
    previous_installer, previous_caller = (
        get_installer_id(),
        registry.ic.caller.return_value,
    )
    _clear_rows()
    VersionInfo(id="main", version="main", packages_lock_sha256="22" * 32)  # the version the manifests name
    apply_env_config({"installer_id": INSTALLER})
    add_user_credits(FOUNDER, 5)
    _call_as(registry, FOUNDER)
    yield registry
    _clear_rows()
    apply_env_config({"installer_id": previous_installer})
    _call_as(registry, previous_caller)


def _clear_rows():
    for entity in (CreditTransaction, DeploymentCreditHold, UserCredits, VersionInfo):
        for row in list(entity.instances()):
            row.delete()
    for key in (SETTING, "invitation_code_mode"):
        if RegistryConfig[key]:
            RegistryConfig[key].delete()


def _call_as(registry, caller, controller=False):
    registry.ic.caller.return_value = caller
    registry.ic.is_controller.return_value = controller


def _manifest(gos="realms-gos"):
    return {
        "name": "Quiet Cove",
        "network": "local",
        "deploy_version": "main",
        "gos": {"implementation": gos, "version": "main"},
        "realm": {"name": "Quiet Cove"},
    }


def _request_deployment(registry, manifest):
    """``request_deployment`` as the IC runs it, the installer queueing every job. Returns the reply and the number of
    calls made to the installer."""
    run = registry.request_deployment(json.dumps(manifest))
    installer_calls, answer = 0, None
    try:
        while True:
            run.send(answer)
            installer_calls += 1
            answer = {
                "Ok": {
                    "job_id": "job_1",
                    "status": "pending",
                    "realm_name": "Quiet Cove",
                    "network": "local",
                }
            }
    except StopIteration as done:
        return json.loads(done.value), installer_calls


def _configure(registry, enabled, controller=True):
    _call_as(registry, CONTROLLER, controller)
    reply = registry.configure(json.dumps({"enabled_gos": enabled}))
    _call_as(registry, FOUNDER)
    return reply


def _runtime_flags(registry):
    return json.loads(registry.get_runtime_flags())


def test_only_realms_gos_is_on_until_a_controller_sets_it(platform):
    assert get_enabled_gos() == ["realms-gos"]
    assert _runtime_flags(platform)["enabled_gos"] == ["realms-gos"]
    assert json.loads(platform.get_env_config())["enabled_gos"] == ["realms-gos"]


def test_monad_gos_is_refused_before_credits_and_the_installer_while_it_is_off(
    platform,
):
    reply, installer_calls = _request_deployment(platform, _manifest("monad-gos"))

    assert reply == {
        "success": False,
        "error": "Monad GOS is not available on this platform",
    }
    assert installer_calls == 0
    assert not list(DeploymentCreditHold.instances())


def test_the_admin_turns_monad_gos_on_and_it_deploys(platform):
    reply = _configure(platform, ["realms-gos", "monad-gos"])

    assert "Ok" in reply, reply
    assert json.loads(reply["Ok"])["enabled_gos"] == ["realms-gos", "monad-gos"]
    assert _runtime_flags(platform)["enabled_gos"] == ["realms-gos", "monad-gos"]
    reply, installer_calls = _request_deployment(platform, _manifest("monad-gos"))
    assert reply["success"] is True, reply
    assert installer_calls == 1


def test_turning_it_off_again_refuses_it_again(platform):
    _configure(platform, ["realms-gos", "monad-gos"])
    _configure(platform, ["realms-gos"])

    reply, installer_calls = _request_deployment(platform, _manifest("monad-gos"))
    assert reply["success"] is False and installer_calls == 0
    reply, installer_calls = _request_deployment(platform, _manifest("realms-gos"))
    assert reply["success"] is True, reply


def test_the_admin_may_turn_realms_gos_off_too(platform):
    _configure(platform, ["monad-gos"])

    reply, installer_calls = _request_deployment(platform, _manifest("realms-gos"))
    assert reply == {
        "success": False,
        "error": "Realms GOS is not available on this platform",
    }
    assert installer_calls == 0


def test_an_empty_list_turns_every_gos_off(platform):
    assert "Ok" in _configure(platform, [])

    assert get_enabled_gos() == []
    for gos in ("realms-gos", "monad-gos"):
        reply, installer_calls = _request_deployment(platform, _manifest(gos))
        assert reply["success"] is False and installer_calls == 0


def test_only_a_controller_changes_it(platform):
    reply = _configure(platform, ["realms-gos", "monad-gos"], controller=False)

    assert reply == {"Err": "Only controllers can configure the registry"}
    assert get_enabled_gos() == ["realms-gos"]


@pytest.mark.parametrize(
    "bad",
    [
        ["Monad-GOS"],
        ["realms gos"],
        [""],
        ["-x"],
        [7],
        "x" * 33,
        {"monad-gos": True},
        "",
        "realms-gos,monad-gos",
    ],
)
def test_only_gos_ids_are_stored(platform, bad):
    reply = _configure(platform, bad)

    assert "Err" in reply
    assert get_enabled_gos() == ["realms-gos"]


def test_ids_come_as_a_list_and_repeat_once():
    assert parse_enabled_gos(["realms-gos", " monad-gos ", "realms-gos"]) == [
        "realms-gos",
        "monad-gos",
    ]
    assert parse_enabled_gos([]) == []
    for not_a_list in ("", "realms-gos, monad-gos", None):
        with pytest.raises(ValueError):
            parse_enabled_gos(not_a_list)
    with pytest.raises(ValueError):
        parse_enabled_gos([f"gos-{n}" for n in range(9)])


def test_a_list_too_long_to_store_is_refused_before_anything_is_stored(platform):
    """RegistryConfig keeps 256 characters: eight 32-character ids joined are 263. The whole configure is refused,
    so the other key sent with it is not stored either."""
    long_ids = [f"{'g' * 31}{n}" for n in range(8)]
    before = json.loads(platform.get_env_config())["portal_url"]
    _call_as(platform, CONTROLLER, True)
    reply = platform.configure(
        json.dumps({"portal_url": "https://changed.example", "enabled_gos": long_ids})
    )
    _call_as(platform, FOUNDER)

    assert "Err" in reply
    assert json.loads(platform.get_env_config())["portal_url"] == before
    assert get_enabled_gos() == ["realms-gos"]


SPELLINGS = [
    "realms-gos",
    " realms-gos ",
    "",
    None,
    "monad-gos",
    " monad-gos ",
    "Monad-GOS",
    "Realms-GOS",
    "something-else",
]
EXACT = {"realms-gos", " realms-gos ", "", None, "monad-gos", " monad-gos "}


@pytest.mark.parametrize(
    "enabled", [["realms-gos"], ["monad-gos"], ["realms-gos", "monad-gos"]]
)
@pytest.mark.parametrize("implementation", SPELLINGS)
def test_what_the_gate_lets_through_the_installer_sets_up_as_a_gos_that_is_on(
    enabled, implementation
):
    """Checked against the installer's own code (bootstrap.setup_entry_kind): only blank or realms-gos gets the
    Realms GOS setup, every other value the Monad GOS enter_setup. So the gate allows only the exact ids, and an odd
    spelling is refused whatever is on."""
    manifest = _manifest(implementation)
    allowed = deployment_gos_error(manifest, enabled) is None
    set_up_as = (
        "realms-gos"
        if bootstrap.setup_entry_kind(manifest) == "setup_install"
        else "monad-gos"
    )
    if allowed:
        assert set_up_as in enabled
    if implementation not in EXACT:
        assert not allowed
    else:
        assert allowed == (set_up_as in enabled)


def test_a_manifest_without_a_gos_block_is_realms_gos():
    manifest = {"name": "Quiet Cove"}
    assert deployment_gos(manifest) == "realms-gos"
    assert bootstrap.setup_entry_kind(manifest) == "setup_install"
    assert deployment_gos_error(manifest, ["realms-gos"]) is None
    assert deployment_gos_error(manifest, ["monad-gos"])
