"""An account's transactions are read through its own history, newest first, never by loading every account's."""

import uuid

import basilisk
import pytest
from ic_python_db import Database
from ic_python_db.storage import MemoryStorage

from installer_sim import empty
from api import credits, vouchers
from api.credits import (
    add_user_credits,
    deduct_user_credits,
    fill_history,
    get_user_transactions,
)
from core.env_config import apply_env_config
from core.models import CreditTransaction, UserCredits

ALICE = "alice-history-principal"
BOB = "bob-history-principal"


class _CanisterSizedMap(MemoryStorage):
    """Refuses what the canister's map refuses (main.py): a key over 96 bytes, a value over 32."""

    def insert(self, key, value):
        if len(key.encode()) > 96 or len(value.encode()) > 32:
            raise ValueError(
                f"too long for the map: key {len(key)}, value {len(value)}"
            )
        return super().insert(key, value)


@pytest.fixture
def fresh_history():
    """A history map of the test's own, and no stored transactions; the suite's map is put back afterwards."""
    shared = credits._history
    empty(CreditTransaction, UserCredits)
    credits.init_history(_CanisterSizedMap())
    yield
    empty(CreditTransaction, UserCredits)
    credits.init_history(shared)


def _descriptions(principal_id, limit=50):
    reply = get_user_transactions(principal_id, limit)
    assert reply["success"], reply
    assert {t["principal_id"] for t in reply["transactions"]} <= {principal_id}
    return [t["description"] for t in reply["transactions"]]


def test_each_account_reads_its_own_newest_transactions_up_to_the_limit(fresh_history):
    for i in range(60):
        add_user_credits(ALICE, 1, "", f"alice {i}")
        if i < 3:
            add_user_credits(BOB, 1, "", f"bob {i}")
    deduct_user_credits(BOB, 2, "bob spends")

    assert _descriptions(ALICE) == [f"alice {i}" for i in range(59, 9, -1)]
    assert _descriptions(BOB) == ["bob spends", "bob 2", "bob 1", "bob 0"]
    assert _descriptions(BOB, limit=2) == ["bob spends", "bob 2"]
    assert _descriptions("nobody-principal") == []


def test_reading_an_account_loads_only_its_own_rows(fresh_history, monkeypatch):
    for i in range(5):
        add_user_credits(ALICE, 1, "", f"alice {i}")
        add_user_credits(BOB, 1, "", f"bob {i}")
    loaded = []
    real_load = CreditTransaction.load.__func__

    def counting_load(cls, entity_id, *args, **kwargs):
        loaded.append(entity_id)
        return real_load(cls, entity_id, *args, **kwargs)

    monkeypatch.setattr(CreditTransaction, "load", classmethod(counting_load))
    assert len(_descriptions(BOB, limit=3)) == 3
    assert len(loaded) == 3


def test_the_history_takes_in_the_transactions_stored_before_it_once(fresh_history):
    # As an upgrade finds them: rows written by a registry that kept no history.
    for i, who in enumerate((ALICE, BOB, ALICE, ALICE)):
        CreditTransaction(
            id=f"tx_old_{i}",
            principal_id=who,
            amount=1,
            transaction_type="topup",
            description=f"old {i}",
            stripe_session_id="",
            timestamp=float(i),
        )
    fill_history()
    fill_history()  # after every upgrade: a second run appends nothing

    assert _descriptions(ALICE) == ["old 3", "old 2", "old 0"]
    assert _descriptions(BOB) == ["old 1"]
    add_user_credits(ALICE, 1, "", "new")
    assert _descriptions(ALICE)[0] == "new"


def _old_row(i, who):
    """A transaction as a release without histories wrote it."""
    CreditTransaction(
        id=f"tx_old_{i}",
        principal_id=who,
        amount=1,
        transaction_type="topup",
        description=f"old {i}",
        stripe_session_id="",
        timestamp=float(i),
    )


def test_an_account_name_too_long_for_the_map_does_not_stop_an_upgrade(fresh_history):
    _old_row(0, "x" * 120)
    _old_row(1, ALICE)
    fill_history()
    assert _descriptions(ALICE) == ["old 1"]
    _old_row(2, ALICE)
    fill_history()  # the skipped row is not tried again
    assert _descriptions(ALICE) == ["old 2", "old 1"]


def test_rows_an_older_release_wrote_while_it_ran_again_are_taken_in(fresh_history):
    add_user_credits(ALICE, 1, "", "new release")
    fill_history()
    _old_row(7, ALICE)  # a rollback to the older release, which keeps no history
    fill_history()  # the upgrade again
    assert _descriptions(ALICE) == ["old 7", "new release"]


def test_credits_go_only_to_a_principal_that_can_sign_in_and_once_for_each_payment(registry, fresh_history):
    billing = basilisk.Principal(bytes=b"\x07" * 29).to_str()
    account = basilisk.Principal(bytes=b"\x02" * 29).to_str()
    apply_env_config({"billing_service_principal": billing})
    registry.ic.caller.return_value = basilisk.Principal.from_str(billing)
    registry.ic.is_controller.return_value = False
    try:
        for not_an_account in ("x" * 120, "alice", "2vxsx-fae"):
            assert "Err" in registry.add_credits(not_an_account, 5, "", "Credit top-up")
            assert UserCredits["principal_id", not_an_account] is None
        assert "Ok" in registry.add_credits(account, 5, "", "Credit top-up")
        first = registry.add_credits(account, 5, "cs_1", "Credit top-up")
        assert first["Ok"]["balance"] == 10
        assert registry.add_credits(account, 5, "cs_1", "Credit top-up") == first  # sent again: done already
        assert registry.add_credits(account, 5, "cs_2", "Credit top-up")["Ok"]["balance"] == 15
        assert registry.add_credits(account, 5, "cs_1", "Credit top-up")["Ok"]["balance"] == 15
        assert registry.add_credits(account, 5, "", "Credit top-up")["Ok"]["total_purchased"] == 20
        assert len(get_user_transactions(account)["transactions"]) == 4
    finally:
        apply_env_config({"billing_service_principal": ""})


OLD_ID = "tx_0123456789abcdef"  # the form of an id written before


def test_transactions_made_after_two_upgrades_have_ids_of_their_own(fresh_history, monkeypatch):
    """A credit transaction's id is never given twice, across upgrades too, and an id written before keeps its form.

    The canister's random source starts from the same state after every install and upgrade until it is seeded, so the
    test makes ``uuid4`` answer one value throughout, and stands for an upgrade by emptying the database's in-memory
    registry, as a fresh heap would, over the same stored rows."""
    monkeypatch.setattr(uuid, "uuid4", lambda: uuid.UUID(int=7))
    old = CreditTransaction(id=OLD_ID, principal_id="account-1", amount=1)

    assert credits.add_user_credits("account-1", 5)["success"]
    Database.get_instance().clear_registry()  # an upgrade: the same rows, a fresh heap
    assert credits.add_user_credits("account-2", 7)["success"]
    vouchers.credit_caller("account-3", 3, "Voucher")

    transactions = list(CreditTransaction.instances())
    ids = [tx.id for tx in transactions]
    assert len(ids) == 4 and len(set(ids)) == 4, ids
    for tx in transactions:
        assert CreditTransaction["id", tx.id]._id == tx._id
    assert CreditTransaction["id", OLD_ID]._id == old._id
    assert [tx.id for tx in transactions if tx.principal_id == "account-3"] == [f"tx_v_{transactions[-1]._id}"]
