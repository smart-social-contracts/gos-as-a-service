"""Realms GOS releases, and which of them a new realm may be deployed on.

A release is ``MAJOR.MINOR.PATCH``, ``v``-prefixed or not, with an optional pre-release (``0.8.0-rc3``) that sorts
below its release, as semver writes and orders them (so no leading zeros: ``0.08.1`` is not a release). ``main``, the
file registry's latest build, is not a release: the minimum does not apply to it.

The minimum is a registry setting (``min_realms_gos_version``, core/env_config.py). Old releases lack what the wizard
offers, so the catalog leaves them out and ``request_deployment`` refuses them. It governs new realms only, never the
upgrade of an existing one.
"""

BRANCH_VERSION = "main"
MONAD_GOS = "monad-gos"
PACKAGES_LOCK_SHA256 = "packages_lock_sha256"
# The list of packages a deployment installs from, as request_deployment names it to the installer:
# {"gos_version": <the catalog's version>, "sha256": <its packages_lock_sha256>}.
PACKAGES_LOCK = "packages_lock"
_HEX = "0123456789abcdef"


def release_key(version) -> tuple | None:
    """Sort key of a release, or None when ``version`` is not one."""
    text = str(version or "").strip()
    if text.startswith("v"):
        text = text[1:]
    core, dash, pre_release = text.partition("-")
    numbers = core.split(".")
    if len(numbers) != 3 or not all(_is_numeric_identifier(n) for n in numbers):
        return None
    if dash and not _is_pre_release(pre_release):
        return None
    major, minor, patch = (int(n) for n in numbers)
    return (major, minor, patch, _pre_release_key(pre_release))


def _is_number(text: str) -> bool:
    return text.isascii() and text.isdigit()


def _is_numeric_identifier(text: str) -> bool:
    """A number as semver writes it: digits, and no leading zero (``08`` is refused)."""
    return _is_number(text) and (text == "0" or not text.startswith("0"))


def _is_pre_release(text: str) -> bool:
    """Dot-separated identifiers, none empty, of ASCII letters, digits and ``-``; the numeric ones without a leading
    zero (semver, rule 9)."""
    return all(
        p != "" and all(c.isascii() and (c.isalnum() or c == "-") for c in p)
        and (not _is_number(p) or _is_numeric_identifier(p))
        for p in text.split(".")
    )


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
    release at or above ``minimum``. A manifest naming no version is left alone.

    Only Monad GOS is exempt, named exactly as the installer matches it (``gos.implementation`` stripped,
    realm_installer/bootstrap.py). Every other value, ``Realms-GOS`` or a name it does not know included, is
    installed from the same stand template as Realms GOS, so it is held to the minimum: an exemption by spelling
    would be a way round it."""
    gos = manifest.get("gos")
    gos = gos if isinstance(gos, dict) else {}
    if str(gos.get("implementation") or "").strip() == MONAD_GOS:
        return None
    for version in (manifest.get("deploy_version"), gos.get("version")):
        version = str(version or "").strip()
        if version and version != BRANCH_VERSION and not is_offered_release(version, minimum):
            return (f"Realms GOS {version} is not offered for new realms: "
                    f"choose {minimum} or a later release, or {BRANCH_VERSION}")
    return None


def packages_lock_sha256_error(value) -> str | None:
    """Why ``value`` is not the SHA-256 of a release's ``packages.lock.json`` as ``publish_version`` keeps it (64
    lowercase hex digits, as ``sha256sum`` prints it), or None when it is."""
    if isinstance(value, str) and len(value) == 64 and all(c in _HEX for c in value):
        return None
    return (f"{PACKAGES_LOCK_SHA256} is the SHA-256 of the release's packages.lock.json: "
            "64 lowercase hex digits, as sha256sum prints it")


def deployment_gos_version(manifest: dict) -> str:
    """The Realms GOS version a deployment names: ``gos.version``, else ``deploy_version``; "" for none, and for
    Monad GOS, whose versions are not in this catalog."""
    gos = manifest.get("gos")
    gos = gos if isinstance(gos, dict) else {}
    if str(gos.get("implementation") or "").strip() == MONAD_GOS:
        return ""
    return str(gos.get("version") or manifest.get("deploy_version") or "").strip()


def _takes_packages(manifest: dict) -> bool:
    realm = manifest.get("realm")
    realm = realm if isinstance(realm, dict) else {}
    return bool(realm.get("codex") or realm.get("extensions"))


def deployment_list_error(manifest: dict, lock) -> str | None:
    """Why a new realm may not be deployed as ``manifest`` asks, given ``lock``, the list of packages the catalog keeps
    for the version it names (None when it keeps none), or None when it may.

    A Realms GOS realm installs its packages from its version's list (and the setup wizard installs only what the
    list's digests, pinned by the installer, let in), so the manifest names its version, in ``gos.version`` and, when
    both are written, the same in ``deploy_version``, and that version has a list; ``main`` too. Monad GOS has no list
    in this catalog: it is deployed only with no codex and no extensions to install."""
    gos = manifest.get("gos")
    gos = gos if isinstance(gos, dict) else {}
    if str(gos.get("implementation") or "").strip() == MONAD_GOS:
        if _takes_packages(manifest):
            return ("Monad GOS has no list of packages, so a Monad realm installs none: "
                    "leave realm.codex and realm.extensions out")
        return None
    named = str(gos.get("version") or "").strip()
    deploy = str(manifest.get("deploy_version") or "").strip()
    if not named and not deploy:
        return "gos.version is required: name the Realms GOS version the realm is deployed on"
    if named and deploy and named != deploy:
        return f"deploy_version {deploy} and gos.version {named} name different versions: name one"
    if lock is None:
        return (f"Realms GOS {named or deploy} has no list of packages, so no new realm is deployed on it: "
                "choose a version the catalog offers")
    return None
