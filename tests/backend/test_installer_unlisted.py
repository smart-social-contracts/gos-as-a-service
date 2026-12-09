"""An unlisted realm: the deploy manifest's ``realm.unlisted`` (the wizard's "Unlisted" box) reaches the registry with
the registration, so the directory never shows the realm, and the realm itself, which keeps the setting and publishes
it with its listing from then on.

Unit tests of the payloads, and runs of the installer's real main.py on a simulated IC (``installer_sim``).
"""

import json
import os
import sys

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(_REPO_ROOT, "src/realm_installer"))

from bootstrap import is_unlisted, realm_unlisted_payload, registration_ids  # noqa: E402
from installer_sim import simulate  # noqa: E402

UNLISTED_STEP = {"step": "realm", "unlisted": True}


def test_only_true_is_unlisted():
    assert is_unlisted({"unlisted": True})
    for listed in ({}, {"unlisted": False}, {"unlisted": "true"}, {"unlisted": 1}, None):
        assert not is_unlisted(listed)


def test_a_listed_realm_needs_no_step():
    assert realm_unlisted_payload({"name": "r"}) == {}
    assert realm_unlisted_payload({"name": "r", "unlisted": True}) == UNLISTED_STEP


def test_registration_names_the_canisters_and_says_unlisted_only_when_asked():
    assert json.loads(registration_ids("fe", "be", {})) == {"frontend_canister_id": "fe", "backend_canister_id": "be"}
    assert json.loads(registration_ids("fe", "be", {"unlisted": True})) == {
        "frontend_canister_id": "fe", "backend_canister_id": "be", "unlisted": True}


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
