"""Realms GOS releases, and which of them a new realm may be deployed on.

A release is ``MAJOR.MINOR.PATCH``, ``v``-prefixed or not, with an optional pre-release (``0.8.0-rc3``) that sorts
below its release, as semver orders them. ``main``, the file registry's latest build, is not a release: the minimum
does not apply to it.

The minimum is a registry setting (``min_realms_gos_version``, core/env_config.py). Old releases lack what the wizard
offers, so the catalog leaves them out and ``request_deployment`` refuses them. It governs new realms only, never the
upgrade of an existing one.
"""

BRANCH_VERSION = "main"
REALMS_GOS = "realms-gos"


def release_key(version) -> tuple | None:
    """Sort key of a release, or None when ``version`` is not one."""
    text = str(version or "").strip()
    if text.startswith("v"):
        text = text[1:]
    core, dash, pre_release = text.partition("-")
    numbers = core.split(".")
    if len(numbers) != 3 or not all(_is_number(n) for n in numbers):
        return None
    if dash and not _is_pre_release(pre_release):
        return None
    major, minor, patch = (int(n) for n in numbers)
    return (major, minor, patch, _pre_release_key(pre_release))


def _is_number(text: str) -> bool:
    return text.isascii() and text.isdigit()


def _is_pre_release(text: str) -> bool:
    return text != "" and all(c.isascii() and (c.isalnum() or c in ".-") for c in text)


def _pre_release_key(pre_release: str) -> tuple:
    """A release outranks its pre-releases, which compare identifier by identifier: numbers as numbers, and below
    words (semver, rule 11)."""
    if not pre_release:
        return (1,)
    return (0, tuple((0, int(p), "") if _is_number(p) else (1, 0, p) for p in pre_release.split(".")))


def is_offered_release(version, minimum: str) -> bool:
    """True when ``version`` is a release at or above ``minimum``."""
    key = release_key(version)
    return key is not None and key >= release_key(minimum)


def deployment_version_error(manifest: dict, minimum: str) -> str | None:
    """Why a new Realms GOS realm may not be deployed on the version ``manifest`` names, or None when it may.

    The wizard writes the version twice, as ``deploy_version`` and ``gos.version``; both must be ``main`` or a
    release at or above ``minimum``. A manifest naming no version is left alone, and so is another GOS."""
    gos = manifest.get("gos")
    gos = gos if isinstance(gos, dict) else {}
    if (gos.get("implementation") or REALMS_GOS) != REALMS_GOS:
        return None
    for version in (manifest.get("deploy_version"), gos.get("version")):
        version = str(version or "").strip()
        if version and version != BRANCH_VERSION and not is_offered_release(version, minimum):
            return (f"Realms GOS {version} is not offered for new realms: "
                    f"choose {minimum} or a later release, or {BRANCH_VERSION}")
    return None
