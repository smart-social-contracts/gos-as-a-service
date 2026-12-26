"""Tests for federation slug claim with GOS metadata."""

import json

import pytest
import _cdk as basilisk

from installer_sim import empty
from realm_registry_backend.api.registry import register_realm_by_caller
from realm_registry_backend.api.slugs import (
    DEFAULT_GGG_CONFORMANCE,
    DEFAULT_GOS_IMPLEMENTATION,
    DEFAULT_LOADER_PROFILE,
    _validate_slug,
    claim_slug_by_caller,
    resolve_slug_json,
)
from realm_registry_backend.core.env_config import apply_env_config
from realm_registry_backend.core.models import RealmRecord, SlugRecord

mock_ic = basilisk.ic

INSTALLER = "installer-principal"


@pytest.fixture(autouse=True)
def _clear_slugs_and_realms():
    empty(SlugRecord, RealmRecord)
    # A claim needs the environment's portal origin (casals.json portal_url).
    apply_env_config({"portal_url": "https://portal.example", "installer_id": INSTALLER})


def _register(backend_id: str, frontend_id: str):
    mock_ic.caller.return_value = backend_id
    result = register_realm_by_caller(
        "Test Realm",
        url="https://test.example",
        frontend_canister_id=frontend_id,
    )
    assert result["success"], result.get("error")


def test_claim_slug_stores_explicit_gos_metadata():
    backend_id = "backend-gos-1"
    frontend_id = "renrk-eyaaa-aaaaa-aaada-cai"
    _register(backend_id, frontend_id)
    mock_ic.caller.return_value = INSTALLER

    result = claim_slug_by_caller(
        "gos-realm",
        frontend_id,
        backend_id,
        gos_implementation="custom-gos",
        gos_version="9.9.9",
        ggg_conformance="2.0",
        loader_profile="custom-loader",
    )
    assert result["success"], result.get("error")

    payload = json.loads(resolve_slug_json("gos-realm"))
    assert payload["success"] is True
    assert payload["gos_implementation"] == "custom-gos"
    assert payload["gos_version"] == "9.9.9"
    assert payload["ggg_conformance"] == "2.0"
    assert payload["loader_profile"] == "custom-loader"


def test_claim_slug_defaults_without_gos_args():
    backend_id = "backend-gos-2"
    frontend_id = "rno2w-sqaaa-aaaaa-aaacq-cai"
    _register(backend_id, frontend_id)
    mock_ic.caller.return_value = INSTALLER

    result = claim_slug_by_caller("legacy-realm", frontend_id, backend_id)
    assert result["success"], result.get("error")

    payload = json.loads(resolve_slug_json("legacy-realm"))
    assert payload["success"] is True
    assert payload["gos_implementation"] == DEFAULT_GOS_IMPLEMENTATION
    assert payload["gos_version"] == ""
    assert payload["ggg_conformance"] == DEFAULT_GGG_CONFORMANCE
    assert payload["loader_profile"] == DEFAULT_LOADER_PROFILE


def test_a_frontend_is_a_canister_id_when_a_realm_registers_or_claims():
    mock_ic.caller.return_value = "backend-fe-check"
    for text in ("evil.example/x", "bkyz2-fmaaa-aaaaa-qaaaq-caj", "2vxsx-fae", "aaaaa-aa",
                 "2eqns-rmzes-7npxw-dxpw2-qdy2s-mw6ix-svdo2-oya7o-a6ldc-sqgwh-bqe"):
        result = register_realm_by_caller("Realm", url="https://x.example", frontend_canister_id=text)
        assert result == {"success": False, "error": "frontend_canister_id must be a canister id"}, text
    _register("backend-fe-check", "bkyz2-fmaaa-aaaaa-qaaaq-cai")
    mock_ic.caller.return_value = INSTALLER
    refused = claim_slug_by_caller("fe-check", "realm.evil.example", "backend-fe-check")
    assert refused == {"success": False, "error": "frontend_canister_id must be a canister id"}
    assert claim_slug_by_caller("fe-check", "bkyz2-fmaaa-aaaaa-qaaaq-cai", "backend-fe-check")["success"]


def test_a_row_stored_before_with_another_frontend_text_still_reads():
    _register("backend-old-row", "bkyz2-fmaaa-aaaaa-qaaaq-cai")
    mock_ic.caller.return_value = INSTALLER
    assert claim_slug_by_caller("old-row", "bkyz2-fmaaa-aaaaa-qaaaq-cai", "backend-old-row")["success"]
    row = SlugRecord["slug", "old-row"]
    row.frontend_canister_id = "not-a-canister"  # as a row from before the check may hold
    resolved = json.loads(resolve_slug_json("old-row"))
    assert resolved["frontend_canister_id"] == "not-a-canister"  # read as stored; the portal does not frame it


def test_a_realm_registers_an_https_address_only():
    mock_ic.caller.return_value = "backend-url-check"
    for url in ("javascript:alert(1)", "data:text/html,x", "http://evil.example/", "https://", "https://a b.example",
                "gos.earth/r/x", "http://abc.localhost:8000/"):
        result = register_realm_by_caller("Realm", url=url, frontend_canister_id="bkyz2-fmaaa-aaaaa-qaaaq-cai")
        assert result == {"success": False, "error": "url must be an https address"}, url
    assert register_realm_by_caller("Realm", url="https://gos.earth/r/x",
                                    frontend_canister_id="bkyz2-fmaaa-aaaaa-qaaaq-cai")["success"]


def test_a_local_registry_takes_an_http_address_on_localhost():
    apply_env_config({"portal_url": "http://localhost:5173", "installer_id": INSTALLER})
    mock_ic.caller.return_value = "backend-url-local"
    assert register_realm_by_caller("Realm", url="http://abc.localhost:8000/",
                                    frontend_canister_id="bkyz2-fmaaa-aaaaa-qaaaq-cai")["success"]
    assert not register_realm_by_caller("Realm", url="http://evil.example/")["success"]
    apply_env_config({"portal_url": "https://portal.example", "installer_id": INSTALLER})


def test_a_row_stored_before_with_another_address_still_reads():
    _register("backend-url-old", "bkyz2-fmaaa-aaaaa-qaaaq-cai")
    RealmRecord["id", "backend-url-old"].url = "javascript:alert(1)"  # as a row from before the check may hold
    assert RealmRecord["id", "backend-url-old"].url == "javascript:alert(1)"
    mock_ic.caller.return_value = "backend-url-old"
    assert register_realm_by_caller("Renamed")["success"]  # an update without a url keeps the row as it is


def test_a_claim_may_name_its_portal_and_hostname_and_takes_the_registered_frontend():
    mock_ic.caller.return_value = "backend-named"
    assert register_realm_by_caller("Test Realm")["success"]
    mock_ic.caller.return_value = INSTALLER
    refused = claim_slug_by_caller("named", "", "backend-named")
    assert refused == {"success": False, "error": "frontend_canister_id required"}
    _register("backend-named", "bkyz2-fmaaa-aaaaa-qaaaq-cai")
    mock_ic.caller.return_value = INSTALLER
    claimed = claim_slug_by_caller("named", "", "backend-named", " https://other.example/ ", " named.example ")
    assert claimed["success"], claimed
    assert (claimed["portal_url"], claimed["pretty_hostname"]) == ("https://other.example/r/named", "named.example")
    assert SlugRecord["slug", "named"].frontend_canister_id == "bkyz2-fmaaa-aaaaa-qaaaq-cai"


@pytest.mark.parametrize("slug,error", [
    ("quiet-cove", None), ("a" * 48, None), ("a" * 49, "too long"), ("-cove", "lowercase alphanumeric"),
    ("cove-", "lowercase alphanumeric"), ("quiet_cove", "lowercase alphanumeric"),
])
def test_a_slug_is_at_most_48_lowercase_letters_digits_and_inner_hyphens(slug, error):
    found = _validate_slug(slug)
    assert found is None if error is None else error in found
