"""A job id ends in 128 random bits, so it cannot be guessed; the job's stand and its log lines show it without them.

Unit tests of the id helpers, and runs of the installer's real main.py on a simulated IC (``installer_sim``).
"""

import os
import sys

from ic_python_logging import clear_logs, get_logs

import installer_sim
from installer_sim import REGISTRY_ID, simulate

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(_REPO_ROOT, "src/realm_installer"))

from deploy_resume import deploy_task_id  # noqa: E402
from stand_create_args import (
    JOB_SECRET_HEX,
    new_job_id,
    public_job_label,
    stand_for_new_job,
)  # noqa: E402

TS, NAME, REQUESTER = "20261224120000", "Quiet Cove", "founder-principal"


def _id(secret):
    return new_job_id(timestamp=TS, realm_name=NAME, requester=REQUESTER, secret=secret)


def test_two_jobs_of_one_requester_and_name_in_the_same_second_get_different_ids():
    first, second = _id(bytes(range(16))), _id(bytes(range(1, 17)))
    assert first != second
    assert public_job_label(first) == public_job_label(second)
    assert (
        first.startswith(public_job_label(first) + "_")
        and len(first.rsplit("_", 1)[1]) == JOB_SECRET_HEX
    )


def test_an_id_and_its_task_id_fit_their_fields():
    job_id = _id(bytes(32))
    assert len(job_id) <= 64  # DeploymentJob.name, DeploymentJobRef.name
    assert (
        deploy_task_id(job_id) == f"deploy_{job_id}"
        and len(deploy_task_id(job_id)) <= 64
    )  # DeployTask.name


def test_the_stand_and_the_label_leave_the_random_part_out():
    secret = bytes(range(16))
    job_id = _id(secret)
    stand = stand_for_new_job(
        requested="",
        realm_slug="quiet-cove",
        job_id=job_id,
        enqueuer_is_controller=False,
    )
    assert secret.hex() not in stand
    assert stand == f"quiet-cove-{TS}-{public_job_label(job_id).rsplit('_', 1)[1]}"
    assert (
        public_job_label(deploy_task_id(job_id)) == f"deploy_{public_job_label(job_id)}"
    )


def test_an_id_made_before_the_random_part_keeps_its_label():
    assert public_job_label("job_20261031120000_ab12") == "job_20261031120000_ab12"
    assert (
        public_job_label("deploy_job_20261031120000_ab12")
        == "deploy_job_20261031120000_ab12"
    )


def _enqueue(installer, sim, manifest):
    replies = []

    def run():
        reply = yield from installer.enqueue_deployment(manifest)
        replies.append(reply)

    sim.caller_id = REGISTRY_ID
    sim.run(run())
    sim.run_until(sim.t + 1)
    return replies[0]


def _manifest(founder="founder-principal-0"):
    import json

    return json.dumps(
        {
            "network": "local",
            "realm": {"name": "realm 0"},
            "casals": {"section": "Deployments"},
            "registry_canister_id": REGISTRY_ID,
            "requesting_principal": founder,
            "founder": founder,
        }
    )


def test_without_random_bytes_no_job_is_stored(installer):
    sim = simulate(installer, realms=0)
    sim.raw_rand_fails = True

    reply = _enqueue(installer, sim, _manifest())

    assert "Err" in reply
    assert list(installer.DeploymentJob.instances()) == []


def test_a_second_request_of_one_requester_and_name_in_the_same_second_waits(installer):
    sim = simulate(installer, realms=0, kick_passes=False)
    installer.apply_installer_config(
        {"max_jobs_in_progress": 0}
    )  # here: two at once, the limit aside

    first = _enqueue(installer, sim, _manifest())
    sim.t -= 1  # the same second
    second = _enqueue(installer, sim, _manifest())

    assert "Ok" in first and "retry in a second" in second["Err"]["message"]
    assert len(list(installer.DeploymentJob.instances())) == 1


def test_the_log_shows_a_job_without_its_random_part(installer, monkeypatch):
    clear_logs()
    simulate(installer, realms=1)
    (job,) = installer.DeploymentJob.instances()
    secret = job.name.rsplit("_", 1)[1]
    assert len(secret) == JOB_SECRET_HEX

    logs = get_logs()
    assert logs
    assert [
        e for e in logs if secret in e["message"] or secret in e["logger_name"]
    ] == []
    assert any(e["logger_name"] == public_job_label(job.name) for e in logs)


OLD_ID = "job_20261031120000_ab12"  # made before ids had a random part
OWNER = "founder-principal-0"


def test_a_job_whose_id_has_no_random_part_answers_only_its_owner_or_a_controller(
    installer,
):
    sim = simulate(installer, realms=1)
    (new,) = installer.DeploymentJob.instances()
    installer._create_job(
        name=OLD_ID,
        status="completed",
        caller_principal=OWNER,
        manifest_json="{}",
        backend_canister_id="realm-old-backend",
        ext_deploy_task_id=f"deploy_{OLD_ID}",
        created_at=1,
    )
    installer.DeployTask(
        name=f"deploy_{OLD_ID}",
        status="completed",
        target_canister_id="realm-old-backend",
    )
    queries = (installer.get_deployment_job_status, installer.get_deploy_task_status)

    for caller in ("2vxsx-fae", "someone-else"):
        sim.caller_id = caller
        for query in queries:
            assert query(OLD_ID) == {"Err": installer.ie(f"unknown job_id: {OLD_ID}")}
            assert "Ok" in query(
                new.name
            )  # an id with its random part: whoever holds it
        assert "Err" in installer.get_deploy_task_status(f"deploy_{OLD_ID}")

    sim.caller_id = OWNER
    assert all("Ok" in query(OLD_ID) for query in queries)
    assert "Ok" in installer.get_deploy_task_status(f"deploy_{OLD_ID}")
    sim.caller_id, sim.is_controller = "controller-principal", lambda _p: True
    assert all("Ok" in query(OLD_ID) for query in queries)
