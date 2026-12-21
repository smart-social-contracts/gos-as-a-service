"""Which GOS a new realm may be deployed on: the registry admin's choice.

The setting is ``enabled_gos`` (core/env_config.py), a list of GOS ids that a controller sets with ``configure``.
Until one does, only Realms GOS is on, so a GOS the portal knows (Monad GOS) shows as "Not available" in the wizard
and ``request_deployment`` refuses it, until the admin turns it on.

A manifest names its GOS as ``gos.implementation``. The check takes it stripped, blank meaning Realms GOS, and allows
it only when that exact id is on. That matches realm_installer/bootstrap.py: only blank or ``realms-gos`` gets the
Realms GOS setup steps, and every other value the Monad GOS ``enter_setup`` path, so an odd spelling (``Monad-GOS``)
must be refused, not read as either GOS.
"""

from core.release_versions import MONAD_GOS

REALMS_GOS = "realms-gos"

# The GOS on until a controller sets others.
DEFAULT_ENABLED_GOS = (REALMS_GOS,)

GOS_NAMES = {REALMS_GOS: "Realms GOS", MONAD_GOS: "Monad GOS"}

MAX_ENABLED_GOS = 8
MAX_GOS_ID_LENGTH = 32
# RegistryConfig.value holds at most 256 characters (core/models.py).
MAX_STORED_LENGTH = 256


def is_gos_id(value) -> bool:
    """A GOS id as the portal writes them: lowercase ASCII letters, digits and ``-``, not starting with ``-``."""
    text = str(value or "")
    return (
        0 < len(text) <= MAX_GOS_ID_LENGTH
        and text.isascii()
        and all(c.islower() or c.isdigit() or c == "-" for c in text)
        and not text.startswith("-")
    )


def parse_enabled_gos(value) -> list:
    """The ``enabled_gos`` a controller sends, a list of GOS ids, as a list of distinct ids in the order given.
    Raises ValueError for anything else, before anything is stored. ``[]`` is allowed: no new realm then.
    """
    if not isinstance(value, (list, tuple)):
        raise ValueError(
            'enabled_gos must be a list of GOS ids, like ["realms-gos", "monad-gos"]'
        )
    ids = []
    for item in value:
        text = item.strip() if isinstance(item, str) else None
        if not is_gos_id(text):
            raise ValueError(
                f"enabled_gos: {item!r} is not a GOS id, like realms-gos or monad-gos"
            )
        if text not in ids:
            ids.append(text)
    if len(ids) > MAX_ENABLED_GOS:
        raise ValueError(f"enabled_gos holds at most {MAX_ENABLED_GOS} GOS")
    if len(",".join(ids)) > MAX_STORED_LENGTH:
        raise ValueError(f"enabled_gos is at most {MAX_STORED_LENGTH} characters")
    return ids


def deployment_gos(manifest: dict) -> str:
    """The GOS ``manifest`` asks for: ``gos.implementation`` stripped, blank (or no ``gos`` block) meaning Realms GOS,
    as realm_installer/bootstrap.py's ``gos_implementation`` reads it."""
    gos = manifest.get("gos") or {}
    implementation = gos.get("implementation") if isinstance(gos, dict) else ""
    return str(implementation or "").strip() or REALMS_GOS


def deployment_gos_error(manifest: dict, enabled) -> str | None:
    """Why ``manifest`` may not be deployed because its GOS is switched off on this platform, or None when it may."""
    gos = deployment_gos(manifest)
    if gos in enabled:
        return None
    return f"{GOS_NAMES.get(gos, gos)} is not available on this platform"
