"""The activity feed: what changed in the realms, for the portal's Activity panel. An unlisted realm is never named.

An entry is data, never text: its ``kind``, the realm it is about, its ``values`` and ``at`` (unix seconds). The
panel words it in the visitor's language. Five kinds are one line a day, updated in place: a realm's counts
(``realm_day``: new proposals, votes, tenders and members), the listed realms' sums (``network_day``), the unlisted
realms' sums (``unlisted_day``), and how many unlisted realms were created and removed (``unlisted_created``,
``unlisted_removed``).

Entries come from the registry's own records (a realm listed or removed, a GOS version published) and from the
poller (api.activity_poll), which hands over each realm answer with the one it kept before.

An entry about a realm shows only while the registry lists that realm. The one exception is ``realm_removed``, which is
written only for a realm the feed showed for SHOWN_MIN at least. A listing with no canister is never in the feed.

Unlisted realms are in the feed without anything that tells which realm it is about: how many were created in a day
(``unlisted_created``) and removed (``unlisted_removed``), and what all of them together did (``unlisted_day``: one
line, so that nobody can follow one realm through it). Anyone can read the feed, so what these entries leave out is
never stored in them: no realm id or name, no department's name, and as ``at`` only the start of the (UTC) day, since a
time to the second could be matched with the creation of a canister. A listed realm that becomes unlisted writes no
entry: its name leaves the directory at that moment.

It keeps KEEP_DAYS days and at most KEEP_MAX entries, pruned when an entry is added and at every tick of the poller.
Entries are deleted oldest first and only there (``prune``), so the live ones are the ids from ``_oldest_id()`` to
``ActivityEntry.max_id()``.

Any canister can register itself as a realm, so what one realm puts in the feed is bounded: at most REALM_MAX entries
about it at once besides its day lines (one a day), each under one of its keys (``_realm_keys``), a new one written
only when one of those is free; one ``realm_listed`` while the feed holds its listing, so listing a realm again writes
nothing and adds nothing to the network's count of realms; and a ``realm_removed`` only for a realm shown long enough.
Nothing in an unlisted realm's entries tells whose they are, so they have no bound per realm: all of them together are
three lines a day, and a realm registered and removed again and again only makes a line's count larger.

A day line keeps the id of its first count while its ``at`` moves on, so on a busy day it sits below newer entries. A
realm's line shows on the page that holds it; the two sums are added to every page that shows their day.
"""

import json

from _cdk import ic
from core.models import ActivityEntry, RealmRecord, VersionInfo
from ic_python_logging import get_logger

logger = get_logger("activity")

DAY = 86_400
KEEP_DAYS = 30
KEEP_MAX = 1_000
PAGE_MAX = 50
# A realm's own line, and the unlisted realms' (which can be a single realm's), say how many members are new from this
# many a day; fewer count towards the network line only (a listed realm's), or are not said (an unlisted one's).
MEMBERS_MIN = 5
NAME_MAX = 128
REALM_MAX = 10
SHOWN_MIN = DAY

# realm_numbers field -> the count a day line adds up
_COUNTS = (("proposals", "proposals"), ("votes", "votes"), ("tenders_open", "tenders"), ("members", "members"))
# status field -> the kind of entry its change writes
_STATUS_CHANGES = (("version", "realm_upgraded"), ("stage", "stage_changed"), ("name", "realm_renamed"))

# What the feed takes a realm for (``standing``)
LISTED = "listed"
UNLISTED = "unlisted"
# The sums shown on every page that shows their day
_DAY_SUMS = ("network_day", "unlisted_day")


def standing(record):
    """LISTED (the feed may name the realm), UNLISTED (it counts without its name), or None: no realm, or a listing with
    no canister behind it, which is not in the feed at all."""
    if record is None or record.publisher:
        return None
    return UNLISTED if record.unlisted else LISTED


def shows(record) -> bool:
    """Whether the feed may name this realm: one the registry lists, with a canister behind it."""
    return standing(record) == LISTED


# ── What the registry knows itself ─────────────────────────────────────


def realm_listed(record, at: int) -> None:
    """A realm joined the directory: registered listed, or listed again after it was unlisted. Once only while the
    feed holds its listing: then nothing is written, and the network's count of realms is not added to."""
    if shows(record) and not any(entry.kind == "realm_listed" for entry in _entries_about(record.id)):
        if _add("realm_listed", record.id, record.name, at, {}):
            _add_counts(f"network_day/{at // DAY}", "network_day", "", "", at, {"realms": 1})


def unlisted_created(at: int) -> None:
    """A new realm registered unlisted: one more in the day's line. Takes no record: nothing about the realm goes into
    the line."""
    _count_unlisted("unlisted_created", at)


def realm_removed(record, at: int) -> None:
    """A realm left the registry, after the feed showed it for SHOWN_MIN at least."""
    if shows(record) and at - _shown_since(record) >= SHOWN_MIN:
        _add("realm_removed", record.id, record.name, at, {})
    elif standing(record) == UNLISTED:
        _count_unlisted("unlisted_removed", at)


def _count_unlisted(kind: str, at: int) -> None:
    """One more unlisted realm in the line ``kind`` of the day."""
    _add_counts(f"{kind}/{at // DAY}", kind, "", "", _day_start(at), {"realms": 1})


def _shown_since(record) -> int:
    """When the feed began to show the realm: ``shown_since``, or its registration for a realm stored before that was
    kept."""
    return int(record.shown_since or 0) or int(record.created_at or 0)


def version_released(version: str, notes_url: str, at: int) -> None:
    """A GOS version was published."""
    _add("version_released", "", "", at, {"version": version, "notes": notes_url})


def version_published(version: str, backend_wasm_url: str) -> None:
    """``publish_version`` is about to store ``version``: its entry, unless the catalog has the version already (a
    republish), dated by the IC's clock (``time.time()`` reads 0 in this canister), with its release page when the
    wasm is a GitHub release asset. Called from that update, which the feed must never fail."""
    try:
        if VersionInfo["id", version] is None:
            version_released(version, release_notes_url(backend_wasm_url), int(ic.time() / 1_000_000_000))
    except Exception as e:
        logger.error(f"activity: version {version}: {e}")


def release_notes_url(asset_url: str) -> str:
    """The GitHub release page of a release asset (``…/releases/download/<tag>/<file>``), or "" for another URL."""
    repo, marker, rest = (asset_url or "").partition("/releases/download/")
    tag = rest.split("/", 1)[0]
    if not (marker and tag and repo.startswith("https://github.com/")):
        return ""
    return f"{repo}/releases/tag/{tag}"


# ── What a realm answered (api.activity_poll) ──────────────────────────


def status_changed(record, before: dict, after: dict, at: int) -> None:
    """Entries for what changed between two answers to the realm's ``status`` read. A value set for the first time (a
    realm in setup has no name yet) is not a change."""
    for field, kind in _STATUS_CHANGES:
        if before[field] and after[field] and after[field] != before[field]:
            _add(kind, record.id, record.name, at, {field: after[field], "previous": before[field]})


def numbers_changed(record, before: dict, after: dict, at: int) -> None:
    """Entries for what changed between two answers to the realm's ``realm_numbers`` read: departments created or
    removed, one entry each, and what its counts grew by, added to the realm's line and the network's for the day.
    A field either answer lacks (None: a release before v0.8.0) is not compared."""
    if before.get("departments") is not None and after.get("departments") is not None:
        for department in sorted(set(after["departments"]) - set(before["departments"])):
            _add("department_created", record.id, record.name, at, {"department": department[:NAME_MAX]})
        for department in sorted(set(before["departments"]) - set(after["departments"])):
            _add("department_removed", record.id, record.name, at, {"department": department[:NAME_MAX]})
    counts = _grown(before, after)
    if counts:
        day = at // DAY
        _add_counts(f"realm_day/{record.id}/{day}", "realm_day", record.id, record.name, at, counts)
        _add_counts(f"network_day/{day}", "network_day", "", "", at, counts)


def unlisted_numbers_changed(before: dict, after: dict, at: int) -> None:
    """What an unlisted realm's counts grew by between two answers, and how many departments are new, added to the
    unlisted realms' line for the day. Takes no record: nothing about the realm goes into the line."""
    counts = _grown(before, after)
    if before.get("departments") is not None and after.get("departments") is not None:
        created = len(set(after["departments"]) - set(before["departments"]))
        if created:
            counts["departments"] = created
    if counts:
        _add_counts(f"unlisted_day/{at // DAY}", "unlisted_day", "", "", _day_start(at), counts)


def _grown(before: dict, after: dict) -> dict:
    """The counts that grew between two answers, by how much. One either answer lacks is not compared."""
    counts = {}
    for field, count in _COUNTS:
        if before.get(field) is None or after.get(field) is None:
            continue
        grown = after[field] - before[field]
        if grown > 0:
            counts[count] = grown
    return counts


# ── Reading the feed ───────────────────────────────────────────────────


def list_activity(from_id: int, count: int) -> dict:
    """A page of entries, newest first: ``from_id`` and the ``count`` - 1 before it (0 is the newest). Pass ``next``
    back as from_id; it is null on the last page. An entry the feed does not show is left out, so a page can be short
    while ``next`` is set."""
    count = max(1, min(int(count or PAGE_MAX), PAGE_MAX))
    newest = ActivityEntry.max_id()
    oldest = _oldest_id()
    start = min(int(from_id or newest), newest)
    stop = max(oldest, start - count + 1)
    shown_realms = {}
    entries = []
    for entry_id in range(start, stop - 1, -1):
        entry = ActivityEntry.load(str(entry_id))
        view = _view(entry, shown_realms) if entry is not None else None
        if view is not None:
            entries.append(view)
    # The sums of each day the page shows, wherever their ids put them (the portal drops one it has already).
    for day in sorted({view["at"] // DAY for view in entries}, reverse=True):
        for kind in _DAY_SUMS:
            line = ActivityEntry["key", f"{kind}/{day}"]
            if line is None or any(view["id"] == int(line._id) for view in entries):
                continue
            view = _view(line, shown_realms)
            if view is not None:
                entries.append(view)
    return {"success": True, "entries": entries, "next": stop - 1 if stop - 1 >= oldest else None}


def _view(entry, shown_realms: dict):
    """The entry as the panel reads it, or None when the feed does not show it."""
    realm_id = entry.realm_id or ""
    if realm_id and entry.kind != "realm_removed":
        if realm_id not in shown_realms:
            shown_realms[realm_id] = shows(RealmRecord["id", realm_id])
        if not shown_realms[realm_id]:
            return None
    values = json.loads(entry.values or "{}")
    if entry.kind in ("realm_day", "unlisted_day"):
        if values.get("members", 0) < MEMBERS_MIN:
            values.pop("members", None)
        if not any(values.values()):
            return None
    return {
        "id": int(entry._id),
        "kind": entry.kind,
        "realm_id": realm_id,
        "realm_name": entry.realm_name or "",
        "at": entry.at or 0,
        "values": values,
    }


# ── Storage ────────────────────────────────────────────────────────────


def _day_start(at: int) -> int:
    return int(at) // DAY * DAY


def _add(kind: str, realm_id: str, realm_name: str, at: int, values: dict, key=None) -> bool:
    """Write an entry; True when it was written. One about a realm with no ``key`` of its own (a day line has one)
    takes a free key of the realm's (``_realm_keys``), and is not written when the realm has none free."""
    if key is None and realm_id:
        key = next((k for k in _realm_keys(realm_id) if ActivityEntry["key", k] is None), None)
        if key is None:
            return False
    ActivityEntry(key=key, kind=kind, realm_id=realm_id, realm_name=(realm_name or "")[:NAME_MAX], at=int(at),
                  values=json.dumps(values, ensure_ascii=False))
    prune(at)
    return True


def _realm_keys(realm_id: str) -> list:
    """The keys of the REALM_MAX entries about a realm the feed holds at once, besides its day lines."""
    return [f"realm/{realm_id}/{n}" for n in range(REALM_MAX)]


def _entries_about(realm_id: str) -> list:
    """The entries the feed holds under the realm's keys."""
    return [entry for entry in (ActivityEntry["key", k] for k in _realm_keys(realm_id)) if entry is not None]


def _add_counts(key: str, kind: str, realm_id: str, realm_name: str, at: int, counts: dict) -> None:
    """Add ``counts`` to the line ``key`` (one a day), which its first count creates."""
    entry = ActivityEntry["key", key]
    if entry is None:
        _add(kind, realm_id, realm_name, at, counts, key=key)
        return
    values = json.loads(entry.values or "{}")
    for name, n in counts.items():
        values[name] = values.get(name, 0) + n
    entry.values = json.dumps(values)
    entry.at = int(at)


def _oldest_id() -> int:
    return ActivityEntry.max_id() - ActivityEntry.count() + 1


def prune(now: int) -> None:
    """Drop the oldest entries while there are more than KEEP_MAX or they are older than KEEP_DAYS days."""
    cutoff = now - KEEP_DAYS * DAY
    while ActivityEntry.count() > 0:
        oldest = ActivityEntry.load(str(_oldest_id()))
        if oldest is None or (ActivityEntry.count() <= KEEP_MAX and (oldest.at or 0) >= cutoff):
            return
        oldest.delete()
