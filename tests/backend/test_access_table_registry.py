"""access_table_registry.md: every public method of the registry, called as every kind of caller, answers as the table
says.

Each cell starts from the same registry: two realms with slugs, a listing without a canister, users with credits, a
voucher, an invitation code, a published version and a credit hold, each made by whoever makes it for real. The method
is called with arguments that work for an allowed caller; a call to the installer is answered as the installer would.
"refused" means a permission error and nothing stored changed; any other error fails the cell.
"""

import hashlib
import json
import re
from pathlib import Path

import basilisk
import pytest
from ic_python_db import Database

import access_tables as tables
from api import activity_poll, listings
from api.credits import (
    add_user_credits,
    create_deployment_hold,
    release_deployment_hold,
)
from api.invitations import hash_code
from api.vouchers import checksum_for_code
from core import models
from core.env_config import apply_env_config
from installer_sim import MemoryMap, empty

ROOT = Path(__file__).resolve().parents[2]
TABLE = Path(__file__).with_name("access_table_registry.md")
DID = ROOT / "src" / "realm_registry_backend" / "realm_registry_backend.did"
MAIN = ROOT / "src" / "realm_registry_backend" / "main.py"


def _canister(n: int) -> str:
    """A canister's id: ten bytes, the last 0x01."""
    return basilisk.Principal(bytes=bytes([n]) * 9 + b"\x01").to_str()


def _key(n: int) -> str:
    """A person's or a service's self-authenticating principal: a hash of its key, then 0x02."""
    return basilisk.Principal(
        bytes=hashlib.sha224(f"key {n}".encode()).digest() + b"\x02"
    ).to_str()


PRINCIPALS = {
    "anonymous": "2vxsx-fae",
    "stranger": _key(1),
    "user": _key(2),
    "other user": _key(3),
    "realm": _canister(4),
    "other realm": _canister(5),
    "listing publisher": _key(6),
    "billing service": _key(7),
    "installer": _canister(8),
    "controller": _key(9),
}
USER, REALM = PRINCIPALS["user"], PRINCIPALS["realm"]
REALM_FRONTEND, OTHER_FRONTEND, NEW_FRONTEND = _canister(10), _canister(11), _canister(12)
LISTING = "atlas-listing"
JOB = "job_1"
MODELS = [
    models.UserCredits,
    models.Voucher,
    models.CreditTransaction,
    models.DeploymentCreditHold,
    models.RealmRecord,
    models.SlugRecord,
    models.InvitationCode,
    models.ActivatedPrincipal,
    models.RegistryConfig,
    models.WizardDraft,
    models.VersionInfo,
    models.ActivityEntry,
]

COLUMNS, ROWS, QUESTIONS = tables.read_table(TABLE)

# The words of the registry's refusals for lack of permission. "A listing without a canister needs an id …" is how
# listing_publish says that a realm's listing is the realm's own.
PERMISSION = re.compile(
    r"only (controllers|a controller|the configured|the installer|the realm|the principal itself|the billing service)"
    r"|only a canister may|may not|does not match|sign in"
    r"|register the realm before|belongs to another|a listing without a canister needs an id"
    r"|can only be edited while test_mode",
    re.I,
)


# -- calling as someone ------------------------------------------------------------------------------------------------


def _act_as(registry, column):
    registry.ic.caller.return_value = basilisk.Principal.from_str(PRINCIPALS[column])
    registry.ic.is_controller.side_effect = None
    registry.ic.is_controller.return_value = column == "controller"


def _answer(call):
    """What the installer answers the registry's calls."""
    if call.args[1].rsplit(".", 1)[-1] == "enqueue_deployment":
        return {"Ok": {"job_id": "job_new", "status": "provisioning", "realm_name": "r", "network": "local"}}
    return {"Ok": "ok"}


def _error(reply):
    """The error a reply carries, or None."""
    if isinstance(reply, str):
        try:
            reply = json.loads(reply)
        except ValueError:
            return None
    if isinstance(reply, dict):
        if "status_code" in reply:  # an HTTP response
            return (
                None
                if reply["status_code"] in (200, 204)
                else f"HTTP {reply['status_code']}"
            )
        if "Err" in reply:
            return str(reply["Err"])
        if reply.get("success") is False or set(reply) == {"error"}:
            return str(reply.get("error"))
    return None


def _outcome(reply):
    error = _error(reply)
    if error is None:
        return "allowed"
    return "refused" if PERMISSION.search(error) else "failed"


def _as(registry, column, method, *args):
    """The method's reply to this caller."""
    _act_as(registry, column)
    return tables.drive(getattr(registry, method)(*args), _answer)


def _ok(registry, column, method, *args):
    reply = _as(registry, column, method, *args)
    assert _outcome(reply) == "allowed", reply


# -- the registry every cell starts from -------------------------------------------------------------------------------


def _realm_args(name, **fields):
    return name, "", "", "", json.dumps(fields)


def _slug_args(slug, frontend, realm):
    return slug, frontend, realm, "", "", None, None, None, None


def _codes(code):
    return json.dumps([{"hash": hash_code(code), "credits": 5, "expires_at": 0}])


def _voucher(code):
    return json.dumps({"checksum": checksum_for_code(code), "credits": 10})


VERSION = {
    "version": "0.9.0",
    "backend_wasm_url": "https://example.org/realm_backend.wasm.gz",
    "frontend_tar_url": "https://example.org/realm_frontend.tar.gz",
    "backend_wasm_hash": "00" * 32,
    "frontend_tar_hash": "00" * 32,
    "packages_lock_sha256": "11" * 32,
}


def _populate(r):
    apply_env_config(
        {
            "portal_url": "https://portal.example",
            "installer_id": PRINCIPALS["installer"],
            "billing_service_principal": PRINCIPALS["billing service"],
            "listing_publishers": [PRINCIPALS["listing publisher"]],
        }
    )
    for column, frontend, slug in (
        ("realm", REALM_FRONTEND, "realm-slug"),
        ("other realm", OTHER_FRONTEND, "other-slug"),
    ):
        _ok(r, column, "register_realm", *_realm_args("Realm", frontend_canister_id=frontend))
        _ok(r, "installer", "claim_slug", *_slug_args(slug, frontend, PRINCIPALS[column]))
    _ok(r, "listing publisher", "listing_publish", json.dumps({"id": LISTING, "name": "Atlas"}))
    for column in ("user", "other user", "realm"):
        add_user_credits(PRINCIPALS[column], 20, "", "Credit top-up")
    _ok(r, "controller", "issue_voucher", _voucher("CELLCODE"))
    _ok(r, "controller", "create_invitation_codes", _codes("INVITE1"))
    _ok(r, "controller", "publish_version", json.dumps(VERSION))
    models.ActivatedPrincipal(
        principal_id=USER, invitation_code_hash=hash_code("EARLIER"), activated_at=1.0
    )
    assert create_deployment_hold(USER, JOB, 5, "Realm deployment")["success"]


def _snapshot():
    maps = [
        dict(m.data)
        for m in (listings._details, activity_poll._due, activity_poll._snapshots)
    ]
    return dict(Database.get_instance()._db_storage.data), maps


def _restore(state):
    """Put back stored rows and maps as they were, and drop the entities held in memory."""
    data, maps = state
    storage = Database.get_instance()._db_storage.data
    storage.clear()
    storage.update(data)
    for target, saved in zip(
        (listings._details, activity_poll._due, activity_poll._snapshots), maps
    ):
        target.data = dict(saved)
    Database.get_instance().clear_registry()


@pytest.fixture(scope="module")
def baseline(registry):
    """The registry every cell starts from, built once; the suite's own rows are put back afterwards."""
    ic = registry.ic
    saved_ic = (
        ic.caller.return_value,
        ic.is_controller.return_value,
        ic.is_controller.side_effect,
    )
    saved_data = dict(Database.get_instance()._db_storage.data)
    listings.init_details(MemoryMap())
    activity_poll.init_poll(MemoryMap(), MemoryMap())
    empty(*MODELS)
    _populate(registry)
    yield _snapshot()
    storage = Database.get_instance()._db_storage.data
    storage.clear()
    storage.update(saved_data)
    Database.get_instance().clear_registry()
    # Loading main.py hands these modules the canister's stable maps, which only work on the IC: leave maps that work.
    listings.init_details(MemoryMap())
    activity_poll.init_poll(MemoryMap(), MemoryMap())
    ic.caller.return_value, ic.is_controller.return_value = saved_ic[:2]
    ic.is_controller.side_effect = saved_ic[2]


@pytest.fixture
def world(registry, baseline):
    _restore(baseline)
    return registry


# -- per row: what must be there first, and the call that works for an allowed caller ---------------------------------


def _invitation_mode(r, _column):
    _ok(r, "controller", "set_invitation_mode", "true")


def _no_slug_yet(_r, _column):
    models.SlugRecord["slug", "realm-slug"].delete()


def _caller_has_credits(_r, column):
    add_user_credits(PRINCIPALS[column], 20, "", "Credit top-up")


def _hold_released(_r, _column):
    assert release_deployment_hold(JOB, "Failed: earlier")["success"]


SETUP = {
    "claim_slug [new slug]": _no_slug_yet,
    "is_principal_activated": _invitation_mode,
    "redeem_invitation_code": _invitation_mode,
    "request_deployment": _caller_has_credits,
    "deployment_retried": _hold_released,
}

HTTP_VERSION = {"method": "GET", "url": "/version", "headers": [], "body": b""}
DEPLOYMENT = {
    "name": "New realm",
    "network": "local",
    "gos": {"implementation": "realms-gos", "version": "0.9.0"},
    "realm": {"name": "New realm"},
}
UPGRADE = {
    "backend_canister_id": REALM,
    "reported_cycles": 2_000_000_000_000,
    "current_version": "0.8.0",
    "network": "local",
}
CALLS = {
    "status": (),
    "http_request": (HTTP_VERSION,),
    "http_request_update": (HTTP_VERSION,),
    "list_realms": (),
    "register_realm": _realm_args("Realm", frontend_canister_id=REALM_FRONTEND, backend_canister_id=REALM),
    "register_realm [itself]": _realm_args("Mine"),
    "get_realm": (REALM,),
    "remove_realm": (REALM,),
    "remove_realm [a listing]": (LISTING,),
    "realm_count": (),
    "listing_publish": (json.dumps({"id": REALM, "name": "Realm"}),),
    "listing_publish [a listing]": (json.dumps({"id": LISTING, "name": "Atlas two"}),),
    "list_listings": (0, 50),
    "get_listings": (json.dumps([LISTING]),),
    "list_activity": (0, 10),
    "configure_activity": (json.dumps({"batch": 5}),),
    "realm_setup_completed": (json.dumps({"realm_backend_canister_id": REALM}),),
    "claim_slug [new slug]": _slug_args("fresh-slug", REALM_FRONTEND, REALM),
    "claim_slug [the realm's slug]": _slug_args("realm-slug", REALM_FRONTEND, REALM),
    "claim_slug [another frontend]": _slug_args("realm-slug", NEW_FRONTEND, REALM),
    "resolve_slug": ("realm-slug",),
    "list_pending_pretty_hostnames": (),
    "set_pretty_hostname_status": ("realm-slug", "live"),
    "get_credits": (USER,),
    "add_credits": (USER, 10, "", "Credit top-up"),
    "deduct_credits": (USER, 1, "Credit spend"),
    "issue_voucher": (_voucher("NEWCODE"),),
    "redeem_voucher": ("CELLCODE",),
    "my_voucher_redemptions": (),
    "get_transactions": (USER, 50),
    "billing_status": (),
    "request_deployment": (json.dumps(DEPLOYMENT),),
    "deployment_failed": (JOB, "the stand did not build", ""),
    "deployment_succeeded": (JOB, ""),
    "deployment_retried": (JOB, ""),
    "publish_version": (json.dumps({"version": "0.9.1"}),),
    "get_latest_version": (),
    "list_versions": (),
    "list_unpaid_deployments": (),
    "request_upgrade": (json.dumps(UPGRADE),),
    "get_invitation_mode": (),
    "is_principal_activated": (USER,),
    "is_principal_activated [invitation mode off]": (USER,),
    "redeem_invitation_code": ("INVITE1",),
    "set_invitation_mode": ("true",),
    "create_invitation_codes": (_codes("NEWCODE"),),
    "revoke_invitation_code": (hash_code("INVITE1"),),
    "deactivate_principal": (USER,),
    "list_invitation_codes": (),
    "list_activated_principals": (),
    "configure": (json.dumps({"portal_url": "https://portal.example"}),),
    "get_env_config": (),
    "get_runtime_flags": (),
    "set_alpha_message": (json.dumps({"en": "Maintenance tonight."}),),
    "set_canister_config_json": (json.dumps({"network": "local"}),),
    "set_test_flags_json": (json.dumps({"test_flags": {"test_mode": False}}),),
}


@tables.every_cell(COLUMNS, ROWS)
def test_the_method_answers_the_caller_as_the_table_says(world, row, column):
    if row in SETUP:
        SETUP[row](world, column)
    before = _snapshot()

    reply = _as(world, column, tables.method_of(row), *CALLS[row])

    outcome = _outcome(reply)
    assert outcome == tables.expected(ROWS[row][column]), f"{row} as {column}: {reply}"
    if outcome != "allowed":
        assert _snapshot() == before, f"{row} as {column} was refused but changed what is stored"


def test_every_public_method_has_a_row_and_every_row_a_method():
    tables.check_methods(ROWS, CALLS, DID, MAIN)


def test_every_row_has_a_cell_for_every_caller_and_every_open_cell_a_question():
    assert COLUMNS == list(PRINCIPALS)
    tables.check_cells(COLUMNS, ROWS, QUESTIONS)
