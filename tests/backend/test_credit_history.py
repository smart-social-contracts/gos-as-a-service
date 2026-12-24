"""An account's transactions are read through its own history, newest first, never by loading every account's."""

import pytest
from ic_python_db.storage import MemoryStorage

from api import credits
from api.credits import add_user_credits, deduct_user_credits, fill_history, get_user_transactions
from core.models import CreditTransaction, UserCredits

ALICE = "alice-history-principal"
BOB = "bob-history-principal"


@pytest.fixture
def fresh_history():
    """A history map of the test's own, and no stored transactions; the suite's map is put back afterwards."""
    shared = credits._history
    for model in (CreditTransaction, UserCredits):
        for row in list(model.instances()):
            row.delete()
    credits.init_history(MemoryStorage())
    yield
    for model in (CreditTransaction, UserCredits):
        for row in list(model.instances()):
            row.delete()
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


def test_the_history_is_filled_once_from_the_transactions_stored_before_it(fresh_history):
    # As an upgrade finds them: rows written by a registry that kept no history.
    for i, who in enumerate((ALICE, BOB, ALICE, ALICE)):
        CreditTransaction(id=f"tx_old_{i}", principal_id=who, amount=1, transaction_type="topup",
                          description=f"old {i}", stripe_session_id="", timestamp=float(i))
    fill_history()
    fill_history()  # after every upgrade: a second run appends nothing

    assert _descriptions(ALICE) == ["old 3", "old 2", "old 0"]
    assert _descriptions(BOB) == ["old 1"]
    add_user_credits(ALICE, 1, "", "new")
    assert _descriptions(ALICE)[0] == "new"
