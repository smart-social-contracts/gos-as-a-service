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
