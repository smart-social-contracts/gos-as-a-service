"""A call about a job reads that job, found by its id, and checks the caller before it reads any other.

What anybody may call (the status queries, delete, destroy, retry) costs the same however many jobs, tasks and steps
the installer holds. Runs the installer's real main.py on a simulated IC (``installer_sim``).
"""

import inspect

from installer_sim import simulate
from test_installer_heartbeat import HISTORY_JOBS, RowReads, finished_history

STRANGER = "someone-else"


def _rows_read(call):
    """The rows ``call`` reads up to its answer, or up to its first inter-canister call."""
    with RowReads() as reads:
        result = call()
        if inspect.isgenerator(result):
            try:
                result.send(None)
            except StopIteration:
                pass
    return reads.rows


def test_a_call_about_a_job_reads_a_few_rows_whatever_the_installer_holds(installer):
    sim = simulate(installer, realms=0, run_s=0)
    finished_history(installer)
    sim.caller_id = STRANGER
    job, task = "job_history_3", "deploy_job_history_3"

    calls = {
        "get_deployment_job_status": lambda j: installer.get_deployment_job_status(j),
        "get_deploy_task_status": lambda j: installer.get_deploy_task_status(j),
        "get_deploy_task_status by task id": lambda j: installer.get_deploy_task_status(
            task if j == job else j
        ),
        "get_deployment_manifest": lambda j: installer.get_deployment_manifest(j),
        "delete_deployment_job": lambda j: installer.delete_deployment_job(j),
        "destroy_realm_job": lambda j: installer.destroy_realm_job(j),
        "retry_deployment": lambda j: installer.retry_deployment(j),
    }
    for name, call in calls.items():
        for job_id in (job, "job_unknown"):
            rows = _rows_read(lambda: call(job_id))
            assert rows <= 4, f"{name}({job_id}) read {rows} of {HISTORY_JOBS} jobs"
    assert installer.DeploymentJob["name", job] is not None  # nothing was deleted


def test_a_task_id_of_the_old_kind_is_searched_for_a_controller_only(installer):
    sim = simulate(installer, realms=0, run_s=0)
    job = installer._create_job(
        name="job_20261224120000_ab12_" + "0f" * 16,
        status="completed",
        manifest_json="{}",
        backend_canister_id="realm-old-backend",
        ext_deploy_task_id="deploy_1790000000000000000",
    )
    installer.DeployTask(
        name=job.ext_deploy_task_id,
        status="completed",
        target_canister_id="realm-old-backend",
    )

    sim.caller_id = STRANGER
    assert "Err" in installer.get_deploy_task_status(job.ext_deploy_task_id)
    sim.caller_id, sim.is_controller = "controller-principal", lambda _p: True
    reply = installer.get_deploy_task_status(job.ext_deploy_task_id)
    assert reply["Ok"]["task_id"] == job.ext_deploy_task_id
