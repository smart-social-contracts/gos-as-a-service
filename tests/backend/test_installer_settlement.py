"""A deployment is charged exactly once, whatever happens to it on the way (gos-as-a-service#109).

The installer settles a job's credit hold with the registry when the job ends:
release on failure, capture on success. Three defects let a realm that failed
and was then retried complete for free: the success settlement was dropped once
any settlement had been sent, the registry refused to capture a released hold,
and the installer marked a settlement done whatever the registry answered.

These run the installer on the simulated IC against the real registry credit
logic: a realm is requested (credits held), fails or not, is retried, and the
test reads where its credits ended up.
"""

import json

import pytest

import installer_sim
from installer_sim import DEPLOYMENT_COST, FOUNDER, STARTING_CREDITS, simulate
from realm_registry_backend.api import credits
from realm_registry_backend.core import env_config, models

OWNER = f"{FOUNDER}-0"
# "retrying" while the registry takes the credits again (retry_deployment).
PATH_AFTER_RETRY = ["provisioning", "failed", "retrying", "provisioning", "extensions", "registering", "completed"]


def the_job(installer):
    (job,) = installer.DeploymentJob.instances()
    return job


def statuses(sim, job_id):
    return [status for _time, status in sim.history[job_id]]


def balance(principal=OWNER):
    return models.UserCredits[principal].balance


def retry_as(installer, sim, caller, results):
    """``caller`` presses Retry; the call's answer is appended to ``results``."""

    def act():
        def call():
            results.append((yield from installer.retry_deployment(the_job(installer).name)))

        sim.caller_id = caller
        sim.run(call())  # runs up to its first inter-canister call, where the caller is read
        sim.caller_id = installer_sim.REGISTRY_ID

    return act


def retry_as_owner(installer, sim, results):
    return retry_as(installer, sim, OWNER, results)


def fail(installer, reason="the stand did not build"):
    return lambda: installer._fail_job(the_job(installer), reason)


def test_a_deployment_that_succeeds_is_charged_once(installer):
    sim = simulate(installer, realms=1)

    job = the_job(installer)
    assert job.status == "completed"
    assert sim.settlements[job.name] == ["succeeded"]
    assert models.DeploymentCreditHold[job.name].status == "captured"
    assert balance() == STARTING_CREDITS - DEPLOYMENT_COST
    assert models.UserCredits[OWNER].total_spent == DEPLOYMENT_COST


def test_a_failed_deployment_is_refunded_and_says_so_in_the_history(installer):
    sim = simulate(installer, realms=1, setup=lambda sim: sim.at(5, fail(installer)))

    job = the_job(installer)
    assert job.status == "failed"
    assert sim.settlements[job.name] == ["failed"]
    assert models.DeploymentCreditHold[job.name].status == "released"
    assert balance() == STARTING_CREDITS
    kinds = [tx.transaction_type for tx in models.CreditTransaction.instances() if tx.principal_id == OWNER]
    assert sorted(kinds) == ["hold", "release", "topup"]


def test_a_retry_that_succeeds_is_charged_once(installer):
    results = []

    def failure_then_retry(sim):
        sim.at(5, fail(installer))
        sim.at(200, retry_as_owner(installer, sim, results))

    sim = simulate(installer, realms=1, setup=failure_then_retry)

    job = the_job(installer)
    assert "Ok" in results[0]
    assert statuses(sim, job.name) == PATH_AFTER_RETRY
    assert sim.settlements[job.name] == ["failed", "retried", "succeeded"]
    assert models.DeploymentCreditHold[job.name].status == "captured"
    assert balance() == STARTING_CREDITS - DEPLOYMENT_COST
    assert models.UserCredits[OWNER].total_spent == DEPLOYMENT_COST


def test_a_retry_that_fails_again_is_refunded_again(installer):
    def two_failures(sim):
        sim.at(5, fail(installer))
        sim.at(200, retry_as_owner(installer, sim, []))
        sim.at(205, fail(installer, "failed again"))

    sim = simulate(installer, realms=1, setup=two_failures)

    job = the_job(installer)
    assert job.status == "failed"
    assert sim.settlements[job.name] == ["failed", "retried", "failed"]
    assert models.DeploymentCreditHold[job.name].status == "released"
    assert balance() == STARTING_CREDITS


def test_a_retry_the_owner_cannot_pay_for_is_refused(installer):
    results = []

    def broke_before_retry(sim):
        sim.at(5, fail(installer))
        sim.at(100, lambda: credits.deduct_user_credits(OWNER, STARTING_CREDITS))
        sim.at(200, retry_as_owner(installer, sim, results))

    sim = simulate(installer, realms=1, setup=broke_before_retry)

    job = the_job(installer)
    assert "Insufficient credits" in results[0]["Err"]["message"]
    assert job.status == "failed"
    assert sim.settlements[job.name] == ["failed", "retried (refused)"]
    assert models.DeploymentCreditHold[job.name].status == "released"


@pytest.mark.usefixtures("registry_test_build")  # a test-build test (AGENTS.md, "Build variants")
def test_a_job_the_registry_never_held_retries_without_a_charge(installer):
    """A registry in can_test_mode holds nothing: there is no hold to take again, and nothing to refuse."""
    results = []

    def no_hold(sim):
        sim.at(1, lambda: env_config.apply_env_config({"can_test_mode": True}))
        sim.at(1, lambda: models.DeploymentCreditHold[the_job(installer).name].delete())
        sim.at(5, fail(installer))
        sim.at(200, retry_as_owner(installer, sim, results))

    simulate(installer, realms=1, setup=no_hold)

    assert "Ok" in results[0]
    assert the_job(installer).status == "completed"


def test_a_settlement_the_registry_refuses_is_tried_again(installer):
    """The hold is missing when the failure is settled (the registry creates it a moment late)."""

    def hold_arrives_late(sim):
        sim.at(1, lambda: models.DeploymentCreditHold[the_job(installer).name].delete())
        sim.at(5, fail(installer))
        sim.at(100, lambda: credits.create_deployment_hold(OWNER, the_job(installer).name, DEPLOYMENT_COST))

    sim = simulate(installer, realms=1, setup=hold_arrives_late)

    job = the_job(installer)
    assert sim.settlements[job.name] == ["failed (refused)", "failed (refused)", "failed"]
    assert int(job.settlement_notified) == 1
    assert models.DeploymentCreditHold[job.name].status == "released"


def test_a_registry_that_does_not_answer_is_tried_again_then_left(installer):
    def registry_down(sim):
        sim.at(4, lambda: setattr(sim, "registry_down", True))
        sim.at(5, fail(installer))

    sim = simulate(installer, realms=1, setup=registry_down, run_s=5000)

    job = the_job(installer)
    assert int(job.settlement_attempts) == installer._SETTLEMENT_MAX_ATTEMPTS
    assert int(job.settlement_notified) == 0
    assert sim.settlements == {}


def test_a_settlement_being_tried_again_survives_an_upgrade(installer):
    def upgrade_while_registry_is_down(sim):
        def upgrade():
            sim._events.clear()  # an upgrade drops the canister's timers
            sim.registry_down = False
            installer._resume_pending_settlements()

        sim.at(4, lambda: setattr(sim, "registry_down", True))
        sim.at(5, fail(installer))
        sim.at(10, upgrade)

    sim = simulate(installer, realms=1, setup=upgrade_while_registry_is_down)

    job = the_job(installer)
    assert sim.settlements[job.name] == ["failed"]
    assert int(job.settlement_notified) == 1
    assert models.DeploymentCreditHold[job.name].status == "released"


def test_a_retry_waits_for_the_failure_to_be_settled(installer):
    """Taking the hold again before the refund arrived would let the refund release the retry's hold."""
    results = []

    def retry_too_early(sim):
        sim.at(4, lambda: setattr(sim, "registry_down", True))
        sim.at(5, fail(installer))
        sim.at(20, retry_as_owner(installer, sim, results))

    simulate(installer, realms=1, setup=retry_too_early, run_s=30)

    assert "still being settled" in results[0]["Err"]["message"]
    assert the_job(installer).status == "failed"


def test_only_the_owner_or_a_controller_retries(installer):
    results = []

    def stranger_retries(sim):
        sim.at(5, fail(installer))
        sim.at(20, retry_as(installer, sim, "someone-else", results))

    simulate(installer, realms=1, setup=stranger_retries, run_s=30)

    assert "unauthorized" in results[0]["Err"]["message"]
    assert the_job(installer).status == "failed"


def test_a_retry_that_comes_before_the_failure_is_settled_waits_and_the_realm_is_charged_once(installer):
    """The order: the job fails, the owner's retry arrives before the failure's settlement has run, then the refund."""
    early, later = [], []

    def retry_before_the_refund(sim):
        sim.at(5, fail(installer))
        sim.at(5, retry_as_owner(installer, sim, early))  # after the failure, before its settlement's timer
        sim.at(200, retry_as_owner(installer, sim, later))

    sim = simulate(installer, realms=1, setup=retry_before_the_refund)

    job = the_job(installer)
    assert "still being settled" in early[0]["Err"]["message"]
    assert "Ok" in later[0]
    assert job.status == "completed"
    assert sim.settlements[job.name] == ["failed", "retried", "succeeded"]
    assert models.DeploymentCreditHold[job.name].status == "captured"
    assert balance() == STARTING_CREDITS - DEPLOYMENT_COST


def test_a_settlement_armed_for_an_earlier_run_changes_nothing_of_a_later_one(installer):
    results = []

    def late_refund_of_the_first_run(sim):
        sim.at(5, fail(installer))
        sim.at(200, retry_as_owner(installer, sim, results))
        sim.at(201, lambda: installer.schedule_registry_settlement(the_job(installer).name, False, "late", run=0))

    sim = simulate(installer, realms=1, setup=late_refund_of_the_first_run)

    job = the_job(installer)
    assert "Ok" in results[0] and job.status == "completed"
    assert sim.settlements[job.name] == ["failed", "retried", "succeeded"]
    assert models.DeploymentCreditHold[job.name].status == "captured"
    assert balance() == STARTING_CREDITS - DEPLOYMENT_COST


def test_a_failure_armed_before_an_upgrade_is_settled_after_it(installer):
    def upgrade_before_the_settlement_ran(sim):
        def upgrade():
            sim._events.clear()  # an upgrade drops the canister's timers, this settlement's too
            installer._resume_pending_settlements()

        sim.at(5, fail(installer))
        sim.at(5, upgrade)

    sim = simulate(installer, realms=1, setup=upgrade_before_the_settlement_ran)

    job = the_job(installer)
    assert sim.settlements[job.name] == ["failed"]
    assert models.DeploymentCreditHold[job.name].status == "released"
    assert balance() == STARTING_CREDITS


def test_a_failed_job_is_not_deleted_before_its_credits_are_given_back(installer):
    results = {}

    def delete_while_the_registry_is_down(sim):
        def delete(key):
            def act():
                sim.caller_id = OWNER
                results[key] = installer.delete_deployment_job(the_job(installer).name)
                sim.caller_id = installer_sim.REGISTRY_ID

            return act

        sim.at(4, lambda: setattr(sim, "registry_down", True))
        sim.at(5, fail(installer))
        sim.at(20, delete("early"))
        sim.at(30, lambda: setattr(sim, "registry_down", False))
        sim.at(200, delete("later"))

    sim = simulate(installer, realms=1, setup=delete_while_the_registry_is_down)

    assert "still being settled" in results["early"]["Err"]["message"]
    assert "Ok" in results["later"]
    assert balance() == STARTING_CREDITS


def test_a_job_whose_settlement_was_given_up_is_still_retried_and_charged_once(installer):
    """Not stuck for good: once the installer has given the settlement up the job is no longer pending, so its owner may
    retry it. The registry still holds the credits, and the retry is charged with them."""
    results = []

    def registry_down_until_it_gives_up(sim):
        sim.at(4, lambda: setattr(sim, "registry_down", True))
        sim.at(5, fail(installer))
        sim.at(2500, lambda: setattr(sim, "registry_down", False))
        sim.at(2600, retry_as_owner(installer, sim, results))

    sim = simulate(installer, realms=1, setup=registry_down_until_it_gives_up, run_s=3500)

    job = the_job(installer)
    assert "Ok" in results[0] and job.status == "completed"
    assert sim.settlements[job.name] == ["retried", "succeeded"]  # the refund never reached the registry
    assert models.DeploymentCreditHold[job.name].status == "captured"
    assert balance() == STARTING_CREDITS - DEPLOYMENT_COST


def launched_during(installer, operation):
    """The realm's founder launches it while the installer runs ``operation``: from then on it takes no setup step."""

    def refuse(call):
        if call.args[0] == operation:
            installer.ic.realm_status = "alpha"
        elif call.args[0] == "setup_step" and installer.ic.realm_status != "setup":
            return "the realm has launched: configuration is governed now"

    return refuse


def test_a_job_that_ends_because_its_realm_has_launched_is_charged_once(installer):
    results = []
    sim = simulate(installer, realms=1, realm_refuses=launched_during(installer, "frontend_pin"),
                   setup=lambda sim: sim.at(600, retry_as_owner(installer, sim, results)))

    job = the_job(installer)
    assert job.status == "failed" and "the realm has launched" in job.error
    assert sim.settlements[job.name] == ["succeeded", "retried (refused)"]
    assert "already captured" in results[0]["Err"]["message"]
    assert int(job.settlement_notified) == 1
    assert balance() == STARTING_CREDITS - DEPLOYMENT_COST
    assert models.UserCredits[OWNER].total_spent == DEPLOYMENT_COST

    sim.is_controller, sim.caller_id = lambda _principal: True, OWNER
    assert json.loads(installer.list_abandoned_stands())["stands"] == []  # its stand is in use, deleted job or not
    assert "Ok" in installer.delete_deployment_job(job.name)
    assert json.loads(installer.list_abandoned_stands())["stands"] == []


def then_its_realm_answers(installer, *replies):
    """The job fails at its infrastructure, and from then on its realm answers the ``status`` reads with these."""

    def refuse(call):
        if call.args[0] == "setup_step" and '"infrastructure"' in call.args[1]:
            installer.ic.script["status"] = installer_sim.in_turn(*replies)
            return "no"

    return refuse


def test_a_lost_read_of_the_launched_realm_is_tried_again(installer):
    lost, launched = {"Err": "SYS_TRANSIENT: the queue is full"}, installer_sim.said(status="alpha")
    sim = simulate(installer, realms=1, realm_refuses=then_its_realm_answers(installer, lost, lost, launched))

    assert sim.settlements[the_job(installer).name] == ["succeeded"]
    assert balance() == STARTING_CREDITS - DEPLOYMENT_COST


def test_a_realm_known_to_have_launched_is_not_asked_again_when_its_job_is_retried(installer):
    results = []

    def registry_down_until_it_gives_up(sim):
        sim.at(4, lambda: setattr(sim, "registry_down", True))
        sim.at(2500, lambda: setattr(sim, "registry_down", False))
        sim.at(2600, lambda: sim.script.update(status={"Err": "the canister is stopped"}))
        sim.at(2600, retry_as_owner(installer, sim, results))

    sim = simulate(installer, realms=1, realm_refuses=launched_during(installer, "frontend_pin"),
                   setup=registry_down_until_it_gives_up, run_s=3500)

    job = the_job(installer)
    assert "Ok" in results[0] and job.status == "failed"
    assert sim.settlements[job.name] == ["retried", "succeeded"]
    assert balance() == STARTING_CREDITS - DEPLOYMENT_COST


@pytest.mark.parametrize("stages, settled, left", [
    (["alpha", "setup"], "succeeded", STARTING_CREDITS - DEPLOYMENT_COST),
    (["setup", "alpha"], "failed", STARTING_CREDITS),
])
def test_the_first_try_to_settle_a_failure_decides_whether_its_realm_had_launched(installer, stages, settled, left):
    def registry_down_once(sim):
        def down(call):
            del sim.script[call.method]
            return {"Err": "down"}

        sim.script.update(deployment_failed=down, deployment_succeeded=down)

    answers = [installer_sim.said(status=stage) for stage in stages]
    sim = simulate(installer, realms=1, before=registry_down_once,
                   realm_refuses=then_its_realm_answers(installer, *answers))

    job = the_job(installer)
    assert int(job.settlement_attempts) == 1
    assert sim.settlements[job.name] == [settled]
    assert balance() == left


@pytest.mark.parametrize("answer", [
    installer_sim.said(status="setup"), installer_sim.said(status=""), installer_sim.said(ok=False, status="alpha"),
    {"Err": "IC0503: the canister trapped"},
])
def test_a_job_whose_realm_does_not_say_it_has_launched_is_refunded(installer, answer):
    sim = simulate(installer, realms=1, realm_refuses=then_its_realm_answers(installer, answer, answer, answer))

    job = the_job(installer)
    assert job.status == "failed" and job.stand_claim == "created"
    assert sim.settlements[job.name] == ["failed"]
    assert balance() == STARTING_CREDITS


def test_a_failed_job_that_did_not_build_the_realm_is_refunded_whatever_its_stage(installer):
    def fail_on_a_realm_it_did_not_build(sim):
        sim.at(5, lambda: setattr(the_job(installer), "stand_claim", ""))
        sim.at(5, lambda: setattr(the_job(installer), "backend_canister_id", "realm-of-before-backend"))
        sim.at(5, fail(installer))

    sim = simulate(installer, realms=1, setup=fail_on_a_realm_it_did_not_build,
                   before=lambda sim: setattr(sim, "realm_status", "alpha"))

    assert sim.settlements[the_job(installer).name] == ["failed"]
    assert balance() == STARTING_CREDITS


def named_the_founder(sim):
    """How many times each operation that gives somebody a right in the realm was asked of it, in order."""
    return [c.args[0] for c in sim.calls if c.args and (c.args[0] == "role_assign" or
                                                        c.args[0] == "setup_step" and '"founder"' in c.args[1])]


@pytest.mark.parametrize("fails_at", ["infrastructure", "frontend_pin", "realm", "register_realm"])
def test_a_job_that_fails_leaves_a_realm_without_a_founder_and_its_retry_names_them(installer, fails_at):
    results, trapped = [], {"Err": "IC0503: the canister trapped"}

    def fail_once(sim):
        if fails_at == "frontend_pin":  # the last step of the deploy task
            sim.script["list_permitted"] = sim.script["grant_permission"] = trapped
        elif fails_at == "register_realm":
            sim.script["register_realm"] = trapped
        else:
            sim.script["setup_step"] = lambda call: (
                installer_sim.refused("no") if f'"step": "{fails_at}"' in call.args[1] else installer_sim.said())

    def failed_and_refunded(sim):
        assert the_job(installer).status == "failed" and named_the_founder(sim) == []
        assert balance() == STARTING_CREDITS
        sim.script.clear()

    sim = simulate(installer, realms=1, before=fail_once, setup=lambda sim: (
        sim.at(600, lambda: failed_and_refunded(sim)), sim.at(601, retry_as_owner(installer, sim, results))))

    job = the_job(installer)
    assert "Ok" in results[0] and job.status == "completed"
    assert named_the_founder(sim) == ["setup_step", "role_assign"]
    assert sim.settlements[job.name] == ["failed", "retried", "succeeded"]
    assert balance() == STARTING_CREDITS - DEPLOYMENT_COST
