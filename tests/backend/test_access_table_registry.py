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
from unittest import mock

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
from core import legal_texts, models
from core.env_config import apply_env_config
from core.runtime_flags import get_flag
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
        for m in (listings._details, activity_poll._due, activity_poll._snapshots, legal_texts._texts)
    ]
    return dict(Database.get_instance()._db_storage.data), maps


def _restore(state):
    """Put back stored rows and maps as they were, and drop the entities held in memory."""
    data, maps = state
    storage = Database.get_instance()._db_storage.data
    storage.clear()
    storage.update(data)
    for target, saved in zip(
        (listings._details, activity_poll._due, activity_poll._snapshots, legal_texts._texts), maps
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
    legal_texts.init_legal_texts(MemoryMap())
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
    legal_texts.init_legal_texts(MemoryMap())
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
    "set_terms": ("# Terms of Use\n\nBe kind.",),
    "set_privacy": ("# Privacy Policy\n\nWe keep little.",),
    "set_signin_screen": ("# Welcome\n\nBe kind.\n☐ I am kind.",),
    "set_join_screen": ("# Before you join\n\nBe kind.\n☐ I am kind.",),
    "set_developer_terms": ("# Developer Terms\n\nBe kind.\n☐ I am kind.",),
    "get_legal_text": (json.dumps({"doc": "terms"}),),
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


STORE_FAILS, CALLER_FAILS = "the stable map cannot be read", "the caller cannot be read"
# The methods that answer without asking who calls, and those the next test leaves out: they read no row, answer no
# error, or are tested apart (request_upgrade in test_registry_upgrades.py, set_test_flags_json below).
OPEN_TO_ALL = {
    "list_realms", "get_realm", "list_listings", "get_listings", "list_activity", "resolve_slug",
    "get_latest_version", "list_versions", "get_invitation_mode", "is_principal_activated [invitation mode off]",
    "get_env_config", "get_runtime_flags", "get_legal_text",
}
LEFT_OUT = {"status", "http_request", "http_request_update", "realm_count", "request_upgrade", "set_test_flags_json"}


@pytest.mark.parametrize("row", [row for row in CALLS if row not in LEFT_OUT])
def test_a_method_that_fails_answers_with_the_error(world, monkeypatch, row):
    if row in SETUP:
        SETUP[row](world, "controller")
    method, args = tables.method_of(row), CALLS[row]
    column = "realm" if row == "register_realm [itself]" else "controller"

    if row not in OPEN_TO_ALL:
        _act_as(world, column)
        with monkeypatch.context() as patched:
            patched.setattr(world.ic.caller, "side_effect", RuntimeError(CALLER_FAILS))
            assert _error(tables.drive(getattr(world, method)(*args), _answer)) == CALLER_FAILS

    monkeypatch.setattr(Database, "get_instance", mock.Mock(side_effect=RuntimeError(STORE_FAILS)))
    monkeypatch.setattr(legal_texts, "_texts", mock.Mock(**{"get.side_effect": RuntimeError(STORE_FAILS)}))
    reply = _as(world, column, method, *args)
    if row == "list_realms":
        assert reply == []
    else:
        assert STORE_FAILS in (_error(reply) or ""), reply


@pytest.mark.parametrize("method,args,reads,reply", [
    ("status", (), "get_status", {"Err": STORE_FAILS}),
    ("list_realms", (), "list_registered_realms", []),
    ("get_realm", (REALM,), "get_registered_realm", {"Err": STORE_FAILS}),
    ("remove_realm", (REALM,), "remove_registered_realm", {"Err": STORE_FAILS}),
])
def test_what_cannot_be_read_is_an_error_whatever_reads_it(world, monkeypatch, method, args, reads, reply):
    monkeypatch.setattr(world, reads, mock.Mock(side_effect=RuntimeError(STORE_FAILS)))
    assert _as(world, "controller", method, *args) == reply


@pytest.mark.parametrize("args,error", [
    ('{"test_flags": {"demo_data": true, "skip_authentication": true}}', None),
    ('{"demo_data": true}', None),
    ("", "No test_flags provided"),
    ("not json", "Expecting value"),
])
def test_anyone_edits_the_test_flags_while_test_mode_is_on_but_never_skips_authentication(
    world, registry_test_build, args, error
):
    _ok(world, "controller", "set_canister_config_json",
        json.dumps({"network": "test", "test_flags": {"test_mode": True}}))
    reply = _as(world, "stranger", "set_test_flags_json", args)
    flags = json.loads(world.get_runtime_flags())
    if error:
        assert error in _error(reply)
    else:
        assert _outcome(reply) == "allowed", reply
    assert flags["test_mode_demo_data"] is (error is None)
    assert get_flag("test_mode_skip_authentication", False) is False


ERRORS = [
    ("configure_activity", ("[1]",), "Expected a JSON object"),
    ("listing_publish", ("[1]",), "Expected a JSON object"),
    ("issue_voucher", ("[1]",), "expected a JSON object"),
    ("configure", ("[1]",), "Expected JSON object"),
    ("get_realm", ("nobody",), "Realm 'nobody' not found"),
    ("publish_version", ("{}",), "version is required"),
    ("revoke_invitation_code", ("00",), "Invitation code not found"),
    ("deactivate_principal", ("nobody",), "Principal not found in activated list"),
    ("create_invitation_codes", ("[1]",), "each invitation must be an object"),
    ("realm_setup_completed", ("{}",), "realm_backend_canister_id is required"),
    ("add_credits", (USER, 0), "Amount must be positive"),
    ("add_credits", (USER, 1001), "Amount cannot exceed 1000"),
    ("deduct_credits", (USER, 0), "Amount must be positive"),
    ("deduct_credits", (PRINCIPALS["stranger"], 1), "User has no credits"),
    ("deduct_credits", (USER, 1000), "Insufficient credits: 15 < 1000"),
    ("redeem_voucher", ("  ",), "invalid voucher code"),
    ("claim_slug", _slug_args("--", REALM_FRONTEND, REALM), "Slug cannot be empty"),
    ("claim_slug", _slug_args("admin", REALM_FRONTEND, REALM), "Slug 'admin' is reserved"),
    ("claim_slug", _slug_args("fresh", REALM_FRONTEND, _canister(13)), "not registered"),
    ("claim_slug", _slug_args("other-slug", REALM_FRONTEND, REALM), "Slug 'other-slug' already claimed"),
    ("set_pretty_hostname_status", ("realm-slug", "gone"), "Invalid status 'gone'"),
    ("set_pretty_hostname_status", ("nothing", "live"), "Unknown slug 'nothing'"),
    ("register_realm", _realm_args("Atlas", backend_canister_id=LISTING), "is a listing without a canister"),
]


@pytest.mark.parametrize("method,args,error", ERRORS, ids=[f"{m}-{e}" for m, _a, e in ERRORS])
def test_a_call_that_cannot_be_done_says_why_and_changes_nothing(world, method, args, error):
    before = _snapshot()
    column = "billing service" if method in ("add_credits", "deduct_credits") else "controller"
    assert error in _error(_as(world, column, method, *args))
    assert _snapshot() == before


def test_an_unknown_slug_and_an_empty_catalog_are_said_to_be_so(world):
    assert json.loads(world.resolve_slug("nothing")["Ok"]) == {"success": False, "error": "Unknown slug 'nothing'"}
    empty(models.VersionInfo)
    assert world.get_latest_version() == {"Err": "No versions published yet"}


def test_invitation_mode_can_be_turned_off_again(world):
    assert world.redeem_invitation_code("INVITE1") == {"Ok": "Invitation mode is not active"}
    _invitation_mode(world, None)
    assert _as(world, "controller", "is_principal_activated", "nobody") == {"Err": "not_activated"}
    refused = _as(world, "stranger", "request_deployment", json.dumps(DEPLOYMENT))
    assert "Please redeem an invitation code first" in _error(refused)
    assert _as(world, "controller", "set_invitation_mode", "off") == {"Ok": "false"}
    assert world.get_invitation_mode() == {"Ok": "disabled"}
