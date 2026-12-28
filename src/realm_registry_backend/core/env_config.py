"""Descriptor-driven environment config for the registry backend.

Stored in stable ``RegistryConfig`` keys. Set at install via init JSON and at
runtime via the controller-only ``configure`` update method.

Can test mode: only the explicit ``can_test_mode`` flag skips credit checks — a
missing ``billing_url`` does *not* imply can test mode (billing_url is
informational for frontends / external integrations). Only the test build honours
it (``core/build_variant.py``): the production build refuses to store it and reads
a stored one as off.
"""

import json

from core import build_variant
from core.models import RegistryConfig
from core.gos_availability import DEFAULT_ENABLED_GOS, parse_enabled_gos
from core.release_versions import release_key
from ic_python_logging import get_logger

_log = get_logger("env_config")

_PORTAL_URL_KEY = "env:portal_url"
_BILLING_URL_KEY = "env:billing_url"
_BILLING_SERVICE_PRINCIPAL_KEY = "env:billing_service_principal"
_CAN_TEST_MODE_KEY = "env:can_test_mode"
_OPEN_MODE_KEY = "env:open_mode"
_INSTALLER_ID_KEY = "env:installer_id"
_CASALS_FRONTEND_KEY = "env:casals_frontend"
_LISTING_PUBLISHERS_KEY = "env:listing_publishers"
_MIN_REALMS_GOS_VERSION_KEY = "env:min_realms_gos_version"
_ENABLED_GOS_KEY = "env:enabled_gos"
_ANONYMOUS = "2vxsx-fae"

# The oldest Realms GOS release a new realm may be deployed on until a controller sets another
# (core/release_versions.py). An older one leaves its founder a plain member at the launch.
DEFAULT_MIN_REALMS_GOS_VERSION = "0.9.0-rc1"


def _truthy(val: str) -> bool:
    return (val or "").strip().lower() in ("true", "1", "yes")


def get_portal_url() -> str:
    cfg = RegistryConfig["key", _PORTAL_URL_KEY]
    return (cfg.value if cfg else "").strip().rstrip("/")


def get_billing_url() -> str:
    cfg = RegistryConfig["key", _BILLING_URL_KEY]
    return (cfg.value if cfg else "").strip()


def get_billing_service_principal() -> str:
    cfg = RegistryConfig["key", _BILLING_SERVICE_PRINCIPAL_KEY]
    return (cfg.value if cfg else "").strip()


def check_billing_service_caller(caller: str, action: str, *, is_controller: bool) -> str | None:
    """Return an error message when *caller* may not mutate credits; else None.

    When ``billing_service_principal`` is set, only that principal may call
    ``add_credits`` / ``deduct_credits``. When it is unset the check fails
    closed: only controllers may.
    """
    expected = get_billing_service_principal()
    if not expected:
        if is_controller:
            return None
        return f"Only a controller may {action} (billing_service_principal is not configured)"
    if caller != expected:
        return f"Only the configured billing service ({expected}) may {action}"
    return None


def check_account_reader(caller: str, principal_id: str, *, is_controller: bool) -> str | None:
    """Return an error message when *caller* may not read *principal_id*'s credits or transactions; else None.

    A user reads their own account; the configured billing service and controllers read any. The anonymous
    principal reads none, its own included.
    """
    if is_controller:
        return None
    if caller and caller != _ANONYMOUS and caller == (principal_id or "").strip():
        return None
    billing = get_billing_service_principal()
    if billing and caller == billing:
        return None
    return "Only the principal itself, the billing service or a controller may read an account"


def check_billing_reader(caller: str, *, is_controller: bool) -> str | None:
    """Return an error message when *caller* may not read the totals over every account; else None."""
    if is_controller:
        return None
    billing = get_billing_service_principal()
    if billing and caller == billing:
        return None
    return "Only the billing service or a controller may read the billing status"


def is_can_test_mode() -> bool:
    """Return True only when ``can_test_mode`` was explicitly enabled via configure/init, in the test build."""
    if not build_variant.honours_test_settings():
        return False
    cfg = RegistryConfig["key", _CAN_TEST_MODE_KEY]
    if cfg is not None and _truthy(cfg.value):
        return True
    cfg = RegistryConfig["key", _OPEN_MODE_KEY]
    return cfg is not None and _truthy(cfg.value)


def get_installer_id() -> str:
    cfg = RegistryConfig["key", _INSTALLER_ID_KEY]
    return (cfg.value if cfg else "").strip()


def is_installer(caller: str) -> bool:
    installer = get_installer_id()
    return bool(installer) and caller == installer


def get_casals_frontend_canister_id() -> str:
    """Casals frontend principal for the portal Infrastructure link.

    Runtime config, not a build-time constant: the sheet's ``configure`` row
    writes it on every ``casals up`` (``casals_frontend_canister_id:
    $canister:casals-frontend``), so a re-minted Casals frontend needs no
    portal rebuild.
    """
    cfg = RegistryConfig["key", _CASALS_FRONTEND_KEY]
    return (cfg.value if cfg else "").strip()


def get_listing_publishers() -> list:
    """Principals that may publish listings with no canister behind them."""
    cfg = RegistryConfig["key", _LISTING_PUBLISHERS_KEY]
    return [p for p in (cfg.value if cfg else "").split(",") if p]


def get_min_realms_gos_version() -> str:
    """The oldest Realms GOS release a new realm may be deployed on."""
    cfg = RegistryConfig["key", _MIN_REALMS_GOS_VERSION_KEY]
    return (cfg.value if cfg else "").strip() or DEFAULT_MIN_REALMS_GOS_VERSION


def get_enabled_gos() -> list:
    """The GOS a new realm may be deployed on (core/gos_availability.py): Realms GOS only until a controller sets
    ``enabled_gos``. A stored empty list means none."""
    cfg = RegistryConfig["key", _ENABLED_GOS_KEY]
    if cfg is None:
        return list(DEFAULT_ENABLED_GOS)
    return [g for g in (cfg.value or "").split(",") if g]


def apply_env_config(params: dict) -> None:
    """Persist env config fields present in *params* (all optional)."""
    wants_test_mode = bool(params.get("can_test_mode")) or bool(params.get("open_mode"))
    if wants_test_mode and not build_variant.honours_test_settings():
        raise ValueError("can_test_mode needs the test build of the registry; this is the production build")
    min_version = None
    if "min_realms_gos_version" in params:
        min_version = str(params.get("min_realms_gos_version") or "").strip()
        if release_key(min_version) is None:
            raise ValueError("min_realms_gos_version must be a Realms GOS release, like 0.8.1")
    enabled_gos = None
    if "enabled_gos" in params:
        enabled_gos = parse_enabled_gos(params.get("enabled_gos"))
    publishers = None
    if "listing_publishers" in params:
        val = params.get("listing_publishers") or []
        if isinstance(val, str):
            val = val.split(",")
        publishers = ",".join(str(p).strip() for p in val if str(p).strip())
        if len(publishers) > 256:
            raise ValueError("listing_publishers holds at most four principals")
    if "portal_url" in params:
        val = (params.get("portal_url") or "").strip().rstrip("/")
        _set_key(_PORTAL_URL_KEY, val)
    if "billing_url" in params:
        val = (params.get("billing_url") or "").strip()
        _set_key(_BILLING_URL_KEY, val)
    if "billing_service_principal" in params:
        val = (params.get("billing_service_principal") or "").strip()
        _set_key(_BILLING_SERVICE_PRINCIPAL_KEY, val)
    can_test_mode_written = False
    if "can_test_mode" in params:
        val = "true" if params.get("can_test_mode") else "false"
        _set_key(_CAN_TEST_MODE_KEY, val)
        can_test_mode_written = True
    if "open_mode" in params:
        val = "true" if params.get("open_mode") else "false"
        if not can_test_mode_written:
            _set_key(_CAN_TEST_MODE_KEY, val)
        can_test_mode_written = True
    if can_test_mode_written:
        old_cfg = RegistryConfig["key", _OPEN_MODE_KEY]
        if old_cfg:
            old_cfg.delete()
    if "installer_id" in params:
        val = (params.get("installer_id") or "").strip()
        _set_key(_INSTALLER_ID_KEY, val)
    if "casals_frontend_canister_id" in params or "casals_frontend" in params:
        val = (
            params.get("casals_frontend_canister_id")
            or params.get("casals_frontend")
            or ""
        ).strip()
        _set_key(_CASALS_FRONTEND_KEY, val)
    if publishers is not None:
        _set_key(_LISTING_PUBLISHERS_KEY, publishers)
    if min_version is not None:
        _set_key(_MIN_REALMS_GOS_VERSION_KEY, min_version)
    if enabled_gos is not None:
        _set_key(_ENABLED_GOS_KEY, ",".join(enabled_gos))


def apply_env_config_from_json(args: str) -> dict:
    params = json.loads(args) if args else {}
    if not isinstance(params, dict):
        return {"success": False, "error": "Expected JSON object"}
    apply_env_config(params)
    return {"success": True, "message": "Environment config updated"}


def get_env_config_payload() -> dict:
    return {
        "success": True,
        "build_variant": build_variant.BUILD_VARIANT,
        "portal_url": get_portal_url(),
        "billing_url": get_billing_url(),
        "billing_service_principal": get_billing_service_principal(),
        "can_test_mode": is_can_test_mode(),
        "installer_id": get_installer_id(),
        "casals_frontend_canister_id": get_casals_frontend_canister_id(),
        "listing_publishers": get_listing_publishers(),
        "min_realms_gos_version": get_min_realms_gos_version(),
        "enabled_gos": get_enabled_gos(),
    }


def configure_registry(args_json: str, is_controller: bool) -> dict:
    """Apply configure payload; returns {Ok: json} or {Err: message}."""
    if not is_controller:
        return {"Err": "Only controllers can configure the registry"}
    result = apply_env_config_from_json(args_json)
    if not result.get("success"):
        return {"Err": result.get("error", "configure failed")}
    return {"Ok": json.dumps(get_env_config_payload())}


def _require_installer(caller: str, action: str) -> dict | None:
    """Settlement moves credit holds, so only the installer that runs the job may call."""
    if is_installer(caller):
        return None
    return {"success": False, "error": f"Only the configured installer may {action}"}


def settle_deployment_succeeded(job_id: str, caller: str, requester: str = "", amount: int = 0) -> dict:
    """Capture the credits held for a deployment that succeeded. A hold given back on an earlier failure is taken
    again from the balance and captured. One with none held (outside can_test_mode; the installer settles no job a
    controller enqueued), or given back with a balance that no longer covers it, is kept as unpaid for an operator to
    see (``list_unpaid_deployments``) and answered as settled, so the installer does not try again and give up."""
    from api.credits import capture_deployment_hold, record_unpaid_deployment, retake_deployment_hold

    denied = _require_installer(caller, "report a deployment as succeeded")
    if denied:
        return denied

    hold_result = capture_deployment_hold(job_id, "Deployment completed")
    if hold_result.get("success"):
        return {"success": True, "job_id": job_id, "settlement": "captured"}
    error = (hold_result.get("error") or "").lower()
    if "already released" in error and retake_deployment_hold(job_id, "Deployment completed").get("success"):
        hold_result = capture_deployment_hold(job_id, "Deployment completed")
        if hold_result.get("success"):
            _log.warning(f"deployment {job_id} succeeded after its credits were given back: charged again")
            return {"success": True, "job_id": job_id, "settlement": "captured"}
        error = (hold_result.get("error") or "").lower()
    if is_can_test_mode() and "not found" in error:
        return {"success": True, "job_id": job_id, "settlement": "skipped_can_test_mode"}
    if "not found" in error or "already released" in error:
        kept = record_unpaid_deployment(job_id, (requester or "").strip(), amount,
                                        "Deployment succeeded with no credits held")
        if kept.get("success"):
            _log.error(f"deployment {job_id} of {requester or '?'} succeeded with no credits held: kept as unpaid")
            return {"success": True, "job_id": job_id, "settlement": "unpaid"}
    return {"success": False, "error": hold_result.get("error", "capture failed")}


def settle_deployment_failed(job_id: str, reason: str, caller: str) -> dict:
    from api.credits import release_deployment_hold

    denied = _require_installer(caller, "report a deployment as failed")
    if denied:
        return denied

    hold_result = release_deployment_hold(job_id, f"Failed: {reason}")
    if hold_result.get("success"):
        return {"success": True, "job_id": job_id, "settlement": "released"}
    if is_can_test_mode() and "not found" in (hold_result.get("error") or "").lower():
        return {"success": True, "job_id": job_id, "settlement": "skipped_can_test_mode"}
    return {"success": False, "error": hold_result.get("error", "release failed")}


def settle_deployment_retried(job_id: str, caller: str, requester: str = "", amount: int = 0) -> dict:
    """The installer is retrying a failed job: take its credit hold again. A job with no hold takes a new one from
    ``requester``'s credits, or the retry is refused; only can_test_mode retries with none (the installer asks
    nothing for a job a controller enqueued)."""
    from api.credits import create_deployment_hold, retake_deployment_hold

    denied = _require_installer(caller, "report a deployment as retried")
    if denied:
        return denied

    hold_result = retake_deployment_hold(job_id, "Deployment retried")
    if hold_result.get("success"):
        return {"success": True, "job_id": job_id, "settlement": "held"}
    if "not found" not in (hold_result.get("error") or "").lower():
        return {"success": False, "error": hold_result.get("error", "hold failed")}
    if is_can_test_mode():
        return {"success": True, "job_id": job_id, "settlement": "no_hold"}
    requester = (requester or "").strip()
    if not requester or requester == _ANONYMOUS or amount <= 0:
        return {"success": False, "error": f"no credits are held for {job_id}, and no account to hold them from"}
    fresh = create_deployment_hold(requester, job_id, amount, "Deployment retried")
    if fresh.get("success"):
        return {"success": True, "job_id": job_id, "settlement": "held"}
    return {"success": False, "error": fresh.get("error", "hold failed")}


def _set_key(key: str, value: str) -> None:
    cfg = RegistryConfig["key", key]
    if cfg:
        cfg.value = value
    else:
        RegistryConfig(key=key, value=value)


_PRODUCTION_NETWORKS = frozenset({"ic", "production"})

# JSON keys in manifest test_flags → runtime_flags RegistryConfig attr suffix.
_TEST_FLAG_ATTRS = {
    "test_mode": "test_mode",
    "ii_bypass": "test_mode_ii_bypass",
    "user_self_registration": "test_mode_user_self_registration",
    "demo_data": "test_mode_demo_data",
    "skip_terms": "test_mode_skip_terms",
    "skip_passport_zkproof": "test_mode_skip_passport_zkproof",
    "skip_authentication": "test_mode_skip_authentication",
}

def _is_production_network(network: str) -> bool:
    return (network or "").strip().lower() in _PRODUCTION_NETWORKS


def _resolve_logical_network(manifest: dict) -> str:
    """Pick a non-mainnet logical network for can_test_mode manifests.

    The manifest's own (non-production) network wins, then the network this
    registry was configured with (casals.json ``environments.<env>.network``).
    Nothing is inferred from a host name; an unconfigured registry yields "" and
    the realm, which treats an unknown network as production, refuses the test
    flags — failing closed rather than guessing.
    """
    incoming = (manifest.get("network") or "").strip()
    if incoming and not _is_production_network(incoming):
        return incoming

    from core.runtime_flags import get_network

    registry_net = (get_network() or "").strip()
    if registry_net and not _is_production_network(registry_net):
        return registry_net

    return ""


def _inherited_test_flags_from_registry() -> dict:
    from core.runtime_flags import get_flag

    inherited: dict[str, bool] = {}
    for json_key, attr in _TEST_FLAG_ATTRS.items():
        if get_flag(attr, False):
            inherited[json_key] = True
    return inherited


def apply_env_inheritance(manifest: dict) -> dict:
    """Stamp registry env policy onto a deployment/upgrade manifest.

    Mutates and returns *manifest* so realms inherit ``can_test_mode`` and test
    flags from the registry — not from hardcoded network tables or stale realm
    network values (e.g. ``ic`` on test.gos.earth).

    Stored registry runtime flags are copied as-is. ``can_test_mode`` does not
    invent test_mode / ii_bypass.
    """
    manifest["can_test_mode"] = is_can_test_mode()

    if manifest["can_test_mode"]:
        manifest["network"] = _resolve_logical_network(manifest)

        inherited = _inherited_test_flags_from_registry()
        incoming = manifest.get("test_flags")
        merged = dict(inherited)
        if isinstance(incoming, dict):
            merged.update(incoming)
        manifest["test_flags"] = merged
    else:
        manifest.pop("test_flags", None)
        manifest["test_flags"] = {}

    return manifest
