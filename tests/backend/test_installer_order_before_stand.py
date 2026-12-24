"""What a deployment's list and order decide is checked before the conductor creates a canister for it.

An order that can never be installed as its list stands (the list cannot be read, its bytes do not have the
published SHA-256, an ordered package or a dependency is not on it) fails its job before ``stand_create``, with the
words it fails with once the stand exists and with the credits held for it given back. What needs no call is refused
when the job is enqueued, and then no job is stored. The same check runs again once the stand is built, for a list
that stopped being readable in between and for a resumed job.

Runs of the installer's real main.py on a simulated IC (``installer_sim``).
"""

import json

import pytest

from installer_sim import STARTING_CREDITS, simulate
from realm_installer import packages_lock
from test_installer_approval_on import balance
from test_installer_packages_lock import DIGEST, ORDER, installs, lock_bytes, ref_for, run, stand_creates


@pytest.mark.parametrize("case", ["a package not on the list", "a list sha256 other than the catalog's",
                                  "a list the file registry does not hold"])
def test_an_order_that_can_never_be_installed_creates_no_canister_and_gives_the_credits_back(installer, case):
    if case == "a package not on the list":
        sim = run(installer, order={**ORDER, "extensions": [{"id": "ext-b"}]})
        message = "ext-b is not in the list of packages of GOS 0.8.3"
    elif case == "a list sha256 other than the catalog's":
        sim = run(installer, published=ref_for(lock_bytes() + b"\n"))
        message = "published for GOS 0.8.3: nothing was installed"
    else:
        sim = run(installer, prepare=lambda sim: sim.files.clear())
        message = "the file registry did not send release/0.8.3/packages.lock.json"

    (job,) = installer.DeploymentJob.instances()
    assert job.status == "failed" and message in job.error
    assert stand_creates(sim) == [] and sim.stands == {}
    assert sim.settlements[job.name] == ["failed"]
    assert balance() == STARTING_CREDITS


def test_a_good_order_declares_one_stand(installer):
    sim = run(installer)

    (job,) = installer.DeploymentJob.instances()
    assert job.status == "completed"
    assert len(sim.stands) == 1
    assert {json.loads(c.args[0])["name"] for c in stand_creates(sim)} == set(sim.stands)  # re-sent while it builds


def test_a_retry_of_a_job_whose_stand_exists_installs_on_it(installer):
    refusing = {"on": True}
    sim = run(installer, realm_refuses=lambda call: "the file registry did not answer"
              if refusing["on"] and call.args[0] == "codex_install" else None)
    (job,) = installer.DeploymentJob.instances()
    assert job.status == "failed"
    stands = dict(sim.stands)

    refusing["on"] = False
    sim.caller_id = job.caller_principal
    before = len(sim.calls)
    sim.run(installer.retry_deployment(job.name))
    sim.run_until(sim.t + 600)

    assert installer.DeploymentJob["name", job.name].status == "completed"
    assert sim.stands == stands
    assert ("codex_install", {"codex": "codex-a", "version": "1.0.0", "checksum": DIGEST["codex-a"]}) in (
        installs(sim, before))


def test_a_list_that_stops_being_readable_after_the_stand_was_declared_fails_the_job(installer):
    sim = run(installer, prepare=lambda sim: sim.at(20, sim.files.clear))

    (job,) = installer.DeploymentJob.instances()
    assert len(sim.stands) == 1
    assert job.status == "failed"
    assert "the file registry did not send release/0.8.3/packages.lock.json" in job.error
    assert installs(sim) == []
    assert sim.settlements[job.name] == ["failed"]


# -- refused when enqueued: no call needed, no job stored ---------------------------------------------------------------

def enqueue(installer, **fields):
    simulate(installer, realms=0, run_s=0)
    manifest = {"network": "local", "realm": {"name": "Quiet Cove", **ORDER}, "casals": {"section": "Deployments"},
                "registry_canister_id": "registry-principal", "requesting_principal": "founder-principal-0",
                "founder": "founder-principal-0", packages_lock.MANIFEST_KEY: ref_for(lock_bytes()), **fields}
    run_ = installer.enqueue_deployment(json.dumps(manifest))
    try:
        call = run_.send(None)
    except StopIteration as done:
        return done.value
    return {"went on": call.method}


@pytest.mark.parametrize("fields, message", [
    ({packages_lock.MANIFEST_KEY: {"gos_version": "0.8.3", "sha256": "not hex"}}, "is not a GOS version and the sha256"),
    ({packages_lock.MANIFEST_KEY: {"gos_version": "", "sha256": "0" * 64}}, "is not a GOS version and the sha256"),
    ({packages_lock.MANIFEST_KEY: {"gos_version": "v0.8.3", "sha256": "0" * 64}}, "without a leading v"),
    ({"realm": {"name": "Quiet Cove", "codex": {"package": "codex-a"}, "extensions": [{"version": "1.0.0"}]}},
     "realm.extensions[0] names no package id"),
    ({"realm": {"name": "Quiet Cove", "codex": {"version": "1.0.0"}}}, "realm.codex names no package"),
])
def test_what_needs_no_call_is_refused_when_the_job_is_enqueued(installer, fields, message):
    reply = enqueue(installer, **fields)

    assert "Err" in reply and message in json.dumps(reply)
    assert list(installer.DeploymentJob.instances()) == []


def test_a_well_formed_order_with_a_list_goes_on_to_be_stored(installer):
    assert enqueue(installer) == {"went on": "raw_rand"}
