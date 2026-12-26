"""Single-use registry vouchers: checksum in, plaintext never stored."""

import hashlib

import pytest
from ic_python_logging import clear_logs, get_logs

from installer_sim import empty
from realm_registry_backend.api.vouchers import (
    checksum_for_code,
    issue_voucher,
    redeem_voucher,
    redemptions_for,
)
from realm_registry_backend.core.models import UserCredits, Voucher

CALLER = "kpbof-gom7k-b4gsj-sfmka-fvbac-y72nv-sb7f2-b4v4e-4557j-erlzq-2qe"


@pytest.fixture(autouse=True)
def _clear():
    empty(Voucher, UserCredits)


def test_issue_and_redeem_once():
    code = "beta50"
    checksum = checksum_for_code(code)
    assert checksum == "sha256:" + hashlib.sha256(b"BETA50").hexdigest()

    denied = issue_voucher(checksum, 50, is_controller=False)
    assert denied["success"] is False

    issued = issue_voucher(checksum, 50, is_controller=True)
    assert issued["success"] is True
    assert Voucher[checksum].redeemer == ""

    again = issue_voucher(checksum, 50, is_controller=True)
    assert again["success"] is False

    first = redeem_voucher("  beta50  ", CALLER)
    assert first["success"] is True
    assert first["credits"] == 50
    assert first["balance"] == 50
    assert UserCredits[CALLER].balance == 50

    second = redeem_voucher("BETA50", "other-principal")
    assert second["success"] is False
    assert second["error"] == "already used"
    assert UserCredits[CALLER].balance == 50

    unknown = redeem_voucher("NOPE", CALLER)
    assert unknown["error"] == "invalid voucher code"

    history = redemptions_for(CALLER)
    assert history == [{"credits": 50, "redeemed_at": history[0]["redeemed_at"]}]
    assert "checksum" not in history[0]
    assert "BETA50" not in str(history)


def test_credits_bounds():
    checksum = checksum_for_code("ONE")
    assert issue_voucher(checksum, 0, is_controller=True)["success"] is False
    assert issue_voucher(checksum, 10001, is_controller=True)["success"] is False
    assert issue_voucher("not-a-hash", 10, is_controller=True)["success"] is False
    assert issue_voucher(checksum, 10000, is_controller=True)["success"] is True


def test_issuing_and_redeeming_log_the_voucher_row_not_its_checksum_or_redeemer():
    checksum = checksum_for_code("LOGGED7")
    clear_logs()

    issue_voucher(checksum, 25, is_controller=True)
    redeem_voucher("LOGGED7", CALLER)

    row = Voucher[checksum]._id
    messages = [entry["message"] for entry in get_logs(logger_name="vouchers")]
    assert messages == [f"issued voucher #{row} credits=25", f"redeemed voucher #{row} credits=25"]
    hex_digest = checksum.split(":", 1)[1]
    assert not [m for m in messages if CALLER[:8] in m or hex_digest[:8] in m]


def test_a_voucher_that_is_not_one_is_refused():
    refused = {"success": False, "error": "credits must be an integer"}
    assert issue_voucher("a" * 64, None, is_controller=True) == refused
    refused = issue_voucher("sha256:" + "g" * 64, 50, is_controller=True)
    assert refused == {"success": False, "error": "checksum must be sha256: and 64 hex characters"}
    Voucher(checksum=checksum_for_code("EMPTY"), credits=0, redeemer="", redeemed_at=0.0)
    assert redeem_voucher("EMPTY", CALLER) == {"success": False, "error": "invalid voucher code"}
    assert UserCredits[CALLER] is None
