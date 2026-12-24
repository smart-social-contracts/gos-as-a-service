"""Single-use credit vouchers. The canister stores sha256 checksums only."""

import hashlib
import uuid

from _cdk import ic
from api.credits import record_transaction
from core.models import UserCredits, Voucher
from ic_python_logging import get_logger

logger = get_logger("vouchers")

MIN_CREDITS = 1
MAX_CREDITS = 10_000
INVALID = "invalid voucher code"
USED = "already used"


def _now() -> float:
    """Seconds since 1970 on the IC's clock.

    Basilisk's frozen ``time`` (up to v0.17) returns 0.
    """
    return ic.time() / 1_000_000_000


def normalize_code(code: str) -> str:
    return (code or "").strip().upper()


def checksum_for_code(code: str) -> str:
    normalized = normalize_code(code)
    if not normalized:
        raise ValueError("empty voucher code")
    digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
    return f"sha256:{digest}"


def is_sha256_hex(value: str) -> bool:
    if len(value) != 64:
        return False
    for ch in value:
        if ch not in "0123456789abcdef":
            return False
    return True


def parse_checksum(value: str) -> str:
    text = (value or "").strip().lower()
    if not text.startswith("sha256:"):
        text = f"sha256:{text}"
    digest = text[7:]
    if not is_sha256_hex(digest):
        raise ValueError("checksum must be sha256: and 64 hex characters")
    return text


def issue_voucher(checksum: str, credits: int, *, is_controller: bool) -> dict:
    if not is_controller:
        return {"success": False, "error": "Only controllers can issue vouchers"}
    try:
        amount = int(credits)
    except (TypeError, ValueError):
        return {"success": False, "error": "credits must be an integer"}
    if amount < MIN_CREDITS or amount > MAX_CREDITS:
        return {"success": False, "error": f"credits must be from {MIN_CREDITS} to {MAX_CREDITS}"}
    try:
        stored = parse_checksum(checksum)
    except ValueError as exc:
        return {"success": False, "error": str(exc)}
    if Voucher["checksum", stored]:
        return {"success": False, "error": "voucher already issued"}
    voucher = Voucher(checksum=stored, credits=amount, redeemer="", redeemed_at=0.0)
    logger.info(f"issued voucher #{voucher._id} credits={amount}")
    return {"success": True, "checksum": stored, "credits": amount}


def credit_caller(principal_id: str, amount: int, description: str) -> dict:
    uc = UserCredits["principal_id", principal_id]
    if uc:
        uc.balance = (uc.balance or 0) + amount
        uc.total_purchased = (uc.total_purchased or 0) + amount
    else:
        uc = UserCredits(
            principal_id=principal_id, balance=amount,
            total_purchased=amount, total_spent=0,
        )
    record_transaction(
        id=f"tx_v_{uuid.uuid4().hex[:16]}",
        principal_id=principal_id,
        amount=amount,
        transaction_type="topup",
        description=description,
        stripe_session_id="",
        timestamp=_now(),
    )
    return uc.to_dict()


def redeem_voucher(code: str, caller: str) -> dict:
    caller = (caller or "").strip()
    if not caller or caller == "2vxsx-fae":
        return {"success": False, "error": "sign in to redeem a voucher"}
    try:
        stored = checksum_for_code(code)
    except ValueError:
        return {"success": False, "error": INVALID}
    voucher = Voucher["checksum", stored]
    if not voucher:
        return {"success": False, "error": INVALID}
    if (voucher.redeemer or "").strip():
        return {"success": False, "error": USED}
    amount = int(voucher.credits or 0)
    if amount < MIN_CREDITS:
        return {"success": False, "error": INVALID}
    credits = credit_caller(caller, amount, "Voucher")
    voucher.redeemer = caller
    voucher.redeemed_at = _now()
    logger.info(f"redeemed voucher #{voucher._id} credits={amount}")
    return {
        "success": True,
        "message": f"Successfully redeemed {amount} credits",
        "credits": amount,
        "balance": credits["balance"],
        "total_purchased": credits["total_purchased"],
        "total_spent": credits["total_spent"],
    }


def redemptions_for(caller: str) -> list:
    caller = (caller or "").strip()
    if not caller or caller == "2vxsx-fae":
        return []
    rows = []
    for voucher in Voucher.instances():
        if (voucher.redeemer or "") != caller:
            continue
        rows.append({
            "credits": int(voucher.credits or 0),
            "redeemed_at": float(voucher.redeemed_at or 0),
        })
    rows.sort(key=lambda row: row["redeemed_at"], reverse=True)
    return rows
