"""Sheet-driven installer config (stable storage via InstallerConfig entity).

Every environment-specific value — product canister ids, the shared NFT
canister, the shared token ledgers — arrives through `configure`, called by the
Casals conductor from the `environments` block of casals.json. The canister
holds no per-network table of its own: such a table silently points a rebuilt
environment at a deleted canister.
"""

import json

from ic_python_db import Entity, Integer, String


class InstallerConfig(Entity):
    __alias__ = "key"
    key = String(max_length=16, default="singleton")
    provision_via_casals = Integer(default=0)
    casals_canister_id = String(max_length=64, default="")
    casals_section = String(max_length=64, default="Deployments")
    registry_principal = String(max_length=64, default="")
    file_registry_id = String(max_length=64, default="")
    # Logical name only (production, staging, test, demo). Not a canister id.
    gos_environment = String(max_length=32, default="")
    marketplace_id = String(max_length=64, default="")
    nft_canister_id = String(max_length=64, default="")
    # {symbol: {ledger, indexer, decimals}} — shared ledgers the installer can
    # pass to a realm. The launch manifest does not select one.
    shared_tokens_json = String(max_length=4096, default="{}")
    portal_url = String(max_length=512, default="")
    cycle_threshold_cycles = Integer(default=2_000_000_000_000)
    # What one requester may have at once (a controller is never limited): jobs in progress, and jobs that failed in
    # the last day, after which a new one waits. 0 turns a limit off. A retry is never held to the second.
    max_jobs_in_progress = Integer(default=1)
    max_failed_jobs_per_day = Integer(default=3)
    # The subnet types an ordinary requester may ask for (the portal's "European"); [] offers none.
    allowed_subnet_types_json = String(max_length=1024, default='["european"]')


CASALS_DESTROY_REQUIRED = (
    "casals_canister_id is required to destroy canisters; "
    "refusing raw IC delete_canister (it burns leftover cycles)"
)


def require_casals_for_destroy(casals_id: str = "") -> str:
    cid = (casals_id or "").strip()
    if not cid:
        cid = (get_config().casals_canister_id or "").strip()
    if not cid:
        raise RuntimeError(CASALS_DESTROY_REQUIRED)
    return cid


def get_config() -> InstallerConfig:
    list(InstallerConfig.instances())
    cfg = InstallerConfig["key", "singleton"]
    if cfg is None:
        cfg = InstallerConfig(key="singleton")
    return cfg


def configured_gos_environment() -> str:
    """The logical environment name this installer stamps on new realms."""
    return (get_config().gos_environment or "").strip().lower()


def configured_file_registry_id(network: str = "") -> str:
    """The configured file registry, or "" when nobody has configured one."""
    return (get_config().file_registry_id or "").strip()


def configured_marketplace_id(network: str = "") -> str:
    """The configured marketplace, or "" when nobody has configured one."""
    return (get_config().marketplace_id or "").strip()


def configured_nft_canister_id() -> str:
    """The shared land-NFT canister, or "" when the environment has none."""
    return (get_config().nft_canister_id or "").strip()


def configured_shared_tokens() -> dict:
    """{symbol: {ledger, indexer, decimals}} from the sheet; {} when unset."""
    try:
        value = json.loads(get_config().shared_tokens_json or "{}")
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def portal_url_to_origin(portal_url: str) -> str:
    """Extract scheme://host from a portal base or federation page URL."""
    url = (portal_url or "").strip().rstrip("/")
    if not url:
        return ""
    if "://" not in url:
        return url
    scheme, rest = url.split("://", 1)
    host = rest.split("/", 1)[0]
    return f"{scheme}://{host}"


def configured_portal_base(manifest=None):
    """The portal realms are listed under: the configured ``portal_url``, or where nothing is configured the origin of
    the manifest's ``federation.portal_url``."""
    configured = (get_config().portal_url or "").strip().rstrip("/")
    if configured:
        return configured
    federation = (manifest or {}).get("federation")
    url = federation.get("portal_url") if isinstance(federation, dict) else ""
    return portal_url_to_origin(url) if isinstance(url, str) else ""


def apply_installer_config(params: dict) -> None:
    cfg = get_config()
    if "registry_backend_id" in params:
        cfg.registry_principal = (params.get("registry_backend_id") or "").strip()
    if "registry_principal" in params:
        cfg.registry_principal = (params.get("registry_principal") or "").strip()
    # The sheet is the only caller: a key that is present is applied verbatim,
    # "" included, so `converged_when: equals_args` can hold.
    if "file_registry_id" in params:
        cfg.file_registry_id = (params.get("file_registry_id") or "").strip()
    if "gos_environment" in params:
        cfg.gos_environment = (params.get("gos_environment") or "").strip().lower()
    if "marketplace_id" in params:
        cfg.marketplace_id = (params.get("marketplace_id") or "").strip()
    if "nft_canister_id" in params:
        cfg.nft_canister_id = (params.get("nft_canister_id") or "").strip()
    if "shared_tokens" in params:
        tokens = params.get("shared_tokens") or {}
        if not isinstance(tokens, dict):
            raise ValueError("shared_tokens must be an object {symbol: {ledger, indexer, decimals}}")
        cfg.shared_tokens_json = json.dumps(tokens, sort_keys=True)
    if "casals_canister_id" in params:
        cfg.casals_canister_id = (params.get("casals_canister_id") or "").strip()
    if "casals_section" in params:
        cfg.casals_section = (params.get("casals_section") or "Deployments").strip()
    if "portal_url" in params:
        cfg.portal_url = (params.get("portal_url") or "").strip().rstrip("/")
    if "provision_via_casals" in params:
        cfg.provision_via_casals = 1 if params["provision_via_casals"] else 0
    if "cycle_threshold_cycles" in params:
        cfg.cycle_threshold_cycles = int(params.get("cycle_threshold_cycles") or 0)
    if "allowed_subnet_types" in params:
        kinds = params.get("allowed_subnet_types")
        if not isinstance(kinds, list) or not all(isinstance(k, str) and k.strip() for k in kinds):
            raise ValueError("allowed_subnet_types must be a list of subnet types, like [\"european\"]")
        cfg.allowed_subnet_types_json = json.dumps(sorted({k.strip() for k in kinds}))
    for key in ("max_jobs_in_progress", "max_failed_jobs_per_day"):
        if key in params:
            value = params.get(key)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"{key} must be a whole number, 0 for no limit")
            setattr(cfg, key, value)


def configured_subnet_types() -> list:
    """The subnet types an ordinary requester may ask for."""
    try:
        kinds = json.loads(get_config().allowed_subnet_types_json or "[]")
    except ValueError:
        return []
    return [k for k in kinds if isinstance(k, str)] if isinstance(kinds, list) else []


def configured_cycle_threshold_cycles() -> int:
    value = int(get_config().cycle_threshold_cycles or 0)
    return value if value > 0 else 2_000_000_000_000


def installer_config_payload() -> dict:
    cfg = get_config()
    return {
        "success": True,
        "registry_backend_id": cfg.registry_principal or "",
        "file_registry_id": cfg.file_registry_id or "",
        "gos_environment": cfg.gos_environment or "",
        "marketplace_id": cfg.marketplace_id or "",
        "nft_canister_id": cfg.nft_canister_id or "",
        "shared_tokens": configured_shared_tokens(),
        "casals_canister_id": cfg.casals_canister_id or "",
        "casals_section": cfg.casals_section or "Deployments",
        "portal_url": cfg.portal_url or "",
        "provision_via_casals": bool(cfg.provision_via_casals),
        "cycle_threshold_cycles": configured_cycle_threshold_cycles(),
        "max_jobs_in_progress": int(cfg.max_jobs_in_progress or 0),
        "max_failed_jobs_per_day": int(cfg.max_failed_jobs_per_day or 0),
        "allowed_subnet_types": configured_subnet_types(),
    }


def apply_installer_config_from_json(args: str) -> dict:
    params = json.loads(args) if args else {}
    apply_installer_config(params)
    return installer_config_payload()
