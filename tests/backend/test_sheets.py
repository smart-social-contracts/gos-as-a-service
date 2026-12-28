"""The environment sheets (casals*.json): what their principals declare and what refers to them."""

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SHEETS = sorted(ROOT.glob("casals*.json"))
# Staging and test commanders get their access from the Casals UI (Operator access, Access code), not from the sheet.
NO_ACCESS_CODE_SLOTS = ("casals.staging.json", "casals.test.json")


def _principals(sheet: dict) -> dict:
    """Alias -> value over every environment, without the comments."""
    found = {}
    for env in sheet["environments"].values():
        found.update(
            {
                k: v
                for k, v in (env.get("principals") or {}).items()
                if not k.startswith("$")
            }
        )
    return found


def test_the_sheets_are_found():
    assert {path.name for path in SHEETS} >= {"casals.json", *NO_ACCESS_CODE_SLOTS}


@pytest.mark.parametrize("name", NO_ACCESS_CODE_SLOTS)
def test_the_sheet_declares_no_access_code_slot(name):
    sheet = json.loads((ROOT / name).read_text())
    slots = [
        alias
        for alias, value in _principals(sheet).items()
        if str(value).startswith("sha256:")
    ]
    assert slots == []


@pytest.mark.parametrize("path", SHEETS, ids=lambda p: p.name)
def test_every_principal_reference_names_a_declared_principal(path):
    text = path.read_text()
    referenced = set(re.findall(r'"\$principal:([A-Za-z0-9_-]+)"', text))
    assert referenced <= set(_principals(json.loads(text)))


def _installer_configure_args(sheet: dict) -> list:
    """The args of every ``configure`` row of the realm installer's canister."""
    found = []
    for section in sheet.get("sections") or []:
        for stand in section.get("stands") or []:
            for canister in stand.get("canisters") or []:
                if canister.get("name") != "realm-installer":
                    continue
                found += [
                    row["args"]
                    for row in canister.get("config") or []
                    if row.get("method") == "configure"
                ]
    return found


@pytest.mark.parametrize("path", SHEETS, ids=lambda p: p.name)
def test_the_installer_is_configured_with_the_environments_marketplace(path):
    sheet = json.loads(path.read_text())
    rows = _installer_configure_args(sheet)

    assert rows, "no configure row for the realm installer"
    for args in rows:
        assert args.get("marketplace_id") == "$env.realms_product.marketplace_id"
    for env in sheet["environments"].values():
        assert (env.get("realms_product") or {}).get("marketplace_id")


@pytest.mark.parametrize("path", SHEETS, ids=lambda p: p.name)
def test_the_portal_may_call_the_token_server_its_sheet_names(path):
    policy = (ROOT / "src/realm_registry_frontend/static/.ic-assets.json5").read_text()
    allowed = policy.split("connect-src", 1)[1].split(";", 1)[0].split()
    environments = json.loads(path.read_text())["environments"]
    named = {k: v["ggg_mcp_url"] for k, v in environments.items() if "ggg_mcp_url" in v}

    assert [url for url in named.values() if url and url not in allowed] == []
    if named:  # one file, shared by the sheet's environments, passes it on
        assert set(named) == set(environments)
        assert r"ggg_mcp_url:\"$env.ggg_mcp_url\"" in path.read_text()


def test_gos_earth_names_its_own_token_server():
    sheet = json.loads((ROOT / "casals.json").read_text())
    production = sheet["environments"]["production"]
    assert production["ggg_mcp_url"] == "https://mcp.gos.earth"


@pytest.mark.parametrize("path", SHEETS, ids=lambda p: p.name)
def test_a_new_realm_is_offered_the_sites_test_money_and_no_real_token(path):
    sheet = json.loads(path.read_text())
    canisters = {
        canister["name"]: canister
        for section in sheet["sections"]
        for stand in section.get("stands") or []
        for canister in stand["canisters"]
    }
    for args in _installer_configure_args(sheet):
        tokens = dict(args["shared_tokens"])
        assert tokens.pop("TEST") == {
            "ledger": "$canister:test-money-ledger",
            "decimals": 8,
            "name": "Test money",
            "monetary": False,
            "page": "$env.test_money_url",
        }
        assert tokens == {
            symbol: {"available": False} for symbol in ("ckBTC", "ckUSDC", "ckEURC")
        }
    assert "test = opt true" in canisters["test-money-ledger"]["install_arg"]
    page = canisters["test-money-page"]["files"]["/canister_ids.js"]
    assert '"$stand.ledger"' in page and '"$env.sign_in_origin"' in page
    portal = canisters["realm-registry-frontend"]["files"]
    origins = json.loads(portal["/.well-known/ii-alternative-origins"])
    assert origins == {"alternativeOrigins": ["$env.test_money_url"]}
    hosts = {row["host"]: row["canister"] for row in sheet["domains"]}
    for env in sheet["environments"].values():
        if env["network"] == "local":  # Casals fills no canister id in an $env value
            assert env["test_money_url"] == env["sign_in_origin"] == ""
            continue
        assert hosts[env["test_money_url"].removeprefix("https://")] == "test-money-page"
        assert env["sign_in_origin"] == env["portal_url"]


@pytest.mark.parametrize("path", SHEETS, ids=lambda p: p.name)
def test_every_wasm_and_bundle_a_canister_names_has_its_row(path):
    sheet = json.loads(path.read_text())
    wasms = {f"{row['family']}@{row['version']}" for row in sheet["registry"]["wasms"]}
    bundles = {row["path"] for row in sheet["registry"]["bundles"]}
    named = json.dumps(sheet["sections"])
    assert set(re.findall(r'"wasm": "([^"]+@[^"]+)"', named)) <= wasms
    assert set(re.findall(r'"content": "([^"]+)"', named)) <= bundles
