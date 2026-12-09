"""The poller behind the activity feed (api.activity).

A timer (main.py) runs ``poll_tick`` every ``tick_seconds``. Each realm the registry lists with a canister has two due
times, one per read: ``status`` (one record, cheap) every ``status_every`` seconds and ``realm_numbers`` (many rows,
and an event-log count the realm pays for) every ``numbers_every``. A tick reads at most ``batch`` realms, the most
overdue first, so its calls stay the same however many realms there are; more realms only make a round longer.

Both reads go through the realm's generic query ``read(name, "{}")``, which answers JSON text. A realm that does not
answer, traps, or runs a release without the read is skipped until its next due time. Its first answer to each read
is only kept, as the baseline the next one is compared with: otherwise every realm would fill the feed on the first
round.

The due times live in a stable map of their own, one short row per realm, so choosing a batch reads no realm records.
The last answers live in another (``snapshots``), read only for the realms polled. The values are changeable by a
controller (``set_config``).
"""

import json

from api import activity
from core.models import RealmRecord, RegistryConfig
from ic_python_logging import get_logger

logger = get_logger("activity_poll")

READS = ("status", "realm_numbers")
DEFAULTS = {"tick_seconds": 60, "batch": 10, "status_every": 15 * 60, "numbers_every": 6 * 3600}
LIMITS = {
    "tick_seconds": (10, 3600),
    "batch": (1, 50),
    "status_every": (60, 7 * 86_400),
    "numbers_every": (600, 7 * 86_400),
}
_CONFIG_KEY = "activity:{}"

_due = None  # realm id -> "<status due> <realm_numbers due>", unix seconds
_snapshots = None  # realm id -> JSON {read name: the last answer kept}


def init_poll(due_storage, snapshot_storage) -> None:
    """Use these stable maps (StableBTreeMap[str, str] on the canister) for the due times and the kept answers."""
    global _due, _snapshots
    _due = due_storage
    _snapshots = snapshot_storage


# ── Settings ───────────────────────────────────────────────────────────


def config() -> dict:
    values = dict(DEFAULTS)
    for name in DEFAULTS:
        stored = RegistryConfig[_CONFIG_KEY.format(name)]
        if stored is not None and stored.value:
            values[name] = int(stored.value)
    return values


def set_config(params: dict) -> dict:
    """Store the settings in ``params`` (each optional) after checking them all against LIMITS."""
    changes = {}
    for name, value in params.items():
        if name not in LIMITS:
            return {"success": False, "error": f"unknown setting '{name}'"}
        low, high = LIMITS[name]
        if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
            return {"success": False, "error": f"{name} is a whole number from {low} to {high}"}
        changes[name] = value
    for name, value in changes.items():
        key = _CONFIG_KEY.format(name)
        stored = RegistryConfig[key]
        if stored is None:
            RegistryConfig(key=key, value=str(value))
        else:
            stored.value = str(value)
    return {"success": True, "config": config()}


# ── Which realms are watched ───────────────────────────────────────────


def listing_changed(record, was_shown: bool, now: int) -> None:
    """The registry stored a realm: one the feed did not show and now does joined the directory, and is polled from
    now on. Called from the registry's updates, which the feed must never fail."""
    try:
        if activity.shows(record) and not was_shown:
            activity.realm_listed(record, now)
            watch(record.id, now)
    except Exception as e:
        logger.error(f"activity: listing {record.id}: {e}")


def realm_gone(record, now: int) -> None:
    """The registry is removing a realm. Called from its update, which the feed must never fail."""
    try:
        activity.realm_removed(record, now)
        forget(record.id)
    except Exception as e:
        logger.error(f"activity: removing {record.id}: {e}")


def watch(realm_id: str, now: int) -> None:
    """Poll this realm from now on; both reads are due at once."""
    if _due.get(realm_id) is None:
        _due.insert(realm_id, f"{now} {now}")


def forget(realm_id: str) -> None:
    _due.remove(realm_id)
    _snapshots.remove(realm_id)


def watch_every_realm(now: int) -> None:
    """Watch the listed realms that are not watched yet: those that predate the feed. Run after an upgrade."""
    from_id = 1
    while from_id:
        page = RealmRecord.load_some(from_id, 50)
        for record in page:
            if activity.shows(record):
                watch(record.id, now)
        from_id = int(page[-1]._id) + 1 if len(page) == 50 else 0


# ── The tick ───────────────────────────────────────────────────────────


def due_batch(now: int, batch: int) -> list:
    """``(realm id, [reads due])`` for at most ``batch`` realms, the most overdue first."""
    due = []
    for realm_id, row in _due.items():
        times = _due_times(row)
        reads = [read for read in READS if times[read] <= now]
        if reads:
            due.append((min(times[read] for read in reads), realm_id, reads))
    due.sort()
    return [(realm_id, reads) for _, realm_id, reads in due[:batch]]


def poll_tick(now: int, read):
    """Generator: poll the realms that are due. ``read(realm_id, name)`` returns the inter-canister call to yield.

    A realm's due times move on before it is called, so a realm that fails waits for its next due time, and a tick
    that overlaps a slow one picks other realms."""
    settings = config()
    batch = due_batch(now, settings["batch"])
    for realm_id, reads in batch:
        _move_due_times(realm_id, reads, now, settings)
    for realm_id, reads in batch:
        if not _polled(realm_id):
            continue
        answers = {}
        for name in reads:
            answers[name] = yield from _ask(read, realm_id, name)
        try:
            _keep(realm_id, answers, now)
        except Exception as e:
            logger.error(f"activity: {realm_id}: {e}")


def _polled(realm_id: str) -> bool:
    """Whether to call the realm. One that left the registry stops being watched; one the feed does not show (now
    unlisted) loses its kept answers, so that it starts from a new baseline if it is listed again."""
    record = RealmRecord[realm_id]
    if record is None:
        forget(realm_id)
        return False
    if not activity.shows(record):
        _snapshots.remove(realm_id)
        return False
    return True


def _ask(read, realm_id: str, name: str):
    """Generator: the realm's answer to the read ``name``, or None when there is none to keep."""
    try:
        result = yield read(realm_id, name)
        return parse_answer(name, result)
    except Exception as e:
        logger.warning(f"activity: {realm_id} {name}: {e}")
        return None


def _keep(realm_id: str, answers: dict, now: int) -> None:
    """Compare each answer with the one kept before (none: this one is the baseline), then keep it."""
    record = RealmRecord[realm_id]  # read again: the realm may have changed while the calls were out
    if not activity.shows(record):
        return
    kept = json.loads(_snapshots.get(realm_id) or "{}")
    for name, answer in answers.items():
        if answer is None:
            continue
        before = kept.get(name)
        if before is not None:
            compare = activity.status_changed if name == "status" else activity.numbers_changed
            compare(record, before, answer, now)
        kept[name] = answer
    _snapshots.insert(realm_id, json.dumps(kept, separators=(",", ":")))


def parse_answer(name: str, result):
    """The fields the feed compares, from a ``read`` reply (an inter-canister result holding JSON text), or None
    when the realm refused the read or answered something else."""
    if isinstance(result, dict):
        if result.get("Err") is not None:
            return None
        result = result.get("Ok")
    reply = json.loads(result)
    if not reply.get("ok"):
        return None
    if name == "status":
        return {"version": str(reply["version"]), "stage": str(reply["status"]), "name": str(reply["name"])}
    # A demo realm shows a head count of its own; the members it counts are the ones that join. A release before
    # v0.8.0 answers members, proposals and votes only: what it leaves out is None, never compared.
    members = reply.get("members_counted") if reply.get("members_simulated") else reply.get("members")
    departments = reply.get("departments")
    return {
        "members": _count(members),
        "proposals": _count(reply.get("proposals")),
        "votes": _count(reply.get("votes")),
        "tenders_open": _count(reply.get("tenders_open")),
        "departments": None if departments is None else sorted(str(d["name"]) for d in departments),
    }


def _count(value):
    return None if value is None else int(value)


def _due_times(row: str) -> dict:
    status_due, numbers_due = row.split()
    return {"status": int(status_due), "realm_numbers": int(numbers_due)}


def _move_due_times(realm_id: str, reads: list, now: int, settings: dict) -> None:
    times = _due_times(_due.get(realm_id))
    if "status" in reads:
        times["status"] = now + settings["status_every"]
    if "realm_numbers" in reads:
        times["realm_numbers"] = now + settings["numbers_every"]
    _due.insert(realm_id, f"{times['status']} {times['realm_numbers']}")
