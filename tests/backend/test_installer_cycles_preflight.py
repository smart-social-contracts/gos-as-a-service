"""Tests for Casals cycles preflight before on-chain provisioning."""


import pytest

from cycles_preflight import (
    DEFAULT_CYCLE_THRESHOLD_CYCLES,
    FILE_REGISTRY_CANISTER_NAME,
    PREFLIGHT_OPS_MARGIN_CYCLES,
    PREFLIGHT_PER_CANISTER_CREATE_CYCLES,
    check_cycles_preflight,
    conductor_spendable,
    estimate_canister_creation_count,
    estimate_conductor_cycles_required,
    format_terse_cycles,
    parse_cycles_report,
    resolve_file_registry_id,
)

CASALS_ID = "qthgp-3yaaa-aaaae-agveq-cai"
FR_ID = "uq2mu-kaaaa-aaaah-avqcq-cai"


TRILLION = 1_000_000_000_000
REQUIRED = 7 * TRILLION


def _check(treasury, **file_registry):
    return check_cycles_preflight(
        {"treasury": treasury, "canisters": ["junk", {"name": "other"}, *file_registry.pop("rows", [])]},
        casals_canister_id=CASALS_ID,
        required_conductor_cycles=REQUIRED,
        **file_registry,
    )


@pytest.mark.parametrize("manifest", [
    {"deploy_scope": "both"},
    {"deploy_scope": "backend_only"},
    # A token in an old manifest does not add a canister.
    {"realm": {"token": {"name": "Alpha Token", "symbol": "ALP"}}},
    {"realm": {"token": {"existing": "ckBTC"}}},
])
def test_a_realm_requires_seven_trillion_for_baton_backend_frontend(manifest):
    assert estimate_canister_creation_count(manifest) == 3
    required = estimate_conductor_cycles_required(manifest)
    assert required == 3 * PREFLIGHT_PER_CANISTER_CREATE_CYCLES + PREFLIGHT_OPS_MARGIN_CYCLES == REQUIRED


def test_resolve_file_registry_id_prefers_manifest_infra():
    manifest = {"infra": {"file_registry_canister_id": FR_ID}, "network": "test"}
    assert resolve_file_registry_id(manifest, network="test", configured_id="other-id") == FR_ID


def test_insufficient_conductor_returns_actionable_error():
    err = _check({"spendable": 1_490_000_000_000}, file_registry_cycles=2 * TRILLION, file_registry_id=FR_ID)
    assert err == (
        f"insufficient cycles: conductor {CASALS_ID} has 1.49T, needs 7.0T (shortfall 5.51T); "
        f"top up: icp canister top-up {CASALS_ID} --amount 5510000000000 -n ic"
    )


@pytest.mark.parametrize("file_registry", [
    {"file_registry_cycles": 100_000_000_000, "file_registry_id": FR_ID},
    # Read from the report's own row when the caller names no balance.
    {"rows": [{"name": FILE_REGISTRY_CANISTER_NAME, "canister_id": FR_ID, "cycles": 100_000_000_000}]},
    {"file_registry_cycles": 100_000_000_000, "file_registry_id": FR_ID, "file_registry_min_cycles": -1},
])
def test_insufficient_file_registry_returns_actionable_error(file_registry):
    err = _check({"balance": 10 * TRILLION}, **file_registry)
    assert err == (
        f"insufficient cycles: file_registry {FR_ID} has 100.00G, needs 2.0T (shortfall 1.9T); "
        f"top up: icp canister top-up {FR_ID} --amount 1900000000000 -n ic"
    )


@pytest.mark.parametrize("file_registry", [
    {"file_registry_cycles": DEFAULT_CYCLE_THRESHOLD_CYCLES + 1, "file_registry_id": FR_ID},
    # The configured minimum replaces the default.
    {"file_registry_cycles": 1_500_000_000_000, "file_registry_id": FR_ID, "file_registry_min_cycles": TRILLION},
    {"file_registry_id": ""},  # no file registry row: skipped
])
def test_sufficient_balances_pass_preflight(file_registry):
    assert _check({"spendable": REQUIRED + 1}, **file_registry) is None


@pytest.mark.parametrize("report,spendable", [
    ({"treasury": {"balance": 5, "spendable": 3}}, 3),
    ({"treasury": {"balance": 5}}, 5),
    ({"treasury": {}}, None),
    ({"treasury": "none"}, None),
    ({"treasury": {"spendable": 0}, "snapshot_incomplete": True}, None),  # unknown is not zero
])
def test_the_conductors_spendable_cycles_are_unknown_until_it_reports_them(report, spendable):
    assert conductor_spendable(report) == spendable


@pytest.mark.parametrize("raw,parsed", [
    ('{"treasury":{"spendable":8000000000000}}', {"treasury": {"spendable": 8 * TRILLION}}),
    ({"treasury": {}}, {"treasury": {}}),
    ("", {}),
    (None, {}),
    ("not json", {}),
    ("[1]", {}),
])
def test_parse_cycles_report_reads_an_object_or_nothing(raw, parsed):
    assert parse_cycles_report(raw) == parsed


@pytest.mark.parametrize("cycles,text", [
    (12 * TRILLION, "12T"), (2 * TRILLION, "2.0T"), (1_250_000_000_000, "1.25T"), (3_000_000_000, "3.00G"),
    (4_500_000, "4.50M"), (999, "999"),
])
def test_cycles_are_written_short(cycles, text):
    assert format_terse_cycles(cycles) == text
