"""The registry's credit hold for a deployment: held, captured or released, and held again on a retry."""

from unittest import mock

import pytest
from ic_python_db import Database

import api.credits

from installer_sim import empty
from realm_registry_backend.api import credits
from realm_registry_backend.api.credits import (
    add_user_credits,
    capture_deployment_hold,
    create_deployment_hold,
    drop_provisional_hold,
    move_deployment_hold,
    record_unpaid_deployment,
    release_deployment_hold,
    retake_deployment_hold,
)
from realm_registry_backend.core.env_config import (
    apply_env_config,
    is_can_test_mode,
    settle_deployment_retried,
    settle_deployment_succeeded,
)
from realm_registry_backend.core.models import CreditTransaction, DeploymentCreditHold, UserCredits

OWNER = "owner-principal"
INSTALLER = "installer-principal"
JOB = "job-1"


@pytest.fixture(autouse=True)
def _clean_credits():
    empty(CreditTransaction, DeploymentCreditHold, UserCredits)
    apply_env_config({"installer_id": INSTALLER, "can_test_mode": False})
    add_user_credits(OWNER, 20)
    create_deployment_hold(OWNER, JOB, 5, "Realm deployment")
    yield
    apply_env_config({"can_test_mode": False})


def balance():
    return UserCredits[OWNER].balance


def kinds():
    return sorted(tx.transaction_type for tx in CreditTransaction.instances() if tx.principal_id == OWNER)


def test_releasing_a_hold_writes_its_transaction():
    assert release_deployment_hold(JOB, "Failed: boom")["success"]

    assert balance() == 20
    assert kinds() == ["hold", "release", "topup"]
    release = next(tx for tx in CreditTransaction.instances() if tx.transaction_type == "release")
    assert release.amount == 5
    assert JOB in release.description


def test_a_released_hold_is_taken_again_and_then_captured():
    release_deployment_hold(JOB)

    assert retake_deployment_hold(JOB)["success"]
    assert DeploymentCreditHold[JOB].status == "held"
    assert balance() == 15
    assert kinds() == ["hold", "hold", "release", "topup"]

    assert capture_deployment_hold(JOB)["success"]
    assert UserCredits[OWNER].total_spent == 5
    assert balance() == 15


def test_taking_a_held_hold_again_changes_nothing():
    out = retake_deployment_hold(JOB)

    assert out["success"] and out["idempotent"]
    assert balance() == 15
    assert kinds() == ["hold", "topup"]


def test_a_captured_hold_cannot_be_taken_again():
    capture_deployment_hold(JOB)

    out = retake_deployment_hold(JOB)

    assert out["success"] is False
    assert "captured" in out["error"]


def test_a_hold_is_not_taken_again_when_the_balance_is_short():
    release_deployment_hold(JOB)
    UserCredits[OWNER].balance = 4

    out = retake_deployment_hold(JOB)

    assert out["success"] is False
    assert "Insufficient credits" in out["error"]
    assert DeploymentCreditHold[JOB].status == "released"
    assert balance() == 4


def test_only_the_installer_reports_a_retry():
    release_deployment_hold(JOB)

    assert settle_deployment_retried(JOB, "someone-else")["success"] is False
    assert DeploymentCreditHold[JOB].status == "released"

    out = settle_deployment_retried(JOB, INSTALLER)
    assert out == {"success": True, "job_id": JOB, "settlement": "held"}
    assert DeploymentCreditHold[JOB].status == "held"


def test_a_retry_of_a_job_that_was_never_held_takes_a_new_hold_from_its_requester():
    before = balance()

    out = settle_deployment_retried("job-without-hold", INSTALLER, OWNER, 5)

    assert out == {"success": True, "job_id": "job-without-hold", "settlement": "held"}
    assert DeploymentCreditHold["job-without-hold"].status == "held"
    assert balance() == before - 5


def test_a_retry_of_a_job_that_was_never_held_is_refused_without_the_credits():
    out = settle_deployment_retried("job-without-hold", INSTALLER, "someone-with-nothing", 5)

    assert out["success"] is False and "no credits" in out["error"].lower()
    assert DeploymentCreditHold["job-without-hold"] is None


def test_a_retry_of_a_job_that_was_never_held_names_whom_to_charge():
    for requester in ("", "2vxsx-fae"):
        out = settle_deployment_retried("job-without-hold", INSTALLER, requester, 5)
        assert out["success"] is False and "no account to hold them from" in out["error"]


@pytest.mark.usefixtures("registry_test_build")  # can_test_mode exists in the test build only
def test_only_test_mode_retries_a_job_with_nothing_held():
    apply_env_config({"can_test_mode": True})
    try:
        out = settle_deployment_retried("job-without-hold", INSTALLER, OWNER, 5)
    finally:
        apply_env_config({"can_test_mode": False})

    assert out == {"success": True, "job_id": "job-without-hold", "settlement": "no_hold"}
    assert DeploymentCreditHold["job-without-hold"] is None


@pytest.mark.parametrize("setting", ["can_test_mode", "open_mode"])  # open_mode: its deprecated name
@pytest.mark.usefixtures("registry_test_build")
def test_test_mode_asks_for_no_hold_when_a_job_succeeds(setting):
    apply_env_config({setting: True})
    assert is_can_test_mode() is True
    out = settle_deployment_succeeded("job-without-hold", INSTALLER)
    assert out["success"] is True
    assert out["settlement"] == "skipped_can_test_mode"


@pytest.mark.usefixtures("registry_test_build")
def test_with_test_mode_off_the_test_build_asks_for_credits_as_the_production_build_does():
    out = settle_deployment_succeeded("job-without-hold", INSTALLER, "requester-principal", 5)
    assert out["settlement"] == "unpaid"
    assert DeploymentCreditHold["job_id", "job-without-hold"].status == "unpaid"
    assert credits.get_user_credits("user-no-credits")["credits"]["balance"] == 0
    assert create_deployment_hold("user-no-credits", "job-2", 5, "test")["success"] is False


def test_a_success_after_the_credits_were_given_back_is_charged_again_or_kept_unpaid():
    release_deployment_hold(JOB, "Failed: boom")

    out = settle_deployment_succeeded(JOB, INSTALLER, OWNER, 5)

    assert out == {"success": True, "job_id": JOB, "settlement": "captured"}
    assert DeploymentCreditHold[JOB].status == "captured"
    assert balance() == 15 and UserCredits[OWNER].total_spent == 5
    assert kinds() == ["hold", "hold", "release", "topup"]

    create_deployment_hold(OWNER, "job-2", 5, "Realm deployment")
    release_deployment_hold("job-2", "Failed: boom")
    UserCredits[OWNER].balance = 4  # the balance no longer covers it

    out = settle_deployment_succeeded("job-2", INSTALLER, OWNER, 5)

    assert out == {"success": True, "job_id": "job-2", "settlement": "unpaid"}
    assert DeploymentCreditHold["job-2"].status == "unpaid"
    assert balance() == 4


def test_a_success_that_can_be_neither_charged_nor_kept_is_an_error(monkeypatch):
    release_deployment_hold(JOB)
    for name in ("capture_deployment_hold", "record_unpaid_deployment"):
        monkeypatch.setattr(api.credits, name, lambda *_a: {"success": False, "error": "already released"})
    out = settle_deployment_succeeded(JOB, INSTALLER, OWNER, 5)
    assert out == {"success": False, "error": "already released"}


@pytest.mark.parametrize("call,error", [
    (lambda: create_deployment_hold(OWNER, "job-2", 0), "Invalid amount or job_id"),
    (lambda: create_deployment_hold(OWNER, "", 5), "Invalid amount or job_id"),
    (lambda: capture_deployment_hold(""), "job_id required"),
    (lambda: release_deployment_hold(""), "job_id required"),
    (lambda: retake_deployment_hold(""), "job_id required"),
    (lambda: move_deployment_hold("request_1", "job-2"), "No held credits under request_1"),
])
def test_a_hold_that_cannot_be_named_moves_no_credits(call, error):
    assert call() == {"success": False, "error": error}
    assert balance() == 15 and kinds() == ["hold", "topup"]


def test_settling_a_hold_twice_changes_nothing():
    again = create_deployment_hold(OWNER, JOB, 5)
    assert again["success"] and again["idempotent"] and balance() == 15
    capture_deployment_hold(JOB)
    again = capture_deployment_hold(JOB)
    assert again["success"] and again["idempotent"] and UserCredits[OWNER].total_spent == 5
    assert release_deployment_hold(JOB) == {"success": False, "error": "Hold already captured"}
    kept = record_unpaid_deployment(JOB, OWNER, 5, "no credits held")
    assert kept["success"] is False and kept["idempotent"] and kept["hold"]["status"] == "captured"
    assert drop_provisional_hold("request_1") == {"success": True, "idempotent": True}
    assert balance() == 15


@pytest.mark.parametrize("settle,left", [
    (capture_deployment_hold, (0, 5)), (release_deployment_hold, (5, 0)), (drop_provisional_hold, (5, 0)),
])
def test_a_hold_is_settled_for_an_account_whose_row_is_gone(settle, left):
    UserCredits[OWNER].delete()
    assert settle(JOB)["success"]
    assert (balance(), UserCredits[OWNER].total_spent) == left


@pytest.mark.parametrize("name,args", [
    ("get_user_credits", (OWNER,)), ("add_user_credits", (OWNER, 1)), ("deduct_user_credits", (OWNER, 1)),
    ("get_billing_status", ()), ("get_user_transactions", (OWNER,)), ("create_deployment_hold", (OWNER, "job-2", 5)),
    ("capture_deployment_hold", (JOB,)), ("release_deployment_hold", (JOB,)), ("retake_deployment_hold", (JOB,)),
    ("move_deployment_hold", (JOB, "job-2")), ("drop_provisional_hold", (JOB,)),
    ("record_unpaid_deployment", (JOB, OWNER, 5, "no credits held")),
])
def test_credits_that_cannot_be_read_are_an_error_and_do_not_trap(monkeypatch, name, args):
    monkeypatch.setattr(Database, "get_instance", mock.Mock(side_effect=RuntimeError("the store is gone")))
    monkeypatch.setattr(credits, "_history", None)
    result = getattr(credits, name)(*args)
    assert result["success"] is False and result["error"]
