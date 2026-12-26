"""Upgrades asked for by a realm are not available yet.

``request_upgrade`` refuses everyone but a controller in one sentence, before any credit is looked at or held and
before the installer is asked: who asks, who pays, and whether Casals or the installer upgrades a realm are still to
be designed. A controller asks for one under the id of the realm's own backend, which pays for it.
"""

import json

import pytest

from core.env_config import apply_env_config, get_installer_id
from core.models import CreditTransaction, DeploymentCreditHold, RealmRecord, UserCredits, VersionInfo
from installer_sim import empty

REALM = "rrkah-fqaaa-aaaaa-aaaaq-cai"
FRONTEND = "ryjl3-tyaaa-aaaaa-aaaba-cai"
REQUEST = {"backend_canister_id": REALM, "reported_cycles": 10**13, "current_version": "0.8.2", "network": "local"}
ACCEPTED = {"Ok": {"job_id": "job_1", "status": "pending", "realm_name": "Quiet Cove", "network": "local"}}


class _Installer:
    """Stands in for the installer: records what it is asked."""

    asked = []

    def __init__(self, principal):
        pass

    def enqueue_deployment(self, manifest_json):
        _Installer.asked.append(json.loads(manifest_json))

    def cancel_deployment(self, job_id):
        _Installer.asked.append(f"cancel {job_id}")


@pytest.fixture
def realm(registry, monkeypatch):
    """A registered realm with credits, a newer version in the catalog, and the realm calling as a controller."""
    models = RealmRecord, UserCredits, VersionInfo, DeploymentCreditHold, CreditTransaction
    installer_id = get_installer_id()
    empty(*models)
    apply_env_config({"installer_id": "aaaaa-aa"})
    RealmRecord(id=REALM, name="Quiet Cove", frontend_canister_id=FRONTEND)
    UserCredits(principal_id=REALM, balance=20, total_purchased=20, total_spent=0)
    VersionInfo(id="0.8.2", version="0.8.2", is_latest=False)
    VersionInfo(id="0.8.3", version="0.8.3", is_latest=True, backend_wasm_url="https://w", frontend_tar_url="https://t",
                backend_wasm_hash="ab" * 32)
    registry.ic.caller.return_value = REALM
    registry.ic.is_controller.return_value = True
    registry.ic.id.return_value = "registry-id"
    monkeypatch.setattr(registry, "RealmInstallerService", _Installer)
    monkeypatch.setattr(_Installer, "asked", [])
    yield registry
    empty(*models)
    apply_env_config({"installer_id": installer_id, "can_test_mode": False})
    registry.ic.is_controller.return_value = False


def _ask(registry, *answers, **fields):
    """The reply to an upgrade request, the installer giving ``answers`` in turn (an exception is raised)."""
    run = registry.request_upgrade(json.dumps({**REQUEST, **fields}))
    try:
        run.send(None)
        for answer in answers:
            run.throw(answer) if isinstance(answer, Exception) else run.send(answer)
    except StopIteration as done:
        return json.loads(done.value)
    raise AssertionError("it asked the installer more than the test answers")


def test_a_realm_asking_for_an_upgrade_is_refused_before_anything_else(realm, monkeypatch):
    asked = []
    for name in ("get_user_credits", "get_registered_realm"):
        monkeypatch.setattr(realm, name, lambda *a: asked.append(a) or {"success": True})
    realm.ic.is_controller.return_value = False

    reply = _ask(realm)

    assert reply == {"success": False, "error": realm.UPGRADES_REFUSED}
    assert reply["error"] == (
        "Upgrades asked for by a realm are not available yet: "
        "only a controller may start one for now."
    )
    assert asked == _Installer.asked == []
    assert list(DeploymentCreditHold.instances()) == list(CreditTransaction.instances()) == []


@pytest.mark.parametrize("fields,change,error", [
    ({"backend_canister_id": FRONTEND}, None, f"Caller {REALM} does not match backend_canister_id {FRONTEND}"),
    ({"network": " "}, None, "network is required"),
    ({}, lambda: empty(RealmRecord), f"Realm not registered: {REALM}"),
    ({}, lambda: setattr(RealmRecord["id", REALM], "frontend_canister_id", ""),
     f"No frontend recorded for realm: {REALM}"),
    ({}, lambda: setattr(UserCredits["principal_id", REALM], "balance", 4), "Insufficient credits: 4 < 5."),
    ({"reported_cycles": 10**12 - 1}, None, "Insufficient cycles: 999999999999 < 1000000000000."),
    ({}, lambda: empty(VersionInfo), "No versions available for upgrade"),
    ({"current_version": "0.8.3"}, None, "Already on latest version: 0.8.3"),
    ({}, lambda: apply_env_config({"installer_id": ""}), "No installer configured"),
    ({"reported_cycles": "many"}, None, "invalid literal"),
])
def test_an_upgrade_that_cannot_be_done_never_reaches_the_installer(realm, fields, change, error):
    if change:
        change()
    reply = _ask(realm, **fields)
    assert reply["success"] is False and error in reply["error"]
    assert _Installer.asked == []


def test_a_controllers_upgrade_is_queued_for_the_realms_own_canisters_and_paid_by_it(realm):
    reply = _ask(realm, ACCEPTED)

    assert reply == {"success": True, **ACCEPTED["Ok"], "credits_held": 5, "target_version": "0.8.3"}
    (manifest,) = _Installer.asked
    assert manifest["deploy_mode"] == "upgrade" and manifest["network"] == "local"
    assert manifest["canister_ids"] == {"backend": REALM, "frontend": FRONTEND}
    assert manifest["artifacts"] == {"realm_backend": "https://w", "realm_frontend": "https://t"}
    assert manifest["expected_hashes"] == {"backend_wasm": "ab" * 32}
    assert manifest["requesting_principal"] == REALM and manifest["registry_canister_id"] == "registry-id"
    assert DeploymentCreditHold["job_id", "job_1"].status == "held"
    assert UserCredits["principal_id", REALM].balance == 15


@pytest.mark.parametrize("answer,error", [
    ({"Err": {"message": "too many jobs"}}, "too many jobs"),
    ({"Ok": {"job_id": " "}}, "installer missing job_id"),
])
def test_an_upgrade_the_installer_does_not_queue_costs_nothing(realm, answer, error):
    assert _ask(realm, answer) == {"success": False, "error": error}
    assert UserCredits["principal_id", REALM].balance == 20


@pytest.mark.parametrize("cancelled", ["ok", RuntimeError("the installer is gone")])
def test_an_upgrade_whose_credits_cannot_be_held_is_cancelled(realm, monkeypatch, cancelled):
    monkeypatch.setattr(realm, "create_deployment_hold", lambda *_a: {"success": False, "error": "no credits left"})
    assert _ask(realm, ACCEPTED, cancelled) == {"success": False, "error": "no credits left"}
    assert _Installer.asked[1:] == ["cancel job_1"]


def test_in_test_mode_an_upgrade_costs_nothing(realm, registry_test_build):
    apply_env_config({"can_test_mode": True})
    empty(UserCredits)
    reply = _ask(realm, ACCEPTED)
    assert reply["credits_held"] == 0 and reply["can_test_mode"] is True
    assert list(DeploymentCreditHold.instances()) == []
