import json

from api import activity, activity_poll
from api.listings import caller_may_manage, is_canister_text, is_key_principal, remove_listing_details
from core.env_config import get_portal_url, is_installer
from core.models import RealmRecord, SlugRecord
from _cdk import ic
from ic_python_logging import get_logger

logger = get_logger("registry")


REALMS_PAGE = 500  # a row is at most 2,000 bytes (main.py), so a page fits one reply


def list_registered_realms(after: str = "") -> list:
    """A page of the listed realms, newest first: the newest ones, or those registered before the realm ``after``. An
    unlisted one is left out (``RealmRecord.unlisted``). Empty when there are no more, or no realm ``after``."""
    try:
        last = RealmRecord["id", after] if after else None
        row = int(last._id) - 1 if last else 0 if after else RealmRecord.max_id()
        realms = []
        while row > 0 and len(realms) < REALMS_PAGE:
            realm = RealmRecord.load(str(row))
            if realm and not realm.unlisted:
                realms.append(realm.to_dict())
            row -= 1
        return realms
    except Exception as e:
        logger.error(f"Error listing realms: {e}")
        return []


def registration_ids(canister_ids_json: str) -> tuple:
    """``(frontend_canister_id, realm_id_override, unlisted)`` from ``register_realm``'s last argument: either
    ``frontend|token|nft|backend`` (a realm registering itself names no backend) or a JSON object with
    ``frontend_canister_id``, ``backend_canister_id`` and ``unlisted`` (true or false, the installer's word from the deploy
    manifest). ``unlisted`` is None when the argument does not say."""
    text = (canister_ids_json or "").strip()
    if "|" in text:
        parts = text.split("|")
        return parts[0], (parts[3].strip() if len(parts) > 3 else ""), None
    if text.startswith("{"):
        ids = json.loads(text)
        unlisted = ids.get("unlisted")
        return (ids.get("frontend_canister_id", ""), ids.get("backend_canister_id", ""),
                unlisted if isinstance(unlisted, bool) else None)
    return "", "", None


def _host(url: str) -> str:
    rest = url.split("://", 1)[1]
    for stop in "/?#":
        rest = rest.split(stop, 1)[0]
    return rest.rsplit("@", 1)[-1].split(":", 1)[0].lower()


def _local(host: str) -> bool:
    return host == "localhost" or host.endswith(".localhost") or host == "127.0.0.1"


def visit_url_ok(url: str) -> bool:
    """An address the portal may link visitors to: https with a host, or, on a registry whose own portal is local,
    http on localhost. String checks only: the canister's Python has no urllib."""
    if not url or len(url) > 2048 or any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in url):
        return False
    if url.startswith("https://"):
        return bool(_host(url))
    if url.startswith("http://"):
        portal = get_portal_url()
        return portal.startswith("http://") and _local(_host(portal)) and _local(_host(url))
    return False


def register_realm_by_caller(
    name: str, url: str = "", logo: str = "", backend_url: str = "",
    frontend_canister_id: str = "", realm_id_override: str = "", unlisted=None,
) -> dict:
    """Register a realm, or update the one registered. ``unlisted`` (True or False) sets whether the directory leaves
    it out; None keeps what the record says, listed for a new one."""
    caller = str(ic.caller())
    realm_id = realm_id_override.strip() if realm_id_override else caller
    if not name or not name.strip():
        return {"success": False, "error": "Realm name cannot be empty"}
    if realm_id != caller and not is_installer(caller) and not ic.is_controller(ic.caller()):
        return {"success": False, "error": f"Caller {caller} may not register realm {realm_id}"}
    # A realm registers itself from its canister. The directory takes any canister, other GOS implementations too,
    # but no key: a person or a service is no realm.
    if realm_id == caller and is_key_principal(caller):
        return {"success": False, "error": "Only a canister may register itself as a realm"}
    # The portal frames the frontend and hands it the visitor's session: it is a canister id, nothing else.
    if frontend_canister_id and not is_canister_text(frontend_canister_id.strip()):
        return {"success": False, "error": "frontend_canister_id must be a canister id"}
    # The portal links visitors to the realm's address: an https one.
    if url and not visit_url_ok(url.strip()):
        return {"success": False, "error": "url must be an https address"}
    try:
        existing = RealmRecord["id", realm_id]
        if existing and existing.publisher:
            return {"success": False, "error": f"'{realm_id}' is a listing without a canister"}
        if existing:
            existing.name = name.strip()
            if url:
                existing.url = url.strip()
            if backend_url:
                existing.backend_url = backend_url.strip()
            if logo:
                existing.logo = logo.strip()
            if frontend_canister_id:
                existing.frontend_canister_id = frontend_canister_id.strip()
            if unlisted is not None:
                was = activity.standing(existing)
                existing.unlisted = bool(unlisted)
                activity_poll.listing_changed(existing, was, int(ic.time() / 1_000_000_000))
            if realm_id != caller:
                activity_poll.watch(realm_id, int(ic.time() / 1_000_000_000), not existing.unlisted, deployed=True)
            return {"success": True, "message": f"Realm '{realm_id}' updated"}

        record = RealmRecord(
            id=realm_id, name=name.strip(),
            url=url.strip(), backend_url=backend_url.strip(),
            logo=logo.strip(),
            created_at=float(ic.time() / 1_000_000_000),
            frontend_canister_id=frontend_canister_id.strip(),
            listing_status="setup",
            unlisted=bool(unlisted),
        )
        activity_poll.listing_changed(record, None, int(ic.time() / 1_000_000_000), deployed=realm_id != caller)
        return {"success": True, "message": f"Realm '{realm_id}' registered"}
    except Exception as e:
        logger.error(f"Error registering realm {realm_id}: {e}")
        return {"success": False, "error": str(e)}


def get_registered_realm(realm_id: str) -> dict:
    try:
        realm = RealmRecord["id", realm_id]
        if realm is None:
            return {"success": False, "error": f"Realm '{realm_id}' not found"}
        return {"success": True, "realm": realm.to_dict()}
    except Exception as e:
        return {"success": False, "error": str(e)}


def remove_registered_realm(realm_id: str) -> dict:
    try:
        realm = RealmRecord["id", realm_id]
        if realm is None:
            return {"success": False, "error": f"Realm '{realm_id}' not found"}
        if not caller_may_manage(realm_id, str(ic.caller()), ic.is_controller(ic.caller())):
            return {"success": False, "error": f"Caller {ic.caller()} may not remove '{realm_id}'"}
        if not realm.publisher:
            for slug_rec in list(SlugRecord.instances()):
                if (slug_rec.realm_id or "") == realm_id:
                    slug_rec.delete()
        remove_listing_details(realm_id)
        activity_poll.realm_gone(realm, int(ic.time() / 1_000_000_000))
        realm.delete()
        return {"success": True, "message": f"Realm '{realm_id}' removed"}
    except Exception as e:
        return {"success": False, "error": str(e)}


def count_registered_realms() -> int:
    """Every realm the registry holds, the unlisted ones too: their number is public, as the directory shows it."""
    try:
        return RealmRecord.count()
    except Exception:
        return 0


def complete_realm_setup(realm_backend_canister_id: str) -> dict:
    """Mark a freshly provisioned realm as live after setup completes."""
    realm_id = (realm_backend_canister_id or "").strip()
    if not realm_id:
        return {"success": False, "error": "realm_backend_canister_id is required"}
    caller = str(ic.caller())
    if caller != realm_id and not ic.is_controller(ic.caller()):
        return {
            "success": False,
            "error": f"Caller {caller} does not match realm backend {realm_id}",
        }
    try:
        realm = RealmRecord["id", realm_id]
        if realm is None:
            return {"success": False, "error": f"Realm '{realm_id}' not found"}
        realm.listing_status = "live"
        return {"success": True}
    except Exception as e:
        logger.error(f"Error completing setup for realm {realm_id}: {e}")
        return {"success": False, "error": str(e)}
