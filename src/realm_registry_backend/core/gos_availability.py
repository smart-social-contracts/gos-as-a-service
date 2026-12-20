"""Which GOS a new realm may be deployed on: the registry admin's choice.

The setting is ``enabled_gos`` (core/env_config.py), a list of GOS ids that a controller sets with ``configure``.
Until one does, only Realms GOS is on, so a GOS the portal knows (Monad GOS) shows as "Not available" in the wizard
and ``request_deployment`` refuses it, until the admin turns it on.

A manifest names its GOS as ``gos.implementation``. The installer installs Monad GOS only for exactly ``monad-gos``
(stripped, realm_installer/bootstrap.py) and every other value from the Realms GOS stand template, so this check
reads it the same way: anything but ``monad-gos`` is Realms GOS. Otherwise a spelling (``Monad-GOS``) would decide
which switch applies, not what gets installed.
"""

from core.release_versions import MONAD_GOS

REALMS_GOS = "realms-gos"

# The GOS on until a controller sets others.
DEFAULT_ENABLED_GOS = (REALMS_GOS,)

GOS_NAMES = {REALMS_GOS: "Realms GOS", MONAD_GOS: "Monad GOS"}

MAX_ENABLED_GOS = 8
MAX_GOS_ID_LENGTH = 32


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
    """The ``enabled_gos`` a controller sends, a list or a comma-separated text, as a list of distinct ids in the
    order given. Raises ValueError for anything that is not one. An empty list is allowed: no new realm then.
    """
    if isinstance(value, str):
        items = value.split(",")
    elif isinstance(value, (list, tuple)):
        items = list(value)
    else:
        raise ValueError(
            'enabled_gos must be a list of GOS ids, like ["realms-gos", "monad-gos"]'
        )
    ids = []
    for item in items:
        text = str(item).strip() if isinstance(item, str) else None
        if text == "" and isinstance(value, str):
            continue
        if not is_gos_id(text):
            raise ValueError(
                f"enabled_gos: {item!r} is not a GOS id, like realms-gos or monad-gos"
            )
        if text not in ids:
            ids.append(text)
    if len(ids) > MAX_ENABLED_GOS:
        raise ValueError(f"enabled_gos holds at most {MAX_ENABLED_GOS} GOS")
    return ids


def deployment_gos(manifest: dict) -> str:
    """The GOS the installer will install for ``manifest``: Monad GOS for exactly ``monad-gos``, else Realms GOS."""
    gos = manifest.get("gos")
    gos = gos if isinstance(gos, dict) else {}
    return (
        MONAD_GOS
        if str(gos.get("implementation") or "").strip() == MONAD_GOS
        else REALMS_GOS
    )


def deployment_gos_error(manifest: dict, enabled) -> str | None:
    """Why ``manifest`` may not be deployed because its GOS is switched off on this platform, or None when it may."""
    gos = deployment_gos(manifest)
    if gos in enabled:
        return None
    return f"{GOS_NAMES.get(gos, gos)} is not available on this platform"
