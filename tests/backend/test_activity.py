"""The activity feed: the registry polls its listed realms on a timer and keeps what changed (api.activity_poll,
api.activity). A tick is driven here as the canister drives it: each call it yields is answered by a fake realm."""

import json

import pytest

import _cdk as basilisk

from api import activity, activity_poll
from api.activity import DAY, KEEP_DAYS, KEEP_MAX, list_activity
from api.listings import publish_listing
from api.registry import register_realm_by_caller, remove_registered_realm
from core.env_config import apply_env_config
from core.models import ActivityEntry, RealmRecord, RegistryConfig

mock_ic = basilisk.ic

NOW = 1_791_939_600  # 2026-10-14 01:00 UTC, so that the ticks of a test up to 12 h later fall on one day
HOUR = 3600
PUBLISHER = "62e75-t5hl5-jtm6x-nkw6a-jcykv-zr4pr-eohoq-mg53n-7meud-v7op3-fqe"
BERLIN = "q5b2e-vqaaa-aaaas-qhbrq-cai"
TOKYO = "rrkah-fqaaa-aaaaa-aaaaq-cai"
NAIROBI = "ryjl3-tyaaa-aaaaa-aaaba-cai"


class _Storage:
    def __init__(self):
        self.data = {}

    def get(self, key):
        return self.data.get(key)

    def insert(self, key, value):
        self.data[key] = value

    def remove(self, key):
        self.data.pop(key, None)

    def items(self):
        return list(self.data.items())


class FakeRealm:
    """What a realm answers to read("status") and read("realm_numbers"). ``fails`` makes every call reject."""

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
        self.before_v080 = False  # set: realm_numbers answers members, proposals and votes only
        self.fails = False

    def reply(self, name):
        if name == "status":
            return {"ok": True, "version": self.version, "build_variant": "production", "status": self.stage,
                    "name": self.name, "canister": "", "operations": 120}
        reply = {"ok": True, "members": self.members, "proposals": self.proposals, "votes": self.votes,
                 "proposals_open": 0, "active": 0, "active_since": 0, "zones": [], "cases": 0,
                 "tenders_open": self.tenders_open,
                 "departments": [{"name": d, "description": ""} for d in self.departments]}
        if self.members_counted is not None:
            reply.update(members_simulated=True, members_counted=self.members_counted)
        if self.before_v080:
            reply = {"ok": True, "members": self.members, "proposals": self.proposals, "votes": self.votes}
        return reply


@pytest.fixture(autouse=True)
def _fresh():
    for realm in list(RealmRecord.instances()):
        realm.delete()
    for entry in list(ActivityEntry.instances()):
        entry.delete()
    for row in list(RegistryConfig.instances()):
        if row.key.startswith("activity:"):
            row.delete()
    activity_poll.init_poll(_Storage(), _Storage())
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
    calls = []
    tick = activity_poll.poll_tick(now, lambda realm_id, name: (realm_id, name))
    try:
        call = next(tick)
        while True:
            calls.append(call)
            realm = realms[call[0]]
            if realm.fails:
                call = tick.throw(RuntimeError("IC0503: canister trapped"))
            else:
                call = tick.send({"Ok": json.dumps(realm.reply(call[1]))})
    except StopIteration:
        pass
    return calls


def _feed():
    """Every entry the feed shows, newest first, as (kind, realm name, values)."""
    shown, from_id = [], 0
    while True:
        page = list_activity(from_id, 50)
        shown += [(e["kind"], e["realm_name"], e["values"]) for e in page["entries"]]
        if page["next"] is None:
            return shown
        from_id = page["next"]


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
    assert remove_registered_realm(BERLIN)["success"]

    feed = _feed()
    assert ("realm_removed", "Berlin", {}) in feed
    assert ("version_released", "", {
        "version": "0.9.2",
        "notes": "https://github.com/smart-social-contracts/realms-gos/releases/tag/v0.9.2"}) in feed
    assert "realm_listed" not in _kinds()  # an entry about a realm shows while the registry lists it
    [released] = [e for e in list_activity(0, 50)["entries"] if e["kind"] == "version_released"]
    assert released["at"] == NOW  # the IC's clock: time.time() reads 0 on the canister


# ── Realms the feed never shows ────────────────────────────────────────


def test_an_unlisted_realm_is_never_read_nor_shown():
    _register(BERLIN, "Berlin", unlisted=True)
    assert _tick(NOW, {BERLIN: FakeRealm("Berlin")}) == []
    assert _feed() == []


def test_a_realm_that_becomes_unlisted_leaves_the_feed(berlin):
    berlin.stage = "beta"
    _tick(NOW + HOUR, {BERLIN: berlin})
    assert _feed()

    assert publish_listing({"unlisted": True}, BERLIN, False, float(NOW + HOUR + 60))["success"]
    assert _tick(NOW + 2 * HOUR, {BERLIN: berlin}) == []
    assert _feed() == [("network_day", "", {"realms": 1})]  # a sum, which names no realm


def test_a_realm_listed_again_starts_from_a_new_baseline(berlin):
    publish_listing({"unlisted": True}, BERLIN, False, float(NOW + 60))
    _tick(NOW + HOUR, {BERLIN: berlin})
    berlin.departments = ["Finance", "Housing"]
    publish_listing({"unlisted": False}, BERLIN, False, float(NOW + HOUR + 5 * 60))
    _tick(NOW + HOUR + 15 * 60, {BERLIN: berlin})
    _tick(NOW + 8 * HOUR, {BERLIN: berlin})

    assert _kinds() == ["realm_listed", "realm_listed"]


def test_a_listing_with_no_canister_is_never_watched_nor_shown():
    result = publish_listing({"id": "valencia-demo", "name": "València", "unlisted": False}, PUBLISHER, False, float(NOW))
    assert result["success"], result
    activity_poll.watch_every_realm(NOW)

    assert activity_poll.due_batch(NOW, 10) == []
    assert _feed() == []


def test_realms_that_predate_the_feed_are_watched_after_an_upgrade():
    RealmRecord(id=BERLIN, name="Berlin", created_at=0.0, listing_status="live")
    RealmRecord(id=TOKYO, name="Tokyo", created_at=0.0, listing_status="live", unlisted=True)
    activity_poll.watch_every_realm(NOW)

    assert activity_poll.due_batch(NOW, 10) == [(BERLIN, ["status", "realm_numbers"])]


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
    assert not activity_poll.set_config({"batch": 0})["success"]
    assert not activity_poll.set_config({"tick_seconds": "60"})["success"]
    assert not activity_poll.set_config({"every": 60})["success"]
    result = activity_poll.set_config({"batch": 20, "status_every": 600})
    assert result["success"]
    assert result["config"] == {"tick_seconds": 60, "batch": 20, "status_every": 600, "numbers_every": 6 * 3600}
