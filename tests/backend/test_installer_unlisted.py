"""An unlisted realm: the deploy manifest's ``realm.unlisted`` (the wizard's "Unlisted" box) reaches the registry with
the registration, so the directory never shows the realm, and the realm itself, which keeps the setting and publishes
it with its listing from then on.

Unit tests of the payloads, and runs of the installer's real main.py on a simulated IC (``installer_sim``).
"""

import json
import os
import sys

import pytest

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(_REPO_ROOT, "src/realm_installer"))

from bootstrap import is_unlisted, realm_unlisted_payload, registration_ids_json  # noqa: E402
from core.env_config import apply_env_config, get_installer_id  # noqa: E402
from core.models import RealmRecord  # noqa: E402
from installer_sim import INSTALLER_ID, simulate  # noqa: E402

UNLISTED_STEP = {"step": "realm", "unlisted": True}


def test_only_true_is_unlisted():
    assert is_unlisted({"unlisted": True})
    for listed in ({}, {"unlisted": False}, {"unlisted": "true"}, {"unlisted": 1}, None):
        assert not is_unlisted(listed)


def test_a_listed_realm_needs_no_step():
    assert realm_unlisted_payload({"name": "r"}) == {}
    assert realm_unlisted_payload({"name": "r", "unlisted": True}) == UNLISTED_STEP


def test_registration_names_the_canisters_and_says_unlisted_only_when_asked():
    assert json.loads(registration_ids_json("rdmx6-jaaaa-aaaaa-aaadq-cai", "be", {})) == {
        "frontend_canister_id": "rdmx6-jaaaa-aaaaa-aaadq-cai", "backend_canister_id": "be"}
    assert json.loads(registration_ids_json("rdmx6-jaaaa-aaaaa-aaadq-cai", "be", {"unlisted": True})) == {
        "frontend_canister_id": "rdmx6-jaaaa-aaaaa-aaadq-cai", "backend_canister_id": "be", "unlisted": True}


QUIET_COVE = "quiet-cove-backend"


@pytest.fixture
def registry_called_by_installer(registry):
    """The registry's real main.py, called by the installer. The installer id, the caller and Quiet Cove's record are
    put back afterwards, even when the test fails, so later tests start as before."""
    previous_installer, previous_caller = get_installer_id(), registry.ic.caller.return_value
    apply_env_config({"installer_id": INSTALLER_ID})
    registry.ic.caller.return_value = INSTALLER_ID
    yield registry
    if RealmRecord[QUIET_COVE]:
        RealmRecord[QUIET_COVE].delete()
    apply_env_config({"installer_id": previous_installer})
    registry.ic.caller.return_value = previous_caller


def test_the_registry_keeps_a_realm_the_installer_registers_unlisted_out_of_its_list(registry_called_by_installer):
    """The installer's argument, given to the registry's real ``register_realm``: the simulations below fake the
    registry, so only this shows that the endpoint passes ``unlisted`` on."""
    registry = registry_called_by_installer
    ids = registration_ids_json("rdmx6-jaaaa-aaaaa-aaadq-cai", QUIET_COVE, {"unlisted": True})

    reply = registry.register_realm("Quiet Cove", "", "", "", ids)

    assert "Ok" in reply, reply
    assert RealmRecord[QUIET_COVE].unlisted is True
    assert QUIET_COVE not in [realm["id"] for realm in registry.list_realms()]


def test_get_realm_tells_whether_the_realm_is_unlisted(registry_called_by_installer):
    """My Dashboard tags a realm "Unlisted" from ``get_realm``: a listed realm says false, an unlisted one true."""
    registry = registry_called_by_installer

    registry.register_realm("Quiet Cove", "", "", "", registration_ids_json("rdmx6-jaaaa-aaaaa-aaadq-cai", QUIET_COVE, {}))
    assert registry.get_realm(QUIET_COVE)["Ok"]["unlisted"] is False

    registry.register_realm("Quiet Cove", "", "", "", registration_ids_json("rdmx6-jaaaa-aaaaa-aaadq-cai", QUIET_COVE, {"unlisted": True}))
    assert registry.get_realm(QUIET_COVE)["Ok"]["unlisted"] is True


def _registrations(sim):
    return [call.args[4] for call in sim.calls if call.method == "register_realm"]


def _realm_steps(sim):
    return [json.loads(call.args[1]) for call in sim.calls
            if call.method == "run" and call.args[0] == "setup_step"]


def test_an_unlisted_realm_is_registered_unlisted_and_told_so(installer):
    sim = simulate(installer, realms=1, realm_fields={"unlisted": True})

    (registration,) = _registrations(sim)
    assert json.loads(registration)["unlisted"] is True
    assert UNLISTED_STEP in _realm_steps(sim)
    (job_id,) = sim.history
    assert sim.history[job_id][-1][1] == "completed"


def test_a_listed_realm_is_registered_as_before(installer):
    sim = simulate(installer, realms=1)

    (registration,) = _registrations(sim)
    assert "unlisted" not in json.loads(registration)
    assert not [step for step in _realm_steps(sim) if "unlisted" in step]


def test_a_release_whose_realm_refuses_the_setting_still_deploys(installer):
    """An older realm answers "cannot configure unlisted here": the deployment completes, and the registry, told at
    registration, keeps the realm out of the directory."""
    def refuse(call):
        if call.method == "run" and call.args[0] == "setup_step" and "unlisted" in json.loads(call.args[1]):
            return "cannot configure unlisted here"
        return None

    sim = simulate(installer, realms=1, realm_fields={"unlisted": True}, realm_refuses=refuse)

    (job_id,) = sim.history
    assert sim.history[job_id][-1][1] == "completed"
    assert sim.settlements[job_id] == ["succeeded"]
    (registration,) = _registrations(sim)
    assert json.loads(registration)["unlisted"] is True
