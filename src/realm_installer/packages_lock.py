"""The list of packages of a GOS release, and the version and digest it names for each package.

A release's list is the file ``packages.lock.json`` in namespace ``release/<gos version>`` of the file registry::

    {"format": "realms-gos/packages-lock 1", "gos_version": "0.8.3",
     "packages": [{"id": "agora", "kind": "codex", "version": "1.0.0", "digest": "sha256:<hex>"}, ...]}

The registry names the list a deployment installs from, as ``packages_lock`` in the manifest it sends: the GOS
version and the SHA-256 of the list's bytes it published with that version (``publish_version``). The installer reads
the file itself and uses it only when its bytes have that SHA-256. Every package step then installs the version the
list names and names the list's digest as ``checksum``, so the realm installs that package and nothing else; a package
the list does not name is not installed. Keys this format does not define are ignored; another ``format`` is refused.
"""

import hashlib
import json

import reply_json

FORMAT = "realms-gos/packages-lock 1"
KINDS = ("codex", "extension")
MANIFEST_KEY = "packages_lock"
FILE = "packages.lock.json"
BYTES_MAX = 512 * 1024  # a list of a few hundred packages is far smaller
_HEX = frozenset("0123456789abcdef")


# Why a deployment that installs packages and names no list installs none: a package is installed only at the
# version and digest a list names.
NO_LIST = (
    "the deployment installs packages and names no list of packages to install them from: "
    "nothing was installed"
)


class ListError(Exception):
    """Why the list cannot be used, or does not name a package: the message says what, and that nothing was
    installed."""


def is_sha256_hex(value) -> bool:
    return isinstance(value, str) and len(value) == 64 and set(value) <= _HEX


def is_digest(value) -> bool:
    """``sha256:<64 lowercase hex digits>``, a package digest as the realm computes it."""
    return (
        isinstance(value, str)
        and value.startswith("sha256:")
        and is_sha256_hex(value[7:])
    )


def location(gos_version: str) -> tuple:
    """The file registry namespace and path of the list of ``gos_version``."""
    return f"release/{gos_version}", FILE


def where(gos_version: str) -> str:
    namespace, path = location(gos_version)
    return f"{namespace}/{path}"


def requested(manifest: dict):
    """The list the deployment installs from, ``{"gos_version", "sha256"}``, or None when it names none."""
    ref = manifest.get(MANIFEST_KEY)
    if ref is None:
        return None
    version = ref.get("gos_version") if isinstance(ref, dict) else None
    if not (
        isinstance(version, str)
        and version.strip()
        and "/" not in version
        and is_sha256_hex(ref.get("sha256"))
    ):
        raise ListError(
            f"the deployment's {MANIFEST_KEY} is not a GOS version and the sha256 of its list: "
            "nothing was installed"
        )
    if version.strip().startswith("v"):
        raise ListError(
            f"the deployment's {MANIFEST_KEY} names GOS {version.strip()!r}: a version with a list is "
            "written without a leading v, as the catalog writes it: nothing was installed"
        )
    return {"gos_version": version.strip(), "sha256": ref["sha256"]}


def order_problem(manifest: dict) -> str:
    """Why a deployment with a list can be refused before anything is stored, with no call: its ``packages_lock`` is
    not one, or its order names a package without an id. "" otherwise, and for a deployment without a list."""
    try:
        if requested(manifest) is None:
            return ""
    except ListError as e:
        return str(e)
    realm = manifest.get("realm") or {}
    codex = realm.get("codex")
    if codex is not None:
        package = codex.get("package") if isinstance(codex, dict) else None
        name = package.get("name") if isinstance(package, dict) else package
        if not (isinstance(name, str) and name.strip()):
            return "realm.codex names no package: nothing was installed"
    for n, ext in enumerate(realm.get("extensions") or []):
        package_id = (
            ext
            if isinstance(ext, str)
            else ext.get("id")
            if isinstance(ext, dict)
            else None
        )
        if not (isinstance(package_id, str) and package_id.strip()):
            return f"realm.extensions[{n}] names no package id: nothing was installed"
    return ""


def read(data: bytes, ref: dict) -> dict:
    """The packages of the list whose bytes are ``data``, as ``{id: {"kind", "version", "digest"}}``, when those bytes
    have the SHA-256 ``ref`` names and hold a list of ``ref``'s GOS version; else a ListError."""
    version, name = ref["gos_version"], where(ref["gos_version"])
    actual = hashlib.sha256(data).hexdigest()
    if actual != ref["sha256"]:
        raise ListError(
            f"{name} has sha256 {actual}, not the {ref['sha256']} published for GOS {version}: "
            "nothing was installed"
        )
    try:
        doc = reply_json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as e:
        raise ListError(f"{name} is not JSON ({str(e)[:100]}): nothing was installed")
    if not isinstance(doc, dict):
        raise ListError(f"{name} is not a JSON object: nothing was installed")
    if doc.get("format") != FORMAT:
        raise ListError(
            f"{name} is in format {doc.get('format')!r}; this installer reads {FORMAT!r}: "
            "nothing was installed"
        )
    if doc.get("gos_version") != version:
        raise ListError(
            f"{name} is the list of GOS {doc.get('gos_version')!r}, not of {version}: "
            "nothing was installed"
        )
    entries = doc.get("packages")
    if not isinstance(entries, list):
        raise ListError(f"{name} has no list of packages: nothing was installed")
    packages = {}
    for n, entry in enumerate(entries):
        if not isinstance(entry, dict):
            raise ListError(
                f"{name}: package {n} is not a JSON object: nothing was installed"
            )
        package_id, kind, package_version = (
            entry.get("id"),
            entry.get("kind"),
            entry.get("version"),
        )
        if not (isinstance(package_id, str) and package_id and "/" not in package_id):
            raise ListError(f"{name}: package {n} has no id: nothing was installed")
        if kind not in KINDS:
            raise ListError(
                f"{name}: {package_id} is of kind {kind!r}, not codex or extension: nothing was installed"
            )
        if not (
            isinstance(package_version, str)
            and package_version
            and "/" not in package_version
        ):
            raise ListError(
                f"{name}: {package_id} has no version: nothing was installed"
            )
        if not is_digest(entry.get("digest")):
            raise ListError(
                f"{name}: {package_id} has no digest sha256:<64 hex digits>: nothing was installed"
            )
        if package_id in packages:
            raise ListError(f"{name} lists {package_id} twice: nothing was installed")
        packages[package_id] = {
            "kind": kind,
            "version": package_version,
            "digest": entry["digest"],
        }
    return packages


def pinned(
    packages: dict, gos_version: str, kind: str, package_id: str, version=None
) -> tuple:
    """The version and digest the list names for ``package_id``, a package of ``kind``; a ListError naming the
    package when the list does not name it, names it as another kind, or names another version than ``version``."""
    entry = packages.get(package_id)
    if entry is None:
        raise ListError(
            f"{package_id} is not in the list of packages of GOS {gos_version}: it was not installed"
        )
    if entry["kind"] != kind:
        raise ListError(
            f"{package_id} is a {entry['kind']} in the list of packages of GOS {gos_version}, "
            f"not a {kind}: it was not installed"
        )
    version = str(version or "").strip()
    if version and version != entry["version"]:
        raise ListError(
            f"{package_id} {version} is not in the list of packages of GOS {gos_version}, which names "
            f"{package_id} {entry['version']}: it was not installed"
        )
    return entry["version"], entry["digest"]


def _bare(version) -> str:
    text = str(version or "").strip()
    return text[1:] if text.startswith("v") else text


def realm_problem(status: dict, gos_version: str) -> str:
    """Why the realm whose ``status`` read this is cannot take the list's packages, or "": it must check the
    checksum an install names (``installs_by_checksum``) and run the GOS version of the list (a release build reports
    its tag, ``v0.8.3`` for the list of ``0.8.3``)."""
    running = str((status or {}).get("version") or "").strip() or "an unknown version"
    if not (status or {}).get("installs_by_checksum"):
        return (
            f"the realm runs Realms GOS {running}, which does not check a package's checksum, and the deployment "
            f"installs the packages of GOS {gos_version}: nothing was installed"
        )
    if _bare(running) != _bare(gos_version):
        return (
            f"the realm runs Realms GOS {running}, not the {gos_version} whose packages the deployment installs: "
            "nothing was installed"
        )
    return ""
