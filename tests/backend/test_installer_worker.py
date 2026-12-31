"""A job a worker builds, and what an upgrade of the installer does to the jobs in flight.

A job a controller enqueues without a Casals block waits at "pending". Whoever builds its canisters (Casals or a
controller) has the backend's snapshot taken, reports the canisters ready and then the frontend verified; the installer
compares the modules, and runs the realm's bootstrap and registration. A failure loads the snapshot back.

Runs of the installer's real main.py on a simulated IC (``installer_sim``).
"""

import json

import pytest

import installer_sim
from access_tables import drive
from installer_sim import CASALS_ID, REGISTRY_ID, simulate

BACKEND, FRONTEND, FOUNDER = "realm-w-backend", "realm-w-frontend", "founder-principal-0"
READY = {"backend_canister_id": BACKEND, "frontend_canister_id": FRONTEND}
SNAPSHOT = {"canister_id": BACKEND, "snapshot_id": b"\x01"}
RIGHT, WRONG = "ab" * 32, "cd" * 32
NOT_CHECKED = 2


def module(digest):
    """The management canister's status of a canister that runs the module ``digest``."""
    return {"Ok": {"module_hash": digest}}


class Worker:
    """A controller's job on a simulated IC, and the calls of the worker that builds it."""

    def __init__(self, installer, **manifest):
        self.installer = installer
        self.sim = simulate(installer, realms=0, run_s=0)
        self.sim.is_controller = lambda _principal: True
        reply = self.call("enqueue_deployment", {
            "realm": {"name": "Worked"}, "founder": FOUNDER, "registry_canister_id": REGISTRY_ID, **manifest})
        self.job = installer.DeploymentJob["name", reply["Ok"]["job_id"]]
        assert self.job.status == "pending"

    def call(self, method, args):
        return drive(getattr(self.installer, method)(json.dumps(args)), self.sim._answer)

    def says(self, method, **args):
        reply = self.call(method, {"job_id": self.job.name, **args})
        assert "Ok" in reply, reply
        return reply["Ok"]

    def snapshot(self):
        return self.says("take_pre_upgrade_snapshot", backend_canister_id=BACKEND)

    def settle(self):
        self.sim.run_until(self.sim.t + 120)
        assert self.sim.traps == []

    def sent(self, method):
        return [c.args[0] for c in self.sim.calls if c.method == method]


@pytest.mark.parametrize("digest", [bytes.fromhex(RIGHT), list(bytes.fromhex(RIGHT)), f"0x{RIGHT}"])
@pytest.mark.parametrize("expected", [{"backend_wasm": RIGHT.upper(), "frontend_wasm": RIGHT}, {}])
def test_a_realm_a_worker_builds_is_compared_bootstrapped_and_registered(installer, digest, expected):
    worker = Worker(installer, expected_hashes=expected)
    worker.sim.script["canister_status"] = module(digest)

    ready = worker.says("report_canister_ready", **READY, actual_wasm_hash=RIGHT)
    assert ready["wasm_verified"] is True and ready["actual_wasm_hash"] == RIGHT
    assert ready["expected_wasm_hash"].lower() == RIGHT  # without one in the manifest, the worker's
    assert (ready["status"], worker.job.status) == ("verifying", "verifying")

    verified = worker.says("report_frontend_verified", assets_hash="A55E", frontend_wasm_hash=RIGHT)
    assert verified["frontend_wasm_verified"] is True and verified["actual_frontend_wasm_hash"] == RIGHT
    assert (verified["status"], verified["assets_verified"]) == ("extensions", 1)
    assert verified["actual_assets_hash"] == "a55e"

    worker.settle()
    job = worker.job
    assert (job.status, job.wasm_verified, job.frontend_wasm_verified, job.assets_verified) == ("completed", 1, 1, 1)
    assert len(worker.sent("register_realm")) == 1


def test_a_backend_that_is_not_the_expected_module_fails_verification(installer):
    worker = Worker(installer, expected_hashes={"backend_wasm": RIGHT})
    worker.sim.script["canister_status"] = module(bytes.fromhex(WRONG))
    reply = worker.says("report_canister_ready", **READY)
    assert reply["failed_verification"] is True and reply["wasm_verified"] is False
    assert (worker.job.status, worker.job.wasm_verified) == ("failed_verification", -1)
    assert worker.job.error == f"WASM mismatch: expected {RIGHT}, got {WRONG}"


@pytest.mark.parametrize("expected,said,error,verified", [
    ({}, {"frontend_wasm_hash": RIGHT}, "frontend WASM mismatch", (-1, 0)),
    ({"expected_assets_hash": RIGHT}, {"assets_hash": WRONG}, "assets mismatch", (1, -1)),
])
def test_a_frontend_that_is_not_the_expected_one_fails_verification(installer, expected, said, error, verified):
    worker = Worker(installer)
    worker.says("report_canister_ready", **READY)
    for field, value in expected.items():
        setattr(worker.job, field, value)
    worker.sim.script["canister_status"] = module(bytes.fromhex(WRONG))
    reply = worker.says("report_frontend_verified", **said)
    assert reply["failed_verification"] is True
    job = worker.job
    assert (job.status, job.error, (job.frontend_wasm_verified, job.assets_verified)) == (
        "failed_verification", f"{error}: expected {RIGHT}, got {WRONG}", verified)
    worker.settle()
    assert installer.DeployTask["name", installer.deploy_task_id(job.name)] is None  # nothing was run on the realm


@pytest.mark.parametrize("scope,built,missing", [
    ("both", {"backend_canister_id": BACKEND}, "canister IDs required"),
    ("backend_only", {"frontend_canister_id": FRONTEND}, "backend_canister_id required"),
    ("frontend_only", {"backend_canister_id": BACKEND}, "frontend_canister_id required"),
])
def test_the_canisters_of_the_jobs_scope_must_be_named(installer, scope, built, missing):
    worker = Worker(installer, deploy_scope=scope)
    reply = worker.call("report_canister_ready", {"job_id": worker.job.name, **built})
    assert reply["Err"]["message"] == missing
    assert worker.job.status == "pending"
    if scope != "both":
        assert worker.says("report_canister_ready", **READY)["status"] == "verifying"


@pytest.mark.parametrize("scope,built", [("frontend_only", {"frontend_canister_id": FRONTEND}), ("both", READY)])
def test_a_module_that_cannot_be_read_counts_as_not_checked(installer, scope, built):
    """The installer is no controller of a stand's canisters, so it cannot read their status."""
    worker = Worker(installer, deploy_scope=scope)
    worker.sim.script["canister_status"] = {"Err": "only controllers may ask"}
    assert worker.says("report_canister_ready", **built)["wasm_verified"] is False
    assert worker.says("report_frontend_verified")["frontend_wasm_verified"] is False
    assert (worker.job.wasm_verified, worker.job.frontend_wasm_verified) == (NOT_CHECKED, NOT_CHECKED)


def test_a_report_the_installer_cannot_store_fails_the_job(installer):
    worker = Worker(installer)
    reply = worker.call("report_canister_ready", {"job_id": worker.job.name, **READY, "backend_canister_id": 7})
    assert reply["Err"]["message"] == worker.job.error != ""
    assert worker.job.status == "failed"


# -- the snapshot a failed upgrade goes back to ------------------------------------------------------------------------


@pytest.mark.parametrize("answered", [b"\x01", [1], "0x01"])
def test_a_failed_upgrade_goes_back_to_its_snapshot(installer, answered):
    worker = Worker(installer, canister_ids={"backend": BACKEND, "frontend": FRONTEND})
    worker.sim.script["take_canister_snapshot"] = {"Ok": {"id": answered}}
    assert worker.snapshot() == {"job_id": worker.job.name, "snapshot_id": "01", "skipped": False}

    worker.says("report_deployment_failure", error="the new module trapped", registry_canister_id="another-registry")
    worker.settle()

    assert worker.sent("load_canister_snapshot") == [SNAPSHOT]
    assert (worker.job.status, worker.job.error) == ("failed", "the new module trapped")
    assert worker.job.registry_canister_id == REGISTRY_ID  # the job's own stays


@pytest.mark.parametrize("spoil,loads", [
    (lambda worker: setattr(worker.job, "backend_canister_id", ""), 0),
    (lambda worker: worker.sim.script.update(load_canister_snapshot={"Err": "no such snapshot"}), 1),
    (lambda worker: setattr(worker.job, "snapshot_id", "not hex"), 0),
])
def test_a_rollback_that_cannot_be_done_leaves_the_job_failed(installer, spoil, loads):
    worker = Worker(installer, canister_ids={"backend": BACKEND, "frontend": FRONTEND}, registry_canister_id="")
    worker.snapshot()
    spoil(worker)
    worker.says("report_deployment_failure", registry_canister_id=REGISTRY_ID)
    worker.settle()
    assert len(worker.sent("load_canister_snapshot")) == loads
    assert (worker.job.status, worker.job.error) == ("failed", "deployment failed")
    assert worker.job.registry_canister_id == REGISTRY_ID  # it had none


def test_a_snapshot_the_backend_does_not_give_is_not_recorded(installer):
    worker = Worker(installer)
    for answer, error in [({"Ok": {}}, "snapshot response missing id"), ({"Err": "no memory"}, "no memory")]:
        worker.sim.script["take_canister_snapshot"] = answer
        reply = worker.call("take_pre_upgrade_snapshot", {"job_id": worker.job.name, "backend_canister_id": BACKEND})
        assert error in reply["Err"]["message"]
        assert not worker.job.snapshot_taken


@pytest.mark.parametrize("spoil,deleted", [
    ({}, [SNAPSHOT]), ({"snapshot_id": "not hex"}, []), ({"backend_canister_id": ""}, []),
])
def test_the_snapshot_goes_once_the_registry_has_settled_the_deployment(installer, spoil, deleted):
    """Only of a job no controller enqueued: a controller's holds no credits, so it is never settled."""
    worker = Worker(installer, canister_ids={"backend": BACKEND, "frontend": FRONTEND})
    worker.snapshot()
    worker.job.enqueued_by_controller = 0
    for field, value in spoil.items():
        setattr(worker.job, field, value)
    worker.sim.script["deployment_succeeded"] = installer_sim.said(success=True)
    worker.job.status = "completed"
    installer.schedule_registry_settlement(worker.job.name, success=True)
    worker.settle()
    assert worker.job.settlement_notified == 1
    assert worker.sent("delete_canister_snapshot") == deleted


# -- the installer starts, and is upgraded -----------------------------------------------------------------------------


@pytest.mark.parametrize("config,casals", [
    (json.dumps({"casals_canister_id": "another-casals"}), "another-casals"), ("", CASALS_ID), ("not json", CASALS_ID),
])
def test_a_new_installer_takes_its_configuration_and_arms_its_heartbeat(installer, config, casals):
    sim = simulate(installer, realms=0, run_s=0)
    sim._events.clear()
    installer._on_init(config)
    assert installer._config().casals_canister_id == casals
    assert [when for when, _order, _action in sim._events] == [installer.PROVISION_HEARTBEAT_INTERVAL_S]


def test_a_realm_whose_step_was_running_when_the_installer_was_upgraded_is_completed(installer):
    sim = simulate(installer, realms=1, heartbeat_phase_s=600, run_s=116)
    (job,), (task,) = installer.DeploymentJob.instances(), installer.DeployTask.instances()
    assert (job.status, task.status) == ("extensions", "running")
    assert "running" in [step.status for step in task.steps]
    installer_sim.empty(installer.DeploymentJobRef)
    twin = installer.DeployTask(
        name="deploy_twin", target_canister_id=task.target_canister_id, started_at=installer.now_s() + 1)

    sim._events.clear()  # an upgrade drops the canister's timers and the calls it waited for
    installer._on_post_upgrade()

    assert twin.status == "waiting"  # one task at a time on a realm
    sim.run_until(sim.t + 100)
    assert (job.status, task.status) == ("completed", "completed")
    assert sim.settlements[job.name] == ["succeeded"]
    assert installer.DeploymentJobRef["name", job.name].caller_principal == job.caller_principal


@pytest.mark.parametrize("by_timer", [True, False])
def test_the_references_of_jobs_kept_from_before_are_made_in_batches(installer, by_timer):
    sim = simulate(installer, realms=0, run_s=0)
    sim.is_controller = lambda _principal: True
    jobs = [installer._create_job(name=f"job_{n}", status="completed", caller_principal=FOUNDER, created_at=n,
                                  manifest_json=json.dumps({"realm": {"name": f"Realm {n}"}})) for n in range(30)]
    if by_timer:
        installer._schedule_job_ref_backfill()
        sim.run_until(5)
    else:
        first, second = (json.loads(installer.backfill_job_refs_batch()) for _ in range(2))
        assert first == {"ok": True, "done": False, "resume": jobs[24].name}
        assert second == {"ok": True, "done": True, "resume": ""}
    references = {ref.name: ref.created_at for ref in installer.DeploymentJobRef.instances()}
    assert references == {job.name: job.created_at for job in jobs}
    assert [j.realm_name for j in jobs] == [f"Realm {n}" for n in range(30)]
