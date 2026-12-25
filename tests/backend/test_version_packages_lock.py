"""A published version keeps the SHA-256 of its list of packages (``release/<version>/packages.lock.json``) and shows it.

``publish_version`` takes it as ``packages_lock_sha256``, 64 lowercase hex digits. A caller that sends none publishes a
version without a list, as every caller did before; publishing a version again without it keeps the list it has. A
row stored before the field existed reads as a version without a list.
"""

import json

import pytest
from ic_python_db import Database

from realm_registry_backend.core.models import VersionInfo

LOCK = "3f" * 32
OTHER_LOCK = "a0" * 32


@pytest.fixture(autouse=True)
def no_versions(registry):
    registry.ic.is_controller.return_value = True
    for row in list(VersionInfo.instances()):
        row.delete()
    yield
    for row in list(VersionInfo.instances()):
        row.delete()


def publish(registry, **fields):
    return registry.publish_version(json.dumps({"version": "0.8.3", **fields}))


def latest(registry):
    return json.loads(registry.get_latest_version()["Ok"])


def listed(registry):
    reply = json.loads(registry.list_versions())
    assert reply["success"], reply
    return {v["version"]: v for v in reply["versions"]}


def test_a_version_published_with_its_list_shows_the_lists_sha256(registry):
    assert "Ok" in publish(registry, packages_lock_sha256=LOCK)

    assert VersionInfo["id", "0.8.3"].packages_lock_sha256 == LOCK
    assert latest(registry)["packages_lock_sha256"] == LOCK
    assert listed(registry)["0.8.3"]["packages_lock_sha256"] == LOCK


def test_a_caller_that_sends_no_list_publishes_a_version_without_one_which_is_not_offered(
    registry,
):
    assert "Ok" in publish(
        registry, backend_wasm_url="https://example.org/realm_backend.wasm.gz"
    )

    assert latest(registry)["packages_lock_sha256"] == ""
    assert "0.8.3" not in listed(registry)  # no new realm is deployed on it


def test_a_version_with_a_leading_v_is_refused_with_a_list(registry):
    reply = registry.publish_version(
        json.dumps({"version": "v0.8.3", "packages_lock_sha256": LOCK})
    )

    assert "without a leading v (0.8.3, not v0.8.3)" in reply["Err"]
    assert VersionInfo["id", "v0.8.3"] is None
    assert "Ok" in registry.publish_version(
        json.dumps({"version": "v0.8.3"})
    )  # without a list, as before


def test_publishing_again_without_the_field_keeps_the_list(registry):
    assert "Ok" in publish(registry, packages_lock_sha256=LOCK)
    assert "Ok" in publish(
        registry, backend_wasm_url="https://example.org/again.wasm.gz"
    )

    assert latest(registry)["packages_lock_sha256"] == LOCK
    assert latest(registry)["backend_wasm_url"] == "https://example.org/again.wasm.gz"


def test_publishing_again_with_another_list_replaces_it(registry):
    assert "Ok" in publish(registry, packages_lock_sha256=LOCK)
    assert "Ok" in publish(registry, packages_lock_sha256=OTHER_LOCK)

    assert latest(registry)["packages_lock_sha256"] == OTHER_LOCK


@pytest.mark.parametrize(
    "value",
    [
        "",
        None,
        7,
        "sha256:" + LOCK,
        LOCK.upper(),
        LOCK[:-1],
        LOCK + "0",
        "g" * 64,
        " " + LOCK[1:],
    ],
)
def test_a_value_that_is_not_a_sha256_is_refused_and_nothing_is_stored(registry, value):
    reply = publish(registry, packages_lock_sha256=value)

    assert "64 lowercase hex digits" in reply["Err"]
    assert VersionInfo["id", "0.8.3"] is None


def test_a_refused_value_leaves_the_stored_list_as_it_was(registry):
    assert "Ok" in publish(registry, packages_lock_sha256=LOCK)

    assert "Err" in publish(registry, packages_lock_sha256="sha256:" + OTHER_LOCK)
    assert latest(registry)["packages_lock_sha256"] == LOCK


def test_only_a_controller_publishes_a_list(registry):
    registry.ic.is_controller.return_value = False

    assert "Err" in publish(registry, packages_lock_sha256=LOCK)
    assert VersionInfo["id", "0.8.3"] is None


def test_a_row_stored_before_the_field_existed_reads_as_a_version_without_a_list(
    registry,
):
    assert "Ok" in publish(
        registry, backend_wasm_url="https://example.org/realm_backend.wasm.gz"
    )
    storage = Database.get_instance()._db_storage.data
    rows = [
        k
        for k, v in storage.items()
        if '"packages_lock_sha256"' in str(v) and '"0.8.3"' in str(v)
    ]
    assert len(rows) == 1
    old = json.loads(storage[rows[0]])
    del old["packages_lock_sha256"]
    storage[rows[0]] = json.dumps(old)
    Database.get_instance().clear_registry()

    assert latest(registry)["packages_lock_sha256"] == ""
    assert "0.8.3" not in listed(registry)
    assert "Ok" in publish(
        registry, packages_lock_sha256=LOCK
    )  # the old row takes a list when published again
    assert latest(registry)["packages_lock_sha256"] == LOCK
