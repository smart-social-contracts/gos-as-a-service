"""Listings: realms publish their own, listing publishers own listings with no canister."""

import json

import pytest

import _cdk as basilisk

from installer_sim import MemoryMap, empty
from api import activity_poll, listings
from api.listings import (
    get_listing_details,
    list_listings,
    looks_like_principal,
    publish_listing,
)
from api.registry import (
    count_registered_realms,
    get_registered_realm,
    list_registered_realms,
    register_realm_by_caller,
    registration_ids,
    remove_registered_realm,
)
from core.env_config import apply_env_config
from core.models import RealmRecord

mock_ic = basilisk.ic

PUBLISHER = "62e75-t5hl5-jtm6x-nkw6a-jcykv-zr4pr-eohoq-mg53n-7meud-v7op3-fqe"
REALM = "q5b2e-vqaaa-aaaas-qhbrq-cai"
STRANGER = "2vxsx-fae"
NOW = 1_792_000_000.0
ZONE = {"h3_index": "86394600fffffff", "user_count": 40, "location_name": "Centre"}


@pytest.fixture(autouse=True)
def _fresh():
    empty(RealmRecord)
    listings.init_details(MemoryMap())
    apply_env_config({"listing_publishers": [PUBLISHER], "installer_id": ""})
    mock_ic.is_controller.return_value = False
    yield
    mock_ic.is_controller.return_value = False


def _register_realm(realm_id=REALM, name="Harbour Town"):
    mock_ic.caller.return_value = realm_id
    result = register_realm_by_caller(name, "https://example.org")
    assert result["success"], result


def _publish(payload, caller=PUBLISHER, controller=False):
    return publish_listing(payload, caller, controller, NOW)


def test_principal_text_is_recognised_by_its_checksum():
    assert looks_like_principal(REALM)
    assert looks_like_principal(PUBLISHER)
    assert looks_like_principal(STRANGER)
    assert looks_like_principal("aaaaa-aa")
    assert not looks_like_principal(REALM.replace("q", "1"))
    assert not looks_like_principal("harbour")
    assert not looks_like_principal("san-francisco")
    assert not looks_like_principal("cape-town-commons")
    assert not looks_like_principal("amber-sky")
    assert not looks_like_principal("river-dusk")
    assert not looks_like_principal("2vxsx-fad")


def test_principal_shaped_words_are_valid_ids():
    assert _publish({"id": "amber-sky", "name": "Amber Sky"})["success"]
    refused = _publish({"id": "2vxsx-fae", "name": "Squatter"})
    assert not refused["success"]


def test_publisher_creates_a_listing_without_a_canister():
    result = _publish({
        "id": "harbour", "name": "Harbour", "stage": "beta", "users_count": 900,
        "last_activity_at": 1_791_000_000, "manifesto": "Tejo " * 100, "zones": [ZONE],
    })
    assert result == {"success": True, "id": "harbour", "revision": 1}

    page = list_listings(1, 50)
    (summary,) = page["listings"]
    assert summary["id"] == "harbour"
    assert summary["canister_id"] == ""
    assert summary["url"] == ""
    assert summary["stage"] == "beta"
    assert summary["users_count"] == 900
    assert summary["revision"] == 1
    assert len(summary["manifesto_preview"]) == listings.PREVIEW_CHARS
    assert page["next"] is None

    details = get_listing_details(["harbour"])["listings"]["harbour"]
    assert details["manifesto"].startswith("Tejo")
    assert details["zones"] == [ZONE]


def test_listing_ids_cannot_look_like_canisters():
    result = _publish({"id": REALM, "name": "Fake Harbour Town"})
    assert not result["success"]
    assert RealmRecord[REALM] is None
    assert not _publish({"id": "Harbour!", "name": "x"})["success"]


def test_only_listing_publishers_create_listings_without_a_canister():
    result = _publish({"id": "harbour", "name": "Harbour"}, caller=STRANGER)
    assert not result["success"]
    assert RealmRecord["harbour"] is None


def test_a_listing_belongs_to_its_publisher():
    _publish({"id": "harbour", "name": "Harbour"})
    apply_env_config({"listing_publishers": [PUBLISHER, STRANGER]})
    result = _publish({"id": "harbour", "name": "Taken"}, caller=STRANGER)
    assert not result["success"]
    assert RealmRecord["harbour"].name == "Harbour"


def test_a_realm_publishes_its_own_listing():
    _register_realm()
    result = _publish({
        "name": "Harbour Town", "stage": "alpha", "users_count": 1_250,
        "manifesto": "Una ciutat oberta.", "zones": [ZONE],
    }, caller=REALM)
    assert result["success"], result

    (summary,) = list_listings(1, 50)["listings"]
    assert summary["canister_id"] == REALM
    assert summary["url"] == "https://example.org"
    assert summary["users_count"] == 1_250


def test_a_realm_must_register_before_publishing():
    assert not _publish({"name": "Unregistered"}, caller=REALM)["success"]


def test_publishers_cannot_edit_a_canister_realm():
    _register_realm()
    result = _publish({"id": REALM, "users_count": 1})
    assert not result["success"]


def test_revision_moves_only_with_details():
    _publish({"id": "harbour", "name": "Harbour", "manifesto": "a"})
    assert _publish({"id": "harbour", "users_count": 5})["revision"] == 1
    assert _publish({"id": "harbour", "zones": [ZONE]})["revision"] == 2
    assert get_listing_details(["harbour"])["listings"]["harbour"]["manifesto"] == "a"
    assert _publish({"id": "harbour", "manifesto": "a", "zones": [ZONE], "users_count": 6})["revision"] == 2


def test_background_and_its_credit_are_listed():
    photo = "https://epywb-ryaaa-aaaas-qg7za-cai.icp0.io/listings/harbour/background.jpg?v=1"
    source = "https://commons.wikimedia.org/wiki/File:Harbour.jpg"
    assert _publish({
        "id": "harbour", "name": "Harbour", "background": photo,
        "background_credit": "Photo: Someone, CC BY-SA 4.0", "background_source": source,
    })["success"]
    summary = list_listings(1, 10)["listings"][0]
    assert summary["background"] == photo
    assert summary["background_credit"] == "Photo: Someone, CC BY-SA 4.0"
    assert summary["background_source"] == source

    for key in ("background", "background_source"):
        refused = _publish({"id": "harbour", key: "http://example.org/x.jpg"})
        assert not refused["success"] and key in refused["error"]


def test_crc32_and_base32_match_the_stdlib():
    import base64
    import zlib

    for data in (b"", b"\x00", b"realm registry", bytes(range(256))):
        assert listings._crc32(data) == zlib.crc32(data)
        text = base64.b32encode(data).decode().lower().rstrip("=")
        assert listings._b32decode(text) == data


def test_zones_append_and_cap():
    _publish({"id": "harbour", "name": "Harbour", "zones": [ZONE]})
    other = dict(ZONE, h3_index="86394601fffffff")
    _publish({"id": "harbour", "zones": [other], "zones_append": True})
    zones = get_listing_details(["harbour"])["listings"]["harbour"]["zones"]
    assert [z["h3_index"] for z in zones] == [ZONE["h3_index"], other["h3_index"]]

    too_many = [ZONE] * (listings.ZONES_MAX + 1)
    result = _publish({"id": "harbour", "zones": too_many})
    assert not result["success"]
    assert len(get_listing_details(["harbour"])["listings"]["harbour"]["zones"]) == 2


@pytest.mark.usefixtures("registry_test_build")  # can_test_mode is the test build's (AGENTS.md, "Build variants")
def test_a_registry_that_may_run_in_test_mode_takes_local_images_and_no_other_http_ones():
    """A local stack serves its files at http://<canister>.localhost:<port>/ and has no https: its globe showed the
    cities without their photos (2 Dec 2026)."""
    local = "http://74rwa-a3777-77775-aaaia-cai.localhost:8001/listings/harbour/background.jpg?v=1"
    logo = "http://localhost:8001/listings/harbour/logo.svg"
    assert not _publish({"id": "harbour", "name": "Harbour", "background": local})["success"]
    apply_env_config({"can_test_mode": True})
    assert _publish({"id": "harbour", "name": "Harbour", "background": local, "logo": logo})["success"]
    summary = list_listings(1, 10)["listings"][0]
    assert (summary["background"], summary["logo"]) == (local, logo)
    for key, value in (("background", "http://example.org/x.jpg"), ("logo", "http://evil.example/localhost/x.png"),
                       ("logo", "http://localhost.example.org/x.png"), ("logo", "http://x.localhost:80a/x.png"),
                       ("logo", "http://user@x.localhost:8001/x.png"),
                       ("background_source", "http://localhost:8001/File:x.jpg")):
        refused = _publish({"id": "harbour", key: value})
        assert not refused["success"] and key in refused["error"], value


def test_rejected_publish_writes_nothing():
    result = _publish({"id": "porto", "name": "Porto", "zones": [{"h3_index": "nope"}]})
    assert not result["success"]
    assert RealmRecord["porto"] is None


@pytest.mark.parametrize("fields,error", [
    ({"stage": "live"}, "stage"),
    ({"logo": "http://x/logo.png"}, "logo"),
    ({"logo": "ftp://x/logo.png"}, "logo"),
    ({"manifesto": "x" * 8001}, "manifesto"),
    ({"name": ""}, "name"),
    ({"name": "x" * 1000}, "name is longer than"),
    ({"zones": "everywhere"}, "zones must be a list"),
    ({"zones": ["here"]}, "each zone must be an object"),
    ({"zones": [{**ZONE, "user_count": -1}]}, "user_count must not be negative"),
])
@pytest.mark.usefixtures("registry_test_build")
def test_bad_values_are_rejected(fields, error):
    apply_env_config({"can_test_mode": True})  # which takes local http images, and no other address that is not https
    refused = _publish({"id": "porto", "name": "Porto", **fields})
    apply_env_config({"can_test_mode": False})
    assert not refused["success"] and error in refused["error"]
    assert RealmRecord["porto"] is None


def test_an_update_with_an_empty_name_keeps_the_name():
    _publish({"id": "porto", "name": "Porto"})
    assert _publish({"id": "porto", "name": " ", "users_count": 3})["success"]
    assert (RealmRecord["porto"].name, RealmRecord["porto"].users_count) == ("Porto", 3)


def test_counts_and_times_beyond_their_bounds_are_refused_and_change_nothing():
    _register_realm()
    assert _publish({"users_count": 1_250, "last_activity_at": 1_791_000_000}, caller=REALM)["success"]

    for payload, message in [
        ({"users_count": 10**20}, "users_count is at most 10000000000"),
        ({"users_count": 10**10 + 1}, "users_count is at most 10000000000"),
        ({"last_activity_at": int(NOW) + 2 * 86_400}, "last_activity_at is a time to come"),
        ({"zones": [{**ZONE, "user_count": 10**20}]}, "user_count is at most 10000000000"),
    ]:
        result = _publish(payload, caller=REALM)
        assert not result["success"] and message in result["error"], (payload, result)

    (summary,) = list_listings(1, 50)["listings"]
    assert (summary["users_count"], summary["last_activity_at"]) == (1_250, 1_791_000_000)
    assert get_listing_details([REALM])["listings"][REALM]["zones"] == []
    assert _publish({"users_count": 10**10}, caller=REALM)["success"]  # a demo realm's head count of the world


def test_a_count_stored_beyond_the_bound_is_answered_within_it(registry):
    RealmRecord(id=REALM, name="Harbour Town", created_at=NOW, listing_status="live", users_count=10**20)

    (realm,) = [r for r in registry.list_realms() if r["id"] == REALM]
    assert realm["users_count"] == 10**10
    assert registry.get_realm(REALM)["Ok"]["users_count"] == 10**10


def test_pages_follow_the_cursor():
    for i in range(7):
        _publish({"id": f"city-{i}", "name": f"City {i}"})
    seen, cursor = [], 1
    while cursor is not None:
        page = list_listings(cursor, 3)
        seen += [s["id"] for s in page["listings"]]
        cursor = page["next"]
    assert seen == [f"city-{i}" for i in range(7)]


def test_details_batch_is_bounded():
    assert not get_listing_details([f"x-{i}" for i in range(11)])["success"]
    assert get_listing_details(["missing"])["listings"] == {}


def _zones(count):
    """Zones whose texts are all characters past ASCII, so that each takes about 2,400 bytes as stored."""
    return [{"h3_index": f"8839540ad{n:06x}f", "name": "🏛" * 80, "location_name": "🌊" * 80, "zone_type": "🗺" * 32}
            for n in range(count)]


def test_a_listings_details_take_at_most_their_bytes_and_a_refusal_keeps_the_ones_stored():
    assert _publish({"id": "harbour", "name": "Harbour", "zones": [ZONE]})["success"]

    result = _publish({"id": "harbour", "zones": _zones(200)})  # about 480,000 bytes

    assert not result["success"] and "a listing keeps at most 400000" in result["error"], result
    assert get_listing_details(["harbour"])["listings"]["harbour"]["zones"] == [ZONE]
    assert len(listings._details.get("harbour")) < 1_000


def test_a_reply_of_details_carries_at_most_a_million_bytes_and_names_the_rest():
    ids = ["harbour-1", "harbour-2", "harbour-3"]
    for listing_id in ids:
        assert _publish({"id": listing_id, "name": "Harbour", "zones": _zones(145)})["success"]
        assert 333_334 <= len(listings._details.get(listing_id)) <= 400_000

    first = get_listing_details(ids)

    assert sorted(first["listings"]) == ids[:2] and first["rest"] == ids[2:]
    assert sum(len(json.dumps(d, separators=(",", ":"))) for d in first["listings"].values()) <= 1_000_000
    again = get_listing_details(first["rest"])
    assert sorted(again["listings"]) == ids[2:] and again["rest"] == []


def test_remove_requires_the_owner():
    _publish({"id": "harbour", "name": "Harbour", "zones": [ZONE]})
    mock_ic.caller.return_value = STRANGER
    assert not remove_registered_realm("harbour")["success"]
    mock_ic.caller.return_value = PUBLISHER
    assert remove_registered_realm("harbour")["success"]
    assert RealmRecord["harbour"] is None
    assert listings._details.get("harbour") is None


def test_strangers_cannot_remove_or_hijack_a_realm():
    _register_realm()
    mock_ic.caller.return_value = STRANGER
    assert not remove_registered_realm(REALM)["success"]
    result = register_realm_by_caller("Hijacked", "https://evil.example", realm_id_override=REALM)
    assert not result["success"]
    assert RealmRecord[REALM].name == "Harbour Town"


def test_installer_and_controllers_may_register_for_a_realm():
    apply_env_config({"installer_id": "installer-principal"})
    mock_ic.caller.return_value = "installer-principal"
    assert register_realm_by_caller("Via installer", "", realm_id_override=REALM)["success"]
    mock_ic.caller.return_value = STRANGER
    mock_ic.is_controller.return_value = True
    assert remove_registered_realm(REALM)["success"]


def test_publishers_config_round_trip():
    apply_env_config({"listing_publishers": f"{PUBLISHER}, {STRANGER}"})
    from core.env_config import get_listing_publishers

    assert get_listing_publishers() == [PUBLISHER, STRANGER]
    with pytest.raises(ValueError):
        apply_env_config({"listing_publishers": [PUBLISHER] * 5})


def test_list_json_is_serialisable():
    _publish({"id": "harbour", "name": "Harbour"})
    assert json.loads(json.dumps(list_listings(1, 10)))["listings"][0]["id"] == "harbour"


def test_a_realm_publishes_its_figures_as_its_backend_sends_them():
    """The payload realms-gos sends (``api/listing.py``, realms-gos#736): no ``id``, so it is the caller's; the logo only
    when it is an https URL; no ``last_activity_at`` of the clock, only of a change."""
    _register_realm()
    sent = {"name": "Harbour Town", "users_count": 17, "stage": "alpha", "logo": "https://x.icp0.io/harbour/logo.png",
            "last_activity_at": 1_791_000_000}
    assert _publish(sent, caller=REALM) == {"success": True, "id": REALM, "revision": 0}
    (summary,) = list_listings(1, 50)["listings"]
    assert (summary["users_count"], summary["stage"], summary["logo"], summary["last_activity_at"]) == (
        17, "alpha", "https://x.icp0.io/harbour/logo.png", 1_791_000_000)

    without_logo = {key: value for key, value in sent.items() if key != "logo"} | {"users_count": 18}
    assert _publish(without_logo, caller=REALM)["success"]
    (summary,) = list_listings(1, 50)["listings"]
    assert (summary["users_count"], summary["logo"]) == (18, "https://x.icp0.io/harbour/logo.png")  # a field left out is kept


def test_a_realm_in_setup_cannot_publish_a_stage_the_registry_does_not_have():
    """So the realm publishes nothing until it has launched: ``setup`` is no stage."""
    _register_realm()
    assert not _publish({"stage": "setup", "users_count": 1}, caller=REALM)["success"]


# ── Unlisted realms ────────────────────────────────────────────────────

OTHER_REALM = "ryjl3-tyaaa-aaaaa-aaaba-cai"
INSTALLER = "uxrrr-q7777-77774-qaaaq-cai"


def _register_by_installer(realm_id, name, unlisted):
    apply_env_config({"installer_id": INSTALLER})
    mock_ic.caller.return_value = INSTALLER
    result = register_realm_by_caller(name, "https://example.org", realm_id_override=realm_id, unlisted=unlisted)
    assert result["success"], result


def test_a_realm_the_installer_registers_is_in_the_feed_however_many_register_themselves(monkeypatch):
    def watched():
        return {realm_id for realm_id, _reads in activity_poll.due_batch(2**40, 10)}

    monkeypatch.setattr(activity_poll, "WATCHED_MAX", 0)
    mock_ic.caller.return_value = OTHER_REALM
    assert register_realm_by_caller("Harbour Town", "https://example.org")["success"]
    _register_by_installer(REALM, "Quiet Cove", unlisted=None)
    assert watched() == {REALM}
    _register_by_installer(OTHER_REALM, "Harbour Town", unlisted=None)  # it had registered itself before
    assert watched() == {REALM, OTHER_REALM}


def _listed_ids():
    return [summary["id"] for summary in list_listings(1, 50)["listings"]]


def test_a_realm_the_installer_registers_unlisted_is_left_out_of_the_directory_from_the_start():
    """The deploy manifest's realm.unlisted reaches the registry with the registration, before the realm has published
    anything: the globe never shows it, even while the founder is still setting it up."""
    _register_by_installer(REALM, "Quiet Cove", unlisted=True)
    _register_by_installer(OTHER_REALM, "Harbour Town", unlisted=None)

    page = list_listings(1, 50)
    assert [summary["id"] for summary in page["listings"]] == [OTHER_REALM]
    assert page["unlisted"] == 1
    assert [realm["id"] for realm in list_registered_realms()] == [OTHER_REALM]
    assert get_listing_details([REALM, OTHER_REALM])["listings"].keys() == {OTHER_REALM}
    # Unlisted, not private: whoever has its address still reaches it, and the count is public.
    assert get_registered_realm(REALM)["realm"]["name"] == "Quiet Cove"
    assert count_registered_realms() == 2


def test_a_registration_that_does_not_say_keeps_what_the_record_says():
    _register_by_installer(REALM, "Quiet Cove", unlisted=True)
    _register_by_installer(REALM, "Quiet Cove", unlisted=None)  # a retry, or the realm's own realm_register
    assert RealmRecord[REALM].unlisted is True
    _register_by_installer(REALM, "Quiet Cove", unlisted=False)
    assert RealmRecord[REALM].unlisted is False


def test_a_realm_unlists_itself_and_comes_back_through_its_listing():
    _register_realm()
    assert _publish({"name": "Harbour Town", "stage": "alpha", "zones": [ZONE]}, caller=REALM)["success"]
    assert _listed_ids() == [REALM]

    assert _publish({"unlisted": True}, caller=REALM)["success"]
    assert _listed_ids() == [] and list_listings(1, 50)["unlisted"] == 1
    assert get_listing_details([REALM])["listings"] == {}

    assert _publish({"users_count": 3}, caller=REALM)["success"]  # a realm that does not say keeps it
    assert _listed_ids() == []

    assert _publish({"unlisted": False}, caller=REALM)["success"]
    assert _listed_ids() == [REALM] and list_listings(1, 50)["unlisted"] == 0
    assert get_listing_details([REALM])["listings"][REALM]["zones"][0]["h3_index"] == ZONE["h3_index"]


def test_unlisted_is_true_or_false():
    _register_realm()
    for wrong in ("yes", 1, None):
        refused = _publish({"unlisted": wrong}, caller=REALM)
        assert not refused["success"] and "unlisted" in refused["error"]
    assert RealmRecord[REALM].unlisted is False


def test_a_listing_publisher_unlists_its_own_listing():
    assert _publish({"id": "harbour", "name": "Harbour", "unlisted": True})["success"]
    assert _listed_ids() == []


def test_pages_skip_unlisted_rows_and_count_them():
    """A page is short while ``next`` is set; the counts over the pages add up to every unlisted listing."""
    for i in range(5):
        assert _publish({"id": f"town-{i}", "name": f"Town {i}", "unlisted": i % 2 == 0})["success"]
    seen, unlisted, cursor = [], 0, 1
    while cursor is not None:
        page = list_listings(cursor, 2)
        seen += [summary["id"] for summary in page["listings"]]
        unlisted += page["unlisted"]
        cursor = page["next"]
    assert seen == ["town-1", "town-3"]
    assert unlisted == 3


def test_registration_ids_read_both_forms():
    assert registration_ids("fe|||be") == ("fe", "be", None)
    assert registration_ids("fe|tok|nft") == ("fe", "", None)  # a realm registering itself
    assert registration_ids('{"frontend_canister_id": "fe", "backend_canister_id": "be"}') == ("fe", "be", None)
    assert registration_ids('{"frontend_canister_id": "fe", "backend_canister_id": "be", "unlisted": true}') == (
        "fe", "be", True)
    assert registration_ids('{"backend_canister_id": "be", "unlisted": "yes"}') == ("", "be", None)
    assert registration_ids("{}") == ("", "", None)
    assert registration_ids("") == ("", "", None)


_DUMPS = json.dumps


def _canister_json(monkeypatch):
    """json.dumps as the canister's Python writes it: a character past ASCII as it is, not as a \\u escape."""

    def dumps(*args, **kwargs):
        kwargs["ensure_ascii"] = False
        return _DUMPS(*args, **kwargs)

    monkeypatch.setattr(json, "dumps", dumps)


def test_a_listings_details_are_bounded_in_utf8_bytes(monkeypatch):
    _canister_json(monkeypatch)
    zone = dict(ZONE, location_name="\U0001F600" * 80)
    zones = [dict(zone, h3_index=f"8639460{n:08x}"[:15]) for n in range(listings.ZONES_MAX)]
    details = json.dumps({"manifesto": "\U0001F600" * listings.MANIFESTO_MAX, "zones": zones})
    assert len(details) < listings.DETAILS_BYTES_MAX < len(details.encode())  # under in characters, over in bytes

    result = _publish({"id": "harbour", "name": "Harbour", "manifesto": "\U0001F600" * listings.MANIFESTO_MAX,
                       "zones": zones})

    assert not result["success"] and "bytes; a listing keeps at most" in result["error"]


def test_a_details_reply_is_bounded_in_utf8_bytes(monkeypatch):
    _canister_json(monkeypatch)
    for listing_id in ("harbour", "inlet"):
        assert _publish({"id": listing_id, "name": listing_id, "manifesto": "\U0001F600" * 2000})["success"]
    monkeypatch.setattr(listings, "REPLY_BYTES_MAX", 10_000)  # each takes about 8,000 bytes, 2,000 characters

    reply = get_listing_details(["harbour", "inlet"])

    assert list(reply["listings"]) == ["harbour"] and reply["rest"] == ["inlet"]
