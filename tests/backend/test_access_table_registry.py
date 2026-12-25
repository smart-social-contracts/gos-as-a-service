"""access_table_registry.md: every public method of the registry, called as every kind of caller, answers as the table
says.

Each cell starts from the same registry: two realms with slugs, a listing without a canister, users with credits, a
voucher, an invitation code, a published version and a credit hold, each made by whoever makes it for real. The method
is called with arguments that work for an allowed caller; a call to the installer is answered as the installer would.
"refused" means a permission error and nothing stored changed; any other error fails the cell.
"""

import hashlib
import inspect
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
REALM_FRONTEND, OTHER_FRONTEND, NEW_FRONTEND = (
    _canister(10),
    _canister(11),
    _canister(12),
)
LISTING = "atlas-listing"
JOB = "job_1"
MODELS = [
    getattr(models, name)
    for name in (
        "UserCredits",
        "Voucher",
        "CreditTransaction",
        "DeploymentCreditHold",
        "RealmRecord",
        "SlugRecord",
        "InvitationCode",
        "ActivatedPrincipal",
        "RegistryConfig",
        "WizardDraft",
        "VersionInfo",
        "ActivityEntry",
    )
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
    method = call.args[1].rsplit(".", 1)[-1]
    if method == "enqueue_deployment":
        return {
            "Ok": {
                "job_id": "job_new",
                "status": "provisioning",
                "realm_name": "r",
                "network": "local",
            }
        }
    return {"Ok": "ok"}


def _run(result):
    """The reply of a method, driving an async one through its calls."""
    if not inspect.isgenerator(result):
        return result
    reply = None
    try:
        while True:
            reply = _answer(result.send(reply))
    except StopIteration as stop:
        return stop.value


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


def _as(registry, column, call):
    _act_as(registry, column)
    return _run(call())


def _ok(reply):
    assert _outcome(reply) == "allowed", reply


# -- the registry every cell starts from -------------------------------------------------------------------------------


def _clear():
    for model in MODELS:
        for row in list(model.instances()):
            row.delete()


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
        _ok(
            _as(
                r,
                column,
                lambda: r.register_realm(
                    "Realm", "", "", "", json.dumps({"frontend_canister_id": frontend})
                ),
            )
        )
        realm = PRINCIPALS[column]
        _ok(
            _as(
                r,
                "installer",
                lambda: r.claim_slug(
                    slug, frontend, realm, "", "", None, None, None, None
                ),
            )
        )
    _ok(
        _as(
            r,
            "listing publisher",
            lambda: r.listing_publish(json.dumps({"id": LISTING, "name": "Atlas"})),
        )
    )
    for column in ("user", "other user", "realm"):
        add_user_credits(PRINCIPALS[column], 20, "", "Credit top-up")
    _ok(
        _as(
            r,
            "controller",
            lambda: r.issue_voucher(
                json.dumps({"checksum": checksum_for_code("CELLCODE"), "credits": 10})
            ),
        )
    )
    _ok(
        _as(
            r,
            "controller",
            lambda: r.create_invitation_codes(
                json.dumps(
                    [{"hash": hash_code("INVITE1"), "credits": 5, "expires_at": 0}]
                )
            ),
        )
    )
    _ok(
        _as(
            r,
            "controller",
            lambda: r.publish_version(
                json.dumps(
                    {
                        "version": "0.9.0",
                        "backend_wasm_url": "https://example.org/realm_backend.wasm.gz",
                        "frontend_tar_url": "https://example.org/realm_frontend.tar.gz",
                        "backend_wasm_hash": "00" * 32,
                        "frontend_tar_hash": "00" * 32,
                        "packages_lock_sha256": "11" * 32,
                    }
                )
            ),
        )
    )
    models.ActivatedPrincipal(
        principal_id=USER, invitation_code_hash=hash_code("EARLIER"), activated_at=1.0
    )
    assert create_deployment_hold(USER, JOB, 5, "Realm deployment")["success"]


class _Map:
    """The stable maps' interface, in memory: listing details, and the activity poller's due times and answers."""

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


def _snapshot(_r):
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
    listings.init_details(_Map())
    activity_poll.init_poll(_Map(), _Map())
    _clear()
    _populate(registry)
    yield _snapshot(registry)
    storage = Database.get_instance()._db_storage.data
    storage.clear()
    storage.update(saved_data)
    Database.get_instance().clear_registry()
    # Loading main.py hands these modules the canister's stable maps, which only work on the IC: leave maps that work.
    listings.init_details(_Map())
    activity_poll.init_poll(_Map(), _Map())
    ic.caller.return_value, ic.is_controller.return_value = saved_ic[:2]
    ic.is_controller.side_effect = saved_ic[2]


@pytest.fixture
def world(registry, baseline):
    _restore(baseline)
    return registry


# -- per row: what must be there first, and the call that works for an allowed caller ---------------------------------


def _invitation_mode(r, _column):
    _ok(_as(r, "controller", lambda: r.set_invitation_mode("true")))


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
CALLS = {
    "status": lambda r: r.status(),
    "http_request": lambda r: r.http_request(HTTP_VERSION),
    "http_request_update": lambda r: r.http_request_update(HTTP_VERSION),
    "list_realms": lambda r: r.list_realms(),
    "register_realm": lambda r: r.register_realm(
        "Realm",
        "",
        "",
        "",
        json.dumps(
            {"frontend_canister_id": REALM_FRONTEND, "backend_canister_id": REALM}
        ),
    ),
    "register_realm [itself]": lambda r: r.register_realm("Mine", "", "", "", "{}"),
    "get_realm": lambda r: r.get_realm(REALM),
    "remove_realm": lambda r: r.remove_realm(REALM),
    "remove_realm [a listing]": lambda r: r.remove_realm(LISTING),
    "realm_count": lambda r: r.realm_count(),
    "listing_publish": lambda r: r.listing_publish(
        json.dumps({"id": REALM, "name": "Realm"})
    ),
    "listing_publish [a listing]": lambda r: r.listing_publish(
        json.dumps({"id": LISTING, "name": "Atlas two"})
    ),
    "list_listings": lambda r: r.list_listings(0, 50),
    "get_listings": lambda r: r.get_listings(json.dumps([LISTING])),
    "list_activity": lambda r: r.list_activity(0, 10),
    "configure_activity": lambda r: r.configure_activity(json.dumps({"batch": 5})),
    "realm_setup_completed": lambda r: r.realm_setup_completed(
        json.dumps({"realm_backend_canister_id": REALM})
    ),
    "claim_slug [new slug]": lambda r: r.claim_slug(
        "fresh-slug", REALM_FRONTEND, REALM, "", "", None, None, None, None
    ),
    "claim_slug [the realm's slug]": lambda r: r.claim_slug(
        "realm-slug", REALM_FRONTEND, REALM, "", "", None, None, None, None
    ),
    "claim_slug [another frontend]": lambda r: r.claim_slug(
        "realm-slug", NEW_FRONTEND, REALM, "", "", None, None, None, None
    ),
    "resolve_slug": lambda r: r.resolve_slug("realm-slug"),
    "list_pending_pretty_hostnames": lambda r: r.list_pending_pretty_hostnames(),
    "set_pretty_hostname_status": lambda r: r.set_pretty_hostname_status(
        "realm-slug", "live"
    ),
    "get_credits": lambda r: r.get_credits(USER),
    "add_credits": lambda r: r.add_credits(USER, 10, "", "Credit top-up"),
    "deduct_credits": lambda r: r.deduct_credits(USER, 1, "Credit spend"),
    "issue_voucher": lambda r: r.issue_voucher(
        json.dumps({"checksum": checksum_for_code("NEWCODE"), "credits": 10})
    ),
    "redeem_voucher": lambda r: r.redeem_voucher("CELLCODE"),
    "my_voucher_redemptions": lambda r: r.my_voucher_redemptions(),
    "get_transactions": lambda r: r.get_transactions(USER, 50),
    "billing_status": lambda r: r.billing_status(),
    "request_deployment": lambda r: r.request_deployment(
        json.dumps(
            {
                "name": "New realm",
                "network": "local",
                "gos": {"implementation": "realms-gos", "version": "0.9.0"},
                "realm": {"name": "New realm"},
            }
        )
    ),
    "deployment_failed": lambda r: r.deployment_failed(
        JOB, "the stand did not build", ""
    ),
    "deployment_succeeded": lambda r: r.deployment_succeeded(JOB, ""),
    "deployment_retried": lambda r: r.deployment_retried(JOB, ""),
    "publish_version": lambda r: r.publish_version(json.dumps({"version": "0.9.1"})),
    "get_latest_version": lambda r: r.get_latest_version(),
    "list_versions": lambda r: r.list_versions(),
    "list_unpaid_deployments": lambda r: r.list_unpaid_deployments(),
    "request_upgrade": lambda r: r.request_upgrade(
        json.dumps(
            {
                "backend_canister_id": REALM,
                "reported_cycles": 2_000_000_000_000,
                "current_version": "0.8.0",
                "network": "local",
            }
        )
    ),
    "get_invitation_mode": lambda r: r.get_invitation_mode(),
    "is_principal_activated": lambda r: r.is_principal_activated(USER),
    "is_principal_activated [invitation mode off]": lambda r: r.is_principal_activated(
        USER
    ),
    "redeem_invitation_code": lambda r: r.redeem_invitation_code("INVITE1"),
    "set_invitation_mode": lambda r: r.set_invitation_mode("true"),
    "create_invitation_codes": lambda r: r.create_invitation_codes(
        json.dumps([{"hash": hash_code("NEWCODE"), "credits": 5, "expires_at": 0}])
    ),
    "revoke_invitation_code": lambda r: r.revoke_invitation_code(hash_code("INVITE1")),
    "deactivate_principal": lambda r: r.deactivate_principal(USER),
    "list_invitation_codes": lambda r: r.list_invitation_codes(),
    "list_activated_principals": lambda r: r.list_activated_principals(),
    "configure": lambda r: r.configure(
        json.dumps({"portal_url": "https://portal.example"})
    ),
    "get_env_config": lambda r: r.get_env_config(),
    "get_runtime_flags": lambda r: r.get_runtime_flags(),
    "set_alpha_message": lambda r: r.set_alpha_message(
        json.dumps({"en": "Maintenance tonight."})
    ),
    "set_canister_config_json": lambda r: r.set_canister_config_json(
        json.dumps({"network": "local"})
    ),
    "set_test_flags_json": lambda r: r.set_test_flags_json(
        json.dumps({"test_flags": {"test_mode": False}})
    ),
}

CELLS = [
    (row, column)
    for row in ROWS
    if tables.method_of(row) not in tables.BUILT_INS
    for column in COLUMNS
]


@pytest.mark.parametrize("row,column", CELLS, ids=[f"{r}-{c}" for r, c in CELLS])
def test_the_method_answers_the_caller_as_the_table_says(world, row, column):
    if row in SETUP:
        SETUP[row](world, column)
    before = _snapshot(world)

    reply = _as(world, column, lambda: CALLS[row](world))

    outcome = _outcome(reply)
    assert outcome == tables.expected(ROWS[row][column]), f"{row} as {column}: {reply}"
    if outcome != "allowed":
        assert (
            _snapshot(world) == before
        ), f"{row} as {column} was refused but changed what is stored"


def test_every_public_method_has_a_row_and_every_row_a_method():
    did = tables.did_methods(DID)
    rows = {tables.method_of(row) for row in ROWS}
    assert did - rows == set(), "methods without a row"
    assert rows - did == set(), "rows without a method"
    assert (
        tables.decorated_methods(MAIN) | (did & tables.BUILT_INS) == did
    ), "main.py and the .did name different methods"
    assert set(CALLS) == {
        row for row in ROWS if tables.method_of(row) not in tables.BUILT_INS
    }


def test_every_row_has_a_cell_for_every_caller_and_every_open_cell_a_question():
    assert COLUMNS == list(PRINCIPALS)
    tables.check_cells(COLUMNS, ROWS, QUESTIONS)
