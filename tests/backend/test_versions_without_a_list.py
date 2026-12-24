"""No new Realms GOS realm is deployed on a version without a list of packages, ``main`` included.

The registry refuses such a version in one sentence and does not offer it, refuses a manifest that names no version
(naming the field), and one whose two version fields differ. Monad GOS has no list here: it is deployed only with no
package to install. The installer, whatever the registry checked, installs no package without a list: it refuses such
an order when it is enqueued, and fails a stored job that orders packages without one before a canister exists.
"""

import json

import pytest

from realm_registry_backend.api.credits import add_user_credits
from realm_registry_backend.core.env_config import apply_env_config
from realm_registry_backend.core.models import VersionInfo
from realm_installer import packages_lock
from test_registry_deployment_list import (
    LOCK,
    _Installer,
    _manifest,
    _request,
    registry_sending,
)  # noqa: F401
from test_installer_order_before_stand import enqueue


def _catalog(registry):
    return [v["version"] for v in json.loads(registry.list_versions())["versions"]]


def test_a_release_without_a_list_is_refused_and_not_offered(registry_sending):
    reply = _request(registry_sending, _manifest("0.8.2"))

    assert reply["error"] == (
        "Realms GOS 0.8.2 has no list of packages, so no new realm is deployed on it: "
        "choose a version the catalog offers"
    )
    assert _Installer.sent == []
    assert _catalog(registry_sending) == ["0.8.3"]


def test_main_is_deployed_only_with_a_list(registry_sending):
    reply = _request(registry_sending, _manifest("main"))
    assert "Realms GOS main has no list of packages" in reply["error"]
    assert "main" not in _catalog(registry_sending)

    VersionInfo(
        id="main", version="main", packages_lock_sha256="cd" * 32, published_at=3.0
    )
    reply = _request(registry_sending, _manifest("main"))
    assert reply["success"], reply
    assert _Installer.sent[-1]["packages_lock"] == {
        "gos_version": "main",
        "sha256": "cd" * 32,
    }
    assert _catalog(registry_sending) == ["main", "0.8.3"]


def test_a_manifest_that_names_no_version_is_refused_naming_the_field(registry_sending):
    manifest = _manifest("0.8.3")
    del manifest["deploy_version"]
    del manifest["gos"]["version"]

    reply = _request(registry_sending, manifest)

    assert (
        reply["error"]
        == "gos.version is required: name the Realms GOS version the realm is deployed on"
    )
    assert _Installer.sent == []


def test_a_manifest_whose_two_version_fields_differ_is_refused(registry_sending):
    manifest = _manifest("0.8.3")
    manifest["deploy_version"] = "main"

    reply = _request(registry_sending, manifest)

    assert (
        reply["error"]
        == "deploy_version main and gos.version 0.8.3 name different versions: name one"
    )


def test_either_version_field_alone_names_the_version(registry_sending):
    manifest = _manifest("0.8.3")
    del manifest["deploy_version"]
    assert _request(registry_sending, manifest)["success"]
    add_user_credits("founder-principal", 5)  # for the second realm
    manifest = _manifest("0.8.3")
    del manifest["gos"]["version"]
    assert _request(registry_sending, manifest)["success"]


def test_monad_gos_is_deployed_without_a_list_only_when_it_installs_no_package(
    registry_sending,
):
    apply_env_config({"enabled_gos": ["realms-gos", "monad-gos"]})
    try:
        bare = {
            **_manifest("0.1.0"),
            "gos": {"implementation": "monad-gos", "version": "0.1.0"},
        }
        assert _request(registry_sending, bare)["success"]
        assert "packages_lock" not in _Installer.sent[-1]

        with_codex = {
            **bare,
            "realm": {
                "name": "Quiet Cove",
                "codex": {"package": "agora", "version": "1.1.0"},
            },
        }
        reply = _request(registry_sending, with_codex)
        assert reply["error"] == (
            "Monad GOS has no list of packages, so a Monad realm installs none: "
            "leave realm.codex and realm.extensions out"
        )
    finally:
        apply_env_config({"enabled_gos": ["realms-gos"]})


# -- the installer ------------------------------------------------------------------------------------------------------


def test_the_installer_refuses_an_order_of_packages_without_a_list_when_it_is_enqueued(
    installer,
):
    reply = enqueue(installer, **{packages_lock.MANIFEST_KEY: None})

    assert "Err" in reply and packages_lock.NO_LIST in json.dumps(reply)
    assert list(installer.DeploymentJob.instances()) == []


def test_an_order_without_packages_or_a_list_is_enqueued(installer):
    reply = enqueue(
        installer, **{packages_lock.MANIFEST_KEY: None, "realm": {"name": "Quiet Cove"}}
    )

    assert reply == {"went on": "raw_rand"}


@pytest.mark.parametrize(
    "manifest, problem",
    [
        (
            {"realm": {"codex": {"package": "agora", "version": "1.1.0"}}},
            packages_lock.NO_LIST,
        ),
        ({"realm": {"name": "Quiet Cove"}}, ""),
    ],
)
def test_a_stored_job_that_orders_packages_without_a_list_fails_before_a_canister_exists(
    installer, manifest, problem
):
    """A job stored before this check (by an older installer) reaches the provisioning pass, which checks it before
    stand_create with the function that builds its package steps."""
    run_ = installer._order_problem(manifest)
    with pytest.raises(StopIteration) as done:
        run_.send(
            None
        )  # no call: what the list would decide, the missing list decides already
    assert done.value.value == problem


def test_a_package_step_without_a_digest_installs_nothing(installer):
    with pytest.raises(
        installer.packages_lock.ListError, match="names no list of packages"
    ):
        installer._order_against_list(
            {"realm": {"codex": {"package": "agora", "version": "1.1.0"}}},
            "file-registry-principal",
        ).send(None)
