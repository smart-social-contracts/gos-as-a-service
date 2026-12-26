"""Destroying a realm: what its owner reads when the conductor will not destroy the stand, and that nothing changes.

The installer holds only ``stand.create`` on the conductor (the sheets' ``created_by``), and Casals' ``stand_destroy``
needs ``stand.delete``. So the owner of a completed alpha realm reads "Deleting a realm isn't available yet. Nothing was
changed." with no traceback: the job, the realm's listing, its stand and the credits stay as they were. Where the
conductor lets the installer destroy the stand, the realm is destroyed as before.

Runs of the installer's real main.py on a simulated IC (``installer_sim``).
"""

import json
from types import SimpleNamespace

import pytest

from access_tables import drive
from installer_sim import DEPLOYMENT_COST, STARTING_CREDITS, refused, said
from test_installer_approval_on import balance
from test_installer_packages_lock import run


def completed_realm(installer):
    sim = run(installer)
    (job,) = installer.DeploymentJob.instances()
    assert job.status == "completed"
    sim.realm_status = (
        "alpha"  # launched by its founder: the stage a realm is destroyed in
    )
    sim.caller_id = job.caller_principal
    return sim, job


def destroy(installer, sim, job):
    before = len(sim.calls)
    reply = drive(installer.destroy_realm_job(job.name), sim._answer)
    return reply, sim.calls[before:]


def test_the_owner_reads_that_deleting_is_not_available_and_nothing_changes(installer):
    sim, job = completed_realm(installer)
    stands, credits = dict(sim.stands), balance()

    reply, calls = destroy(installer, sim, job)

    assert (
        reply["Err"]["message"]
        == "Deleting a realm isn't available yet. Nothing was changed."
    )
    assert not reply["Err"].get("traceback")
    assert [c.method for c in calls if c.method == "stand_destroy"] == ["stand_destroy"]
    assert not [c for c in calls if c.method == "remove_realm"]  # still listed
    assert installer.DeploymentJob["name", job.name].status == "completed"
    assert sim.stands == stands
    assert balance() == credits == STARTING_CREDITS - DEPLOYMENT_COST


def test_where_the_conductor_lets_the_installer_destroy_the_stand_the_realm_is_destroyed(
    installer,
):
    sim, job = completed_realm(installer)
    sim.casals_grants.add("stand.delete")

    reply, calls = destroy(installer, sim, job)

    assert reply["Ok"]["status"] == "destroyed", reply
    assert [c.method for c in calls if c.method == "remove_realm"] == ["remove_realm"]
    assert installer.DeploymentJob["name", job.name] is None
    assert sim.stands == {}


def test_another_failure_of_the_conductor_is_not_worded_away(installer):
    sim, job = completed_realm(installer)
    sim.script["stand_destroy"] = refused("canister lz3um is locked by a running action")
    reply, _calls = destroy(installer, sim, job)

    assert "locked by a running action" in reply["Err"]["message"]
    assert installer.DeploymentJob["name", job.name].status == "completed"


NO_METHOD, NO_ANSWER = {"Err": "canister has no query method 'x'"}, {"Err": "IC0504: out of cycles"}


@pytest.mark.parametrize("gos,script,error", [
    ("", {"realm_info": said(realm={"status": "Alpha"})}, None),
    ("", {"realm_info": NO_METHOD}, None),  # what an aborted destroy left: no method answers
    ("", {"realm_info": said(realm={"status": "production"})}, "cannot destroy realm in 'production' stage"),
    ("", {"realm_info": refused("not a member")}, "failed to read realm stage: not a member"),
    ("", {"realm_info": NO_ANSWER}, "IC0504"),
    ("monad-gos", {"get_runtime_flags": {"Ok": b'("{\\"realm_stage\\": \\"alpha\\"}",)'}}, None),
    ("monad-gos", {"get_runtime_flags": {"Ok": ['{"realm_stage": "beta"}']}}, "cannot destroy realm in 'beta' stage"),
    ("monad-gos", {"get_runtime_flags": {"Ok": {"realm_stage": "alpha"}}}, None),
    ("monad-gos", {"get_runtime_flags": {"Ok": {"success": False, "error": "no flags"}}}, "no flags"),
    ("monad-gos", {"get_runtime_flags": {"Ok": '("not json")'}}, "Expecting value"),
    ("monad-gos", {"get_runtime_flags": NO_METHOD}, None),
    ("monad-gos", {"get_runtime_flags": NO_ANSWER}, "IC0504"),
    ("", {"stand_destroy": said(errors=["realm-x is locked"])}, "casals could not destroy all canisters"),
    ("", {"remove_realm": {"Ok": None}}, "empty registry response"),
    ("", {"remove_realm": {"Ok": {"Err": "not listed"}}}, "not listed"),
    ("", {"remove_realm": {"Ok": {"success": False}}}, "registry remove failed"),
    ("", {"remove_realm": {"Ok": b'{"success": false, "error": "not yours"}'}}, "not yours"),
    ("", {"remove_realm": SimpleNamespace(Ok=SimpleNamespace(Err="not listed"))}, "not listed"),
    ("", {"remove_realm": SimpleNamespace(Err="IC0504: out of cycles")}, "IC0504"),
    ("", {"remove_realm": {"Ok": {"Ok": ""}}}, None),
    ("", {"remove_realm": {"Ok": {}}}, None),
    ("", {"remove_realm": SimpleNamespace(Ok=SimpleNamespace())}, None),
    ("", {"remove_realm": SimpleNamespace()}, None),
    ("", {"remove_realm": "removed"}, None),
])
def test_only_an_alpha_realm_is_destroyed_and_its_job_stays_until_the_registry_has_let_it_go(
    installer, gos, script, error
):
    sim, job = completed_realm(installer)
    job.manifest_json = json.dumps({**json.loads(job.manifest_json), "gos": {"implementation": gos or "realms-gos"}})
    sim.casals_grants.add("stand.delete")
    sim.script = script

    reply, _calls = destroy(installer, sim, job)

    if error:
        assert error in reply["Err"]["message"]
        assert installer.DeploymentJob["name", job.name].status == "completed"
    else:
        assert reply["Ok"]["status"] == "destroyed", reply
        assert installer.DeploymentJob["name", job.name] is None


def test_a_deployment_without_a_backend_has_nothing_to_destroy(installer):
    sim, job = completed_realm(installer)
    job.backend_canister_id = ""
    reply, calls = destroy(installer, sim, job)
    assert reply["Err"]["message"] == "deployment has no backend canister id" and calls == []
