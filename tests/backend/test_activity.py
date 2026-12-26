"""The activity feed: the registry polls its realms on a timer and keeps what changed (api.activity_poll,
api.activity); what an unlisted realm does is kept without its name. A tick is driven here as the canister drives it:
each call it yields is answered by a fake realm."""

import json
from unittest import mock

import pytest

import _cdk as basilisk
from ic_python_logging import clear_logs, get_logs

from installer_sim import MemoryMap, empty
from api import activity, activity_poll
from api.activity import DAY, KEEP_DAYS, KEEP_MAX, list_activity
from api.listings import publish_listing
from api.registry import register_realm_by_caller, remove_registered_realm
from core.env_config import apply_env_config, get_portal_url
from core.models import ActivityEntry, RealmRecord, RegistryConfig, VersionInfo

mock_ic = basilisk.ic

NOW = 1_791_939_600  # 2026-10-14 01:00 UTC, so that the ticks of a test up to 12 h later fall on one day
HOUR = 3600
PUBLISHER = "62e75-t5hl5-jtm6x-nkw6a-jcykv-zr4pr-eohoq-mg53n-7meud-v7op3-fqe"
BERLIN = "q5b2e-vqaaa-aaaas-qhbrq-cai"
TOKYO = "rrkah-fqaaa-aaaaa-aaaaq-cai"
NAIROBI = "ryjl3-tyaaa-aaaaa-aaaba-cai"


class FakeRealm:
    """What a realm answers to read("status") and read("realm_numbers"). ``fails`` makes every call reject. Its JSON is
    written as a Basilisk realm writes it, a character past ASCII as it is; ``escapes`` writes \\u escapes instead,
    as Python's json.dumps or JavaScript would."""

    def __init__(self, name):
        self.name = name
        self.version = "0.9.1"
        self.stage = "alpha"
        self.members = 10
        self.members_counted = None  # set: a demo realm, whose ``members`` is a head count of its own
        self.proposals = 0
        self.votes = 0
        self.tenders_open = 0
        self.departments = ["Finance"]
        self.zones = []
        self.before_v080 = False  # set: realm_numbers answers members, proposals and votes only
        self.fails = False
        self.escapes = False

    def reply(self, name):
        if name == "status":
            return {"ok": True, "version": self.version, "build_variant": "production", "status": self.stage,
                    "name": self.name, "canister": "", "operations": 120}
        reply = {"ok": True, "members": self.members, "proposals": self.proposals, "votes": self.votes,
                 "proposals_open": 0, "active": 0, "active_since": 0, "zones": self.zones, "cases": 0,
                 "tenders_open": self.tenders_open,
                 "departments": [{"name": d, "description": ""} for d in self.departments]}
        if self.members_counted is not None:
            reply.update(members_simulated=True, members_counted=self.members_counted)
        if self.before_v080:
            reply = {"ok": True, "members": self.members, "proposals": self.proposals, "votes": self.votes}
        return reply


@pytest.fixture(autouse=True)
def _fresh():
    empty(RealmRecord, ActivityEntry, VersionInfo)
    for row in list(RegistryConfig.instances()):
        if row.key.startswith("activity:"):
            row.delete()
    activity_poll.init_poll(MemoryMap(), MemoryMap())
    activity_poll._in_flight.clear()
    apply_env_config({"listing_publishers": [PUBLISHER], "installer_id": ""})
    mock_ic.is_controller.return_value = False
    mock_ic.time.return_value = NOW * 1_000_000_000
    yield
    mock_ic.is_controller.return_value = False


def _register(realm_id, name, unlisted=None):
    mock_ic.caller.return_value = realm_id
    result = register_realm_by_caller(name, "https://example.org", unlisted=unlisted)
    assert result["success"], result


def _tick(now, realms):
    """Run one tick at ``now``; ``realms`` maps a realm id to its FakeRealm. Returns the calls it made."""
    tick, call = _start(now)
    return _finish(tick, call, realms)


def _start(now):
    """Start a tick at ``now`` and leave its first call unanswered: (the tick, that call, None when it made none)."""
    tick = activity_poll.poll_tick(now, lambda realm_id, name: (realm_id, name))
    return tick, next(tick, None)


def _finish(tick, call, realms):
    """Answer ``call`` and every call after it from ``realms``; the calls answered."""
    calls = []
    try:
        while call is not None:
            calls.append(call)
            realm = realms[call[0]]
            if realm.fails:
                call = tick.throw(RuntimeError("IC0503: canister trapped"))
            else:
                call = tick.send({"Ok": json.dumps(realm.reply(call[1]), ensure_ascii=realm.escapes)})
    except StopIteration:
        pass
    return calls


def _feed():
    """Every entry the feed shows, newest first, as (kind, realm name, values); once each, as the portal keeps them."""
    shown, seen, from_id = [], set(), 0
    while True:
        page = list_activity(from_id, 50)
        shown += [(e["kind"], e["realm_name"], e["values"]) for e in page["entries"] if e["id"] not in seen]
        seen |= {e["id"] for e in page["entries"]}
        if page["next"] is None:
            return shown
        from_id = page["next"]


def _stored_kinds():
    """The kinds of every entry stored, shown or not."""
    return [entry.kind for entry in ActivityEntry.instances()]


def _kinds():
    """The kinds of the entries about realms (the network's day lines left out), newest first."""
    return [kind for kind, _, _ in _feed() if kind != "network_day"]


@pytest.fixture
def berlin():
    _register(BERLIN, "Berlin")
    realm = FakeRealm("Berlin")
    _tick(NOW, {BERLIN: realm})  # the baseline: both reads were due at once
    return realm


# ── The batch ──────────────────────────────────────────────────────────


def test_a_tick_reads_the_most_overdue_realms_and_never_more_than_the_batch():
    activity_poll.set_config({"batch": 3})
    realms = {}
    for i in range(6):
        realm_id = f"realm-{i}"
        activity_poll.watch(realm_id, NOW - 100 * i)  # realm-5 has waited longest
        realms[realm_id] = FakeRealm(realm_id)
        RealmRecord(id=realm_id, name=realm_id, created_at=0.0, listing_status="live")

    calls = _tick(NOW, realms)

    assert sorted({realm_id for realm_id, _ in calls}) == ["realm-3", "realm-4", "realm-5"]
    assert len(calls) == 6  # status and realm_numbers each


def test_a_realm_is_read_again_only_when_due():
    _register(BERLIN, "Berlin")
    realm = FakeRealm("Berlin")
    assert _tick(NOW, {BERLIN: realm}) == [(BERLIN, "status"), (BERLIN, "realm_numbers")]
    assert _tick(NOW + 60, {BERLIN: realm}) == []
    assert _tick(NOW + 15 * 60, {BERLIN: realm}) == []  # status is read hourly
    assert _tick(NOW + HOUR, {BERLIN: realm}) == [(BERLIN, "status")]
    assert _tick(NOW + 6 * 3600, {BERLIN: realm}) == [(BERLIN, "status"), (BERLIN, "realm_numbers")]


def test_a_realm_that_fails_does_not_stop_the_batch(berlin):
    _register(TOKYO, "Tokyo")
    _register(NAIROBI, "Nairobi")
    tokyo, nairobi = FakeRealm("Tokyo"), FakeRealm("Nairobi")
    realms = {BERLIN: berlin, TOKYO: tokyo, NAIROBI: nairobi}
    _tick(NOW, realms)
    for realm in realms.values():
        realm.stage = "beta"
    tokyo.fails = True

    calls = _tick(NOW + HOUR, realms)  # Tokyo, in the middle of the batch, traps

    assert [realm_id for realm_id, _ in calls] == [BERLIN, TOKYO, NAIROBI]
    assert ("stage_changed", "Berlin", {"stage": "beta", "previous": "alpha"}) in _feed()
    assert ("stage_changed", "Nairobi", {"stage": "beta", "previous": "alpha"}) in _feed()
    assert _tick(NOW + HOUR + 5 * 60, realms) == []  # Tokyo waits for its next due time
    tokyo.fails = False
    assert _tick(NOW + 2 * HOUR, realms) == [(BERLIN, "status"), (TOKYO, "status"), (NAIROBI, "status")]
    assert ("stage_changed", "Tokyo", {"stage": "beta", "previous": "alpha"}) in _feed()


def test_a_realm_that_answers_without_the_read_is_skipped(berlin):
    old_release = FakeRealm("Berlin")
    old_release.reply = lambda name: {"ok": False, "error": f"unknown operation '{name}'"}
    _tick(NOW + 6 * 3600, {BERLIN: old_release})
    berlin.departments = ["Finance", "Housing"]
    _tick(NOW + 12 * 3600, {BERLIN: berlin})

    feed = _feed()  # the refused answer left the baseline as it was: only Housing is new
    assert ("department_created", "Berlin", {"department": "Housing"}) in feed
    assert "department_removed" not in _kinds()


def test_a_tick_that_overlaps_a_slow_one_picks_other_realms():
    activity_poll.set_config({"batch": 3})
    realms = {}
    for i in range(6):
        realm_id = f"realm-{i}"
        activity_poll.watch(realm_id, NOW - 100 * i)
        realms[realm_id] = FakeRealm(realm_id)
        RealmRecord(id=realm_id, name=realm_id, created_at=0.0, listing_status="live")

    slow, call = _start(NOW)  # realm-5, 4 and 3; realm-5 does not answer yet
    assert call == ("realm-5", "status")

    assert {realm_id for realm_id, _ in _tick(NOW + 60, realms)} == {"realm-0", "realm-1", "realm-2"}


def test_batch_zero_pauses_polling_while_the_calls_out_drain(berlin):
    slow, call = _start(NOW + HOUR)
    assert activity_poll.set_config({})["calls_out"] == 1
    assert activity_poll.set_config({"batch": 0})["success"]
    assert _tick(NOW + 2 * HOUR, {BERLIN: berlin}) == []
    _finish(slow, call, {BERLIN: berlin})
    assert activity_poll.set_config({})["calls_out"] == 0

    assert activity_poll.set_config({"batch": 10})["success"]
    assert _tick(NOW + 3 * HOUR, {BERLIN: berlin}) == [(BERLIN, "status")]


def test_a_realm_whose_call_is_out_is_not_called_again(berlin):
    slow, call = _start(NOW + HOUR)
    assert call == (BERLIN, "status")

    assert _tick(NOW + 2 * HOUR, {BERLIN: berlin}) == []  # due again, but its call has not returned
    _finish(slow, call, {BERLIN: berlin})
    assert _tick(NOW + 3 * HOUR, {BERLIN: berlin}) == [(BERLIN, "status")]


def test_a_reply_over_the_cap_is_refused(berlin):
    berlin.departments = ["Finance", "Housing"]
    berlin.zones = [{"h3_index": "8a1fb46622dffff", "name": "z" * 80}] * (activity_poll.REPLY_MAX // 100)
    _tick(NOW + 6 * HOUR, {BERLIN: berlin})
    assert "department_created" not in _kinds()

    berlin.zones = []
    _tick(NOW + 18 * HOUR, {BERLIN: berlin})  # read again after twice its interval: the refused reply was a strike
    assert "department_created" in _kinds()  # the refused reply left the baseline as it was


def test_a_realm_whose_replies_are_over_their_cap_is_backed_off_then_dropped(berlin):
    berlin.name = "B" * 20_000  # a status reply above STATUS_REPLY_MAX
    status_reads = []
    for hour in range(1, 31):
        calls = _tick(NOW + hour * HOUR, {BERLIN: berlin})
        status_reads += [hour for _, name in calls if name == "status"]

    assert status_reads == [1, 3, 7]  # every hour, then two, then four; then dropped
    assert _tick(NOW + 7 * HOUR + activity_poll.DROPPED_S - 60, {BERLIN: berlin}) == []
    assert _tick(NOW + 7 * HOUR + activity_poll.DROPPED_S, {BERLIN: berlin}) != []
    assert "realm_renamed" not in _stored_kinds()


def test_a_realm_listed_again_or_registered_again_is_read_no_sooner_than_it_was_due(berlin):
    publish_listing({"unlisted": True}, BERLIN, False, float(NOW + 60))
    publish_listing({"unlisted": False}, BERLIN, False, float(NOW + 120))
    assert _tick(NOW + 180, {BERLIN: berlin}) == []

    mock_ic.caller.return_value = BERLIN
    assert remove_registered_realm(BERLIN)["success"]
    _register(BERLIN, "Berlin")
    assert _tick(NOW + 300, {BERLIN: berlin}) == []

    # Listed again, its status read is due with its realm_numbers, no sooner than that was due.
    assert _tick(NOW + HOUR, {BERLIN: berlin}) == []
    assert sorted(_tick(NOW + 6 * HOUR, {BERLIN: berlin})) == [(BERLIN, "realm_numbers"), (BERLIN, "status")]


def test_at_most_a_thousand_realms_are_watched():
    for i in range(1_005):
        activity_poll.watch(f"realm-{i}", NOW)

    assert len(activity_poll.due_batch(NOW, 2_000)) == 1_000


def test_an_entry_that_fails_is_lost_once_and_the_others_are_written(berlin, monkeypatch):
    berlin.version, berlin.departments = "0.9.2", ["Finance", "Housing"]

    def refused(*args):
        raise RuntimeError("entry refused")

    monkeypatch.setattr(activity, "status_changed", refused)
    _tick(NOW + 6 * HOUR, {BERLIN: berlin})
    monkeypatch.undo()
    _tick(NOW + 7 * HOUR, {BERLIN: berlin})

    assert _kinds() == ["department_created", "realm_listed"]


def test_an_answer_that_cannot_be_kept_writes_no_entry(berlin):
    class Full(MemoryMap):
        def insert(self, key, value):
            raise ValueError("value too large")

    full = Full()
    full.data = dict(activity_poll._snapshots.data)  # Berlin's baseline
    activity_poll.init_poll(activity_poll._due, full)
    berlin.stage = "beta"
    _tick(NOW + HOUR, {BERLIN: berlin})
    _tick(NOW + 2 * HOUR, {BERLIN: berlin})

    assert "stage_changed" not in _kinds()


# ── What the feed shows ────────────────────────────────────────────────


def test_the_first_answer_is_only_kept(berlin):
    assert _feed() == [("network_day", "", {"realms": 1}), ("realm_listed", "Berlin", {})]


def test_status_changes_are_entries(berlin):
    berlin.version, berlin.stage, berlin.name = "0.9.2", "beta", "Berlin-Mitte"
    _tick(NOW + HOUR, {BERLIN: berlin})

    feed = _feed()
    assert ("realm_upgraded", "Berlin", {"version": "0.9.2", "previous": "0.9.1"}) in feed
    assert ("stage_changed", "Berlin", {"stage": "beta", "previous": "alpha"}) in feed
    assert ("realm_renamed", "Berlin", {"name": "Berlin-Mitte", "previous": "Berlin"}) in feed


def test_a_name_given_in_setup_is_not_a_rename():
    _register(BERLIN, "Berlin")
    realm = FakeRealm("")
    _tick(NOW, {BERLIN: realm})
    realm.name = "Berlin"
    _tick(NOW + HOUR, {BERLIN: realm})

    assert "realm_renamed" not in _kinds()


def test_a_long_rename_is_cut_and_written_once():
    _register(BERLIN, "Berlin")
    realm = FakeRealm("柏\x01" * 300)
    _tick(NOW, {BERLIN: realm})
    realm.name, realm.version = "林" * 600, "0.9.2"
    _tick(NOW + HOUR, {BERLIN: realm})
    _tick(NOW + 2 * HOUR, {BERLIN: realm})

    assert _kinds() == ["realm_renamed", "realm_upgraded", "realm_listed"]
    assert ("realm_renamed", "Berlin", {"name": "林" * 128, "previous": "柏" * 128}) in _feed()


def test_whatever_a_realm_answers_is_kept_within_a_snapshot_row():
    _register(BERLIN, "Berlin")
    realm = FakeRealm("🏛" * 600)
    realm.version = realm.stage = "🏛" * 600
    realm.departments = [f"{i:03d}" + "🏛" * 600 for i in range(activity_poll.DEPARTMENTS_MAX)]
    _tick(NOW, {BERLIN: realm})

    kept = activity_poll._snapshots.get(BERLIN)
    assert len(kept.encode()) <= 32_000  # the map's max_value_size (main.py)
    assert len(json.loads(kept)["realm_numbers"]["departments"]) == activity_poll.DEPARTMENTS_MAX


def test_a_realm_with_more_departments_than_kept_has_them_compared_no_more(berlin, monkeypatch):
    monkeypatch.setattr(activity, "REALM_MAX", 1000)  # every change is written, so what is compared shows
    names = [f"Dept {i:02d}" for i in range(activity_poll.DEPARTMENTS_MAX)]
    berlin.departments = names
    _tick(NOW + 6 * HOUR, {BERLIN: berlin})  # at the cap: compared
    assert ("department_removed", "Berlin", {"department": "Finance"}) in _feed()
    before = len(_feed())

    for step, departments in enumerate([names + ["Arts"], names + ["Arts", "Zoo"], names[:-1], names[:-2]], 2):
        berlin.departments = departments
        _tick(NOW + 6 * step * HOUR, {BERLIN: berlin})

    # Past the cap nothing is compared, so no name cut off the list shows as removed; back at it, comparing resumes.
    assert _feed()[: len(_feed()) - before] == [("department_removed", "Berlin", {"department": "Dept 48"})]


def test_a_count_out_of_range_is_not_compared(berlin):
    berlin.members, berlin.proposals = activity_poll.COUNT_MAX + 1, -1
    _tick(NOW + 6 * HOUR, {BERLIN: berlin})
    berlin.members, berlin.proposals = 20, 2
    _tick(NOW + 12 * HOUR, {BERLIN: berlin})
    assert [values for kind, _, values in _feed() if kind == "realm_day"] == []

    berlin.members, berlin.proposals = 26, 3
    _tick(NOW + 18 * HOUR, {BERLIN: berlin})
    assert [values for kind, _, values in _feed() if kind == "realm_day"] == [{"members": 6, "proposals": 1}]


def test_a_lone_surrogate_is_read_as_the_replacement_character_before_it_is_stored(berlin):
    berlin.name = "Ber\ud800lin"
    berlin.departments = ["Finance", "Arts\udfff"]
    _tick(NOW + 6 * HOUR, {BERLIN: berlin})

    activity_poll._snapshots.get(BERLIN).encode()  # a stable map stores UTF-8, which has no lone surrogate
    assert all(entry.values.encode() for entry in ActivityEntry.instances())
    assert ("department_created", "Berlin", {"department": "Arts\ufffd"}) in _feed()
    assert ("realm_renamed", "Berlin", {"name": "Ber\ufffdlin", "previous": "Berlin"}) in _feed()


def test_an_answer_written_with_escapes_is_kept_as_the_characters_they_stand_for(berlin):
    berlin.escapes = True
    berlin.departments = ["Finance", "Arts \U0001F3A8"]  # written as \\ud83c\\udfa8: two surrogates if decoded as is
    _tick(NOW + 6 * HOUR, {BERLIN: berlin})

    assert ("department_created", "Berlin", {"department": "Arts \U0001F3A8"}) in _feed()
    assert BERLIN not in activity_poll._in_flight


def test_departments_created_and_removed_are_one_entry_each(berlin):
    berlin.departments = ["Housing", "Transport"]
    _tick(NOW + 6 * 3600, {BERLIN: berlin})

    feed = _feed()
    assert ("department_created", "Berlin", {"department": "Housing"}) in feed
    assert ("department_created", "Berlin", {"department": "Transport"}) in feed
    assert ("department_removed", "Berlin", {"department": "Finance"}) in feed


def test_the_counts_of_a_day_are_one_line_per_realm(berlin):
    berlin.proposals, berlin.votes = 2, 30
    _tick(NOW + 6 * 3600, {BERLIN: berlin})
    berlin.proposals, berlin.votes, berlin.tenders_open = 3, 41, 1
    _tick(NOW + 12 * 3600, {BERLIN: berlin})

    day_lines = [values for kind, name, values in _feed() if kind == "realm_day"]
    assert day_lines == [{"proposals": 3, "votes": 41, "tenders": 1}]


def test_a_realm_before_v0_8_0_still_counts_what_it_answers():
    _register(BERLIN, "Berlin")
    realm = FakeRealm("Berlin")
    realm.before_v080 = True
    _tick(NOW, {BERLIN: realm})
    realm.proposals, realm.votes, realm.members = 2, 30, 16
    _tick(NOW + 6 * 3600, {BERLIN: realm})

    assert [values for kind, _, values in _feed() if kind == "realm_day"] == [{"members": 6, "proposals": 2, "votes": 30}]
    assert "department_removed" not in _kinds()


def test_the_next_day_starts_a_new_line(berlin):
    berlin.proposals = 1
    _tick(NOW + 6 * 3600, {BERLIN: berlin})
    berlin.proposals = 3
    _tick(NOW + 30 * 3600, {BERLIN: berlin})

    day_lines = [values for kind, name, values in _feed() if kind == "realm_day"]
    assert day_lines == [{"proposals": 2}, {"proposals": 1}]


def test_new_members_show_on_the_realm_line_from_five_a_day(berlin):
    berlin.members += 3
    _tick(NOW + 6 * 3600, {BERLIN: berlin})
    assert [kind for kind in _kinds() if kind == "realm_day"] == []
    assert ("network_day", "", {"realms": 1, "members": 3}) in _feed()

    berlin.members += 2
    _tick(NOW + 12 * 3600, {BERLIN: berlin})
    assert ("realm_day", "Berlin", {"members": 5}) in _feed()


def test_a_demo_realm_counts_the_members_it_counts_not_its_head_count():
    _register(BERLIN, "Berlin")
    demo = FakeRealm("Berlin")
    demo.members, demo.members_counted = 3_400_000, 4
    _tick(NOW, {BERLIN: demo})
    demo.members, demo.members_counted = 3_500_000, 10
    _tick(NOW + 6 * 3600, {BERLIN: demo})

    assert ("realm_day", "Berlin", {"members": 6}) in _feed()


def test_the_network_line_sums_the_day(berlin):
    _register(TOKYO, "Tokyo")
    tokyo = FakeRealm("Tokyo")
    _tick(NOW, {TOKYO: tokyo})
    berlin.members, berlin.votes = berlin.members + 7, 4
    tokyo.members, tokyo.proposals = tokyo.members + 2, 1
    _tick(NOW + 6 * 3600, {BERLIN: berlin, TOKYO: tokyo})

    network = [values for kind, _, values in _feed() if kind == "network_day"]
    assert network == [{"realms": 2, "members": 9, "votes": 4, "proposals": 1}]


def test_realms_listed_and_removed_and_versions_released():
    _register(BERLIN, "Berlin")
    activity.version_published(
        "0.9.2", "https://github.com/smart-social-contracts/realms-gos/releases/download/v0.9.2/realm_backend.wasm.gz")
    mock_ic.caller.return_value = BERLIN
    mock_ic.time.return_value = (NOW + DAY) * 1_000_000_000  # shown for a day
    assert remove_registered_realm(BERLIN)["success"]

    feed = _feed()
    assert ("realm_removed", "Berlin", {}) in feed
    assert ("version_released", "", {
        "version": "0.9.2",
        "notes": "https://github.com/smart-social-contracts/realms-gos/releases/tag/v0.9.2"}) in feed
    assert "realm_listed" not in _kinds()  # an entry about a realm shows while the registry lists it
    [released] = [e for e in list_activity(0, 50)["entries"] if e["kind"] == "version_released"]
    assert released["at"] == NOW  # the IC's clock: time.time() reads 0 on the canister


def _network_realms():
    return sum(values.get("realms", 0) for kind, _, values in _feed() if kind == "network_day")


def test_a_realm_registered_and_removed_again_and_again_is_listed_once_and_its_removals_not_shown():
    for i in range(50):
        mock_ic.time.return_value = (NOW + 60 * i) * 1_000_000_000
        _register(BERLIN, f"Berlin {i}")
        mock_ic.caller.return_value = BERLIN
        assert remove_registered_realm(BERLIN)["success"]

    assert _stored_kinds() == ["realm_listed", "network_day"]  # its listing, hidden while it is gone
    assert _network_realms() == 1

    _register(TOKYO, "Tokyo")
    mock_ic.time.return_value = (NOW + 60 * 50 + DAY) * 1_000_000_000
    mock_ic.caller.return_value = TOKYO
    assert remove_registered_realm(TOKYO)["success"]
    assert _kinds() == ["realm_removed"]  # shown for a day, so its removal is


def test_a_realm_unlisted_and_listed_again_and_again_is_listed_once(berlin):
    for i in range(50):
        assert publish_listing({"unlisted": True}, BERLIN, False, float(NOW + 2 * i))["success"]
        assert publish_listing({"unlisted": False}, BERLIN, False, float(NOW + 2 * i + 1))["success"]

    assert _kinds() == ["realm_listed"]
    assert _network_realms() == 1


def test_the_feed_holds_a_bounded_number_of_entries_about_one_realm(berlin):
    _register(TOKYO, "Tokyo")
    for hour in range(1, 31):  # a new name at every hourly status read
        berlin.name = f"Berlin {hour}"
        _tick(NOW + hour * HOUR, {BERLIN: berlin, TOKYO: FakeRealm("Tokyo")})

    about_berlin = [name for kind, name, _ in _feed() if kind != "network_day" and name.startswith("Berlin")]
    assert len(about_berlin) == activity.REALM_MAX
    assert ("realm_listed", "Tokyo", {}) in _feed()


# ── Unlisted realms: in the feed, never named ──────────────────────────


@pytest.fixture
def hidden():
    """An unlisted realm, polled once: its baseline."""
    _register(BERLIN, "Berlin", unlisted=True)
    realm = FakeRealm("Berlin")
    _tick(NOW, {BERLIN: realm})
    return realm


def _day_line():
    """The values of the unlisted realms' day lines the feed shows, newest first."""
    return [values for kind, _, values in _feed() if kind == "unlisted_day"]


def test_a_new_unlisted_realm_is_counted_without_its_name():
    _register(BERLIN, "Berlin", unlisted=True)

    assert _feed() == [("unlisted_created", "", {"realms": 1})]


def test_an_unlisted_realm_removed_is_counted_without_its_name():
    _register(BERLIN, "Berlin", unlisted=True)
    assert remove_registered_realm(BERLIN)["success"]

    assert _feed() == [("unlisted_removed", "", {"realms": 1}), ("unlisted_created", "", {"realms": 1})]
    # No longer watched: never called again, and its row goes once it is due.
    assert _tick(NOW + 30 * DAY, {BERLIN: FakeRealm("Berlin")}) == []
    assert activity_poll.due_batch(NOW + 60 * DAY, 10) == []


def test_unlisted_realms_created_and_removed_are_one_line_a_day_each():
    _register(BERLIN, "Berlin", unlisted=True)
    mock_ic.time.return_value = (NOW + HOUR) * 1_000_000_000
    _register(TOKYO, "Tokyo", unlisted=True)
    mock_ic.time.return_value = (NOW + DAY) * 1_000_000_000
    for realm_id in (BERLIN, TOKYO):
        mock_ic.caller.return_value = realm_id
        assert remove_registered_realm(realm_id)["success"]
    _register(BERLIN, "Berlin", unlisted=True)

    today, tomorrow = NOW // DAY * DAY, NOW // DAY * DAY + DAY
    assert [(e["kind"], e["at"], e["values"]) for e in list_activity(0, 50)["entries"]] == [
        ("unlisted_created", tomorrow, {"realms": 1}),
        ("unlisted_removed", tomorrow, {"realms": 2}),
        ("unlisted_created", today, {"realms": 2}),
    ]


def test_an_unlisted_realm_registered_and_removed_again_and_again_pushes_nothing_out_of_the_feed():
    _register(TOKYO, "Tokyo")
    for i in range(activity.KEEP_MAX // 2 + 1):  # an entry each would be more than the feed keeps
        _register(BERLIN, f"Berlin {i}", unlisted=True)
        mock_ic.caller.return_value = BERLIN
        assert remove_registered_realm(BERLIN)["success"]

    assert sorted(_stored_kinds()) == ["network_day", "realm_listed", "unlisted_created", "unlisted_removed"]
    assert ("realm_listed", "Tokyo", {}) in _feed()


def test_an_unlisted_realm_is_asked_for_its_numbers_only():
    _register(BERLIN, "Berlin", unlisted=True)
    realm = FakeRealm("Berlin")

    assert _tick(NOW, {BERLIN: realm}) == [(BERLIN, "realm_numbers")]
    assert _tick(NOW + HOUR, {BERLIN: realm}) == []
    assert _tick(NOW + 6 * HOUR, {BERLIN: realm}) == [(BERLIN, "realm_numbers")]
    assert activity_poll.due_batch(NOW + 20 * 365 * DAY, 10) == [(BERLIN, ["realm_numbers"])]


def test_what_unlisted_realms_do_in_a_day_is_one_line_for_all_of_them(hidden):
    _register(TOKYO, "Tokyo", unlisted=True)
    tokyo = FakeRealm("Tokyo")
    _tick(NOW + 60, {TOKYO: tokyo})
    hidden.proposals, hidden.votes, hidden.departments = 2, 8, ["Finance", "Housing"]
    tokyo.proposals, tokyo.votes, tokyo.tenders_open = 1, 4, 1
    _tick(NOW + 6 * HOUR + 60, {BERLIN: hidden, TOKYO: tokyo})

    assert _day_line() == [{"proposals": 3, "votes": 12, "tenders": 1, "departments": 1}]
    assert "network_day" not in _stored_kinds()  # the listed realms' sum is theirs alone


def test_the_next_day_starts_a_new_line_for_unlisted_realms(hidden):
    hidden.votes = 1
    _tick(NOW + 6 * HOUR, {BERLIN: hidden})
    hidden.votes = 3
    _tick(NOW + 30 * HOUR, {BERLIN: hidden})

    assert _day_line() == [{"votes": 2}, {"votes": 1}]


def test_a_few_new_members_of_unlisted_realms_are_not_said(hidden):
    hidden.members += 3
    _tick(NOW + 6 * HOUR, {BERLIN: hidden})
    assert _day_line() == []  # nothing else to say either, and the page is not broken by it

    hidden.members += 2
    _tick(NOW + 12 * HOUR, {BERLIN: hidden})
    assert _day_line() == [{"members": 5}]


def test_a_department_an_unlisted_realm_closes_is_not_said(hidden):
    hidden.departments = []
    _tick(NOW + 6 * HOUR, {BERLIN: hidden})

    assert "unlisted_day" not in _stored_kinds()


def test_nothing_stored_or_shown_tells_which_unlisted_realm_it_is(hidden):
    hidden.name, hidden.version, hidden.stage = "Berlin-Mitte", "0.9.2", "beta"
    hidden.departments, hidden.votes = ["Finance", "Secret Society"], 5
    _tick(NOW + 6 * HOUR + 17, {BERLIN: hidden})
    mock_ic.time.return_value = (NOW + 7 * HOUR + 23) * 1_000_000_000
    assert remove_registered_realm(BERLIN)["success"]

    entries = list(ActivityEntry.instances())
    assert sorted(entry.kind for entry in entries) == ["unlisted_created", "unlisted_day", "unlisted_removed"]
    stored = [[entry.key or "", entry.realm_id or "", entry.realm_name or "", entry.values] for entry in entries]
    for text in (json.dumps(stored), json.dumps(list_activity(0, 50))):
        for telling in (BERLIN, "Berlin", "Mitte", "Secret", "Finance", "0.9.2", "beta"):
            assert telling not in text
    # A time to the second could be matched with the creation of a canister: only the day is kept.
    assert {entry.at for entry in entries} == {NOW // DAY * DAY}


@pytest.mark.parametrize("step", ["read", "entry", "listing", "removal"])
def test_the_log_never_names_an_unlisted_realm(hidden, monkeypatch, step):
    lines = []
    for level in ("warning", "error"):
        monkeypatch.setattr(activity_poll.logger, level, lines.append)

    def refused(*args):
        raise RuntimeError(f"canister {BERLIN} (Berlin) refused")

    if step == "read":
        tick, _ = _start(NOW + 6 * HOUR)
        with pytest.raises(StopIteration):
            tick.throw(RuntimeError(f"IC0503: canister {BERLIN} trapped"))
    elif step == "entry":
        monkeypatch.setattr(activity, "unlisted_numbers_changed", refused)
        hidden.votes = 1
        _tick(NOW + 6 * HOUR, {BERLIN: hidden})
    elif step == "listing":
        monkeypatch.setattr(activity, "unlisted_created", refused)
        activity_poll.listing_changed(RealmRecord[BERLIN], None, NOW)
    else:
        monkeypatch.setattr(activity, "realm_removed", refused)
        assert remove_registered_realm(BERLIN)["success"]

    assert len(lines) == 1
    assert BERLIN not in lines[0] and "Berlin" not in lines[0]


def test_an_unlisted_realm_registering_again_is_created_once():
    _register(BERLIN, "Berlin", unlisted=True)
    _register(BERLIN, "Berlin", unlisted=True)
    _register(BERLIN, "Berlin")  # does not say: stays unlisted

    assert _feed() == [("unlisted_created", "", {"realms": 1})]


def test_a_realm_that_becomes_unlisted_leaves_the_feed_without_a_word(berlin):
    berlin.stage = "beta"
    _tick(NOW + HOUR, {BERLIN: berlin})
    before = _stored_kinds()

    assert publish_listing({"unlisted": True}, BERLIN, False, float(NOW + HOUR + 60))["success"]
    assert _stored_kinds() == before  # an entry now would tell which realm went unlisted
    assert _feed() == [("network_day", "", {"realms": 1})]  # a sum, which names no realm


def test_what_a_realm_did_while_listed_is_not_counted_among_the_unlisted(berlin):
    berlin.votes = 7  # not read yet when the realm becomes unlisted
    publish_listing({"unlisted": True}, BERLIN, False, float(NOW + 60))
    assert _tick(NOW + 120, {BERLIN: berlin}) == []  # read no sooner than it was due
    assert _tick(NOW + 6 * HOUR, {BERLIN: berlin}) == [(BERLIN, "realm_numbers")]  # a new baseline
    assert _day_line() == []

    berlin.votes = 9
    _tick(NOW + 12 * HOUR, {BERLIN: berlin})
    assert _day_line() == [{"votes": 2}]


def test_what_a_realm_did_while_unlisted_is_not_said_under_its_name(hidden):
    hidden.votes, hidden.stage = 7, "beta"
    publish_listing({"unlisted": False}, BERLIN, False, float(NOW + 60))
    _tick(NOW + 120, {BERLIN: hidden})
    _tick(NOW + 7 * HOUR, {BERLIN: hidden})

    assert _feed() == [
        ("network_day", "", {"realms": 1}), ("realm_listed", "Berlin", {}), ("unlisted_created", "", {"realms": 1})]


def test_each_page_carries_the_unlisted_line_of_its_days(hidden):
    hidden.votes = 4
    _tick(NOW + 6 * HOUR, {BERLIN: hidden})
    for i in range(60):
        activity.version_released(f"0.{i}.0", "", NOW + i)

    page = list_activity(0, 50)["entries"]
    assert [e["values"] for e in page if e["kind"] == "unlisted_day"] == [{"votes": 4}]
    assert len(page) == 51


def test_a_realm_listed_again_starts_from_a_new_baseline(berlin):
    publish_listing({"unlisted": True}, BERLIN, False, float(NOW + 60))
    _tick(NOW + HOUR, {BERLIN: berlin})
    berlin.departments = ["Finance", "Housing"]
    publish_listing({"unlisted": False}, BERLIN, False, float(NOW + HOUR + 5 * 60))
    _tick(NOW + HOUR + 15 * 60, {BERLIN: berlin})
    _tick(NOW + 8 * HOUR, {BERLIN: berlin})

    assert _kinds() == ["realm_listed"]  # listed once while the feed holds its listing; no department_created


def test_a_listing_with_no_canister_is_never_watched_nor_shown():
    result = publish_listing({"id": "valencia-demo", "name": "València", "unlisted": False}, PUBLISHER, False, float(NOW))
    assert result["success"], result
    activity_poll.watch_every_realm(NOW)

    assert activity_poll.due_batch(NOW, 10) == []
    assert _feed() == []


@pytest.mark.parametrize("unlisted", [False, True])
def test_a_listing_with_no_canister_removed_writes_nothing(unlisted):
    listing = {"id": "valencia-demo", "name": "València", "unlisted": unlisted}
    assert publish_listing(listing, PUBLISHER, False, float(NOW))["success"]
    mock_ic.caller.return_value = PUBLISHER
    assert remove_registered_realm("valencia-demo")["success"]

    assert _stored_kinds() == []


def test_a_listed_realm_registering_again_joins_once():
    _register(BERLIN, "Berlin")
    _register(BERLIN, "Berlin", unlisted=False)

    assert _kinds() == ["realm_listed"]


def test_a_realm_listed_again_before_it_is_polled_starts_from_a_new_baseline(berlin):
    publish_listing({"unlisted": True}, BERLIN, False, float(NOW + 60))
    berlin.stage = "beta"
    publish_listing({"unlisted": False}, BERLIN, False, float(NOW + 120))
    _tick(NOW + 180, {BERLIN: berlin})
    _tick(NOW + 2 * HOUR, {BERLIN: berlin})

    assert "stage_changed" not in _kinds()


def test_a_realm_unlisted_while_its_call_is_out_writes_nothing(berlin):
    berlin.stage, berlin.votes = "beta", 3
    tick, call = _start(NOW + HOUR)
    publish_listing({"unlisted": True}, BERLIN, False, float(NOW + HOUR))
    _finish(tick, call, {BERLIN: berlin})

    assert _stored_kinds() == ["realm_listed", "network_day"]


def test_a_realm_gone_from_the_registry_is_no_longer_watched(berlin):
    RealmRecord[BERLIN].delete()
    _tick(NOW + HOUR, {BERLIN: berlin})

    assert activity_poll.due_batch(NOW + 30 * DAY, 10) == []


def test_realms_that_predate_the_feed_are_watched_after_an_upgrade():
    RealmRecord(id=BERLIN, name="Berlin", created_at=0.0, listing_status="live")
    RealmRecord(id=TOKYO, name="Tokyo", created_at=0.0, listing_status="live", unlisted=True)
    activity_poll.watch_every_realm(NOW)

    assert activity_poll.due_batch(NOW, 10) == [(BERLIN, ["status", "realm_numbers"]), (TOKYO, ["realm_numbers"])]
    assert _feed() == []  # they are not new


def test_a_realm_still_watched_as_listed_at_the_upgrade_starts_over_as_unlisted(berlin):
    """A release that did not poll unlisted realms stopped watching one only at its next due time."""
    RealmRecord[BERLIN].unlisted = True
    berlin.votes = 5
    activity_poll.watch_every_realm(NOW + 60)

    assert _tick(NOW + 60, {BERLIN: berlin}) == []  # read no sooner than it was due
    assert _tick(NOW + 6 * HOUR, {BERLIN: berlin}) == [(BERLIN, "realm_numbers")]  # a new baseline
    assert _day_line() == []


def test_every_realm_is_watched_after_an_upgrade_past_the_first_page():
    for i in range(60):
        RealmRecord(id=f"realm-{i:02d}", name=f"realm-{i:02d}", created_at=0.0, listing_status="live")
    activity_poll.watch_every_realm(NOW)

    assert len(activity_poll.due_batch(NOW, 100)) == 60


# ── Keeping and reading ────────────────────────────────────────────────


def test_entries_past_thirty_days_are_dropped(berlin):
    berlin.stage = "beta"
    _tick(NOW + HOUR, {BERLIN: berlin})
    later = NOW + (KEEP_DAYS + 1) * DAY
    berlin.stage = "production"
    _tick(later, {BERLIN: berlin})

    assert _feed() == [("stage_changed", "Berlin", {"stage": "production", "previous": "beta"})]


def test_at_most_a_thousand_entries_are_kept():
    for i in range(KEEP_MAX + 5):
        activity.version_released(f"0.{i}.0", "", NOW)

    assert ActivityEntry.count() == KEEP_MAX
    versions = [values["version"] for _, _, values in _feed()]
    assert versions[0] == f"0.{KEEP_MAX + 4}.0" and versions[-1] == "0.5.0"


def test_a_quiet_registry_still_drops_entries_past_thirty_days():
    activity.version_released("0.9.2", "", NOW)
    _tick(NOW + (KEEP_DAYS + 1) * DAY, {})

    assert _feed() == []


def test_each_page_carries_the_network_line_of_its_days(berlin):
    assert [e["kind"] for e in list_activity(0, 50)["entries"]] == ["network_day", "realm_listed"]  # once
    for i in range(60):
        activity.version_released(f"0.{i}.0", "", NOW + i)

    page = list_activity(0, 50)["entries"]
    assert [e["values"] for e in page if e["kind"] == "network_day"] == [{"realms": 1}]
    assert len(page) == 51


def test_a_republished_version_writes_nothing():
    VersionInfo(id="0.9.2", version="0.9.2", is_latest=True)
    activity.version_published("0.9.2", "")

    assert _stored_kinds() == []


def test_publishing_a_version_never_fails_for_the_feed():
    activity.version_published("0.9.3", 5)  # not a URL: no entry, and no error for publish_version

    assert _stored_kinds() == []


def test_the_feed_is_read_a_page_at_a_time_newest_first():
    for i in range(7):
        activity.version_released(f"0.{i}.0", "", NOW + i)

    first = list_activity(0, 3)
    second = list_activity(first["next"], 3)
    third = list_activity(second["next"], 3)

    assert [e["values"]["version"] for e in first["entries"]] == ["0.6.0", "0.5.0", "0.4.0"]
    assert [e["values"]["version"] for e in second["entries"]] == ["0.3.0", "0.2.0", "0.1.0"]
    assert [e["values"]["version"] for e in third["entries"]] == ["0.0.0"]
    assert third["next"] is None


def test_settings_are_checked():
    assert not activity_poll.set_config({"batch": -1})["success"]
    assert not activity_poll.set_config({"batch": 51})["success"]
    assert not activity_poll.set_config({"tick_seconds": "60"})["success"]
    assert not activity_poll.set_config({"every": 60})["success"]
    result = activity_poll.set_config({"batch": 20, "status_every": 600})
    assert result["success"]
    assert result["config"] == {"tick_seconds": 60, "batch": 20, "status_every": 600, "numbers_every": 6 * 3600}


def test_a_reply_that_is_no_json_is_logged_and_the_next_realm_is_read(berlin):
    berlin.reply = lambda name: "not an object"
    assert _tick(NOW + 6 * HOUR, {BERLIN: berlin})
    assert activity_poll.parse_answer("status", {"Err": "IC0503: canister trapped"}) is None
    assert _stored_kinds() == ["realm_listed", "network_day"]


def test_a_realm_removed_while_its_call_is_out_writes_nothing(berlin):
    berlin.stage = "beta"
    tick, call = _start(NOW + HOUR)
    remove_registered_realm(BERLIN)
    before = _stored_kinds()
    _finish(tick, call, {BERLIN: berlin})
    assert _stored_kinds() == before


def test_the_canister_polls_from_its_init_on_at_the_interval_it_is_configured_with(registry, monkeypatch):
    ic, asked = registry.ic, []
    monkeypatch.setattr(ic, "set_timer_interval", mock.Mock(side_effect=["first timer", "second timer"]))
    monkeypatch.setattr(ic, "clear_timer", mock.Mock())
    monkeypatch.setattr(registry, "_activity_timer", None)
    monkeypatch.setattr(registry, "RealmReadService", lambda realm: mock.Mock(
        read=lambda name, args: asked.append((str(realm), name, args)) or "a call"))
    registry.init_canister('{"portal_url": "https://init.example"}')
    assert get_portal_url() == "https://init.example"
    ic.clear_timer.assert_not_called()

    monkeypatch.setattr(ic.is_controller, "return_value", True)
    assert json.loads(registry.configure_activity('{"tick_seconds": 90}'))["success"]
    ic.clear_timer.assert_called_once_with("first timer")
    interval, tick = ic.set_timer_interval.call_args.args
    assert int(interval) == 90

    _register(BERLIN, "Berlin")
    assert next(tick()) == "a call"
    assert asked == [(BERLIN, "status", "{}")]
    monkeypatch.setattr(activity_poll, "poll_tick", mock.Mock(side_effect=RuntimeError("no store")))
    clear_logs()
    assert list(tick()) == []  # a failed tick is logged, and the timer goes on
    assert "activity tick: no store" in get_logs()[-1]["message"]
