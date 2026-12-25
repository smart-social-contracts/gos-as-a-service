"""A credit transaction's id is never given twice, across upgrades too, and an id written before keeps its form.

The canister's random source starts from the same state after every install and upgrade until it is seeded, so the
tests make ``uuid4`` answer one value throughout, and stand for an upgrade by emptying the database's in-memory
registry, as a fresh heap would, over the same stored rows.
"""

import uuid

import pytest
from ic_python_db import Database

from realm_registry_backend.api import credits, vouchers
from realm_registry_backend.core.models import CreditTransaction, UserCredits

ACCOUNTS = ("account-1", "account-2", "account-3")
OLD_ID = "tx_0123456789abcdef"  # the form of an id written before


@pytest.fixture(autouse=True)
def _clean():
    def empty():
        for row in list(CreditTransaction.instances()):
            row.delete()
        for row in list(UserCredits.instances()):
            if row.principal_id in ACCOUNTS:
                row.delete()

    empty()
    yield
    empty()


def test_transactions_made_after_two_upgrades_have_ids_of_their_own(monkeypatch):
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
    assert [tx.id for tx in transactions if tx.principal_id == "account-3"] == [
        f"tx_v_{transactions[-1]._id}"
    ]
