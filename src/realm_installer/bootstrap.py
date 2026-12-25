"""Post-install bootstrap helpers for the in-realm setup wizard.

A Realms GOS backend takes every operation by name: ``run(name, json_args)``,
or ``read(name, json_args)`` for a query, and answers ``{"ok": true, ...}`` or
``{"ok": false, "error": ...}``. The installer sets a new realm up with
``setup_step``, one ``step`` at a time; the founder finishes in the wizard and
launches the realm (``setup_launch``) themselves.
"""

import json

from deploy_resume import coerce_realm_json
from principal_text import is_canonical_principal
from installer_config import (
    configured_file_registry_id,
    configured_gos_environment,
    configured_marketplace_id,
)

ANONYMOUS_PRINCIPAL = "2vxsx-fae"

# The fields of setup_step "infrastructure" (realm_backend api/setup.py FIELDS).
INFRASTRUCTURE_FIELDS = (
    "frontend_canister_id",
    "file_registry_canister_id",
    "marketplace_canister_id",
    "installer_canister_id",
    "baton_canister_id",
    "conductor_canister_id",
    "casals_stand",
)
# The Casals conductor and stand, which a realm needs to ask for its next quarter. A realm
# built before it knew them refuses the fields; the step then goes again without them.
CASALS_FIELDS = ("conductor_canister_id", "casals_stand")

# The profile that makes the founder the realm's administrator. The realm gives the founder only
# the setup-time ``founder`` profile and ``setup_launch`` removes it, so without this the creator of
# a realm would end up a plain member.
FOUNDER_ADMIN_PROFILE = "admin"

# Package step kind -> (realm operation, argument naming the package).
PACKAGE_INSTALL_OPS = {
    "extension": ("extension_install", "extension"),
    "codex": ("codex_install", "codex"),
}


def _resolve_file_registry_canister_id(manifest: dict) -> str:
    """Resolve the file registry from manifest infra, not the realm registry."""
    infra = manifest.get("infra") or {}
    return (
        (manifest.get("file_registry_canister_id") or "").strip()
        or (infra.get("file_registry_canister_id") or "").strip()
        or configured_file_registry_id(manifest.get("network", ""))
        or ""
    )


def _resolve_marketplace_canister_id(manifest: dict) -> str:
    """Resolve marketplace from manifest or infra."""
    infra = manifest.get("infra") or {}
    return (
        (manifest.get("marketplace_canister_id") or "").strip()
        or (infra.get("marketplace_canister_id") or "").strip()
        or configured_marketplace_id(manifest.get("network", ""))
        or ""
    )


def _resolve_realm_registry_canister_id(manifest: dict) -> str:
    """Resolve the realm registry id (registry backend), when present."""
    return (
        (manifest.get("realm_registry_canister_id") or "").strip()
        or (manifest.get("registry_canister_id") or "").strip()
    )


def resolve_founder(manifest: dict) -> str:
    founder = (manifest.get("founder") or "").strip()
    if founder:
        return founder
    return (manifest.get("requesting_principal") or "").strip()


def manifest_has_codex_block(manifest: dict) -> bool:
    """True when the manifest carries a legacy realm.codex package block."""
    realm_info = manifest.get("realm") or {}
    codex = realm_info.get("codex")
    if not codex or not isinstance(codex, dict):
        return False
    return bool(codex.get("package"))


def realm_reply(raw) -> tuple[dict, str]:
    """``(reply, error)`` for a realm ``run``/``read`` answer; ``error`` is "" only when the realm did it.

    A governed operation the realm turned into a proposal answers ok with
    ``requires_vote``: nothing ran, so that is an error here too.
    """
    parsed = coerce_realm_json(raw)
    if not isinstance(parsed, dict):
        return {}, f"unreadable realm reply: {str(raw)[:200]}"
    if parsed.get("ok") is not True:
        return parsed, str(parsed.get("error") or "the realm refused the call")
    if parsed.get("requires_vote"):
        return parsed, (
            f"the realm filed this as proposal {parsed.get('proposal') or '?'} "
            "instead of running it: its root department's policy needs a vote"
        )
    return parsed, ""


# The platforms that run on mainnet without being production: their realms are demo or test realms, which a test build
# of the realm lets take test settings (realms-gos scripts/build_variants/test.py, NON_PRODUCTION_NETWORKS).
NOT_PRODUCTION_PLATFORMS = ("demo", "test")
# The networks a realm takes for production (an unset one too).
PRODUCTION_NETWORKS = ("", "ic", "production")


def realm_network(manifest: dict) -> str:
    """The network the realm records at install. A platform set up as a demo or test platform (the installer's
    ``gos_environment``, from its sheet) names its own, whatever the manifest says of mainnet: demo.gos.earth runs on
    mainnet, and its realms are demo realms. Otherwise the manifest's."""
    network = (manifest.get("network") or "").strip()
    platform = configured_gos_environment()
    if platform in NOT_PRODUCTION_PLATFORMS and network.lower() in PRODUCTION_NETWORKS:
        return platform
    return network


def setup_install_args(manifest: dict, backend_id: str) -> dict:
    """Args for the setup_install deploy step: the facts the realm takes once, from the installer."""
    return {
        "backend_canister_id": backend_id,
        "founder": resolve_founder(manifest),
        "network": realm_network(manifest),
        "can_test_mode": bool(manifest.get("can_test_mode")),
        # Not _resolve_realm_registry_canister_id: its fallback, ``registry_canister_id``, is the file registry in a deploy
        # task's manifest, and the realm would publish its listing to a canister that has no listings.
        "registry": (manifest.get("realm_registry_canister_id") or "").strip(),
    }


# The step-argument fields that name a person. A step keeps them; its log lines leave them out.
PERSON_FIELDS = ("founder", "creator_principal")


def step_args_for_log(args: dict) -> dict:
    """A step's arguments without the fields that name a person."""
    return {k: v for k, v in args.items() if k not in PERSON_FIELDS}


def founder_error(founder: str) -> str:
    """Why ``founder`` cannot be the realm's founder, or ""."""
    founder = (founder or "").strip()
    if not founder:
        return "no founder: the manifest has neither founder nor requesting_principal"
    if founder == ANONYMOUS_PRINCIPAL:
        return "the anonymous principal cannot found a realm"
    if not is_canonical_principal(founder):
        return "the founder is not a principal in its text form"
    return ""


def setup_install_payload(args: dict) -> dict:
    """``setup_step`` install: network, can_test_mode and the founder, who gets the founder profile."""
    return {
        "step": "install",
        "network": (args.get("network") or "").strip(),
        "can_test_mode": bool(args.get("can_test_mode")),
        "founder": (args.get("founder") or "").strip(),
    }


def founder_admin_args(manifest: dict, backend_id: str) -> dict:
    """Args for the founder_admin deploy step."""
    return {"backend_canister_id": backend_id, "founder": resolve_founder(manifest)}


def founder_admin_payload(args: dict) -> dict:
    """``role_assign`` arguments that make the founder an administrator."""
    return {"user": (args.get("founder") or "").strip(), "profile": FOUNDER_ADMIN_PROFILE}


def setup_infrastructure_args(manifest: dict, backend_id: str, frontend_id: str) -> dict:
    """Args for the setup_infrastructure deploy step."""
    return {
        "backend_canister_id": backend_id,
        "frontend_canister_id": frontend_id,
        "file_registry_canister_id": _resolve_file_registry_canister_id(manifest),
        "marketplace_canister_id": _resolve_marketplace_canister_id(manifest),
        "installer_canister_id": (manifest.get("installer_canister_id") or "").strip(),
        "baton_canister_id": (manifest.get("baton_canister_id") or "").strip(),
        "conductor_canister_id": (manifest.get("conductor_canister_id") or "").strip(),
        "casals_stand": (manifest.get("casals_stand") or "").strip(),
        "test_flags": manifest.get("test_flags") or {},
    }


def setup_infrastructure_payload(args: dict) -> dict:
    """``setup_step`` infrastructure with the canister ids that are known.

    An id nobody supplied is left out rather than sent empty, so the realm is
    never pointed at nothing (or at a stale default).
    """
    payload = {"step": "infrastructure"}
    for field in INFRASTRUCTURE_FIELDS:
        value = (args.get(field) or "").strip()
        if value:
            payload[field] = value
    return payload


def realm_test_mode_payload(test_flags) -> dict:
    """``setup_step`` realm with the manifest's test flags, or {} when there are none.

    The manifest says ``{"test_mode": true, "ii_bypass": true, ...}``; the realm
    keeps ``test_mode`` apart and the other switches as ``test_mode_<name>``.
    """
    if not isinstance(test_flags, dict) or not test_flags:
        return {}
    switches = {}
    for name, on in test_flags.items():
        if name == "test_mode":
            continue
        key = name if name.startswith("test_mode_") else f"test_mode_{name}"
        switches[key] = bool(on)
    return {"step": "realm", "test_mode": bool(test_flags.get("test_mode")), "test_flags": switches}


# A job keeps its manifest in a field of this many characters, and the realm's name in one of NAME_MAX.
MANIFEST_MAX = 8190
NAME_MAX = 128


def named_realm(manifest: dict) -> dict:
    """The manifest's ``realm`` block with the name the realm gets: ``realm.display_name``, ``realm.name``, or else
    the manifest's top-level ``name``."""
    realm_info = manifest.get("realm") if isinstance(manifest.get("realm"), dict) else {}
    named = dict(realm_info)
    if not (named.get("display_name") or named.get("name")):
        top = manifest.get("name")
        if isinstance(top, str) and top.strip():
            named["name"] = top.strip()
    return named


def registered_name(manifest: dict):
    """The name the realm gets and the registry lists it under (``named_realm``); not checked."""
    named = named_realm(manifest)
    return named.get("display_name") or named.get("name", "")


# What the installer reads of a manifest once the stand is built (the deploy task and registration), as text or as an
# object. Anything else there failed the job after its canisters existed, so it is refused before.
_TEXTS_READ_AFTER_BUILD = ("network", "realm_registry_canister_id", "marketplace_canister_id",
                           "file_registry_canister_id", "founder", "requesting_principal")
_OBJECTS_READ_AFTER_BUILD = {
    "infra": ("marketplace_canister_id", "file_registry_canister_id"),
    "federation": ("slug", "portal_url"),
    "branding": ("namespace", "file_registry_canister_id"),
}


def _shape_problem(manifest: dict) -> str:
    """Which field the installer reads after the build is neither absent nor of the kind it reads, or ""."""
    for field in _TEXTS_READ_AFTER_BUILD:
        if manifest.get(field) is not None and not isinstance(manifest[field], str):
            return f"{field} is not text"
    for block, texts in _OBJECTS_READ_AFTER_BUILD.items():
        value = manifest.get(block)
        if value is None:
            continue
        if not isinstance(value, dict):
            return f"{block} is not an object"
        for field in texts:
            if value.get(field) is not None and not isinstance(value[field], str):
                return f"{block}.{field} is not text"
    files = (manifest.get("branding") or {}).get("files")
    if files is not None and not (isinstance(files, dict) and all(isinstance(v, str) for v in files.values())):
        return "branding.files is not an object of texts"
    return ""


def problem_before_build(manifest: dict, manifest_json: str) -> str:
    """Why a deployment would fail once its stand is built, found before any canister exists, or "": a manifest
    longer than a job keeps, a field the installer reads after the build that is not text or an object as it reads
    it (``_shape_problem``), a founder that cannot found the realm (``founder_error``), a realm with no name or a name
    of more than NAME_MAX characters (the registry lists every realm by its name), or on Realms GOS texts that are
    not text (the realm refuses them when the installer names it)."""
    if len(manifest_json) > MANIFEST_MAX:
        return (f"the deployment's manifest is {len(manifest_json)} characters; a deployment keeps at most "
                f"{MANIFEST_MAX}: nothing was built")
    shape = _shape_problem(manifest) or founder_error(resolve_founder(manifest))
    if shape:
        return f"{shape}: nothing was built"
    name = registered_name(manifest)
    if not isinstance(name, str) or not name.strip():
        return ("the realm has no name (realm.display_name, realm.name, or the manifest's name): "
                "nothing was built")
    if len(name) > NAME_MAX:
        return f"the realm's name is {len(name)} characters; at most {NAME_MAX}: nothing was built"
    if not uses_realms_bootstrap(manifest):
        return ""
    identity = realm_identity_payload(named_realm(manifest))
    for field in ("manifesto", "welcome_message"):
        if not isinstance(identity[field], str):
            return f"realm.{field} is not text: nothing was built"
    return ""


def realm_identity_payload(realm_info: dict) -> dict:
    """``setup_step`` realm with the realm's name, manifesto and welcome message.

    The name is the installer's to set: the wizard never asks for it and the
    realm will not launch without one. ``open_registration`` is left to the
    codex when there is one, which decides its onboarding itself.
    """
    payload = {
        "step": "realm",
        "name": realm_info.get("display_name") or realm_info.get("name", ""),
        "manifesto": realm_info.get("manifesto", ""),
        "welcome_message": realm_info.get("welcome_message", ""),
    }
    if not realm_info.get("codex"):
        payload["open_registration"] = bool(realm_info.get("open_registration", False))
    return payload


def is_unlisted(realm_info: dict) -> bool:
    """Whether the creator asked for the realm to stay out of the directory and the globe (``realm.unlisted`` in the
    deploy manifest: the wizard's "Unlisted" box). Only ``true`` is; anything else is listed, the default."""
    return (realm_info or {}).get("unlisted") is True


def realm_unlisted_payload(realm_info: dict) -> dict:
    """``setup_step`` realm with ``unlisted``, or {} for a listed realm, which needs nothing. A step of its own, so
    that a release whose realm does not know the setting refuses only this step: the registry was told at registration
    (``registration_ids_json``) and keeps the realm out of the directory anyway."""
    return {"step": "realm", "unlisted": True} if is_unlisted(realm_info) else {}


# The platforms whose realms take the platform's own name for a network that is neither a production name nor that
# name; on any other platform (production, staging) they take ic.
OWN_NETWORK_PLATFORMS = ("demo", "test", "local")


def platform_network(network, platform: str):
    """The network a realm of an order no controller made records on ``platform`` (the installer's gos_environment):
    the order's, when it is a production name or the platform's own name; else the platform's own name on demo, test
    and local, and ic on any other platform. Without a platform, or for a network that is not text (refused before the
    build), the order's as it is."""
    if not platform or not isinstance(network, str):
        return network
    name = network.strip().lower()
    if name in PRODUCTION_NETWORKS or name == platform:
        return name
    return platform if platform in OWN_NETWORK_PLATFORMS else "ic"


def configured_over_manifest(manifest: dict, *, marketplace_id: str, registry_id: str, portal_url: str,
                             platform: str = "") -> None:
    """What the installer has configured wins over what an order no controller made names: the marketplace and the
    realm registry (at the top level, where it is written, and under ``infra``, where it is dropped), the portal of
    ``federation.portal_url``, and the network, which ``platform`` decides (``platform_network``). The manifest's
    value is kept only where nothing is configured."""
    if "network" in manifest:
        manifest["network"] = platform_network(manifest["network"], platform)
    infra = manifest.get("infra") if isinstance(manifest.get("infra"), dict) else {}
    for key, configured in (("marketplace_canister_id", marketplace_id), ("realm_registry_canister_id", registry_id)):
        if configured:
            manifest[key] = configured
            infra.pop(key, None)
    federation = manifest.get("federation")
    if portal_url and isinstance(federation, dict) and federation.get("portal_url"):
        slug = federation_slug(manifest)
        federation["portal_url"] = f"{portal_url}/r/{slug}" if slug else portal_url


def federation_slug(manifest: dict) -> str:
    """The slug the manifest's ``federation`` asks for, or "" when it names none as text."""
    federation = manifest.get("federation")
    slug = federation.get("slug") if isinstance(federation, dict) else None
    return slug.strip() if isinstance(slug, str) else ""


def registration_ids_json(frontend_id: str, backend_id: str, realm_info: dict) -> str:
    """``register_realm``'s last argument: the realm's frontend and backend, and ``unlisted`` when the creator asked for
    it, so the directory leaves the realm out from its registration on (a registry that does not know ``unlisted``
    reads the ids as before and lists it)."""
    ids = {"frontend_canister_id": frontend_id or "", "backend_canister_id": backend_id or ""}
    if is_unlisted(realm_info):
        ids["unlisted"] = True
    return json.dumps(ids)


def tokens_payload(nft_canister_id: str, shared_tokens: dict) -> dict:
    """``setup_step`` tokens with the environment's land-NFT canister and shared ledgers, or {}."""
    payload = {"step": "tokens"}
    if (nft_canister_id or "").strip():
        payload["nft_canister_id"] = nft_canister_id.strip()
    if isinstance(shared_tokens, dict) and shared_tokens:
        payload["shared_tokens_json"] = shared_tokens
    return payload if len(payload) > 1 else {}


# manifest.branding.files keys (the portal's upload) -> realm branding fields.
_BRANDING_FIELDS = {
    "/custom/logo.png": "logo_url",
    "/custom/background.png": "background_image_url",
}


def branding_payload(branding: dict, default_registry_id: str = "") -> dict:
    """``setup_step`` branding pointing at the images the user uploaded to the file registry, or {}.

    ``branding`` is ``{file_registry_canister_id, namespace, files}`` with
    ``files`` mapping ``/custom/logo.png`` / ``/custom/background.png`` to a
    path in ``namespace``; the registry serves each at
    ``https://<registry>.icp0.io/<namespace>/<path>``.
    """
    branding = branding or {}
    files = branding.get("files") or {}
    namespace = (branding.get("namespace") or "").strip().strip("/")
    registry = (branding.get("file_registry_canister_id") or default_registry_id or "").strip()
    if not (files and namespace and registry):
        return {}
    payload = {"step": "branding"}
    for asset_key, field in _BRANDING_FIELDS.items():
        path = str(files.get(asset_key) or "").strip().lstrip("/")
        if path:
            payload[field] = f"https://{registry}.icp0.io/{namespace}/{path}"
    return payload if len(payload) > 1 else {}


def package_install_call(kind: str, package_id: str, version: str, checksum: str = "") -> tuple[str, dict]:
    """The realm operation and arguments that install ``package_id`` at ``version`` from the file registry; with
    ``checksum`` (``sha256:<hex>``, the package digest a release's list names), the realm installs it only if the
    package has that digest."""
    op, key = PACKAGE_INSTALL_OPS[kind]
    return op, {key: package_id, "version": version, **({"checksum": checksum} if checksum else {})}


def gos_implementation(manifest: dict) -> str:
    gos = manifest.get("gos") or {}
    if isinstance(gos, dict):
        return (gos.get("implementation") or "").strip()
    return ""


def uses_realms_bootstrap(manifest: dict) -> bool:
    """Realms GOS post-install (setup_step / grant_frontend_access).

    Missing/blank implementation stays Realms so existing jobs keep working.
    """
    impl = gos_implementation(manifest)
    return impl in ("", "realms-gos")


def uses_monad_gos_bootstrap(manifest: dict) -> bool:
    return gos_implementation(manifest) == "monad-gos"


def enter_setup_args(manifest: dict, backend_id: str) -> dict:
    """Build args for the Monad GOS enter_setup deploy step."""
    return {
        "backend_canister_id": backend_id,
        "creator_principal": resolve_founder(manifest),
        "realm_registry_canister_id": _resolve_realm_registry_canister_id(manifest),
        "environment": (manifest.get("network") or "").strip(),
    }


def build_enter_setup_candid(creator: str, registry_id: str, environment: str) -> str:
    """Candid for Monad GOS ``enter_setup(principal, text, text)``. A ValueError for a creator that is not a principal
    in its text form, which is written into the Candid text as it is."""
    if not is_canonical_principal(creator):
        raise ValueError("the creator is not a principal in its text form")

    def _text(value: str) -> str:
        return '"' + str(value).replace("\\", "\\\\").replace('"', '\\"') + '"'

    return f'(principal "{creator}", {_text(registry_id)}, {_text(environment)})'


def needs_enter_setup_step(manifest: dict, backend_id: str = "") -> bool:
    """True when the deploy includes a backend (or will deploy both canisters)."""
    backend = (backend_id or manifest.get("target_canister_id") or "").strip()
    if backend:
        return True
    deploy_scope = (manifest.get("deploy_scope") or "both").strip()
    return deploy_scope == "both"


def setup_entry_kind(manifest: dict) -> str:
    """The first bootstrap step: ``setup_install`` on Realms GOS, ``enter_setup`` on Monad GOS."""
    return "setup_install" if uses_realms_bootstrap(manifest) else "enter_setup"


def deploy_step_kinds(manifest: dict) -> list[str]:
    """Return ordered deploy step kinds matching ``_build_steps``."""
    kinds = []
    frontend_id = manifest.get("frontend_canister_id", "")
    backend_id = manifest.get("target_canister_id", "")
    if needs_enter_setup_step(manifest, backend_id):
        kinds.append(setup_entry_kind(manifest))
        if uses_realms_bootstrap(manifest):
            kinds.append("founder_admin")
    if uses_realms_bootstrap(manifest) and frontend_id and backend_id:
        kinds.extend(["setup_infrastructure", "grant_frontend_access"])

    for ext in manifest.get("extensions") or []:
        ext_id = ext.get("id") if isinstance(ext, dict) else None
        if ext_id:
            kinds.append("extension")

    for cdx in manifest.get("codices") or []:
        cdx_id = cdx.get("id") if isinstance(cdx, dict) else None
        if cdx_id:
            kinds.append("codex")

    return kinds


def resolve_legacy_install_lists(realm_info: dict) -> tuple[list, list]:
    """Resolve extension and codex install lists from a legacy manifest."""
    ext_list = []
    for ext in realm_info.get("extensions") or []:
        if isinstance(ext, str):
            ext_list.append({"id": ext})
        elif isinstance(ext, dict):
            ext_list.append(ext)

    codex_list = []
    codex = realm_info.get("codex")
    if codex and isinstance(codex, dict):
        pkg = codex.get("package")
        if isinstance(pkg, str):
            codex_list.append({"id": pkg, "version": codex.get("version")})
        elif isinstance(pkg, dict):
            codex_list.append({"id": pkg.get("name", ""), "version": pkg.get("version")})

    return ext_list, codex_list
