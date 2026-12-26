"""Tests for the post-install bootstrap of a new realm (in-realm setup wizard, issue #8).

A Realms GOS backend takes ``run(name, json)`` / ``read(name, json)``; the
installer sets it up with ``setup_step`` and installs packages with
``extension_install`` / ``codex_install``.
"""

import json

import pytest

from bootstrap import (
    branding_payload,
    build_enter_setup_candid,
    deploy_step_kinds,
    enter_setup_args,
    founder_admin_args,
    founder_admin_payload,
    founder_error,
    gos_implementation,
    manifest_has_codex_block,
    needs_enter_setup_step,
    package_install_call,
    realm_identity_payload,
    realm_reply,
    resolve_founder,
    resolve_legacy_install_lists,
    setup_entry_kind,
    setup_infrastructure_args,
    setup_infrastructure_payload,
    setup_install_args,
    setup_install_payload,
    realm_test_mode_payload,
    tokens_payload,
    uses_monad_gos_bootstrap,
    uses_realms_bootstrap,
)
from installer_config import InstallerConfig, apply_installer_config
from installer_sim import empty, in_order, installer_source

REALMS_GOS_STEPS = ["setup_install", "founder_admin", "setup_infrastructure", "grant_frontend_access"]


@pytest.fixture(autouse=True)
def _no_installer_config():
    empty(InstallerConfig)
    yield
    empty(InstallerConfig)


def _bootstrap_manifest(**overrides):
    base = {
        "target_canister_id": "backend-principal",
        "frontend_canister_id": "frontend-principal",
        "registry_canister_id": "realm-registry-id",
        "network": "test",
        "requesting_principal": "creator-principal-abc",
        "federation": {"portal_url": "https://portal.example/r/my-realm"},
        "realm": {},
    }
    base.update(overrides)
    return base


def _legacy_codex_manifest():
    return _bootstrap_manifest(
        realm={"extensions": [{"id": "ext-a"}], "codex": {"package": "my-codex", "version": "1.0.0"}}
    )


def _ext_manifest_for_job(manifest, baton="", conductor="", stand=""):
    """Build the deploy-task manifest shape used after _start_extensions_for_job."""
    network = (manifest.get("network") or "").strip()
    realm_registry_id = (
        manifest.get("realm_registry_canister_id")
        or manifest.get("registry_canister_id")
        or ""
    )
    ext_manifest = {
        "target_canister_id": manifest["target_canister_id"],
        "frontend_canister_id": manifest["frontend_canister_id"],
        "realm_registry_canister_id": realm_registry_id,
        "infra": manifest.get("infra") or {},
        "installer_canister_id": "installer-id",
        "baton_canister_id": baton,
        "conductor_canister_id": conductor,
        "casals_stand": stand,
        "network": network,
        "can_test_mode": bool(manifest.get("can_test_mode")),
        "test_flags": manifest.get("test_flags") or {},
        "founder": (manifest.get("founder") or "").strip(),
        "requesting_principal": manifest.get("requesting_principal", ""),
        "federation": manifest.get("federation") or {},
    }
    if manifest_has_codex_block(manifest):
        ext_list, codex_list = resolve_legacy_install_lists(manifest.get("realm") or {})
        if ext_list:
            ext_manifest["extensions"] = ext_list
        if codex_list:
            ext_manifest["codices"] = codex_list
    return ext_manifest


def _infrastructure(manifest):
    args = setup_infrastructure_args(
        manifest, manifest["target_canister_id"], manifest["frontend_canister_id"]
    )
    return args, setup_infrastructure_payload(args)


# ── Which steps a deploy task has ──────────────────────────────────────

def test_a_manifest_without_a_codex_only_bootstraps():
    manifest = _bootstrap_manifest()
    assert not manifest_has_codex_block(manifest)
    ext_manifest = _ext_manifest_for_job(manifest)
    assert deploy_step_kinds(ext_manifest) == REALMS_GOS_STEPS
    assert "codices" not in ext_manifest
    assert "extensions" not in ext_manifest


def test_deploy_steps_with_codex_install_extensions_then_the_codex():
    """No codex_init step (codex_install runs init) and no frontend resync."""
    manifest = _legacy_codex_manifest()
    assert manifest_has_codex_block(manifest)
    assert deploy_step_kinds(_ext_manifest_for_job(manifest)) == [*REALMS_GOS_STEPS, "extension", "codex"]


def test_legacy_install_lists_resolve_extensions_and_codex():
    realm_info = _legacy_codex_manifest()["realm"]
    ext_list, codex_list = resolve_legacy_install_lists(realm_info)
    assert ext_list == [{"id": "ext-a"}]
    assert codex_list == [{"id": "my-codex", "version": "1.0.0"}]


def test_legacy_install_lists_accept_a_package_record():
    _, codex_list = resolve_legacy_install_lists(
        {"codex": {"package": {"name": "agora", "version": "2.1.0"}}}
    )
    assert codex_list == [{"id": "agora", "version": "2.1.0"}]


# ── setup_step install ─────────────────────────────────────────────────

def _install_payload(manifest, backend="backend-principal"):
    return setup_install_payload(setup_install_args(manifest, backend))


def test_setup_install_payload_carries_network_test_mode_and_founder():
    manifest = _bootstrap_manifest(can_test_mode=True, network="staging")
    args = setup_install_args(_ext_manifest_for_job(manifest), "backend-principal")
    assert args["backend_canister_id"] == "backend-principal"
    assert setup_install_payload(args) == {
        "step": "install",
        "network": "staging",
        "can_test_mode": True,
        "founder": "creator-principal-abc",
    }


def test_setup_install_args_name_the_registry_that_lists_the_realm_but_not_the_realm_install_step():
    """The realm keeps its listing in the registry up to date (realms-gos#736), so it is told which one lists it: with
    ``host_registry``, after the install step, which refuses a field it does not know."""
    ext_manifest = _ext_manifest_for_job(_bootstrap_manifest(realm_registry_canister_id="realm-registry-id"))
    args = setup_install_args(ext_manifest, "backend-principal")
    assert args["registry"] == "realm-registry-id"
    assert "registry" not in setup_install_payload(args)


def test_setup_install_does_not_take_the_file_registry_for_the_realm_registry():
    """In a deploy task's manifest ``registry_canister_id`` is the file registry."""
    ext_manifest = {**_ext_manifest_for_job(_bootstrap_manifest()), "registry_canister_id": "file-registry-id",
                    "realm_registry_canister_id": ""}
    assert setup_install_args(ext_manifest, "backend-principal")["registry"] == ""


def test_the_founder_is_the_manifests_own_or_the_requesting_principal():
    """The portal's II principal founds the realm, not the billing caller. The realm's launch removes the founder
    profile, so the installer assigns the same principal admin."""
    for named, founder in (({"founder": "portal-ii-principal"}, "portal-ii-principal"), ({}, "billing-caller")):
        manifest = _bootstrap_manifest(requesting_principal="billing-caller", **named)
        assert resolve_founder(manifest) == founder
        assert _install_payload(manifest)["founder"] == founder
        assert _install_payload(_ext_manifest_for_job(manifest))["founder"] == founder
        args = founder_admin_args(_ext_manifest_for_job(manifest), "backend-principal")
        assert args["backend_canister_id"] == "backend-principal"
        assert args["founder"] == founder
        assert founder_admin_payload(args) == {"user": founder, "profile": "admin"}


@pytest.mark.parametrize("platform,network,installed", [
    # demo.gos.earth runs on mainnet; its realms are demo realms, which a test build lets take test settings.
    *[(platform, network, platform) for platform in ("demo", "test") for network in ("ic", "IC", "production", "")],
    *[(platform, "ic", "ic") for platform in ("production", "staging", "local", "")],
    ("demo", "local", "local"),
])
def test_a_demo_or_test_platform_on_mainnet_installs_realms_of_its_own_network(platform, network, installed):
    apply_installer_config({"gos_environment": platform})
    assert setup_install_args(_bootstrap_manifest(network=network), "be")["network"] == installed


def test_setup_install_without_test_mode_says_so():
    payload = _install_payload(_bootstrap_manifest())
    assert payload["can_test_mode"] is False
    assert payload["network"] == "test"


def test_founder_must_be_a_signed_in_principal():
    assert founder_error("2eqns-rmzes-7npxw-dxpw2-qdy2s-mw6ix-svdo2-oya7o-a6ldc-sqgwh-bqe") == ""
    assert "no founder" in founder_error("")
    assert "no founder" in founder_error("   ")
    assert "anonymous" in founder_error("2vxsx-fae")


# ── setup_step infrastructure (+ test flags, trust policy) ─────────────

def test_infrastructure_payload_lists_the_realms_canisters():
    manifest = _bootstrap_manifest(
        infra={
            "file_registry_canister_id": "live-file-registry",
            "marketplace_canister_id": "live-marketplace",
        },
    )
    _args, payload = _infrastructure(_ext_manifest_for_job(manifest, baton="baton-id"))
    assert payload == {
        "step": "infrastructure",
        "frontend_canister_id": "frontend-principal",
        "file_registry_canister_id": "live-file-registry",
        "marketplace_canister_id": "live-marketplace",
        "installer_canister_id": "installer-id",
        "baton_canister_id": "baton-id",
    }


def test_infrastructure_tells_the_realm_its_casals_conductor_and_stand():
    """A realm asks Casals for its next quarter (quarter_add) on the stand it runs on."""
    manifest = _bootstrap_manifest()
    ext_manifest = _ext_manifest_for_job(manifest, baton="b", conductor="conductor-id", stand="agora")
    _args, payload = _infrastructure(ext_manifest)
    assert payload["conductor_canister_id"] == "conductor-id" and payload["casals_stand"] == "agora"


INFRASTRUCTURE = "def _execute_setup_infrastructure", "def _execute_package_install"


def test_infrastructure_goes_again_without_the_casals_fields_for_an_older_realm():
    body = installer_source(*INFRASTRUCTURE)
    assert in_order(body, '"cannot configure" in str(error)', "if error:\n        _finish_realm_step")
    assert "CASALS_FIELDS" in body


def test_infrastructure_payload_omits_unknown_canisters():
    """No baked-in per-network defaults: an id nobody supplied is not sent at all."""
    _args, payload = _infrastructure(_bootstrap_manifest())
    assert payload == {"step": "infrastructure", "frontend_canister_id": "frontend-principal"}


def test_infrastructure_payload_prefers_top_level_marketplace_over_infra():
    manifest = _bootstrap_manifest(
        infra={
            "file_registry_canister_id": "infra-file-registry",
            "marketplace_canister_id": "infra-marketplace-id",
        },
        marketplace_canister_id="top-level-marketplace",
    )
    _args, payload = _infrastructure(manifest)
    assert payload["file_registry_canister_id"] == "infra-file-registry"
    assert payload["marketplace_canister_id"] == "top-level-marketplace"


def test_infrastructure_payload_sends_only_infrastructure_fields():
    """setup_step refuses any field outside the step's own (``cannot configure x here``)."""
    manifest = _bootstrap_manifest(can_test_mode=True, test_flags={"test_mode": True})
    _args, payload = _infrastructure(_ext_manifest_for_job(manifest, baton="b"))
    assert set(payload) - {"step"} <= {
        "frontend_canister_id", "file_registry_canister_id", "marketplace_canister_id",
        "installer_canister_id", "baton_canister_id", "conductor_canister_id", "casals_stand",
    }


def test_infrastructure_falls_back_to_the_configured_file_registry():
    apply_installer_config({"file_registry_id": "configured-registry"})
    _args, payload = _infrastructure(_bootstrap_manifest())
    assert payload["file_registry_canister_id"] == "configured-registry"


def test_test_flags_become_test_mode_and_test_mode_switches():
    manifest = _bootstrap_manifest(
        can_test_mode=True,
        test_flags={"test_mode": True, "ii_bypass": True, "skip_terms": False},
    )
    args, _payload = _infrastructure(_ext_manifest_for_job(manifest))
    assert realm_test_mode_payload(args["test_flags"]) == {
        "step": "realm",
        "test_mode": True,
        "test_flags": {"test_mode_ii_bypass": True, "test_mode_skip_terms": False},
    }


def test_test_flags_already_prefixed_are_kept():
    assert realm_test_mode_payload({"test_mode_demo_data": True})["test_flags"] == {
        "test_mode_demo_data": True,
    }


def test_no_test_flags_no_test_step():
    assert realm_test_mode_payload({}) == {}
    assert realm_test_mode_payload(None) == {}
    args, _payload = _infrastructure(_ext_manifest_for_job(_bootstrap_manifest()))
    assert realm_test_mode_payload(args["test_flags"]) == {}


def test_infrastructure_leaves_the_trust_policy_as_the_realm_has_it():
    assert "trust_policy" not in installer_source(*INFRASTRUCTURE).split('"""', 2)[2]


# ── Packages ───────────────────────────────────────────────────────────

@pytest.mark.parametrize("args,call", [
    (("extension", "vault", "1.2.0"), ("extension_install", {"extension": "vault", "version": "1.2.0"})),
    (("codex", "agora", "3.0.0"), ("codex_install", {"codex": "agora", "version": "3.0.0"})),
    (("extension", "vault", "1.2.0", "sha256:" + "a" * 64),
     ("extension_install", {"extension": "vault", "version": "1.2.0", "checksum": "sha256:" + "a" * 64})),
])
def test_a_package_install_names_the_package_its_version_and_its_digest(args, call):
    assert package_install_call(*args) == call


# ── Registration-time setup steps ──────────────────────────────────────

def test_identity_step_names_the_realm():
    """The wizard never asks for the name and setup_launch refuses a nameless realm."""
    payload = realm_identity_payload(
        {"name": "my-realm", "display_name": "My Realm", "manifesto": "M", "welcome_message": "W"}
    )
    assert payload == {
        "step": "realm",
        "name": "My Realm",
        "manifesto": "M",
        "welcome_message": "W",
        "open_registration": False,
    }


def test_identity_step_leaves_registration_to_the_codex():
    payload = realm_identity_payload({"name": "r", "codex": {"package": "agora"}, "open_registration": True})
    assert "open_registration" not in payload
    assert realm_identity_payload({"name": "r", "open_registration": True})["open_registration"] is True


def test_identity_step_does_not_send_codex_parameters():
    """config_overrides has no setup_step field; the realm would refuse the whole step."""
    assert "config_overrides" not in realm_identity_payload({"name": "r", "config_overrides": {"quorum": 3}})


def test_tokens_step_carries_nft_and_shared_ledgers():
    tokens = {"RLM": {"ledger": "rlm-ledger", "decimals": 8}}
    assert tokens_payload("nft-1", tokens) == {
        "step": "tokens", "nft_canister_id": "nft-1", "shared_tokens_json": tokens,
    }
    assert tokens_payload("", tokens) == {"step": "tokens", "shared_tokens_json": tokens}


def test_no_tokens_no_tokens_step():
    assert tokens_payload("", {}) == {}
    assert tokens_payload("  ", None) == {}


def test_branding_points_at_the_file_registry():
    branding = {
        "file_registry_canister_id": "fr-1",
        "namespace": "branding-my-realm-abc123",
        "files": {"/custom/logo.png": "logo.png", "/custom/background.png": "background.png"},
    }
    assert branding_payload(branding) == {
        "step": "branding",
        "logo_url": "https://fr-1.icp0.io/branding-my-realm-abc123/logo.png",
        "background_image_url": "https://fr-1.icp0.io/branding-my-realm-abc123/background.png",
    }


def test_branding_uses_the_realms_file_registry_when_the_upload_names_none():
    payload = branding_payload(
        {"namespace": "ns", "files": {"/custom/logo.png": "/logo.png"}}, "fr-default",
    )
    assert payload == {"step": "branding", "logo_url": "https://fr-default.icp0.io/ns/logo.png"}


def test_no_branding_no_branding_step():
    assert branding_payload({}) == {}
    assert branding_payload({"namespace": "ns", "files": {}}, "fr") == {}
    assert branding_payload({"files": {"/custom/logo.png": "logo.png"}}, "fr") == {}
    assert branding_payload({"namespace": "ns", "files": {"/other.png": "x.png"}}, "fr") == {}


# ── Realm replies ──────────────────────────────────────────────────────

def test_realm_reply_ok():
    assert realm_reply('{"ok": true, "done": ["install"]}') == ({"ok": True, "done": ["install"]}, "")


def test_realm_reply_unwraps_a_one_value_tuple():
    assert realm_reply(('{"ok": true}',)) == ({"ok": True}, "")
    assert realm_reply(b'{"ok": true}') == ({"ok": True}, "")


def test_realm_reply_reports_the_realms_error():
    reply, error = realm_reply(json.dumps({"ok": False, "error": "setup_step needs realm.configure"}))
    assert error == "setup_step needs realm.configure"
    assert reply["ok"] is False


def test_realm_reply_without_ok_is_an_error():
    """Old-style replies (``success``) and junk do not count as done."""
    assert realm_reply('{"success": true}')[1]
    assert realm_reply("not-json")[1].startswith("unreadable realm reply")
    assert realm_reply(None)[1]


def test_realm_reply_filed_as_proposal_is_an_error():
    _reply, error = realm_reply(json.dumps({"ok": True, "proposal": "P-3", "requires_vote": True}))
    assert "proposal P-3" in error


# ── Monad GOS keeps its own enter_setup ────────────────────────────────

def test_casals_path_always_enters_bootstrap_phase():
    source = installer_source()
    assert "entering bootstrap/extensions phase (casals path)" in source
    assert "no extensions/codex; scheduling registration (casals path)" not in source


def test_monad_gos_skips_realms_bootstrap_steps():
    manifest = _bootstrap_manifest(gos={"implementation": "monad-gos"})
    assert gos_implementation(manifest) == "monad-gos"
    assert uses_monad_gos_bootstrap(manifest)
    assert not uses_realms_bootstrap(manifest)
    assert setup_entry_kind(manifest) == "enter_setup"
    assert deploy_step_kinds(manifest) == ["enter_setup"]
    assert deploy_step_kinds({**manifest, "extensions": [{"id": "leftover-ext"}]}) == ["enter_setup", "extension"]


def test_enter_setup_args_from_manifest():
    manifest = _bootstrap_manifest(
        gos={"implementation": "monad-gos"},
        registry_canister_id="realm-registry-id",
        requesting_principal="creator-principal-abc",
        network="staging",
    )
    args = enter_setup_args(manifest, manifest["target_canister_id"])
    assert args == {
        "backend_canister_id": "backend-principal",
        "creator_principal": "creator-principal-abc",
        "realm_registry_canister_id": "realm-registry-id",
        "environment": "staging",
    }
    assert needs_enter_setup_step(manifest, manifest["target_canister_id"])


def test_enter_setup_args_uses_founder_over_requesting_principal():
    manifest = _bootstrap_manifest(
        requesting_principal="billing-caller",
        founder="portal-ii-principal",
    )
    args = enter_setup_args(manifest, manifest["target_canister_id"])
    assert args["creator_principal"] == "portal-ii-principal"


def test_enter_setup_candid_is_principal_plus_two_texts():
    candid = build_enter_setup_candid(
        "2eqns-rmzes-7npxw-dxpw2-qdy2s-mw6ix-svdo2-oya7o-a6ldc-sqgwh-bqe",
        "fntsr-aqaaa-aaaae-ag22a-cai",
        "staging",
    )
    assert candid == (
        '(principal "2eqns-rmzes-7npxw-dxpw2-qdy2s-mw6ix-svdo2-oya7o-a6ldc-sqgwh-bqe", '
        '"fntsr-aqaaa-aaaae-ag22a-cai", "staging")'
    )


@pytest.mark.parametrize("implementation", ["realms-gos", ""])
def test_realms_gos_or_no_gos_named_gets_setup_install_and_infrastructure(implementation):
    manifest = _bootstrap_manifest(gos={"implementation": implementation})
    assert uses_realms_bootstrap(manifest)
    assert setup_entry_kind(manifest) == "setup_install"
    assert deploy_step_kinds(manifest) == REALMS_GOS_STEPS


# ── Wiring in the canister module (not importable without basilisk) ────

def test_realm_service_declares_only_run_and_read():
    service = installer_source("class RealmTargetService(Service):", "class RealmRegistryService")
    assert '_arg_types = {"run": "text", "read": "text"}' in service
    assert "def run(self, name: text, args: text) -> text" in service
    assert "def read(self, name: text, args: text) -> text" in service
    assert "@service_query\n    def read" in service


@pytest.mark.parametrize("old", [
    "enter_setup_already_satisfied", "register_founder", "set_canister_config_json",
    "update_realm_config", "install_branding_from_registry", "install_extension_from_registry",
    "install_codex_from_registry", "run_codex_init", "resync_extension_frontends",
    "store_admin_invite_hash", "set_quarter_provisioning_config", "pin_directory",
    "setup_launch",  # the founder launches from the wizard
    "def latest_version",  # a package's version is named, never asked for
])
def test_no_old_realm_method_is_called(old):
    assert old not in installer_source()


@pytest.mark.parametrize("start,end,order", [
    # A missing founder is refused before the realm is called.
    ("def _execute_setup_install", "def _execute_setup_infrastructure",
     ["founder_error(", '_realm_call(backend_id, "setup_step"']),
    ("def _execute_setup_install", "def _execute_founder_admin",
     ['_realm_call(backend_id, "setup_step"', "_tell_realm_its_registry("]),
    # The installer holds every permission: on a launched realm the realm's governance decides who administers.
    ("def _execute_founder_admin", "def _setup_stage_problem",
     ["founder_error(", "_setup_stage_problem(backend_id)", '_realm_call(backend_id, "role_assign"']),
    ("def _setup_stage_problem", "def _execute_setup_infrastructure",
     ['_realm_call(backend_id, "status", {}, query=True)', '!= "setup"']),
    ("def _build_steps", "def _next_pending",
     ["kind=kind, label=kind", 'kind="founder_admin"', 'kind="setup_infrastructure"']),
    # Canisters first (a failure fails the step), then test flags.
    (*INFRASTRUCTURE, ["setup_infrastructure_payload(args)", "realm_test_mode_payload("]),
    # A nameless realm cannot launch; tokens and branding stay warnings.
    ("def schedule_registration", "def _count_expected_steps",
     ["uses_realms_bootstrap(manifest)", "realm_identity_payload(", "setup_step realm (name) failed",
      "registry.register_realm("]),
])
def test_a_step_does_its_work_in_order(start, end, order):
    assert in_order(installer_source(start, end), *order)


def test_the_realms_refusal_of_its_registry_is_not_fatal():
    tell = installer_source("def _tell_realm_its_registry", "def _execute_setup_install")
    assert '"host_registry"' in tell and "(non-fatal)" in tell and "except Exception" in tell


def test_founder_admin_step_is_counted():
    count = installer_source("def _count_expected_steps", "def _build_steps")
    assert "count += 2 if uses_realms_bootstrap(manifest) else 1" in count


def test_package_step_never_asks_the_file_registry_for_a_latest_version():
    body = installer_source("def _execute_package_install", "def _execute_trust_pins")
    assert "latest" not in body
    assert "package_install_call(step.kind, package_id, version, checksum)" in body


def test_registration_sets_tokens_and_branding():
    body = installer_source("def schedule_registration", "def _count_expected_steps")
    assert "tokens_payload(" in body and "branding_payload(" in body
