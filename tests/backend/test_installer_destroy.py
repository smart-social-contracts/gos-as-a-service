"""Destroying a realm: what its owner reads when the conductor will not destroy the stand, and that nothing changes.

The installer holds only ``stand.create`` on the conductor (the sheets' ``created_by``), and Casals' ``stand_destroy``
needs ``stand.delete``. So the owner of a completed alpha realm reads "Deleting a realm isn't available yet. Nothing was
changed." with no traceback: the job, the realm's listing, its stand and the credits stay as they were. Where the
conductor lets the installer destroy the stand, the realm is destroyed as before.

Runs of the installer's real main.py on a simulated IC (``installer_sim``).
"""

import json

from installer_sim import DEPLOYMENT_COST, STARTING_CREDITS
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
    run_, answer = installer.destroy_realm_job(job.name), None
    while True:
        try:
            call = run_.send(answer)
        except StopIteration as done:
            return done.value, sim.calls[before:]
        answer = sim._answer(call)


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
    sim.casals_grants.add("stand.delete")
    real = sim._casals

    def no_reply(call):
        if call.method == "stand_destroy":
            return {
                "ok": False,
                "error": "canister lz3um is locked by a running action",
            }
        return real(call)

    sim._casals = no_reply
    reply, _calls = destroy(installer, sim, job)

    assert "locked by a running action" in reply["Err"]["message"]
    assert installer.DeploymentJob["name", job.name].status == "completed"
