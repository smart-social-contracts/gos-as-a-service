"""Realm listings: what the registry directory and globe show about each realm.

A realm canister publishes its own listing (the listing id is its principal).
A listing with no canister behind it is published by a principal named in the
``listing_publishers`` config and belongs to that publisher.

A listing's summary lives on its ``RealmRecord``; its details (manifesto and
zones) live in a separate stable map keyed by listing id, read one listing at
a time, and carry a revision so readers only fetch them again when it changes.

An unlisted listing (``unlisted``, which its publisher sets) is left out of the
pages and the details: the directory and the globe never show it, and a page
says only how many it left out. Unlisted is not private: the realm itself, its
``get_realm`` and its slug still answer anyone who has its address.
"""

import json

from api import activity, activity_poll
from core.env_config import get_installer_id, get_listing_publishers, is_can_test_mode
from core.models import RealmRecord

STAGES = ("alpha", "beta", "production", "deprecation", "terminated")
PAGE_MAX = 50
DETAILS_BATCH_MAX = 10
# The most a listing's manifesto and zones take as stored, in UTF-8 bytes: the listing_details map's max_value_size
# (main.py). The canister's json writes a character past ASCII as it is, in up to four bytes, so its length in
# characters is not its size.
DETAILS_BYTES_MAX = 400_000
# The most details one get_listing_details reply carries, well within the IC's limit on a reply (2 MiB as an update).
REPLY_BYTES_MAX = 1_000_000
PREVIEW_CHARS = 280
MANIFESTO_MAX = 8000
ZONES_MAX = 1000
# The most people a listing or one of its zones counts: more than the world has (a demo realm's head count goes up to
# realms-gos's POPULATION_MAX, ten billion), and far within the nat64 that list_realms answers users_count in.
COUNT_MAX = 10**10
# How far ahead of the registry's clock a listing's last_activity_at may be: a realm takes it from the IC's clock.
AHEAD_MAX_S = 86_400
_TEXT_MAX = {
    "name": 128,
    "logo": 512,
    "background": 512,
    "background_credit": 200,
    "background_source": 512,
}
_HTTPS_FIELDS = ("logo", "background", "background_source")
# Images a local stack's file registry serves (http://<canister>.localhost:<port>/...), which a registry that may run
# in test mode takes too: a local stack has no https, and its portal's CSP allows http://*.localhost:* images.
_LOCAL_IMAGE_FIELDS = ("logo", "background")
_LOCAL_HOSTS = ("localhost", "127.0.0.1")
_HOST_CHARS = frozenset("abcdefghijklmnopqrstuvwxyz0123456789-")
_ZONE_TEXT_MAX = {"name": 80, "location_name": 80, "zone_type": 32}
_ID_CHARS = frozenset("abcdefghijklmnopqrstuvwxyz0123456789")
_HEX_CHARS = frozenset("0123456789abcdef")


# No regular expressions: the canister's frozen stdlib has no `re`.
def _is_listing_id(value: str) -> bool:
    """Lowercase words of letters and digits joined by single dashes."""
    return all(part and set(part) <= _ID_CHARS for part in value.split("-"))


def _is_local_http_url(value: str) -> bool:
    """``http://`` on localhost, 127.0.0.1 or a ``*.localhost`` name, with an optional port and nothing else in
    the authority: what a local stack serves its files at."""
    if not value.startswith("http://"):
        return False
    authority = value[len("http://"):].split("/", 1)[0].split("?", 1)[0].split("#", 1)[0]
    host, colon, port = authority.partition(":")
    if colon and not (port.isdigit() and len(port) <= 5):
        return False
    labels = host.split(".")
    return host in _LOCAL_HOSTS or (labels[-1] == "localhost" and all(
        label and set(label) <= _HOST_CHARS for label in labels[:-1]))


def _image_url_ok(key: str, value: str) -> bool:
    if value.startswith("https://"):
        return True
    return key in _LOCAL_IMAGE_FIELDS and is_can_test_mode() and _is_local_http_url(value)


def _is_h3_index(value: str) -> bool:
    return 15 <= len(value) <= 16 and set(value) <= _HEX_CHARS

_details = None


def init_details(storage) -> None:
    """Use *storage* (a StableBTreeMap[str, str] on the canister) for listing details."""
    global _details
    _details = storage


def _utf8_bytes(text: str) -> int:
    return len(text.encode("utf-8", "surrogatepass"))


def looks_like_principal(value: str) -> bool:
    """True for principal text: base32 groups of five whose first four bytes are
    the CRC32 of the rest. "amber-sky" has the shape of one but not the checksum."""
    parts = value.split("-")
    if len(parts) < 2 or any(len(p) != 5 for p in parts[:-1]) or not 1 <= len(parts[-1]) <= 5:
        return False
    raw = _b32decode("".join(parts))
    return raw is not None and len(raw) >= 4 and _crc32(raw[4:]) == int.from_bytes(raw[:4], "big")


# Hand-rolled: the canister's frozen base64 has no b32decode, and zlib is not there.
_B32 = {c: i for i, c in enumerate("abcdefghijklmnopqrstuvwxyz234567")}
_CRC_TABLE = []
for _n in range(256):
    _c = _n
    for _ in range(8):
        _c = (_c >> 1) ^ 0xEDB88320 if _c & 1 else _c >> 1
    _CRC_TABLE.append(_c)


def is_key_principal(value: str) -> bool:
    """True for the anonymous principal or a self-authenticating one (a person's or a service's key), as opposed to
    a canister's."""
    if value == "2vxsx-fae":
        return True
    if not looks_like_principal(value):
        return False
    raw = _b32decode("".join(value.split("-")))
    return raw[-1] == 0x02  # the self-authenticating tag; a canister's id ends in 0x01


def is_canister_text(value) -> bool:
    """True for a canister id in its canonical text: a principal whose checksum matches, written as the encoder
    writes it (the last character's padding bits included), naming a canister (its bytes end in 0x01), not a key."""
    if not isinstance(value, str) or not looks_like_principal(value):
        return False
    raw = _b32decode("".join(value.split("-")))
    if not raw or len(raw) < 5 or raw[-1] != 0x01:
        return False
    return _principal_text(raw) == value


def _principal_text(raw: bytes) -> str:
    alphabet = "abcdefghijklmnopqrstuvwxyz234567"
    out, bits, nbits = [], 0, 0
    for b in raw:
        bits = (bits << 8) | b
        nbits += 8
        while nbits >= 5:
            nbits -= 5
            out.append(alphabet[(bits >> nbits) & 31])
    if nbits:
        out.append(alphabet[(bits << (5 - nbits)) & 31])
    text = "".join(out)
    return "-".join(text[i:i + 5] for i in range(0, len(text), 5))


def _b32decode(text: str):
    bits = nbits = 0
    out = bytearray()
    for ch in text:
        if ch not in _B32:
            return None
        bits = (bits << 5) | _B32[ch]
        nbits += 5
        if nbits >= 8:
            nbits -= 8
            out.append((bits >> nbits) & 0xFF)
    return bytes(out)


def _crc32(data: bytes) -> int:
    crc = 0xFFFFFFFF
    for byte in data:
        crc = (crc >> 8) ^ _CRC_TABLE[(crc ^ byte) & 0xFF]
    return crc ^ 0xFFFFFFFF


def _load_details(listing_id: str) -> dict:
    raw = _details.get(listing_id)
    if not raw:
        return {"revision": 0, "manifesto": "", "zones": []}
    return json.loads(raw)


def _clean_zone(zone) -> dict:
    if not isinstance(zone, dict):
        raise ValueError("each zone must be an object")
    h3_index = str(zone.get("h3_index") or "").strip().lower()
    if not _is_h3_index(h3_index):
        raise ValueError(f"invalid h3_index {h3_index!r}")
    user_count = int(zone.get("user_count") or 0)
    if user_count < 0:
        raise ValueError("user_count must not be negative")
    if user_count > COUNT_MAX:
        raise ValueError(f"user_count is at most {COUNT_MAX}")
    clean = {"h3_index": h3_index, "user_count": user_count}
    for key, limit in _ZONE_TEXT_MAX.items():
        value = str(zone.get(key) or "").strip()
        if value:
            clean[key] = value[:limit]
    return clean


def _caller_may_manage(record, caller: str, is_controller: bool) -> bool:
    if is_controller:
        return True
    if record.publisher:
        return caller == record.publisher
    installer = get_installer_id()
    return caller == record.id or (bool(installer) and caller == installer)


def caller_may_manage(listing_id: str, caller: str, is_controller: bool) -> bool:
    record = RealmRecord["id", listing_id]
    return record is not None and _caller_may_manage(record, caller, is_controller)


def publish_listing(payload: dict, caller: str, is_controller: bool, now: float) -> dict:
    """Create or update a listing; see the module docstring for who may publish what."""
    listing_id = str(payload.get("id") or caller).strip()
    record = RealmRecord["id", listing_id]

    if listing_id == caller:
        if record is None:
            return {"success": False, "error": "Register the realm before publishing its listing"}
    else:
        if not (is_controller or caller in get_listing_publishers()):
            return {"success": False, "error": "Caller may not publish listings for other ids"}
        if looks_like_principal(listing_id) or not _is_listing_id(listing_id) or not 3 <= len(listing_id) <= 48:
            return {
                "success": False,
                "error": "A listing without a canister needs an id of lowercase words joined by dashes",
            }
        if record is not None and not _caller_may_manage(record, caller, is_controller):
            return {"success": False, "error": f"Listing '{listing_id}' belongs to another publisher"}

    try:
        stage = str(payload.get("stage") or "").strip().lower()
        if stage and stage not in STAGES:
            raise ValueError(f"stage must be one of {', '.join(STAGES)}")
        texts = {}
        for key, limit in _TEXT_MAX.items():
            if key in payload:
                value = str(payload.get(key) or "").strip()
                if len(value) > limit:
                    raise ValueError(f"{key} is longer than {limit} characters")
                texts[key] = value
        if record is None and not texts.get("name"):
            raise ValueError("name is required")
        for key in _HTTPS_FIELDS:
            if texts.get(key) and not _image_url_ok(key, texts[key]):
                raise ValueError(f"{key} must be an https URL")
        manifesto = None
        if "manifesto" in payload:
            manifesto = str(payload.get("manifesto") or "").strip()
            if len(manifesto) > MANIFESTO_MAX:
                raise ValueError(f"manifesto is longer than {MANIFESTO_MAX} characters")
        details = None
        if manifesto is not None or "zones" in payload:
            stored = _load_details(listing_id)
            details = dict(stored)
            if manifesto is not None:
                details["manifesto"] = manifesto
            if "zones" in payload:
                if not isinstance(payload["zones"], list):
                    raise ValueError("zones must be a list")
                zones = [_clean_zone(z) for z in payload["zones"]]
                details["zones"] = details["zones"] + zones if payload.get("zones_append") else zones
                if len(details["zones"]) > ZONES_MAX:
                    raise ValueError(f"A listing has at most {ZONES_MAX} zones")
            if details["manifesto"] == stored["manifesto"] and details["zones"] == stored["zones"]:
                details = None
            else:
                details["revision"] = int(stored.get("revision") or 0) + 1
                details_json = json.dumps(details, separators=(",", ":"))
                details_bytes = _utf8_bytes(details_json)
                if details_bytes > DETAILS_BYTES_MAX:
                    raise ValueError(f"the manifesto and zones take {details_bytes} bytes; a listing keeps at most "
                                     f"{DETAILS_BYTES_MAX}")
        users_count = max(0, int(payload.get("users_count") or 0))
        if users_count > COUNT_MAX:
            raise ValueError(f"users_count is at most {COUNT_MAX}")
        last_activity_at = max(0, int(payload.get("last_activity_at") or 0))
        if last_activity_at > now + AHEAD_MAX_S:
            raise ValueError("last_activity_at is a time to come")
        if "unlisted" in payload and not isinstance(payload["unlisted"], bool):
            raise ValueError("unlisted must be true or false")
    except (TypeError, ValueError) as e:
        return {"success": False, "error": str(e)}

    was = activity.standing(record)
    if record is None:
        record = RealmRecord(
            id=listing_id, name=texts["name"], url="", backend_url="", logo="",
            created_at=now, frontend_canister_id="", listing_status="live",
            publisher=caller,
        )
    for key, value in texts.items():
        if key == "name" and not value:
            continue
        setattr(record, key, value)
    if stage:
        record.stage = stage
    if "users_count" in payload:
        record.users_count = users_count
    if "last_activity_at" in payload:
        record.last_activity_at = last_activity_at
    if "unlisted" in payload:
        record.unlisted = payload["unlisted"]
        activity_poll.listing_changed(record, was, int(now))
    if details is not None:
        _details.insert(listing_id, details_json)
        record.revision = details["revision"]
        if manifesto is not None:
            record.manifesto_preview = manifesto[:PREVIEW_CHARS]

    return {"success": True, "id": listing_id, "revision": record.revision or 0}


def bounded_count(value) -> int:
    """A count stored by an earlier release, as a reader takes it: from 0 to COUNT_MAX."""
    return min(max(int(value or 0), 0), COUNT_MAX)


def remove_listing_details(listing_id: str) -> None:
    if _details is not None:
        _details.remove(listing_id)


def listing_summary(record) -> dict:
    return {
        "id": record.id,
        "name": record.name or "",
        "logo": record.logo or "",
        "background": record.background or "",
        "background_credit": record.background_credit or "",
        "background_source": record.background_source or "",
        "url": record.url or "",
        "frontend_canister_id": record.frontend_canister_id or "",
        "canister_id": "" if record.publisher else record.id,
        "stage": record.stage or "",
        "users_count": record.users_count or 0,
        "last_activity_at": record.last_activity_at or 0,
        "manifesto_preview": record.manifesto_preview or "",
        "revision": record.revision or 0,
        "created_at": record.created_at or 0.0,
        "listing_status": record.effective_listing_status(),
    }


def list_listings(from_id: int, count: int) -> dict:
    """One page of listing summaries in id order; ``next`` is the cursor for the following page. An unlisted listing
    is left out, so a page can be short, or empty, while ``next`` is set; ``unlisted`` counts those this page left
    out, and the sum over the pages is how many the registry holds."""
    count = max(1, min(int(count or PAGE_MAX), PAGE_MAX))
    from_id = max(1, int(from_id or 1))
    page = RealmRecord.load_some(from_id, count)
    next_id = None
    if len(page) == count:
        candidate = int(page[-1]._id) + 1
        if candidate <= RealmRecord.max_id():
            next_id = candidate
    hidden = sum(1 for r in page if r.unlisted)
    return {
        "success": True,
        "listings": [listing_summary(r) for r in page if not r.unlisted],
        "next": next_id,
        "unlisted": hidden,
    }


def get_listing_details(ids: list) -> dict:
    """Manifesto and zones for up to DETAILS_BATCH_MAX listings, at most REPLY_BYTES_MAX bytes of them but always the
    first one found: ``rest`` names those left out for that, to ask for again. An unlisted one is left out, as if
    unknown."""
    if not isinstance(ids, list) or len(ids) > DETAILS_BATCH_MAX:
        return {"success": False, "error": f"Pass a list of at most {DETAILS_BATCH_MAX} ids"}
    found, rest, size = {}, [], 0
    for listing_id in ids:
        listing_id = str(listing_id)
        record = RealmRecord["id", listing_id]
        if record is None or record.unlisted:
            continue
        stored = _utf8_bytes(_details.get(listing_id) or "")
        if found and size + stored > REPLY_BYTES_MAX:
            rest.append(listing_id)
            continue
        size += stored
        found[listing_id] = _load_details(listing_id)
    return {"success": True, "listings": found, "rest": rest}
