"""The registry's basic operations on its rows: realms, their slugs, the status and the credits."""

import time
from unittest import mock

import _cdk as basilisk
import pytest

from api import registry as realms_api
from core import models
from installer_sim import empty
from realm_registry_backend.api.credits import (
    add_user_credits,
    deduct_user_credits,
    get_billing_status,
    get_user_credits,
)
from realm_registry_backend.api.registry import (
    count_registered_realms,
    get_registered_realm,
    list_registered_realms,
    register_realm_by_caller,
    remove_registered_realm,
)
from realm_registry_backend.api.status import get_status
from realm_registry_backend.core.models import RealmRecord, SlugRecord, UserCredits

mock_ic = basilisk.ic


@pytest.fixture(autouse=True)
def _no_rows():
    empty(SlugRecord, RealmRecord, UserCredits)


def add_test_realm(realm_id: str, name: str = "Test Realm", url: str = "https://test.com"):
    """Register a realm as the realm itself."""
    mock_ic.caller.return_value = realm_id
    return register_realm_by_caller(name, url)


def test_register_realm():
    result = add_test_realm("test-realm-1", "Test Realm 1", "https://test1.com")
    assert result["success"], result
    assert "test-realm-1" in result["message"]

    result = add_test_realm("test-realm-1", "Test Realm 1 Updated", "https://test1-updated.com")
    assert result["success"], "Should allow updating existing realm"
    assert "updated" in result.get("message", "").lower()
    assert register_realm_by_caller("Test Realm 1", "", " https://test1.com/logo.png ", " https://api.test1.com ")["success"]
    realm = RealmRecord["id", "test-realm-1"]
    assert (realm.logo, realm.backend_url) == ("https://test1.com/logo.png", "https://api.test1.com")

    result = add_test_realm("test-realm-2", "")
    assert not result["success"], "Should not allow empty realm name"
    assert "cannot be empty" in result["error"]


def test_get_realm():
    add_test_realm("test-realm-1", "Test Realm 1", "https://test1.com")

    result = get_registered_realm("test-realm-1")
    assert result["success"], result
    realm = result["realm"]
    assert (realm["id"], realm["name"], realm["url"]) == ("test-realm-1", "Test Realm 1", "https://test1.com")

    result = get_registered_realm("non-existent")
    assert not result["success"], "Should return error for non-existent realm"
    assert "not found" in result["error"]


def test_list_and_count_realms(monkeypatch):
    assert len(list_registered_realms()) == count_registered_realms() == 0
    for n in (1, 2, 3):
        add_test_realm(f"test-realm-{n}")
    assert len(list_registered_realms()) == count_registered_realms() == 3

    mock_ic.caller.return_value = "test-realm-1"
    remove_registered_realm("test-realm-1")
    assert count_registered_realms() == 2
    monkeypatch.setattr(models.RealmRecord, "count", mock.Mock(side_effect=RuntimeError("the store is gone")))
    assert count_registered_realms() == 0


def test_the_realms_are_listed_a_page_at_a_time_newest_first(monkeypatch, registry):
    monkeypatch.setattr(realms_api, "REALMS_PAGE", 2)
    for n in range(1, 7):
        add_test_realm(f"test-realm-{n}")
    RealmRecord["id", "test-realm-4"].unlisted = True
    remove_registered_realm("test-realm-6")

    def page(after=None):
        return [realm["id"] for realm in registry.list_realms(after)]

    assert page() == ["test-realm-5", "test-realm-3"]
    assert page("test-realm-3") == ["test-realm-2", "test-realm-1"]
    assert page("test-realm-1") == page("test-realm-6") == []


def test_remove_realm():
    """Removing a realm also deletes its slug records."""
    add_test_realm("test-realm-1")
    SlugRecord(
        slug="slug-realm",
        realm_id="test-realm-1",
        frontend_canister_id="fe-canister",
        claimed_by="test-realm-1",
        claimed_at=time.time(),
    )

    result = remove_registered_realm("test-realm-1")
    assert result["success"], result
    assert not get_registered_realm("test-realm-1")["success"], "Realm should not exist after removal"
    assert SlugRecord["slug-realm"] is None

    result = remove_registered_realm("non-existent")
    assert not result["success"], "Should return error for non-existent realm"
    assert "not found" in result["error"]


def test_status():
    status = get_status()
    assert (status["status"], status["realms_count"]) == ("ok", 0)
    for field in ("version", "commit", "commit_datetime"):
        assert status[field], f"{field} should be non-empty"

    add_test_realm("test-realm-1")
    add_test_realm("test-realm-2")
    assert get_status()["realms_count"] == 2


def test_billing_status():
    def billing():
        result = get_billing_status()
        assert result["success"], result
        fields = ("users_count", "total_balance", "total_purchased", "total_spent")
        return tuple(result["billing"][field] for field in fields)

    assert billing() == (0, 0, 0, 0)

    added = add_user_credits("user-1", 100, description="Test top-up")
    assert added["success"], added
    assert added["credits"]["balance"] == 100
    assert billing() == (1, 100, 100, 0)

    added = add_user_credits("user-2", 200, description="Test top-up")
    assert added["success"], added
    assert billing() == (2, 300, 300, 0)

    deducted = deduct_user_credits("user-1", 30, description="Test spend")
    assert deducted["success"], deducted
    assert deducted["credits"]["balance"] == 70
    assert billing() == (2, 270, 300, 30)

    user = get_user_credits("user-1")
    assert user["success"], user
    credits = user["credits"]
    assert (credits["balance"], credits["total_purchased"], credits["total_spent"]) == (70, 100, 30)
