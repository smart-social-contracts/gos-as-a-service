"""Every time the registry stores comes from the IC's clock.

``time.time()`` reads 0 inside the canister, so a version, a credit transaction, a hold or a voucher dated with it
showed 1 January 1970. These tests pin ``time.time()`` to 0, as the canister has it, and give the IC a clock of its own.
"""

import ast
import time
from pathlib import Path

import _cdk as basilisk
import pytest

from realm_registry_backend.api.credits import (
    add_user_credits,
    capture_deployment_hold,
    create_deployment_hold,
    release_deployment_hold,
)
from realm_registry_backend.api.vouchers import (
    checksum_for_code,
    issue_voucher,
    redeem_voucher,
)
from realm_registry_backend.core.models import (
    CreditTransaction,
    DeploymentCreditHold,
    UserCredits,
    VersionInfo,
    Voucher,
)

NOW = 1_796_000_000  # 2026-11-29 UTC
OWNER = "kpbof-gom7k-b4gsj-sfmka-fvbac-y72nv-sb7f2-b4v4e-4557j-erlzq-2qe"
BACKEND = Path(__file__).resolve().parents[2] / "src" / "realm_registry_backend"


@pytest.fixture(autouse=True)
def canister_clock(monkeypatch):
    """The IC's clock says NOW; the wall clock says what it says in the canister: 0."""
    monkeypatch.setattr(basilisk.ic.time, "return_value", NOW * 1_000_000_000)
    monkeypatch.setattr(time, "time", lambda: 0.0)
    monkeypatch.setattr(time, "time_ns", lambda: 0)
    for entity in (
        CreditTransaction,
        DeploymentCreditHold,
        UserCredits,
        Voucher,
        VersionInfo,
    ):
        for row in list(entity.instances()):
            row.delete()


def stamps():
    return sorted(tx.timestamp for tx in CreditTransaction.instances())


def test_a_published_version_is_dated_now(registry):
    registry.ic.is_controller.return_value = True
    assert "Ok" in registry.publish_version('{"version": "0.8.2"}')
    assert VersionInfo["0.8.2"].published_at == NOW

    VersionInfo["0.8.2"].published_at = 1.0
    assert "Ok" in registry.publish_version('{"version": "0.8.2"}')  # published again
    assert VersionInfo["0.8.2"].published_at == NOW


def test_credits_and_holds_are_dated_now():
    add_user_credits(OWNER, 20)
    create_deployment_hold(OWNER, "job-1", 5, "Realm deployment")
    assert DeploymentCreditHold["job-1"].created_at == NOW

    capture_deployment_hold("job-1")
    assert DeploymentCreditHold["job-1"].settled_at == NOW

    create_deployment_hold(OWNER, "job-2", 5, "Realm deployment")
    release_deployment_hold("job-2")
    assert DeploymentCreditHold["job-2"].settled_at == NOW

    assert (
        stamps() == [NOW] * len(stamps()) and len(stamps()) == 4
    )  # topup, hold, hold, release


def test_a_voucher_is_dated_now_and_each_redemption_has_its_own_transaction():
    for code in ("first", "second"):
        issue_voucher(checksum_for_code(code), 10, is_controller=True)

    assert redeem_voucher("first", OWNER)["success"]
    assert Voucher[checksum_for_code("first")].redeemed_at == NOW

    basilisk.ic.time.return_value = (NOW + 60) * 1_000_000_000  # a later message
    assert redeem_voucher("second", OWNER)["success"]

    ids = [tx.id for tx in CreditTransaction.instances()]
    assert (
        len(ids) == 2 and len(set(ids)) == 2
    )  # with time.time_ns() both were tx_v_<sha256(principal:0)>
    assert stamps() == [NOW, NOW + 60]


def wall_clock_calls(source: str) -> list:
    """The lines that call time.time() or time.time_ns()."""
    return [
        node.lineno
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr in ("time", "time_ns")
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "time"
    ]


def test_wall_clock_calls_finds_a_call():
    assert wall_clock_calls("import time\nx = 1\nstamp = time.time()\n") == [3]
    assert wall_clock_calls('"""time.time() reads 0"""\n') == []


def test_the_registry_never_reads_the_wall_clock():
    found = {
        str(path.relative_to(BACKEND)): lines
        for path in sorted(BACKEND.rglob("*.py"))
        if (lines := wall_clock_calls(path.read_text()))
    }
    assert found == {}, "time.time() reads 0 in the canister: use ic.time()"
