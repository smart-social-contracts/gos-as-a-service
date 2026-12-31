"""The poller behind the activity feed (api.activity).

A timer (main.py) runs ``poll_tick`` every ``tick_seconds``. Each realm the registry lists with a canister has two due
times, one per read: ``status`` (one record, cheap) every ``status_every`` seconds and ``realm_numbers`` (many rows,
and an event-log count the realm pays for) every ``numbers_every``. An unlisted realm has ``realm_numbers`` only: the
feed says nothing of its version, stage or name, so it does not pay for that read. A tick reads at most ``batch``
realms, the most overdue first, so its calls stay the same however many realms there are; more realms only make a
round longer.

Both reads go through the realm's generic query ``read(name, "{}")``, which answers JSON text. A realm that does not
answer, traps, or runs a release without the read is skipped until its next due time. Its first answer to each read
is only kept, as the baseline the next one is compared with: otherwise every realm would fill the feed on the first
round.

The due times live in a stable map of their own, one short row per realm, so choosing a batch reads no realm records.
The last answers live in another (``snapshots``), read only for the realms polled. The values are changeable by a
controller (``set_config``).

Any canister can register itself as a realm, so what one realm can make the registry hold is bounded: one call at a
time (``_in_flight``), a reply of at most STATUS_REPLY_MAX bytes to ``status`` and REPLY_MAX to ``realm_numbers``, and
a kept answer of short texts (``_short``), counts from 0 to COUNT_MAX, and the department names of a realm with at most
DEPARTMENTS_MAX departments, which fits the snapshot map's rows. A realm with more departments has them neither kept nor
compared: a cut list would show the names cut off as removed.

What the registry pays for the replies is bounded too. A reply above its cap is paid for before it can be measured, so
each one is a strike against the realm: its reads then wait 2, then 4 times their interval, and from STRIKES_MAX on
DROPPED_S. A realm's due times and strikes outlive a change of listing: unlisted or listed again, it is read no sooner
than they say (unlisted, its ``status`` read is switched off; listed again, it is due with its ``realm_numbers``), and
removed from the registry, its row goes once it is due (``_polled``). A realm that registers itself is watched while
fewer than WATCHED_MAX are, one the installer or a controller registers always, and a tick reads ``batch``.

Limit: a realm's call has no deadline (basilisk has no bounded-wait calls yet). A realm that never answers holds one
call context open until the registry is next upgraded, which empties ``_in_flight``; and a canister with an open call
context never reaches Stopped. A reply that lands after an upgrade finds its call gone: the callback traps (on
PocketIC, "fatal runtime error: rwlock locked for reading"), the reply is dropped, and the realm's next poll reads
what it carried.

To upgrade the registry, either upgrade it without stopping it, as the Casals conductor's ``canister_upgrade`` does,
and accept that a reply may be dropped; or pause polling first:

1. ``configure_activity('{"batch": 0}')``: ticks make no new calls.
2. ``configure_activity('{}')`` until ``calls_out`` is 0, normally within seconds. A realm that never answers keeps
   it above 0: then upgrade without stopping.
3. Stop, upgrade and start the registry.
4. ``configure_activity('{"batch": 10}')``: polling resumes, most overdue realms first.
"""

import json

from api import activity
from core import reply_json
from core.models import RealmRecord, RegistryConfig
from ic_python_logging import get_logger

logger = get_logger("activity_poll")

READS = ("status", "realm_numbers")
# Above the largest reply a realm sends within realms-gos's own limits: 1,000 zones (its ZONES_MAX) with 80-character
# names in a non-Latin script, escaped, come to about 525,000 characters, each one byte.
REPLY_MAX = 600_000
# A status reply is one record: version, stage and a name of at most 128 characters.
STATUS_REPLY_MAX = 10_000
_REPLY_MAX = {"status": STATUS_REPLY_MAX, "realm_numbers": REPLY_MAX}
STRIKES_MAX = 3
DROPPED_S = 30 * 86_400
WATCHED_MAX = 1_000
# 53 texts of 128 characters (status, departments) at 4 bytes each fit a snapshot row (32,000 bytes) with room.
DEPARTMENTS_MAX = 50
COUNT_MAX = 10**9
DEFAULTS = {"tick_seconds": 60, "batch": 10, "status_every": 3600, "numbers_every": 6 * 3600}
LIMITS = {
    "tick_seconds": (10, 3600),
    "batch": (0, 50),  # 0 pauses polling
    "status_every": (60, 7 * 86_400),
    "numbers_every": (600, 7 * 86_400),
}
_CONFIG_KEY = "activity:{}"
# The due time of a read a realm is never asked for: ``status`` of an unlisted one. A time like any other, in the year
# 33658, so a release from before unlisted realms were polled reads the row too (and stops watching the realm).
NEVER = 10**12

_due = None  # realm id -> "<status due> <realm_numbers due>", unix seconds
_snapshots = None  # realm id -> JSON {read name: the last answer kept}
_in_flight = set()  # realms whose call has not returned; the heap, so an upgrade empties it


def init_poll(due_storage, snapshot_storage) -> None:
    """Use these stable maps (StableBTreeMap[str, str] on the canister) for the due times and the kept answers."""
    global _due, _snapshots
    _due = due_storage
    _snapshots = snapshot_storage


# ── Settings ───────────────────────────────────────────────────────────


def config() -> dict:
    values = dict(DEFAULTS)
    for name in DEFAULTS:
        stored = RegistryConfig["key", _CONFIG_KEY.format(name)]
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
        stored = RegistryConfig["key", key]
        if stored is None:
            RegistryConfig(key=key, value=str(value))
        else:
            stored.value = str(value)
    return {"success": True, "config": config(), "calls_out": len(_in_flight)}


# ── Which realms are watched ───────────────────────────────────────────


def listing_changed(record, was, now: int, deployed: bool = False) -> None:
    """The registry stored a realm; ``was`` is what the feed took it for before (``activity.standing``: None for a new
    one). One that is now listed joined the directory, and a new unlisted one was created. Either way, and when a
    listed realm becomes unlisted (which writes no entry), it is polled from now on, from a new baseline: what it did
    under its name is not counted among the unlisted realms, nor the reverse. Called from the registry's updates,
    which the feed must never fail."""
    try:
        now_is = activity.standing(record)
        if now_is is None or now_is == was:
            return
        if now_is == activity.LISTED:
            record.shown_since = int(now)
            activity.realm_listed(record, now)
        elif was is None:
            activity.unlisted_created(now)
        forget(record.id)
        watch(record.id, now, now_is == activity.LISTED, deployed)
    except Exception as e:
        _log_failure(logger.error, "listing", record.id, record, e)


def realm_gone(record, now: int) -> None:
    """The registry is removing a realm. Called from its update, which the feed must never fail."""
    try:
        activity.realm_removed(record, now)
        forget(record.id)
    except Exception as e:
        _log_failure(logger.error, "removing", record.id, record, e)


def _log_failure(log, step: str, realm_id: str, record, error) -> None:
    """Log what went wrong with a realm. One that is not listed is not named, as in the feed, and only the kind of error
    is logged: its text can hold the realm's canister id."""
    if activity.shows(record):
        log(f"activity: {step} {realm_id}: {error}")
    else:
        log(f"activity: {step} a realm that is not listed: {type(error).__name__}")


def _named(realm_id: str, record) -> str:
    """The realm as a log line names it: by its id when the feed may name it, else not at all."""
    return realm_id if activity.shows(record) else "a realm that is not listed"


def watch(realm_id: str, now: int, listed: bool = True, deployed: bool = False) -> None:
    """Poll this realm from now on: a realm not watched yet has its reads due at once (an unlisted realm has
    ``realm_numbers`` only: its ``status`` is due NEVER), unless WATCHED_MAX realms are watched already and it is not
    ``deployed``. A realm watched already keeps its due times and strikes; one that became unlisted has its ``status``
    read switched off, and one listed again has it due with its ``realm_numbers``, not at once. Either way its kept
    answers go: its next answer is a new baseline, so what it did under its name is not counted among the unlisted
    realms, nor the reverse."""
    row = _due.get(realm_id)
    if row is not None:
        times, strikes = _due_row(realm_id, now)
        if (times["status"] != NEVER) != listed:
            forget(realm_id)
            times["status"] = times["realm_numbers"] if listed else NEVER
            _write_due_row(realm_id, times, strikes)
        return
    if _due.len() >= WATCHED_MAX and not deployed:
        logger.warning(f"activity: {WATCHED_MAX} realms are watched already; "
                       f"{realm_id if listed else 'a realm that is not listed'} is not")
        return
    _due.insert(realm_id, f"{now if listed else NEVER} {now}")


def forget(realm_id: str) -> None:
    """The realm left the feed: its kept answers go, so that it starts from a new baseline if it comes back. Its due
    times stay until they are due."""
    _snapshots.remove(realm_id)


def watch_every_realm(now: int) -> None:
    """Watch the realms that are not watched yet: those that predate the feed, and the unlisted ones that predate their
    place in it. Run after an upgrade."""
    from_id = 1
    while from_id:
        page = RealmRecord.load_some(from_id, 50)
        for record in page:
            standing = activity.standing(record)
            if standing is not None:
                watch(record.id, now, standing == activity.LISTED)
        from_id = int(page[-1]._id) + 1 if len(page) == 50 else 0


# ── The tick ───────────────────────────────────────────────────────────


def due_batch(now: int, batch: int) -> list:
    """``(realm id, [reads due])`` for at most ``batch`` realms, the most overdue first."""
    due = []
    # The calls a tick makes are bounded; this scan of every watched realm is not, and is cheap at today's size.
    for realm_id, row in _due.items():
        if realm_id in _in_flight:
            continue
        times = _due_times(row)
        reads = [read for read in READS if times[read] <= now]
        if reads:
            due.append((min(times[read] for read in reads), realm_id, reads))
    due.sort()
    return [(realm_id, reads) for _, realm_id, reads in due[:batch]]


def poll_tick(now: int, read):
    """Generator: poll the realms that are due. ``read(realm_id, name)`` returns the inter-canister call to yield.

    The batch's due times move on before the first call, so a realm that fails waits for its next due time, and a
    tick that overlaps a slow one picks other realms. A realm whose call is out is skipped until it returns."""
    activity.prune(now)
    settings = config()
    batch = due_batch(now, settings["batch"])
    for realm_id, reads in batch:
        _move_due_times(realm_id, reads, now, settings)
    for realm_id, reads in batch:
        if not _polled(realm_id):
            continue
        answers, oversized = {}, False
        _in_flight.add(realm_id)
        try:
            for name in reads:
                answers[name], over = yield from _ask(read, realm_id, name)
                oversized = oversized or over
        finally:
            _in_flight.discard(realm_id)
        try:
            if oversized:
                _strike(realm_id, now, settings)
            _keep(realm_id, answers, now)
        except Exception as e:
            _log_failure(logger.error, "keeping", realm_id, RealmRecord["id", realm_id], e)


def _polled(realm_id: str) -> bool:
    """Whether to call the realm. One gone from the registry stops being watched, its due times with it; one that is
    unlisted is watched for ``realm_numbers`` only (``watch``)."""
    if activity.standing(RealmRecord["id", realm_id]) is not None:
        return True
    forget(realm_id)
    _due.remove(realm_id)
    return False


def _ask(read, realm_id: str, name: str):
    """Generator: ``(answer, oversized)``: the realm's answer to the read ``name``, or None when there is none to keep,
    and whether the reply was above the read's cap."""
    try:
        result = yield read(realm_id, name)
    except Exception as e:
        _log_failure(logger.warning, name, realm_id, RealmRecord["id", realm_id], e)
        return None, False
    if _reply_bytes(result) > _REPLY_MAX[name]:
        logger.warning(f"activity: {_named(realm_id, RealmRecord['id', realm_id])} {name}: "
                       f"the reply is above {_REPLY_MAX[name]} bytes")
        return None, True
    try:
        return parse_answer(name, result), False
    except Exception as e:
        _log_failure(logger.warning, name, realm_id, RealmRecord["id", realm_id], e)
        return None, False


def _reply_bytes(result) -> int:
    text = result.get("Ok") if isinstance(result, dict) else result
    return len(text.encode("utf-8", "surrogatepass")) if isinstance(text, str) else 0


def _strike(realm_id: str, now: int, settings: dict) -> None:
    """One more strike against a realm whose reply was above its cap: its reads are due again after their interval
    times two to the strikes, or DROPPED_S from STRIKES_MAX on. An unlisted realm's ``status`` stays NEVER."""
    times, strikes = _due_row(realm_id, now)
    strikes += 1
    if times["status"] != NEVER:
        times["status"] = now + _interval(settings["status_every"], strikes)
    times["realm_numbers"] = now + _interval(settings["numbers_every"], strikes)
    _write_due_row(realm_id, times, strikes)
    logger.warning(f"activity: {_named(realm_id, RealmRecord['id', realm_id])}: strike {strikes} of {STRIKES_MAX}")


def _interval(every: int, strikes: int) -> int:
    return DROPPED_S if strikes >= STRIKES_MAX else every * 2**strikes


def _keep(realm_id: str, answers: dict, now: int) -> None:
    """Keep each answer, then compare it with the one kept before (none: this one is the baseline). Kept first, so an
    entry that fails to be written is lost once, never written again at the next poll."""
    record = RealmRecord["id", realm_id]  # read again: the realm may have changed while the calls were out
    standing = activity.standing(record)
    if standing is None:
        return
    kept = json.loads(_snapshots.get(realm_id) or "{}")
    changes = []
    for name, answer in answers.items():
        if answer is None:
            continue
        if kept.get(name) is not None:
            changes.append((name, kept[name], answer))
        kept[name] = answer
    _snapshots.insert(realm_id, json.dumps(kept, ensure_ascii=False, separators=(",", ":")))
    for name, before, answer in changes:
        try:
            if standing == activity.UNLISTED:
                if name == "realm_numbers":
                    activity.unlisted_numbers_changed(before, answer, now)
            elif name == "status":
                activity.status_changed(record, before, answer, now)
            else:
                activity.numbers_changed(record, before, answer, now)
        except Exception as e:
            _log_failure(logger.error, name, realm_id, record, e)


def parse_answer(name: str, result):
    """The fields the feed compares, from a ``read`` reply (an inter-canister result holding JSON text, measured
    against its cap before), or None when the realm refused the read or answered something else."""
    if isinstance(result, dict):
        if result.get("Err") is not None:
            return None
        result = result.get("Ok")
    reply = reply_json.loads(result)
    if not reply.get("ok"):
        return None
    if name == "status":
        return {"version": _short(reply["version"]), "stage": _short(reply["status"]), "name": _short(reply["name"])}
    # A demo realm shows a head count of its own; the members it counts are the ones that join. A release before
    # v0.8.0 answers members, proposals and votes only: what it leaves out is None, never compared.
    members = reply.get("members_counted") if reply.get("members_simulated") else reply.get("members")
    departments = reply.get("departments")
    if departments is not None:
        names = {_short(d["name"]) for d in departments}
        departments = sorted(names) if len(names) <= DEPARTMENTS_MAX else None
    return {
        "members": _count(members),
        "proposals": _count(reply.get("proposals")),
        "votes": _count(reply.get("votes")),
        "tenders_open": _count(reply.get("tenders_open")),
        "departments": departments,
    }


def _count(value):
    """A count from 0 to COUNT_MAX, or None (not compared) when the realm left it out or answered one out of range."""
    if value is None:
        return None
    count = int(value)
    return count if 0 <= count <= COUNT_MAX else None


def _short(value) -> str:
    """A realm's text as the feed keeps it: without control characters or lone surrogates (which no stable map can
    store), at most NAME_MAX characters. Whatever a realm answers, an entry about it then fits its 1,024 characters
    (two names, each escaped to at most twice its length)."""
    kept = (c for c in str(value) if c >= " " and not "\x7f" <= c <= "\x9f" and not "\ud800" <= c <= "\udfff")
    return "".join(kept)[: activity.NAME_MAX]


def _due_times(row: str) -> dict:
    status_due, numbers_due = row.split()[:2]
    return {"status": int(status_due), "realm_numbers": int(numbers_due)}


def _due_row(realm_id: str, now: int) -> tuple:
    """``(due times, strikes)`` of a realm: "<status due> <realm_numbers due>[ <strikes>]" (a row of a release before
    strikes has none), or both due now and none for a realm with no row."""
    row = _due.get(realm_id) or f"{now} {now}"
    parts = row.split()
    return _due_times(row), int(parts[2]) if len(parts) > 2 else 0


def _write_due_row(realm_id: str, times: dict, strikes: int) -> None:
    _due.insert(realm_id, f"{times['status']} {times['realm_numbers']}" + (f" {strikes}" if strikes else ""))


def _move_due_times(realm_id: str, reads: list, now: int, settings: dict) -> None:
    times, strikes = _due_row(realm_id, now)
    if "status" in reads:
        times["status"] = now + _interval(settings["status_every"], strikes)
    if "realm_numbers" in reads:
        times["realm_numbers"] = now + _interval(settings["numbers_every"], strikes)
    _write_due_row(realm_id, times, strikes)
