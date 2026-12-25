"""Runtime test-mode flags for the realm registry backend.

Mirrors ``realm_backend/core/runtime_flags.py``: flags live in stable storage
(``RegistryConfig`` keys) and are set at runtime via ``set_canister_config_json``.
The registry frontend reads them through ``get_runtime_flags`` — no rebuild required.

Which build this is decides first (``core/build_variant.py``, AGENTS.md "Build
variants"): the production build reads every test flag as off and refuses to turn
one on, whatever its storage holds; the test build refuses them on mainnet only.
"""

import json

from core import build_variant
from core.models import RegistryConfig

_NETWORK_KEY = "network"

# JSON keys in test_flags / test_flags_json → RegistryConfig key suffix.
_FLAG_MAP = {
    "test_mode": "test_mode",
    "ii_bypass": "test_mode_ii_bypass",
    "user_self_registration": "test_mode_user_self_registration",
    "demo_data": "test_mode_demo_data",
    "skip_terms": "test_mode_skip_terms",
    "skip_passport_zkproof": "test_mode_skip_passport_zkproof",
    "skip_authentication": "test_mode_skip_authentication",
    # Portal Stripe checkout stays in code; this flag only disables charging.
    "disable_card_billing": "test_mode_disable_card_billing",
    # Go-live: keep the assistant; show the experimental notice in chrome.
    "assistant_experimental_notice": "test_mode_assistant_experimental_notice",
}

# disable_card_billing / assistant_experimental_notice are ordinary stored
# flags: an environment that wants them sets them in casals.json
# (``environments.<env>.test_flags``). No network name switches them on, and
# the mainnet guard in ``apply_test_flags`` does not apply to them.
_ORDINARY_FLAGS = ("disable_card_billing", "assistant_experimental_notice")
_ORDINARY_ATTRS = tuple(_FLAG_MAP[k] for k in _ORDINARY_FLAGS)


def _config_key(flag_attr: str) -> str:
    return f"flag:{flag_attr}"


def get_network(default: str = "") -> str:
    cfg = RegistryConfig["key", _config_key(_NETWORK_KEY)]
    if cfg and cfg.value:
        return cfg.value
    return default


def get_flag(name: str, default: bool = False) -> bool:
    """A stored flag. In the production build every test flag reads as off, stored or not."""
    if name not in _ORDINARY_ATTRS and not build_variant.honours_test_settings():
        return False
    cfg = RegistryConfig["key", _config_key(name)]
    if cfg is None:
        return default
    return cfg.value.strip().lower() in ("true", "1", "yes")


def default_disable_card_billing(network: str | None = None) -> bool:
    """Card checkout is live unless the environment stored the flag."""
    return False


def is_card_billing_disabled(network: str | None = None) -> bool:
    """Runtime gate for portal Pay with Card. Stripe path is not removed."""
    return get_flag(
        "test_mode_disable_card_billing",
        default_disable_card_billing(network),
    )


def default_assistant_experimental_notice(network: str | None = None) -> bool:
    """The experimental notice shows only where the environment stored the flag."""
    return False


def is_assistant_experimental_notice_enabled(network: str | None = None) -> bool:
    """Runtime gate for the gos.earth assistant experimental notice. Assistant stays up."""
    return get_flag(
        "test_mode_assistant_experimental_notice",
        default_assistant_experimental_notice(network),
    )


def _set_flag(name: str, value: bool) -> None:
    key = _config_key(name)
    val = "true" if value else "false"
    cfg = RegistryConfig["key", key]
    if cfg:
        cfg.value = val
    else:
        RegistryConfig(key=key, value=val)


def apply_test_flags(flags: dict, network: str | None = None) -> None:
    """Persist test-mode flags. Rejects enabling a test flag in the production build, and on mainnet (network=ic)."""
    effective_network = (network or get_network() or "").strip().lower()
    any_true = any(bool(v) for k, v in flags.items() if k not in _ORDINARY_FLAGS)
    if any_true and not build_variant.test_flags_allowed(effective_network):
        if not build_variant.honours_test_settings():
            raise ValueError(
                "Test mode flags need the test build of the registry; this is the production build"
            )
        raise ValueError("Test mode flags cannot be enabled on mainnet (network=ic)")

    if network is not None:
        key = _config_key(_NETWORK_KEY)
        cfg = RegistryConfig["key", key]
        if cfg:
            cfg.value = network
        else:
            RegistryConfig(key=key, value=network)

    for json_key, attr in _FLAG_MAP.items():
        if json_key in flags:
            _set_flag(attr, bool(flags[json_key]))


def get_runtime_flags_payload() -> dict:
    """Lightweight runtime flags for the registry frontend auth/join flows."""
    from core.alpha_message import get_alpha_message
    from core.env_config import get_casals_frontend_canister_id, get_enabled_gos

    return {
        "success": True,
        "build_variant": build_variant.BUILD_VARIANT,
        "network": get_network(),
        "test_mode": get_flag("test_mode", False),
        "test_mode_ii_bypass": get_flag("test_mode_ii_bypass", False),
        "test_mode_user_self_registration": get_flag(
            "test_mode_user_self_registration", False
        ),
        "test_mode_demo_data": get_flag("test_mode_demo_data", False),
        "test_mode_skip_terms": get_flag("test_mode_skip_terms", False),
        "test_mode_skip_passport_zkproof": get_flag(
            "test_mode_skip_passport_zkproof", False
        ),
        "test_mode_disable_card_billing": is_card_billing_disabled(),
        "test_mode_assistant_experimental_notice": is_assistant_experimental_notice_enabled(),
        "casals_frontend_canister_id": get_casals_frontend_canister_id(),
        # The GOS the wizard offers; the others show as "Not available" (core/gos_availability.py).
        "enabled_gos": get_enabled_gos(),
        # The message in the portal's Alpha bar, by language: {} for the portal's own (core/alpha_message.py).
        "alpha_message": get_alpha_message(),
    }


def set_canister_config_from_json(args: str) -> dict:
    """Apply ``set_canister_config_json`` payload. Returns {success, message?, error?}."""
    from core.env_config import apply_env_config

    params = json.loads(args) if args else {}
    flags_raw = params.get("test_flags_json")
    if flags_raw is None and isinstance(params.get("test_flags"), dict):
        flags_raw = params["test_flags"]
    elif isinstance(flags_raw, str):
        flags_raw = json.loads(flags_raw)

    network = params.get("network")
    if flags_raw:
        apply_test_flags(flags_raw, network=network)
    elif network is not None:
        apply_test_flags({}, network=network)

    if "casals_frontend_canister_id" in params or "casals_frontend" in params:
        apply_env_config(
            {
                "casals_frontend_canister_id": params.get("casals_frontend_canister_id")
                or params.get("casals_frontend")
                or "",
            }
        )

    return {"success": True, "message": "Registry config updated"}
