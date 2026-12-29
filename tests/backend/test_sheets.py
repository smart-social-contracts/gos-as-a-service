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


@pytest.mark.parametrize("key", ["ggg_mcp_url", "geister_api_url"])
@pytest.mark.parametrize("path", SHEETS, ids=lambda p: p.name)
def test_the_portal_may_call_the_servers_its_sheet_names(path, key):
    policy = (ROOT / "src/realm_registry_frontend/static/.ic-assets.json5").read_text()
    allowed = policy.split("connect-src", 1)[1].split(";", 1)[0].split()
    environments = json.loads(path.read_text())["environments"]
    named = {k: v[key] for k, v in environments.items() if key in v}

    assert [url for url in named.values() if url and url not in allowed] == []
    if named:  # one file, shared by the sheet's environments, passes it on
        assert set(named) == set(environments)
        assert rf"{key}:\"$env.{key}\"" in path.read_text()


def test_each_platform_names_its_own_servers():
    named = {}
    for path in SHEETS:
        for name, env in json.loads(path.read_text())["environments"].items():
            for key in ("ggg_mcp_url", "geister_api_url"):
                if env.get(key):
                    named.setdefault(key, {})[name] = env[key]

    assert named["ggg_mcp_url"]["production"] == "https://mcp.gos.earth"
    assert named["geister_api_url"]["production"] == "https://ai.gos.earth"
    for key, servers in named.items():
        assert {"production", "staging", "demo"} <= set(servers), key
        assert len(set(servers.values())) == len(servers), f"two platforms share a {key}"
    environments = [env for path in SHEETS for env in json.loads(path.read_text())["environments"].values()]
    pages = [env["test_money_url"] for env in environments if env["test_money_url"]]
    assert len(set(pages)) == len(pages), "two platforms share a test money page"


@pytest.mark.parametrize("path", SHEETS, ids=lambda p: p.name)
def test_a_new_realm_is_offered_the_sites_test_money(path):
    sheet = json.loads(path.read_text())
    canisters = {
        canister["name"]: canister
        for section in sheet["sections"]
        for stand in section.get("stands") or []
        for canister in stand["canisters"]
    }
    for args in _installer_configure_args(sheet):
        assert args["shared_tokens"].keys() == {"TEST"}
        assert args["shared_tokens"]["TEST"] == {
            "ledger": "$canister:test-money-ledger",
            "decimals": 8,
            "name": "Test money",
            "monetary": False,
            "page": "$env.test_money_url",
        }
    assert "test = opt true" in canisters["test-money-ledger"]["install_arg"]
    page = canisters["test-money-page"]["files"]["/canister_ids.js"]
    assert '"$stand.ledger"' in page and '"$env.sign_in_origin"' in page
    portal = canisters["realm-registry-frontend"]["files"]
    origins = json.loads(portal["/.well-known/ii-alternative-origins"])
    assert origins == {"alternativeOrigins": ["$env.test_money_url"]}
    assert "test-money-page" not in {row["canister"] for row in sheet["domains"]}
    for env in sheet["environments"].values():  # written by hand once the page's canister exists (Casals#104)
        assert re.fullmatch(r"(https://[a-z0-9-]+-cai\.icp0\.io)?", env["test_money_url"])
        assert env["sign_in_origin"] == ("" if env["network"] == "local" else env["portal_url"])


@pytest.mark.parametrize("path", SHEETS, ids=lambda p: p.name)
def test_every_wasm_and_bundle_a_canister_names_has_its_row(path):
    sheet = json.loads(path.read_text())
    wasms = {f"{row['family']}@{row['version']}" for row in sheet["registry"]["wasms"]}
    bundles = {row["path"] for row in sheet["registry"]["bundles"]}
    named = json.dumps(sheet["sections"])
    assert set(re.findall(r'"wasm": "([^"]+@[^"]+)"', named)) <= wasms
    assert set(re.findall(r'"content": "([^"]+)"', named)) <= bundles
