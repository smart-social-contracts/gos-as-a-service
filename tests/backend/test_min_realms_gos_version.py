"""The oldest Realms GOS release a new realm may be deployed on: a controller's setting, 0.9.0-rc1 until one changes
it.
The catalog (``list_versions``) leaves out the releases below it and ``request_deployment`` refuses them."""

import json

import pytest

from installer_sim import empty
from realm_registry_backend.api.credits import add_user_credits
from realm_registry_backend.core.env_config import apply_env_config, get_installer_id
from realm_registry_backend.core.models import (
    CreditTransaction, DeploymentCreditHold, RegistryConfig, UserCredits, VersionInfo,
)
from realm_registry_backend.core.release_versions import release_key

FOUNDER = "founder-principal"
CONTROLLER = "controller-principal"
INSTALLER = "aaaaa-aa"  # any principal the stub parses; the test answers for the installer
SETTING = "env:min_realms_gos_version"
CATALOG = ["0.7.2", "0.8.0-rc3", "0.8.0", "0.8.1", "0.8.2-rc1", "0.9.0"]  # oldest first, each with a list


@pytest.fixture
def registry_with_catalog(registry):
    """The registry's real main.py with CATALOG published, 0.8.1 the minimum, and FOUNDER able to pay for a realm.
    What the test changes is put back afterwards."""
    previous_installer, previous_caller = get_installer_id(), registry.ic.caller.return_value
    _clear_rows()
    for n, version in enumerate(CATALOG):
        VersionInfo(id=version, version=version, published_at=float(n), is_latest=version == CATALOG[-1],
                    packages_lock_sha256=f"{n:02d}" * 32)
    VersionInfo(id="main", version="main", published_at=-1.0, packages_lock_sha256="ab" * 32)
    apply_env_config({"installer_id": INSTALLER, "min_realms_gos_version": "0.8.1"})
    add_user_credits(FOUNDER, 5)
    _call_as(registry, FOUNDER)
    yield registry
    _clear_rows()
    apply_env_config({"installer_id": previous_installer})
    _call_as(registry, previous_caller)


def _clear_rows():
    empty(VersionInfo, CreditTransaction, DeploymentCreditHold, UserCredits)
    for key in (SETTING, "invitation_code_mode", "env:enabled_gos"):
        if RegistryConfig[key]:
            RegistryConfig[key].delete()


def _call_as(registry, caller, controller=False):
    registry.ic.caller.return_value = caller
    registry.ic.is_controller.return_value = controller


def _catalog(registry):
    return json.loads(registry.list_versions())


def _manifest(version, gos="realms-gos"):
    """A manifest as the wizard writes it, which names the version twice."""
    return {"name": "Quiet Cove", "network": "local", "deploy_version": version,
            "gos": {"implementation": gos, "version": version}, "realm": {"name": "Quiet Cove"}}


def _request_deployment(registry, manifest):
    """``request_deployment`` run as the IC runs it, the installer queueing every job it is sent. Returns the reply and
    the number of calls it made to the installer."""
    run = registry.request_deployment(json.dumps(manifest))
    installer_calls, answer = 0, None
    try:
        while True:
            run.send(answer)
            installer_calls += 1
            answer = {"Ok": {"job_id": "job_1", "status": "pending", "realm_name": "Quiet Cove", "network": "local"}}
    except StopIteration as done:
        return json.loads(done.value), installer_calls


def _set_minimum(registry, version, controller=True):
    _call_as(registry, CONTROLLER, controller)
    reply = registry.configure(json.dumps({"min_realms_gos_version": version}))
    _call_as(registry, FOUNDER)
    return reply


# ── Release order ──────────────────────────────────────────────────────


def test_releases_sort_as_semver_with_or_without_a_v():
    order = ["0.7.2", "0.8.0-alpha", "0.8.0-rc.2", "0.8.0-rc.10", "0.8.0-rc3", "v0.8.0", "0.8.1", "0.10.0", "1.0.0"]
    keys = [release_key(v) for v in order]
    assert keys == sorted(keys)
    assert len(set(keys)) == len(keys)
    assert release_key("v0.8.1") == release_key("0.8.1")


@pytest.mark.parametrize("not_a_release", [
    "main", "latest", "", None, "0.8", "0.8.1.2", "0.8.1-", "0.8.1-rc_1", "vv0.8.1", "0.x.1",
    # Semver numbers have no leading zero: a typo such as 08.1.0 is refused, not read as 8.1.0.
    "08.1.0", "0.08.1", "0.8.01", "0.8.1-rc.01", "0.8.1-rc..1", "0.8.1-rc.",
])
def test_only_major_minor_patch_is_a_release(not_a_release):
    assert release_key(not_a_release) is None


@pytest.mark.parametrize("release", ["0.0.0", "0.10.0", "10.0.0", "0.8.1-rc.0", "0.8.1-0a", "0.8.1-rc-1"])
def test_a_zero_alone_and_a_zero_inside_a_word_are_allowed(release):
    assert release_key(release) is not None


# ── The setting ────────────────────────────────────────────────────────


def test_the_minimum_is_the_first_release_that_seats_its_founder_until_a_controller_sets_one(registry_with_catalog):
    registry = registry_with_catalog
    RegistryConfig[SETTING].delete()
    assert _catalog(registry)["min_version"] == "0.9.0-rc1"
    assert json.loads(registry.get_env_config())["min_realms_gos_version"] == "0.9.0-rc1"


def test_only_a_controller_changes_the_minimum(registry_with_catalog):
    registry = registry_with_catalog
    assert _set_minimum(registry, "0.8.2", controller=False) == {"Err": "Only controllers can configure the registry"}
    assert _catalog(registry)["min_version"] == "0.8.1"

    assert "Ok" in _set_minimum(registry, "0.8.2")
    assert _catalog(registry)["min_version"] == "0.8.2"


@pytest.mark.parametrize("not_a_release", ["main", "", "0.8", "08.1.0"])
def test_the_minimum_must_be_a_release(registry_with_catalog, not_a_release):
    registry = registry_with_catalog
    reply = _set_minimum(registry, not_a_release)
    assert "min_realms_gos_version must be a Realms GOS release" in reply["Err"]
    assert _catalog(registry)["min_version"] == "0.8.1"


# ── The catalog ────────────────────────────────────────────────────────


def test_the_catalog_offers_the_releases_from_the_minimum_on_newest_first(registry_with_catalog):
    catalog = _catalog(registry_with_catalog)
    assert catalog["success"] is True
    assert [v["version"] for v in catalog["versions"]] == ["0.9.0", "0.8.2-rc1", "0.8.1", "main"]


# ── request_deployment ─────────────────────────────────────────────────


def test_a_release_below_the_minimum_is_refused_before_credits_and_the_installer(registry_with_catalog):
    registry = registry_with_catalog
    reply, installer_calls = _request_deployment(registry, _manifest("0.8.0"))
    assert reply["success"] is False
    assert "0.8.1" in reply["error"] and "0.8.0" in reply["error"]
    assert installer_calls == 0
    assert list(DeploymentCreditHold.instances()) == []
    assert UserCredits[FOUNDER].balance == 5


def test_the_version_is_checked_wherever_the_manifest_names_it(registry_with_catalog):
    registry = registry_with_catalog
    manifest = _manifest("0.8.1")
    manifest["gos"]["version"] = "0.8.0-rc3"
    reply, installer_calls = _request_deployment(registry, manifest)
    assert "0.8.0-rc3" in reply["error"] and installer_calls == 0


@pytest.mark.parametrize("version", ["0.8.1", "0.9.0", "main"])
def test_the_minimum_a_later_release_and_main_are_deployed(registry_with_catalog, version):
    registry = registry_with_catalog
    reply, installer_calls = _request_deployment(registry, _manifest(version))
    assert reply["success"] is True, reply
    assert installer_calls == 1
    assert DeploymentCreditHold["job_1"].principal_id == FOUNDER


@pytest.mark.parametrize("implementation", ["monad-gos", " monad-gos "])
def test_monad_gos_is_not_held_to_the_realms_gos_minimum(registry_with_catalog, implementation):
    """The installer strips the implementation before it takes the Monad GOS path, and so does the check. (Monad GOS
    is off until the admin turns it on, test_gos_availability.py; here it is on.)"""
    apply_env_config({"enabled_gos": ["realms-gos", "monad-gos"]})
    reply, _ = _request_deployment(registry_with_catalog, _manifest("0.1.0", gos=implementation))
    assert reply["success"] is True, reply


@pytest.mark.parametrize("implementation", ["realms-gos", "realms-gos ", " ", "", None, "Realms-GOS", "Monad-GOS",
                                            "some-other-gos"])
def test_every_other_implementation_is_held_to_the_minimum(registry_with_catalog, implementation):
    """Everything but Monad GOS is installed from the Realms GOS stand template, so no spelling escapes the check.
    An odd spelling (``Realms-GOS``, ``Monad-GOS``) is now refused one check earlier, by the GOS switch
    (test_gos_availability.py), which allows exact GOS ids only, even with Monad GOS on."""
    apply_env_config({"enabled_gos": ["realms-gos", "monad-gos"]})
    reply, installer_calls = _request_deployment(registry_with_catalog, _manifest("0.8.0", gos=implementation))
    assert reply["success"] is False
    assert "0.8.1" in reply["error"] or "is not available on this platform" in reply["error"]
    assert installer_calls == 0


def test_raising_the_minimum_to_0_8_2_hides_and_refuses_0_8_1(registry_with_catalog):
    registry = registry_with_catalog
    assert "Ok" in _set_minimum(registry, "0.8.2")

    assert [v["version"] for v in _catalog(registry)["versions"]] == ["0.9.0", "main"]
    reply, installer_calls = _request_deployment(registry, _manifest("0.8.1"))
    assert "0.8.2" in reply["error"] and installer_calls == 0
    # 0.8.2-rc1 is a pre-release of 0.8.2, so below it.
    reply, installer_calls = _request_deployment(registry, _manifest("0.8.2-rc1"))
    assert reply["success"] is False and installer_calls == 0
