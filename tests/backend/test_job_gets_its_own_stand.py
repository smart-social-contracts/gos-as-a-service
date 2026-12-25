"""A job always gets its own stand.

Every job of an ordinary requester gets a stand named for the job, in the configured section, whether its manifest
has a ``casals`` block or not: a stand the request names, or one named after the realm, could be the platform's or
another requester's. The job records a stand's canisters only when its own ``stand_create`` created the stand (or on a
later pass of a job whose first one did). An upgrade request uses the stand the realm was built on, or is refused.

Runs of the installer's real main.py on a simulated IC (``installer_sim``).
"""

import json

import pytest

from installer_sim import FOUNDER, REGISTRY_ID, simulate
from test_installer_packages_lock import stand_creates

ONE = f"{FOUNDER}-0"


def stored(installer):
    (job,) = installer.DeploymentJob.instances()
    return job, json.loads(job.manifest_json)


@pytest.mark.parametrize(
    "casals",
    [
        None,
        {},
        {"section": "Infra", "stand": "realm-registry"},
        {"section": "Deployments", "stand": "someone-elses-stand"},
    ],
)
def test_an_ordinary_job_gets_a_stand_of_its_own_in_the_configured_section(
    installer, casals
):
    def without_block(sim):
        if casals is None:
            sim.manifest_fields["casals"] = None

    sim = simulate(
        installer,
        realms=1,
        realm_fields={"name": "Realm Registry"},
        manifest_fields={} if casals is None else {"casals": casals},
        before=without_block,
    )

    job, manifest = stored(installer)
    stand = manifest["casals"]["stand"]
    assert stand.startswith("realm-registry-") and stand == installer.stand_for_new_job(
        requested="",
        realm_slug="realm-registry",
        job_id=job.name,
        enqueuer_is_controller=False,
    )
    assert manifest["casals"]["section"] == "Deployments"
    assert {
        (a["name"], a["section"])
        for a in (json.loads(c.args[0]) for c in stand_creates(sim))
    } == {(stand, "Deployments")}
    assert job.status == "completed" and job.stand_claim == "created"


def test_a_controller_keeps_the_stand_and_section_it_names(installer):
    sim = simulate(installer, realms=0, run_s=0)
    sim.is_controller, sim.caller_id = (lambda _principal: True), "controller-principal"
    manifest = {
        "network": "local",
        "realm": {"name": "Ops Realm"},
        "registry_canister_id": REGISTRY_ID,
        "requesting_principal": "controller-principal",
        "founder": "controller-principal",
        "casals": {"section": "Deployments", "stand": "ops-stand"},
    }
    reply = {}

    def go():
        reply["value"] = yield from installer.enqueue_deployment(json.dumps(manifest))

    sim.run(go())
    sim.run_until(900)
    job, kept = stored(installer)
    assert kept["casals"]["stand"] == "ops-stand" and job.stand_claim == ""
    assert job.status == "completed"


def test_a_stand_that_existed_before_the_job_is_not_the_jobs(installer):
    def stand_exists_already(sim):
        real = sim._casals

        def casals(call):
            answer = real(call)
            if call.method == "stand_create":
                answer["created"] = False  # Casals answers so for a stand it had before
            return answer

        sim._casals = casals

    sim = simulate(installer, realms=1, before=stand_exists_already)

    job, _manifest = stored(installer)
    assert job.status == "failed"
    assert (
        "existed before this job; it is not this job's: nothing was recorded"
        in job.error
    )
    assert job.backend_canister_id == "" and job.frontend_canister_id == ""
    assert not [
        c for c in sim.calls if c.target.startswith("realm-")
    ]  # nothing was asked of its canisters
    assert sim.settlements[job.name] == ["failed"]


def test_later_passes_of_a_job_whose_stand_it_created_record_its_canisters(installer):
    sim = simulate(installer, realms=1)

    job, _manifest = stored(installer)
    answers = [c for c in sim.calls if c.method == "stand_create"]
    assert len(answers) > 1  # created on the first pass, declared again while it built
    assert (
        job.stand_claim == "created"
        and job.backend_canister_id
        and job.status == "completed"
    )


# -- an upgrade uses the realm's own stand ------------------------------------------------------------------------------


def _upgrade(installer, sim, canister_ids):
    sim.caller_id = REGISTRY_ID
    manifest = {
        "network": "local",
        "deploy_mode": "upgrade",
        "realm": {"name": "realm 0"},
        "registry_canister_id": REGISTRY_ID,
        "requesting_principal": ONE,
        "founder": ONE,
        "canister_ids": canister_ids,
    }
    reply = {}

    def go():
        reply["value"] = yield from installer.enqueue_deployment(json.dumps(manifest))

    sim.run(go())
    sim.run_until(sim.t + 5)
    return reply["value"]


def test_an_upgrade_uses_the_stand_its_realm_was_built_on(installer):
    sim = simulate(installer, realms=1)
    built, built_manifest = stored(installer)
    installer.apply_installer_config({"max_jobs_in_progress": 0})

    reply = _upgrade(
        installer,
        sim,
        {"backend": built.backend_canister_id, "frontend": built.frontend_canister_id},
    )

    upgrade = installer.DeploymentJob["name", reply["Ok"]["job_id"]]
    assert (
        json.loads(upgrade.manifest_json)["casals"]["stand"]
        == built_manifest["casals"]["stand"]
    )


def test_an_upgrade_of_canisters_no_completed_deployment_built_is_refused(installer):
    def fails_after_the_stand(call):
        if (
            call.method == "run"
            and call.args[0] == "setup_step"
            and '"infrastructure"' in call.args[1]
        ):
            return "the file registry did not answer"
        return None

    sim = simulate(installer, realms=1, realm_refuses=fails_after_the_stand)
    failed, _manifest = stored(installer)
    assert failed.status == "failed" and failed.backend_canister_id

    reply = _upgrade(installer, sim, {"backend": failed.backend_canister_id})

    assert (
        "no deployment of this installer built these canisters"
        in reply["Err"]["message"]
    )
    assert len(list(installer.DeploymentJob.instances())) == 1


# -- a module hash that was not compared is "not checked", never "verified" ---------------------------------------------


def test_a_stand_built_by_casals_is_not_called_verified(installer):
    simulate(installer, realms=1)

    job, _manifest = stored(installer)
    assert job.status == "completed"
    assert (job.wasm_verified, job.frontend_wasm_verified, job.assets_verified) == (
        installer.NOT_CHECKED,
        installer.NOT_CHECKED,
        1,
    )


def test_a_reported_canister_whose_module_hash_cannot_be_read_is_not_checked(installer):
    sim = simulate(installer, realms=0, run_s=0)
    installer._create_job(
        name="job_report_1",
        status="pending",
        caller_principal=ONE,
        manifest_json="{}",
        created_at=1,
    )
    sim.caller_id, sim.is_controller = "controller-principal", (lambda _principal: True)
    reply = {}

    def report():
        reply["value"] = yield from installer.report_canister_ready(
            json.dumps(
                {
                    "job_id": "job_report_1",
                    "backend_canister_id": "realm-backend",
                    "frontend_canister_id": "realm-f",
                }
            )
        )

    sim.run(report())  # the management canister answers with no module hash
    sim.run_until(sim.t + 5)

    assert reply["value"]["Ok"]["wasm_verified"] is False
    assert (
        installer.DeploymentJob["name", "job_report_1"].wasm_verified
        == installer.NOT_CHECKED
    )
