"""A deployment that fails costs the platform little.

What makes a deployment fail once its stand is built and can be known before (a realm with no name, a name or a
manifest longer than a job keeps, texts that are not text) is refused when it is requested, before any canister
exists. The job is read again right before ``stand_create``: a job cancelled or failed during the awaits of its pass
builds nothing. One requester has one job in progress at a time, and after a few failed jobs in a day a new one waits;
both are configurable, a controller is not limited, and a retry is never held to the second. A retry goes on with the
stand its job already has.

Runs of the installer's real main.py on a simulated IC (``installer_sim``).
"""

import json

import pytest

from installer_sim import FOUNDER, simulate
from test_installer_packages_lock import installs, run, stand_creates

ONE = f"{FOUNDER}-0"  # every request below is this one requester's
SAME_REQUESTER = {"requesting_principal": ONE, "founder": ONE}


def fails_its_bootstrap(call):
    if (
        call.method == "run"
        and call.args[0] == "setup_step"
        and '"infrastructure"' in call.args[1]
    ):
        return "the file registry did not answer"
    return None


def refused(sim, message):
    return [m for m in sim.refused if message in m]


# -- known before a canister exists -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "realm, message",
    [
        ({"name": ""}, "the realm has no name"),
        ({"name": "   "}, "the realm has no name"),
        ({"name": "N" * 129}, "the realm's name is 129 characters; at most 128"),
        (
            {"name": "Quiet Cove", "manifesto": ["not", "text"]},
            "realm.manifesto is not text",
        ),
        (
            {"name": "Quiet Cove", "welcome_message": 7},
            "realm.welcome_message is not text",
        ),
        (
            {"name": "Quiet Cove", "manifesto": "m" * 8200},
            "the deployment's manifest is",
        ),
    ],
)
def test_what_would_fail_after_the_stand_is_refused_before_one_exists(
    installer, realm, message
):
    sim = simulate(installer, realms=1, realm_fields=realm)

    assert refused(sim, message), sim.refused
    assert refused(sim, "nothing was built")
    assert list(installer.DeploymentJob.instances()) == []
    assert stand_creates(sim) == [] and sim.settlements == {}


@pytest.mark.parametrize(
    "fields, message",
    [
        ({"branding": "x"}, "branding is not an object"),
        ({"branding": {"namespace": 5, "files": {}}}, "branding.namespace is not text"),
        (
            {"branding": {"file_registry_canister_id": ["a"]}},
            "branding.file_registry_canister_id is not text",
        ),
        (
            {"branding": {"namespace": "n", "files": {"/custom/logo.png": 7}}},
            "branding.files is not an object of texts",
        ),
        (
            {"branding": {"namespace": "n", "files": "logo.png"}},
            "branding.files is not an object of texts",
        ),
        ({"federation": "x"}, "federation is not an object"),
        ({"federation": {"slug": 5}}, "federation.slug is not text"),
        (
            {"federation": {"slug": "cove", "portal_url": 5}},
            "federation.portal_url is not text",
        ),
        ({"realm_registry_canister_id": 1}, "realm_registry_canister_id is not text"),
        ({"marketplace_canister_id": 1}, "marketplace_canister_id is not text"),
        ({"infra": "x"}, "infra is not an object"),
        (
            {"infra": {"marketplace_canister_id": 1}},
            "infra.marketplace_canister_id is not text",
        ),
        ({"network": 5}, "network is not text"),
    ],
)
def test_a_field_read_after_the_build_is_checked_before_a_canister_exists(
    installer, fields, message
):
    sim = simulate(installer, realms=1, manifest_fields=fields)

    assert refused(sim, f"{message}: nothing was built"), sim.refused
    assert list(installer.DeploymentJob.instances()) == []
    assert stand_creates(sim) == [] and sim.settlements == {}


def test_every_gos_needs_a_name_the_registry_lists_it_under(installer):
    sim = simulate(
        installer,
        realms=1,
        realm_fields={"name": ""},
        manifest_fields={"gos": {"implementation": "monad-gos"}},
    )

    assert refused(sim, "the realm has no name"), sim.refused
    assert stand_creates(sim) == []


@pytest.mark.parametrize(
    "fields",
    [
        {"branding": "x"},
        {"branding": {"namespace": "n", "files": "logo.png"}},
        {"federation": "x"},
        {"federation": {"slug": 5}},
    ],
)
def test_a_job_stored_before_its_manifest_was_checked_completes_without_the_optional_steps(
    installer, monkeypatch, fields
):
    monkeypatch.setattr(installer, "problem_before_build", lambda *_args: "")
    sim = simulate(installer, realms=1, manifest_fields=fields)

    (job,) = installer.DeploymentJob.instances()
    assert job.status == "completed", job.error
    assert sim.settlements[job.name] == ["succeeded"]
    assert not [c for c in sim.calls if c.method == "claim_slug"]


def test_a_realm_named_by_the_manifests_name_alone_is_named_and_listed_by_it(
    installer,
):
    sim = simulate(
        installer, realms=1, manifest_fields={"realm": {}, "name": "Quiet Cove"}
    )

    (job,) = installer.DeploymentJob.instances()
    assert job.status == "completed", job.error
    named = [
        json.loads(c.args[1])
        for c in sim.calls
        if c.method == "run"
        and c.args[0] == "setup_step"
        and '"step": "realm"' in c.args[1]
    ]
    assert [n["name"] for n in named] == ["Quiet Cove"]
    (registered,) = [c for c in sim.calls if c.method == "register_realm"]
    assert registered.args[0] == "Quiet Cove"


@pytest.mark.parametrize(
    "realm", [{"display_name": "Quiet Cove", "name": ""}, {"name": "Quiet Cove"}]
)
def test_a_named_realm_is_deployed(installer, realm):
    sim = simulate(installer, realms=1, realm_fields=realm)

    (job,) = installer.DeploymentJob.instances()
    assert job.status == "completed" and sim.refused == []


def test_the_manifests_top_level_name_names_the_realm(installer):
    sim = simulate(
        installer,
        realms=1,
        realm_fields={"name": ""},
        manifest_fields={"name": "Quiet Cove"},
    )

    (job,) = installer.DeploymentJob.instances()
    assert job.status == "completed"
    named = [
        json.loads(c.args[1])
        for c in sim.calls
        if c.method == "run"
        and c.args[0] == "setup_step"
        and '"step": "realm"' in c.args[1]
    ]
    assert named and named[0]["name"] == "Quiet Cove"


# -- read again right before stand_create -------------------------------------------------------------------------------


def test_a_job_cancelled_during_its_first_pass_builds_nothing(installer):
    sim = run(installer, kick_passes=False, run_s=60)
    (job,) = installer.DeploymentJob.instances()
    assert stand_creates(sim) == []

    def cancel():  # while the pass waits for the conductor's answer, after it read the job
        sim.caller_id = "registry-principal"
        installer.cancel_deployment(job.name)

    installer._schedule_provision_kick = installer._real_schedule_provision_kick
    installer._schedule_provision_kick(job.name, 0)
    sim.at(sim.t + 1, cancel)
    sim.run_until(sim.t + 900)

    assert installer.DeploymentJob["name", job.name].status == "cancelled"
    assert stand_creates(sim) == [] and sim.stands == {}
    assert [
        c.method for c in sim.calls if c.method == "orchestra_get"
    ]  # the pass had started


# -- one in progress, and a wait after a few failures -------------------------------------------------------------------


def test_a_requester_has_one_deployment_in_progress_at_a_time(installer):
    sim = simulate(installer, realms=2, request_gap_s=3, manifest_fields=SAME_REQUESTER)

    assert refused(
        sim, "you have 1 deployment in progress; wait until it finishes, then try again"
    )
    assert len(list(installer.DeploymentJob.instances())) == 1


def test_the_next_deployment_starts_once_the_first_has_finished(installer):
    sim = simulate(
        installer,
        realms=2,
        request_gap_s=400,
        run_s=1200,
        manifest_fields=SAME_REQUESTER,
    )

    assert sim.refused == []
    assert [j.status for j in installer.DeploymentJob.instances()] == [
        "completed",
        "completed",
    ]


def test_after_three_failures_in_a_day_a_new_deployment_waits_but_a_retry_does_not(
    installer,
):
    sim = simulate(
        installer,
        realms=4,
        request_gap_s=400,
        run_s=2000,
        manifest_fields=SAME_REQUESTER,
        realm_refuses=fails_its_bootstrap,
    )

    jobs = list(installer.DeploymentJob.instances())
    assert [j.status for j in jobs] == ["failed"] * 3
    (message,) = refused(sim, "3 of your deployments failed in the last day")
    assert (
        "retry one of them from your dashboard, or start a new one in about" in message
    )

    sim.realm_refuses = None
    sim.caller_id = ONE
    sim.run(installer.retry_deployment(jobs[0].name))
    sim.run_until(sim.t + 600)
    assert installer.DeploymentJob["name", jobs[0].name].status == "completed"


def test_the_wait_ends_a_day_after_the_failures(installer):
    sim = simulate(
        installer,
        realms=3,
        request_gap_s=400,
        run_s=1300,
        manifest_fields=SAME_REQUESTER,
        realm_refuses=fails_its_bootstrap,
    )
    sim.realm_refuses = None
    sim.t += 86_400

    from installer_sim import _request_deployment

    sim.run(_request_deployment(installer, 3, {}, SAME_REQUESTER))
    sim.run_until(sim.t + 600)
    assert sim.refused == []
    assert sorted(j.status for j in installer.DeploymentJob.instances()) == [
        "completed",
        "failed",
        "failed",
        "failed",
    ]


def test_the_limits_are_configurable_and_zero_turns_them_off(installer):
    def no_limits(sim):
        installer.apply_installer_config(
            {"max_jobs_in_progress": 0, "max_failed_jobs_per_day": 0}
        )

    sim = simulate(
        installer,
        realms=2,
        request_gap_s=3,
        manifest_fields=SAME_REQUESTER,
        before=no_limits,
    )

    assert sim.refused == []
    assert len(list(installer.DeploymentJob.instances())) == 2
    with pytest.raises(ValueError):
        installer.apply_installer_config({"max_jobs_in_progress": -1})
    assert installer.installer_config_payload()["max_failed_jobs_per_day"] == 0


def test_a_controller_is_not_limited(installer):
    def controller_requester(sim):
        sim.is_controller = lambda principal: str(principal) == ONE

    sim = simulate(
        installer,
        realms=2,
        request_gap_s=3,
        manifest_fields=SAME_REQUESTER,
        before=controller_requester,
    )

    assert sim.refused == []
    assert len(list(installer.DeploymentJob.instances())) == 2


def test_a_retry_waits_while_another_deployment_of_its_requester_is_in_progress(
    installer,
):
    sim = simulate(
        installer,
        realms=1,
        manifest_fields=SAME_REQUESTER,
        realm_refuses=fails_its_bootstrap,
    )
    (failed,) = installer.DeploymentJob.instances()
    sim.realm_refuses = None
    from installer_sim import _request_deployment

    sim.run(
        _request_deployment(installer, 1, {}, SAME_REQUESTER)
    )  # a new one, now in progress
    sim.run_until(sim.t + 5)
    sim.caller_id = ONE
    reply = {}

    def retry():
        reply["value"] = yield from installer.retry_deployment(failed.name)

    sim.run(retry())
    sim.run_until(sim.t + 1)
    assert "in progress" in json.dumps(reply["value"])
    assert installer.DeploymentJob["name", failed.name].status == "failed"


# -- a retry keeps its stand --------------------------------------------------------------------------------------------


def test_a_retry_goes_on_with_the_stand_its_job_already_has(installer):
    sim = simulate(installer, realms=1, realm_refuses=fails_its_bootstrap)
    (job,) = installer.DeploymentJob.instances()
    assert job.status == "failed" and len(sim.stands) == 1
    stand = next(iter(sim.stands))

    sim.realm_refuses = None
    sim.caller_id = job.caller_principal
    before = len(sim.calls)
    sim.run(installer.retry_deployment(job.name))
    sim.run_until(sim.t + 600)

    assert installer.DeploymentJob["name", job.name].status == "completed"
    assert list(sim.stands) == [stand]
    assert {
        json.loads(c.args[0])["name"]
        for c in sim.calls[before:]
        if c.method == "stand_create"
    } <= {stand}
    assert installs(sim, before) == []  # this order has no packages


# -- deleting a failed job gives no turn back; requests sent together; an upgraded installer ----------------------------


def test_deleting_failed_jobs_gives_no_turn_back_and_leaves_their_stands_for_an_operator(
    installer,
):
    sim = simulate(
        installer,
        realms=3,
        request_gap_s=400,
        run_s=1300,
        manifest_fields=SAME_REQUESTER,
        realm_refuses=fails_its_bootstrap,
    )
    jobs = list(installer.DeploymentJob.instances())
    stands = sorted(sim.stands)
    sim.caller_id = ONE
    for job in jobs:
        assert "Ok" in installer.delete_deployment_job(job.name)
    assert list(installer.DeploymentJob.instances()) == []

    from installer_sim import REGISTRY_ID, _request_deployment

    sim.realm_refuses = None
    sim.caller_id = REGISTRY_ID  # a new request comes through the registry
    sim.run(_request_deployment(installer, 3, {}, SAME_REQUESTER))
    sim.run_until(sim.t + 600)
    assert refused(sim, "3 of your deployments failed in the last day")
    assert list(installer.DeploymentJob.instances()) == []

    assert "controller only" in json.loads(installer.list_abandoned_stands())["error"]
    sim.is_controller = lambda _principal: True
    listed = json.loads(installer.list_abandoned_stands())["stands"]
    assert sorted(s["stand"] for s in listed) == stands
    assert {s["job"] for s in listed} == {
        installer.public_job_label(j) for j in [job.name for job in jobs]
    }
    assert all(
        s["requester"] == ONE
        and s["status"] == "failed"
        and s["failed_at"]
        and s["deleted_at"]
        for s in listed
    )


def test_the_stand_a_failed_job_built_is_listed_for_an_operator_until_a_retry_completes(
    installer,
):
    def fail_the_second_before_its_stand():
        (second,) = [
            j
            for j in installer.DeploymentJob.instances()
            if j.caller_principal == f"{FOUNDER}-1"
        ]
        installer._fail_job(second, "the conductor did not answer")

    sim = simulate(
        installer,
        realms=2,
        realm_refuses=fails_its_bootstrap,
        setup=lambda sim: sim.at(4, fail_the_second_before_its_stand),
    )
    first, second = sorted(
        installer.DeploymentJob.instances(), key=lambda j: j.caller_principal
    )
    assert (first.status, second.status) == ("failed", "failed")
    assert len(sim.stands) == 1  # the second failed before it had one
    sim.is_controller = lambda _principal: True

    (listed,) = json.loads(installer.list_abandoned_stands())["stands"]
    assert listed["stand"] == next(iter(sim.stands))
    assert listed["job"] == installer.public_job_label(first.name)
    assert (listed["requester"], listed["status"]) == (ONE, "failed")
    assert listed["backend_canister_id"] == first.backend_canister_id
    assert listed["failed_at"] and listed["deleted_at"] == 0

    sim.is_controller = lambda _principal: False
    sim.realm_refuses = None
    sim.caller_id = ONE
    sim.run(installer.retry_deployment(first.name))
    sim.run_until(sim.t + 600)
    assert installer.DeploymentJob["name", first.name].status == "completed"
    sim.is_controller = lambda _principal: True
    assert json.loads(installer.list_abandoned_stands())["stands"] == []


def test_requests_sent_together_still_get_one_deployment_in_progress(installer):
    sim = simulate(installer, realms=2, request_gap_s=0, manifest_fields=SAME_REQUESTER)

    assert refused(sim, "you have 1 deployment in progress")
    assert len(list(installer.DeploymentJob.instances())) == 1


def test_an_installer_configured_before_the_limits_existed_has_them_at_their_defaults(
    installer,
):
    from ic_python_db import Database

    cfg = installer._config()
    cfg.casals_section = "Deployments"  # the row as the sheet's configure call left it
    storage = Database.get_instance()._db_storage.data
    (key,) = [k for k, v in storage.items() if '"max_jobs_in_progress"' in str(v)]
    row = json.loads(storage[key])
    del (
        row["max_jobs_in_progress"],
        row["max_failed_jobs_per_day"],
    )  # stored before the fields existed
    storage[key] = json.dumps(row)
    Database.get_instance().clear_registry()

    payload = installer.installer_config_payload()
    assert (payload["max_jobs_in_progress"], payload["max_failed_jobs_per_day"]) == (
        1,
        3,
    )


# -- a retry holds its turn while the registry takes the credits again --------------------------------------------------


def _two_failed_jobs(installer):
    sim = simulate(
        installer,
        realms=2,
        request_gap_s=400,
        run_s=900,
        manifest_fields=SAME_REQUESTER,
        realm_refuses=fails_its_bootstrap,
    )
    sim.realm_refuses = None
    sim.caller_id = ONE
    first, second = sorted(
        installer.DeploymentJob.instances(), key=lambda j: j.created_at
    )
    return sim, first, second


def _started(installer, job):
    """A retry, run up to its call to the registry: (generator, the call)."""
    run_ = installer.retry_deployment(job.name)
    return run_, run_.send(None)


def _finish(sim, run_, call):
    try:
        run_.send(sim._answer(call))
    except StopIteration as done:
        return done.value
    raise AssertionError("the retry asked something more")


def test_two_retries_at_once_take_the_credits_once_and_hold_nothing_for_the_refused_one(
    installer,
):
    from realm_registry_backend.core.models import DeploymentCreditHold

    sim, first, second = _two_failed_jobs(installer)
    run_a, call_a = _started(installer, first)
    assert installer.DeploymentJob["name", first.name].status == "retrying"

    reply_b = installer.retry_deployment(second.name)
    with pytest.raises(StopIteration) as refused_b:
        reply_b.send(None)  # refused before the registry is asked
    assert "in progress" in json.dumps(refused_b.value.value)

    reply_a = _finish(sim, run_a, call_a)
    assert "Ok" in reply_a
    assert [c.method for c in sim.calls if c.method == "deployment_retried"] == [
        "deployment_retried"
    ]
    assert DeploymentCreditHold[first.name].status == "held"
    assert (
        DeploymentCreditHold[second.name].status == "released"
    )  # its credits stay given back
    assert installer.DeploymentJob["name", second.name].status == "failed"


def test_a_job_is_not_deleted_while_its_retry_waits_for_the_registry(installer):
    from realm_registry_backend.core.models import DeploymentCreditHold

    sim, first, _second = _two_failed_jobs(installer)
    run_, call = _started(installer, first)

    reply = installer.delete_deployment_job(first.name)
    assert "cannot delete job with status 'retrying'" in json.dumps(reply)

    assert "Ok" in _finish(sim, run_, call)
    job = installer.DeploymentJob["name", first.name]
    assert (
        job.status == "provisioning"
        and DeploymentCreditHold[first.name].status == "held"
    )


def test_a_job_is_not_retried_twice_at_once(installer):
    sim, first, _second = _two_failed_jobs(installer)
    _run, _call = _started(installer, first)

    again = installer.retry_deployment(first.name)
    with pytest.raises(StopIteration) as refused:
        again.send(None)
    assert "cannot retry job with status 'retrying'" in json.dumps(refused.value.value)


def test_a_retry_the_registry_refuses_leaves_the_job_failed(installer):
    from realm_registry_backend.core.models import UserCredits

    sim, first, _second = _two_failed_jobs(installer)
    UserCredits["principal_id", f"{FOUNDER}-0"].balance = 0
    run_, call = _started(installer, first)

    reply = _finish(sim, run_, call)

    assert "Insufficient credits" in json.dumps(reply)
    assert installer.DeploymentJob["name", first.name].status == "failed"


def test_a_retry_an_upgrade_interrupts_is_failed_again_and_its_credits_given_back(
    installer,
):
    from realm_registry_backend.core.models import DeploymentCreditHold

    sim, first, _second = _two_failed_jobs(installer)
    run_, call = _started(installer, first)
    sim._answer(
        call
    )  # the registry took the credits again; then the installer was upgraded, the answer lost
    assert DeploymentCreditHold[first.name].status == "held"

    installer._end_interrupted_retries()
    sim.run_until(sim.t + 60)

    assert installer.DeploymentJob["name", first.name].status == "failed"
    assert DeploymentCreditHold[first.name].status == "released"


def test_a_retry_whose_answer_is_lost_after_the_registry_took_the_credits_gives_them_back(
    installer,
):
    from realm_registry_backend.core.models import DeploymentCreditHold, UserCredits

    sim, first, _second = _two_failed_jobs(installer)
    before = UserCredits["principal_id", f"{FOUNDER}-0"].balance
    run_, call = _started(installer, first)
    sim._answer(call)  # the registry took the credits again ...
    assert DeploymentCreditHold[first.name].status == "held"
    with pytest.raises(StopIteration) as done:
        run_.send(
            {"Err": "IC0504: the reply was lost"}
        )  # ... and its answer never came
    assert "the registry did not answer the retry" in json.dumps(done.value.value)

    sim.run_until(sim.t + 60)
    job = installer.DeploymentJob["name", first.name]
    assert job.status == "failed" and int(job.settlement_notified) == 1
    assert DeploymentCreditHold[first.name].status == "released"
    assert UserCredits["principal_id", f"{FOUNDER}-0"].balance == before


def test_a_retry_whose_answer_is_lost_before_the_registry_took_anything_settles_without_harm(
    installer,
):
    from realm_registry_backend.core.models import DeploymentCreditHold, UserCredits

    sim, first, _second = _two_failed_jobs(installer)
    before = UserCredits["principal_id", f"{FOUNDER}-0"].balance
    run_, _call = _started(installer, first)  # the call never reached the registry
    with pytest.raises(StopIteration):
        run_.send({"Err": "IC0503: the registry is stopped"})

    sim.run_until(sim.t + 60)
    job = installer.DeploymentJob["name", first.name]
    assert job.status == "failed"
    assert (
        int(job.settlement_notified) == 1 and int(job.settlement_attempts) == 0
    )  # the release was accepted at once
    assert DeploymentCreditHold[first.name].status == "released"
    assert UserCredits["principal_id", f"{FOUNDER}-0"].balance == before


def test_a_retry_the_registry_refuses_settles_nothing(installer):
    from realm_registry_backend.core.models import UserCredits

    sim, first, _second = _two_failed_jobs(installer)
    UserCredits["principal_id", f"{FOUNDER}-0"].balance = 0
    settled = len([c for c in sim.calls if c.method == "deployment_failed"])
    run_, call = _started(installer, first)
    _finish(sim, run_, call)
    sim.run_until(sim.t + 60)

    assert installer.DeploymentJob["name", first.name].status == "failed"
    assert len([c for c in sim.calls if c.method == "deployment_failed"]) == settled
