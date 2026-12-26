"""A deployment is paid for.

The registry holds a request's credits before it asks the installer, under a key of the request, and moves the hold
to the job the installer creates, or gives the credits back: two requests at once cannot both count on the same
credits. A retry of a job with no credits held takes a new hold from the job's requester or is refused; only test mode
retries with none, and the installer asks nothing for a job a controller enqueued. A deployment that succeeds with no
credits held is kept as unpaid for an operator to see. An ordinary request names no file registry: the installer reads
its own, for the packages and for the cycles check alike.
"""

import json
from types import SimpleNamespace

import pytest

from installer_sim import CASALS_ID, FILE_REGISTRY_ID, REGISTRY_ID, simulate
from realm_registry_backend.api.credits import add_user_credits, create_deployment_hold
from realm_registry_backend.core.env_config import apply_env_config
from realm_registry_backend.core.models import (
    CreditTransaction,
    DeploymentCreditHold,
    UserCredits,
)
from test_registry_deployment_list import (
    FOUNDER,
    _Installer,
    _manifest,
    _request,
    registry_sending,
)  # noqa: F401

JOB = {
    "Ok": {
        "job_id": "job_paid_1",
        "status": "pending",
        "realm_name": "Quiet Cove",
        "network": "local",
    }
}


def balance():
    return UserCredits["principal_id", FOUNDER].balance


def history():
    return [
        (tx.transaction_type, tx.amount, tx.description)
        for tx in CreditTransaction.instances()
        if tx.principal_id == FOUNDER and "Realm deployment" in (tx.description or "")
    ]


def holds():
    return {h.job_id: h.status for h in DeploymentCreditHold.instances()}


# -- the registry: held before the installer is asked -------------------------------------------------------------------


def test_two_requests_at_once_cannot_both_count_on_the_same_credits(registry_sending):
    first = registry_sending.request_deployment(json.dumps(_manifest("0.8.3")))
    first.send(None)  # the first request now waits for the installer, its credits held
    assert balance() == 0

    second = registry_sending.request_deployment(json.dumps(_manifest("0.8.3")))
    with pytest.raises(StopIteration) as refused:
        second.send(None)
    assert json.loads(refused.value.value) == {
        "success": False,
        "error": "Insufficient credits: 0 < 5",
    }
    assert len(_Installer.sent) == 1  # the second never reached the installer

    with pytest.raises(StopIteration) as done:
        first.send(JOB)
    assert json.loads(done.value.value)["credits_held"] == 5
    assert holds() == {"job_paid_1": "held"}
    assert balance() == 0
    assert history() == [("hold", -5, "Realm deployment: Quiet Cove (job=job_paid_1)")]


@pytest.mark.parametrize(
    "answer",
    [{"Err": {"message": "a deployment with this job id already exists"}}, "raise"],
)
def test_a_request_the_installer_refuses_or_does_not_answer_gives_the_credits_back(
    registry_sending, answer
):
    run = registry_sending.request_deployment(json.dumps(_manifest("0.8.3")))
    run.send(None)
    with pytest.raises(StopIteration) as done:
        if answer == "raise":
            run.throw(RuntimeError("IC0503: the installer trapped"))
        else:
            run.send(answer)

    assert json.loads(done.value.value)["success"] is False
    assert balance() == 5
    assert holds() == {}
    assert history() == []  # it started nothing, so it leaves nothing in the history


def test_a_retry_with_nothing_held_takes_a_hold_from_the_requester(registry_sending):
    apply_env_config({"installer_id": "aaaaa-aa"})
    registry_sending.ic.caller.return_value = "aaaaa-aa"  # the installer

    reply = json.loads(registry_sending.deployment_retried("job_never_held", FOUNDER))

    assert reply == {"success": True, "job_id": "job_never_held", "settlement": "held"}
    assert holds() == {"job_never_held": "held"} and balance() == 0
    reply = json.loads(registry_sending.deployment_retried("job_never_held_2", FOUNDER))
    assert reply["success"] is False and "Insufficient credits" in reply["error"]


def test_a_success_with_nothing_held_is_kept_for_an_operator_to_see(registry_sending):
    apply_env_config({"installer_id": "aaaaa-aa"})
    registry_sending.ic.caller.return_value = "aaaaa-aa"

    reply = json.loads(registry_sending.deployment_succeeded("job_unpaid", FOUNDER))
    assert reply == {"success": True, "job_id": "job_unpaid", "settlement": "unpaid"}
    assert balance() == 5  # nothing was taken: an operator decides

    registry_sending.ic.caller.return_value = FOUNDER
    assert json.loads(registry_sending.list_unpaid_deployments())["success"] is False
    registry_sending.ic.is_controller.return_value = True
    (unpaid,) = json.loads(registry_sending.list_unpaid_deployments())["deployments"]
    assert (
        unpaid["job_id"],
        unpaid["principal_id"],
        unpaid["amount"],
        unpaid["status"],
    ) == ("job_unpaid", FOUNDER, 5, "unpaid")


# -- the installer: whose job holds credits, and which file registry ----------------------------------------------------


def _enqueue(installer, sim, manifest, controller):
    sim.is_controller = lambda _principal: controller
    sim.caller_id = "controller-principal" if controller else REGISTRY_ID
    reply = {}

    def go():
        reply["value"] = yield from installer.enqueue_deployment(json.dumps(manifest))

    sim.run(go())
    sim.run_until(sim.t + 900)
    sim.is_controller = lambda _principal: False
    return reply["value"]


def _manifest_of(founder, **fields):
    return {
        "network": "local",
        "realm": {"name": f"realm of {founder}"},
        "casals": {"section": "Deployments"},
        "registry_canister_id": REGISTRY_ID,
        "requesting_principal": founder,
        "founder": founder,
        **fields,
    }


def test_a_controllers_job_is_recorded_and_never_settled_with_the_registry(installer):
    sim = simulate(installer, realms=0, run_s=0)
    reply = _enqueue(
        installer, sim, _manifest_of("controller-principal"), controller=True
    )

    job = installer.DeploymentJob["name", reply["Ok"]["job_id"]]
    assert job.enqueued_by_controller == 1 and job.status == "completed"
    assert not [
        c
        for c in sim.calls
        if c.method in ("deployment_succeeded", "deployment_failed")
    ]


def test_a_controllers_job_is_retried_without_asking_the_registry(installer):
    sim = simulate(installer, realms=0, run_s=0)
    sim.realm_refuses = (
        lambda call: "the file registry did not answer"
        if (
            call.method == "run"
            and call.args[0] == "setup_step"
            and '"infrastructure"' in call.args[1]
        )
        else None
    )
    reply = _enqueue(
        installer, sim, _manifest_of("controller-principal"), controller=True
    )
    job = installer.DeploymentJob["name", reply["Ok"]["job_id"]]
    assert job.status == "failed"

    sim.realm_refuses = None
    sim.caller_id, sim.is_controller = "controller-principal", lambda _principal: True
    before = len(sim.calls)
    sim.run(installer.retry_deployment(job.name))
    sim.run_until(sim.t + 900)

    assert not [
        c
        for c in sim.calls[before:]
        if c.target == REGISTRY_ID and c.method == "deployment_retried"
    ]
    assert installer.DeploymentJob["name", job.name].status == "completed"


def test_a_users_retry_asks_the_registry_and_is_refused_when_it_refuses(installer):
    sim = simulate(
        installer,
        realms=1,
        realm_refuses=lambda call: "the file registry did not answer"
        if (
            call.method == "run"
            and call.args[0] == "setup_step"
            and '"infrastructure"' in call.args[1]
        )
        else None,
    )
    (job,) = installer.DeploymentJob.instances()
    assert job.status == "failed" and job.enqueued_by_controller == 0
    UserCredits[
        "principal_id", job.caller_principal
    ].balance = 0  # the credits given back on failure are spent

    sim.realm_refuses = None
    sim.caller_id = job.caller_principal
    reply = {}

    def retry():
        reply["value"] = yield from installer.retry_deployment(job.name)

    sim.run(retry())
    sim.run_until(sim.t + 60)

    assert [c.method for c in sim.calls if c.method == "deployment_retried"] == [
        "deployment_retried"
    ]
    assert "Insufficient credits" in json.dumps(reply["value"])
    assert installer.DeploymentJob["name", job.name].status == "failed"


def test_an_ordinary_request_names_no_file_registry(installer):
    sim = simulate(installer, realms=0, run_s=0)
    named = {
        "file_registry_canister_id": "someone-elses-canister",
        "infra": {
            "file_registry_canister_id": "someone-elses-canister",
            "marketplace_canister_id": "m",
        },
    }

    reply = _enqueue(
        installer, sim, _manifest_of("founder-principal-0", **named), controller=False
    )

    stored = json.loads(
        installer.DeploymentJob["name", reply["Ok"]["job_id"]].manifest_json
    )
    assert (
        "file_registry_canister_id" not in stored
        and "file_registry_canister_id" not in stored["infra"]
    )
    assert stored["infra"]["marketplace_canister_id"] == "m"
    assert not [c for c in sim.calls if c.target == "someone-elses-canister"]


def test_a_controller_may_name_the_file_registry(installer):
    sim = simulate(installer, realms=0, run_s=0)
    reply = _enqueue(
        installer,
        sim,
        _manifest_of(
            "controller-principal", file_registry_canister_id=FILE_REGISTRY_ID
        ),
        controller=True,
    )

    stored = json.loads(
        installer.DeploymentJob["name", reply["Ok"]["job_id"]].manifest_json
    )
    assert stored["file_registry_canister_id"] == FILE_REGISTRY_ID


def test_the_cycles_check_reads_the_same_file_registry_at_enqueue_and_before_the_stand(
    installer,
):
    """The check that refused the job at enqueue is the one that runs before stand_create: one function, one file
    registry (the installer's own for an ordinary request)."""
    sim = simulate(installer, realms=0, run_s=0)
    installer.apply_installer_config(
        {"casals_canister_id": CASALS_ID, "file_registry_id": FILE_REGISTRY_ID}
    )
    seen = []

    def preflight(manifest, cfg):
        seen.append(
            installer.resolve_file_registry_id(
                manifest, network="local", configured_id=cfg.file_registry_id
            )
        )
        return None
        yield  # a generator, as the real one

    installer._cycles_preflight_gen = preflight
    _enqueue(
        installer,
        sim,
        _manifest_of(
            "founder-principal-0",
            infra={"file_registry_canister_id": "someone-elses-canister"},
        ),
        controller=False,
    )

    assert seen == [FILE_REGISTRY_ID, FILE_REGISTRY_ID]


# -- nothing an ordinary request names is called; no hold outlives its request -----------------------------------------


def test_a_file_registry_an_ordinary_request_names_is_never_called_not_even_for_the_list(
    installer,
):
    from test_installer_packages_lock import run

    sim = run(
        installer,
        prepare=lambda sim: sim.manifest_fields.update(
            file_registry_canister_id="someone-elses-canister",
            infra={"file_registry_canister_id": "someone-elses-canister"},
        ),
    )

    assert not [c for c in sim.calls if c.target == "someone-elses-canister"]
    assert [
        c
        for c in sim.calls
        if c.target == FILE_REGISTRY_ID and c.method == "get_file_chunk_icc"
    ]
    (job,) = installer.DeploymentJob.instances()
    assert job.status == "completed"


def test_the_registry_asks_only_the_installer_it_is_configured_with(registry_sending):
    apply_env_config({"installer_id": ""})

    reply = _request(
        registry_sending, _manifest("0.8.3", installer_canister_id="aaaaa-aa")
    )

    assert reply == {
        "success": False,
        "error": "No installer configured (set installer_id via configure)",
    }
    assert _Installer.sent == [] and holds() == {} and balance() == 5


def test_an_upgrade_gives_back_the_credits_of_requests_it_interrupted(registry_sending):
    add_user_credits(FOUNDER, 5)
    assert create_deployment_hold(
        FOUNDER, "request_1798000000000000000_1", 5, "Realm deployment: A", record=False
    )["success"]
    assert create_deployment_hold(FOUNDER, "job_real_1", 5, "Realm deployment: B")[
        "success"
    ]
    assert balance() == 0

    registry_sending.post_upgrade_canister()

    assert holds() == {"job_real_1": "held"}  # a job's hold stays
    assert balance() == 5


def test_a_request_whose_callback_fails_gives_its_credits_back(
    registry_sending, monkeypatch
):
    def broken(provisional, job_id):
        raise RuntimeError("the hold could not be moved")

    monkeypatch.setattr(registry_sending, "move_deployment_hold", broken)
    run = registry_sending.request_deployment(json.dumps(_manifest("0.8.3")))
    run.send(None)
    with pytest.raises(StopIteration) as done:
        run.send(JOB)

    assert json.loads(done.value.value) == {
        "success": False,
        "error": "the hold could not be moved",
    }
    assert holds() == {} and balance() == 5


@pytest.mark.parametrize("cancelled", ["ok", RuntimeError("the installer is gone")])
def test_a_job_whose_id_has_a_hold_already_is_cancelled_and_costs_nothing(registry_sending, monkeypatch, cancelled):
    asked = []
    monkeypatch.setattr(_Installer, "cancel_deployment", lambda _self, job_id: asked.append(job_id))
    add_user_credits(FOUNDER, 5)
    create_deployment_hold(FOUNDER, "job_paid_1", 5, "Realm deployment: earlier")
    run = registry_sending.request_deployment(json.dumps(_manifest("0.8.3")))
    run.send(None)
    run.send(JOB)
    with pytest.raises(StopIteration) as done:
        run.throw(cancelled) if isinstance(cancelled, Exception) else run.send(cancelled)

    assert json.loads(done.value.value) == {"success": False, "error": "A hold exists already for job_paid_1"}
    assert asked == ["job_paid_1"]
    assert holds() == {"job_paid_1": "held"} and balance() == 5


@pytest.mark.parametrize("name", ["get_user_credits", "create_deployment_hold"])
def test_a_request_whose_credits_cannot_be_read_or_held_never_reaches_the_installer(registry_sending, monkeypatch, name):
    monkeypatch.setattr(registry_sending, name, lambda *_a, **_k: {"success": False, "error": "no answer"})
    assert _request(registry_sending, _manifest("0.8.3")) == {"success": False, "error": "no answer"}
    assert _Installer.sent == [] and balance() == 5


def test_a_job_without_an_id_is_an_error_and_costs_nothing(registry_sending):
    run = registry_sending.request_deployment(json.dumps(_manifest("0.8.3")))
    run.send(None)
    with pytest.raises(StopIteration) as done:
        run.send({"Ok": {"job_id": " "}})
    assert json.loads(done.value.value) == {"success": False, "error": "installer missing job_id"}
    assert holds() == {} and balance() == 5


def test_in_test_mode_a_deployment_holds_nothing(registry_sending, registry_test_build):
    apply_env_config({"can_test_mode": True})
    try:
        reply = _request(registry_sending, _manifest("0.8.3"))
    finally:
        apply_env_config({"can_test_mode": False})
    assert reply["success"] and reply["credits_held"] == 0 and reply["can_test_mode"] is True
    assert holds() == {} and balance() == 5


QUEUED = {"job_id": "job_1", "status": "pending", "realm_name": "r", "network": "local"}


@pytest.mark.parametrize("raw,read", [
    ({"Ok": QUEUED}, {"success": True, **QUEUED}),
    ({"Ok": {"Ok": QUEUED}}, {"success": True, **QUEUED}),
    (SimpleNamespace(Ok=SimpleNamespace(**QUEUED)), {"success": True, **QUEUED}),
    (SimpleNamespace(Err=SimpleNamespace(message="too many jobs")), {"success": False, "error": "too many jobs"}),
    ({"Err": "too many jobs"}, {"success": False, "error": "too many jobs"}),
    ({"Ok": {"Err": {"message": "too many jobs"}}}, {"success": False, "error": "too many jobs"}),
    ("?", {"success": False, "error": "unexpected response: ?"}),
])
def test_the_installers_answer_is_read_in_every_form_it_comes_in(registry, raw, read):
    assert registry._unwrap_enqueue(raw) == read
