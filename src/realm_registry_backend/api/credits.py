from _cdk import ic
from core.models import CreditTransaction, DeploymentCreditHold, UserCredits
from ic_python_logging import get_logger

logger = get_logger("credits")


# Each account's transactions, in the order they were made, in a stable map of their own (main.py):
# "<principal>#" holds how many there are and "<principal>#<n>" the row id of the n-th; "#last" is the highest row id
# the histories have taken in. get_user_transactions reads an account's own rows with one get each. An ic-python-db
# index on principal_id would keep all of an account's row ids in one stored value, and the registry's values hold
# 2000 bytes: about 200 transactions.
_history = None
_HISTORY_LAST = "#last"
_HISTORY_KEY_MAX = 96  # the map's max_key_size (main.py)


def init_history(storage) -> None:
    """Use *storage* (a StableBTreeMap[str, str] on the canister) for the accounts' histories."""
    global _history
    _history = storage


def _history_count_key(principal_id: str) -> str:
    return f"{principal_id}#"


def _history_key(principal_id: str, n: int) -> str:
    return f"{principal_id}#{n}"


def _fits_history(principal_id) -> bool:
    """Whether the account's keys fit the map (its name and up to ten digits of count)."""
    return bool(principal_id) and len(_history_count_key(principal_id).encode("utf-8")) + 10 <= _HISTORY_KEY_MAX


def _append_to_history(principal_id: str, row_id: str) -> None:
    count = int(_history.get(_history_count_key(principal_id)) or 0)
    _history.insert(_history_key(principal_id, count), str(row_id))
    _history.insert(_history_count_key(principal_id), str(count + 1))
    _history.insert(_HISTORY_LAST, str(row_id))


def record_transaction(prefix: str = "tx_", **fields) -> CreditTransaction:
    """Create a CreditTransaction and append it to its account's history. Its id is ``prefix`` and its row number, a
    number the database stores and never gives twice, so no two transactions share an id, across upgrades too. Ids
    written before keep their form."""
    tx = CreditTransaction(**fields)
    tx.id = f"{prefix}{tx._id}"
    _append_to_history(tx.principal_id, tx._id)
    return tx


def fill_history() -> None:
    """Take into the histories the transactions stored after the last one they hold.

    Runs at init and after every upgrade: the first upgrade that brings histories takes in every stored transaction,
    and a later one those an older release wrote while it ran again. A row whose account name cannot be a key of the
    map is skipped and logged, so it never stops an upgrade.
    """
    from_id = int(_history.get(_HISTORY_LAST) or 0) + 1
    while True:
        page = CreditTransaction.load_some(from_id, 200)
        if not page:
            break
        for tx in page:
            if _fits_history(tx.principal_id):
                _append_to_history(tx.principal_id, tx._id)
            else:
                logger.warning(f"transaction #{tx._id} left out of the histories: its account is not a principal")
        from_id = int(page[-1]._id) + 1
        _history.insert(_HISTORY_LAST, str(page[-1]._id))


def _now() -> float:
    """Seconds since 1970 on the IC's clock.

    Basilisk's frozen ``time`` (up to v0.17) returns 0, which dated every
    transaction and hold 1 January 1970.
    """
    return ic.time() / 1_000_000_000


def get_user_credits(principal_id: str) -> dict:
    try:
        uc = UserCredits["principal_id", principal_id]
        if uc:
            return {"success": True, "credits": uc.to_dict()}
        return {"success": True, "credits": {
            "principal_id": principal_id, "balance": 0,
            "total_purchased": 0, "total_spent": 0,
        }}
    except Exception as e:
        return {"success": False, "error": str(e)}


def add_user_credits(principal_id: str, amount: int,
                     stripe_session_id: str = "", description: str = "Credit top-up") -> dict:
    """Add ``amount`` credits. A ``stripe_session_id`` counts once for the account: sent again, it is answered as done,
    with the account as it is."""
    if amount <= 0:
        return {"success": False, "error": "Amount must be positive"}
    if amount > 1000:
        return {"success": False, "error": "Amount cannot exceed 1000"}
    try:
        if stripe_session_id and any(tx["stripe_session_id"] == stripe_session_id
                                     for tx in get_user_transactions(principal_id, 10**9)["transactions"]):
            logger.info(f"the top-up {stripe_session_id} was added before")
            return {**get_user_credits(principal_id), "idempotent": True}
        uc = UserCredits["principal_id", principal_id]
        if uc:
            uc.balance = (uc.balance or 0) + amount
            uc.total_purchased = (uc.total_purchased or 0) + amount
        else:
            uc = UserCredits(principal_id=principal_id, balance=amount,
                             total_purchased=amount, total_spent=0)
        record_transaction(
            principal_id=principal_id,
            amount=amount, transaction_type="topup", description=description,
            stripe_session_id=stripe_session_id, timestamp=_now(),
        )
        return {"success": True, "credits": uc.to_dict()}
    except Exception as e:
        return {"success": False, "error": str(e)}


def deduct_user_credits(principal_id: str, amount: int,
                        description: str = "Credit spend") -> dict:
    if amount <= 0:
        return {"success": False, "error": "Amount must be positive"}
    try:
        uc = UserCredits["principal_id", principal_id]
        if not uc:
            return {"success": False, "error": "User has no credits"}
        bal = uc.balance or 0
        if bal < amount:
            return {"success": False, "error": f"Insufficient credits: {bal} < {amount}"}
        uc.balance = bal - amount
        uc.total_spent = (uc.total_spent or 0) + amount
        record_transaction(
            principal_id=principal_id,
            amount=-amount, transaction_type="spend", description=description,
            stripe_session_id="", timestamp=_now(),
        )
        return {"success": True, "credits": uc.to_dict()}
    except Exception as e:
        return {"success": False, "error": str(e)}


def get_billing_status() -> dict:
    try:
        users = list(UserCredits.instances())
        return {"success": True, "billing": {
            "users_count": len(users),
            "total_balance": sum(u.balance or 0 for u in users),
            "total_purchased": sum(u.total_purchased or 0 for u in users),
            "total_spent": sum(u.total_spent or 0 for u in users),
        }}
    except Exception as e:
        return {"success": False, "error": str(e)}


def get_user_transactions(principal_id: str, limit: int = 50) -> dict:
    """The account's newest ``limit`` transactions, newest first: its own rows only, found through its history."""
    try:
        count = int(_history.get(_history_count_key(principal_id)) or 0)
        found = []
        for n in range(count - 1, max(count - int(limit), 0) - 1, -1):
            tx = CreditTransaction.load(_history.get(_history_key(principal_id, n)))
            if tx is not None:
                found.append(tx.to_dict())
        return {"success": True, "transactions": found}
    except Exception as e:
        return {"success": False, "error": str(e)}


def create_deployment_hold(principal_id: str, job_id: str, amount: int,
                           description: str = "Deployment hold", record: bool = True) -> dict:
    """Hold ``amount`` credits of ``principal_id`` for ``job_id``. ``record=False`` writes no history line: for the
    provisional hold of a request, which ``move_deployment_hold`` writes under the job id, or ``drop_provisional_hold``
    gives back."""
    if amount <= 0 or not job_id:
        return {"success": False, "error": "Invalid amount or job_id"}
    try:
        existing = DeploymentCreditHold["job_id", job_id]
        if existing:
            return {"success": existing.status in ("held", "captured"),
                    "hold": existing.to_dict(), "idempotent": True}
        uc = UserCredits["principal_id", principal_id]
        if not uc:
            return {"success": False, "error": "User has no credits"}
        bal = uc.balance or 0
        if bal < amount:
            return {"success": False, "error": f"Insufficient credits: {bal} < {amount}"}
        uc.balance = bal - amount
        hold = DeploymentCreditHold(
            job_id=job_id, principal_id=principal_id, amount=amount,
            status="held", reason=description, created_at=_now(), settled_at=0.0,
        )
        if record:
            _log_hold_transaction(hold, "hold", -amount, description)
        return {"success": True, "hold": hold.to_dict()}
    except Exception as e:
        return {"success": False, "error": str(e)}


def capture_deployment_hold(job_id: str, description: str = "Deployment captured") -> dict:
    if not job_id:
        return {"success": False, "error": "job_id required"}
    try:
        hold = DeploymentCreditHold["job_id", job_id]
        if not hold:
            return {"success": False, "error": f"Hold not found: {job_id}"}
        if hold.status == "captured":
            return {"success": True, "hold": hold.to_dict(), "idempotent": True}
        if hold.status == "released":
            return {"success": False, "error": "Hold already released"}
        uc = UserCredits["principal_id", hold.principal_id]
        if not uc:
            uc = UserCredits(principal_id=hold.principal_id, balance=0,
                             total_purchased=0, total_spent=0)
        uc.total_spent = (uc.total_spent or 0) + (hold.amount or 0)
        hold.status = "captured"
        hold.reason = description
        hold.settled_at = _now()
        return {"success": True, "hold": hold.to_dict()}
    except Exception as e:
        return {"success": False, "error": str(e)}


def release_deployment_hold(job_id: str, description: str = "Deployment released") -> dict:
    if not job_id:
        return {"success": False, "error": "job_id required"}
    try:
        hold = DeploymentCreditHold["job_id", job_id]
        if not hold:
            return {"success": False, "error": f"Hold not found: {job_id}"}
        if hold.status == "released":
            return {"success": True, "hold": hold.to_dict(), "idempotent": True}
        if hold.status == "captured":
            return {"success": False, "error": "Hold already captured"}
        uc = UserCredits["principal_id", hold.principal_id]
        if uc:
            uc.balance = (uc.balance or 0) + (hold.amount or 0)
        else:
            uc = UserCredits(principal_id=hold.principal_id, balance=hold.amount or 0,
                             total_purchased=0, total_spent=0)
        hold.status = "released"
        hold.reason = description
        hold.settled_at = _now()
        _log_hold_transaction(hold, "release", hold.amount or 0, description)
        return {"success": True, "hold": hold.to_dict()}
    except Exception as e:
        return {"success": False, "error": str(e)}


def retake_deployment_hold(job_id: str, description: str = "Deployment retried") -> dict:
    """Hold the credits again for a failed job that is being retried.

    The failure released the hold, so a retry that succeeds would otherwise
    complete for free: ``capture_deployment_hold`` refuses a released hold.
    Idempotent while the hold is held; refuses when the balance is short, so
    the retry is refused instead of running unpaid.
    """
    if not job_id:
        return {"success": False, "error": "job_id required"}
    try:
        hold = DeploymentCreditHold["job_id", job_id]
        if not hold:
            return {"success": False, "error": f"Hold not found: {job_id}"}
        if hold.status == "held":
            return {"success": True, "hold": hold.to_dict(), "idempotent": True}
        if hold.status == "captured":
            return {"success": False, "error": "Hold already captured"}
        uc = UserCredits["principal_id", hold.principal_id]
        amount = hold.amount or 0
        balance = (uc.balance or 0) if uc else 0
        if balance < amount:
            return {"success": False, "error": f"Insufficient credits: {balance} < {amount}"}
        uc.balance = balance - amount
        hold.status = "held"
        hold.reason = description
        hold.settled_at = 0.0
        _log_hold_transaction(hold, "hold", -amount, description)
        return {"success": True, "hold": hold.to_dict()}
    except Exception as e:
        return {"success": False, "error": str(e)}


def move_deployment_hold(provisional_id: str, job_id: str) -> dict:
    """Move the provisional hold of a request to the job the installer created for it, and write its history line
    under the job id. The credits stay held: nothing moves. Refuses a job id that has a hold already."""
    try:
        hold = DeploymentCreditHold["job_id", provisional_id]
        if not hold or hold.status != "held":
            return {"success": False, "error": f"No held credits under {provisional_id}"}
        if DeploymentCreditHold["job_id", job_id]:
            return {"success": False, "error": f"A hold exists already for {job_id}"}
        moved = DeploymentCreditHold(
            job_id=job_id, principal_id=hold.principal_id, amount=hold.amount, status="held",
            reason=hold.reason, created_at=hold.created_at, settled_at=0.0,
        )
        hold.delete()
        _log_hold_transaction(moved, "hold", -(moved.amount or 0), moved.reason or "Deployment hold")
        return {"success": True, "hold": moved.to_dict()}
    except Exception as e:
        return {"success": False, "error": str(e)}


def drop_provisional_hold(provisional_id: str) -> dict:
    """Give back the credits a request held while the installer was asked, and forget the hold: the request
    started nothing, so it leaves no row and no history line."""
    try:
        hold = DeploymentCreditHold["job_id", provisional_id]
        if not hold:
            return {"success": True, "idempotent": True}
        if hold.status == "held":
            uc = UserCredits["principal_id", hold.principal_id]
            if uc:
                uc.balance = (uc.balance or 0) + (hold.amount or 0)
            else:
                UserCredits(principal_id=hold.principal_id, balance=hold.amount or 0, total_purchased=0, total_spent=0)
        hold.delete()
        return {"success": True}
    except Exception as e:
        return {"success": False, "error": str(e)}


PROVISIONAL_PREFIX = "request_"


def drop_orphaned_provisional_holds() -> int:
    """Give back every provisional hold (``request_…``): after an upgrade no request is still waiting for the installer,
    so each is left by a request whose answer never came. If its job was created after all, the job's success is kept
    as unpaid (``record_unpaid_deployment``). Returns how many were given back."""
    dropped = 0
    for hold in list(DeploymentCreditHold.instances()):
        if (hold.job_id or "").startswith(PROVISIONAL_PREFIX) and hold.status == "held":
            if drop_provisional_hold(hold.job_id).get("success"):
                dropped += 1
    if dropped:
        logger.warning(f"gave back {dropped} provisional hold(s) left by requests an upgrade interrupted")
    return dropped


def record_unpaid_deployment(job_id: str, principal_id: str, amount: int, description: str) -> dict:
    """Keep a deployment that succeeded with no credits held for it, for an operator to see
    (``list_unpaid_deployments``): a row with status ``unpaid``. No credits move."""
    try:
        existing = DeploymentCreditHold["job_id", job_id]
        if existing and existing.status == "released":  # held once, released on a failure, never taken again
            existing.status, existing.reason, existing.settled_at = "unpaid", description, _now()
            return {"success": True, "hold": existing.to_dict()}
        if existing:
            return {"success": existing.status == "unpaid", "hold": existing.to_dict(), "idempotent": True}
        row = DeploymentCreditHold(job_id=job_id, principal_id=principal_id, amount=amount, status="unpaid",
                                   reason=description, created_at=_now(), settled_at=_now())
        return {"success": True, "hold": row.to_dict()}
    except Exception as e:
        return {"success": False, "error": str(e)}


def unpaid_deployments() -> list:
    """Every deployment kept by ``record_unpaid_deployment``, oldest first."""
    rows = [h for h in DeploymentCreditHold.instances() if h.status == "unpaid"]
    return [h.to_dict() for h in sorted(rows, key=lambda h: h.created_at or 0.0)]


def _log_hold_transaction(hold, transaction_type: str, amount: int, description: str) -> None:
    """History line for a hold that moved credits (a hold, or its release)."""
    record_transaction(
        principal_id=hold.principal_id,
        amount=amount, transaction_type=transaction_type,
        description=f"{description} (job={hold.job_id})",
        stripe_session_id="", timestamp=_now(),
    )
