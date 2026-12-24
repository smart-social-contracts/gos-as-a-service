"""``request_deployment`` names the list of packages the installer installs from: the catalog's, never the caller's.

The manifest it sends the installer carries ``packages_lock``, the GOS version and the ``packages_lock_sha256`` the
catalog keeps for it, when the catalog has one; any ``packages_lock`` the caller wrote is dropped.
"""

import json

import pytest

from realm_registry_backend.api.credits import add_user_credits
from realm_registry_backend.core.env_config import apply_env_config, get_installer_id
from realm_registry_backend.core.models import (
    CreditTransaction,
    DeploymentCreditHold,
    UserCredits,
    VersionInfo,
)

FOUNDER = "founder-principal"
INSTALLER = "aaaaa-aa"
LOCK = "5c" * 32


class _Installer:
    """Stands in for the installer: records the manifests it is sent."""

    sent = []

    def __init__(self, _principal):
        pass

    def enqueue_deployment(self, manifest_json):
        _Installer.sent.append(json.loads(manifest_json))
        return "enqueue"

    def cancel_deployment(self, _job_id):
        return "cancel"


@pytest.fixture
def registry_sending(registry, monkeypatch):
    previous_installer, previous_caller = (
        get_installer_id(),
        registry.ic.caller.return_value,
    )
    _clear()
    VersionInfo(
        id="0.8.3",
        version="0.8.3",
        packages_lock_sha256=LOCK,
        published_at=2.0,
        is_latest=True,
    )
    VersionInfo(id="0.8.2", version="0.8.2", published_at=1.0)
    apply_env_config({"installer_id": INSTALLER})
    add_user_credits(FOUNDER, 5)
    registry.ic.caller.return_value = FOUNDER
    registry.ic.is_controller.return_value = False
    monkeypatch.setattr(registry, "RealmInstallerService", _Installer)
    _Installer.sent = []
    yield registry
    _clear()
    apply_env_config({"installer_id": previous_installer})
    registry.ic.caller.return_value = previous_caller


def _clear():
    for entity in (VersionInfo, CreditTransaction, DeploymentCreditHold, UserCredits):
        for row in list(entity.instances()):
            row.delete()


def _manifest(version, **fields):
    return {
        "name": "Quiet Cove",
        "network": "local",
        "deploy_version": version,
        "gos": {"implementation": "realms-gos", "version": version},
        "realm": {"name": "Quiet Cove"},
        **fields,
    }


_jobs = iter(range(1, 10**6))


def _request(registry, manifest):
    """``request_deployment`` as the IC runs it, the installer queueing the job under a new id."""
    run = registry.request_deployment(json.dumps(manifest))
    answer = None
    try:
        while True:
            run.send(answer)
            answer = {
                "Ok": {
                    "job_id": f"job_{next(_jobs)}",
                    "status": "pending",
                    "realm_name": "Quiet Cove",
                    "network": "local",
                }
            }
    except StopIteration as done:
        return json.loads(done.value)


def test_a_deployment_of_a_version_with_a_list_names_the_catalogs_list(
    registry_sending,
):
    reply = _request(registry_sending, _manifest("0.8.3"))

    assert reply["success"], reply
    (sent,) = _Installer.sent
    assert sent["packages_lock"] == {"gos_version": "0.8.3", "sha256": LOCK}


def test_the_list_a_caller_names_is_replaced_by_the_catalogs(registry_sending):
    _request(
        registry_sending,
        _manifest("0.8.3", packages_lock={"gos_version": "0.8.3", "sha256": "0" * 64}),
    )

    (sent,) = _Installer.sent
    assert sent["packages_lock"] == {"gos_version": "0.8.3", "sha256": LOCK}


def test_a_version_without_a_list_is_refused_even_if_the_caller_names_one(
    registry_sending,
):
    reply = _request(
        registry_sending,
        _manifest("0.8.2", packages_lock={"gos_version": "0.8.3", "sha256": LOCK}),
    )

    assert reply == {
        "success": False,
        "error": "Realms GOS 0.8.2 has no list of packages, so no new realm is "
        "deployed on it: choose a version the catalog offers",
    }
    assert _Installer.sent == []


def test_an_order_the_installer_refuses_against_the_list_is_refused_with_its_reason_and_holds_no_credit(
    registry_sending,
):
    refusal = "founding installs failed (1 failed): ext-b: ext-b is not in the list of packages of GOS 0.8.3"
    manifest = _manifest(
        "0.8.3",
        realm={
            "name": "Quiet Cove",
            "codex": {"package": "agora"},
            "extensions": [{"id": "ext-b"}],
        },
    )
    run = registry_sending.request_deployment(json.dumps(manifest))
    run.send(None)  # the call to the installer
    with pytest.raises(StopIteration) as done:
        run.send({"Err": {"message": refusal}})

    assert json.loads(done.value.value) == {"success": False, "error": refusal}
    assert list(DeploymentCreditHold.instances()) == []
    assert _Installer.sent[0]["packages_lock"] == {
        "gos_version": "0.8.3",
        "sha256": LOCK,
    }
