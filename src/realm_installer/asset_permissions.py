"""Commit-permission handling for a realm's frontend asset canister.

The realm backend needs ``Commit`` on its own asset canister to write
deployment-specific assets (branding under ``/custom/``, extension frontends
under ``/ext/``). Granting it requires ``ManagePermissions`` on that canister,
which the installer deliberately does not hold: on the Casals path the asset
canister is created and controlled by the platform provisioner (Casals) and
the governance multisig, and Casals grants ``Commit`` to the paired backend of
the stand every time it provisions the frontend bundle.

So the installer's job is to *verify* the grant, not to assume it can make it.
When it cannot verify and cannot grant, that is a real hole in the platform
topology and must be reported as such — never quietly marked done, and never
"fixed" by re-running the deployment.
"""

from principal_text import is_canonical_principal

COMMIT = "Commit"

# Rejections that mean "you are not allowed to change permissions here", as
# opposed to a transient transport failure worth re-driving.
_DENIED_MARKERS = (
    "managepermissions",
    "is not a controller",
    "not a controller",
    "unauthorized",
    "not authorized",
    "caller does not have",
)


def list_permitted_candid(permission: str = COMMIT) -> str:
    """Candid arg for the asset canister's ``list_permitted``."""
    perm = (permission or COMMIT).strip() or COMMIT
    return "(record { permission = variant { " + perm + " } })"


def grant_permission_candid(to_principal: str, permission: str = COMMIT) -> str:
    """Candid arg for the asset canister's ``grant_permission``. A ValueError for a principal that is not in its text
    form, which is written into the Candid text as it is."""
    perm = (permission or COMMIT).strip() or COMMIT
    principal = (to_principal or "").strip()
    if not is_canonical_principal(principal):
        raise ValueError("the principal to grant to is not in its text form")
    return (
        '(record { to_principal = principal "' + principal + '"; '
        "permission = variant { " + perm + " } })"
    )


def principal_in_candid_vec(decoded: str, principal: str) -> bool:
    """True when a decoded ``vec principal`` response contains ``principal``."""
    text = decoded if isinstance(decoded, str) else ""
    target = (principal or "").strip()
    if not text or not target:
        return False
    return f'principal "{target}"' in text or f"principal \\\"{target}\\\"" in text


def is_permission_denied(error_text: str) -> bool:
    """True when a ``grant_permission`` rejection is an authorization refusal."""
    low = (error_text or "").strip().lower()
    if not low:
        return False
    return any(marker in low for marker in _DENIED_MARKERS)


def missing_commit_grant_error(backend_id: str, frontend_id: str, denial: str = "") -> str:
    """Precise, actionable error for an unresolvable missing Commit grant."""
    msg = (
        f"realm backend {backend_id} does not hold Commit on frontend asset canister "
        f"{frontend_id}, and the installer cannot grant it: it holds no "
        "ManagePermissions there (by design — the asset canister is controlled by "
        "the platform provisioner and the governance multisig). Casals must grant "
        "Commit to the paired stand backend when it provisions the frontend, or "
        "grant the installer ManagePermissions at create time. Retrying this "
        "deployment cannot change the outcome."
    )
    detail = (denial or "").strip()
    if detail:
        msg += f" Rejection: {detail}"
    return msg


def grant_frontend_access_outcome(
    *,
    permitted_before: bool,
    grant_error: str = "",
    permitted_after: bool = False,
    backend_id: str = "",
    frontend_id: str = "",
) -> tuple:
    """Decide the outcome of the ``grant_frontend_access`` step.

    Returns ``(status, note, error)`` where ``status`` is ``"completed"`` or
    ``"failed"``, ``note`` records who actually granted the permission, and
    ``error`` is the message for a failed step.
    """
    if permitted_before:
        return "completed", "already granted by the platform provisioner", ""

    denial = (grant_error or "").strip()
    if not denial:
        return "completed", "granted by the installer", ""

    if permitted_after:
        return "completed", "already granted by the platform provisioner", ""

    if is_permission_denied(denial):
        return "failed", "", missing_commit_grant_error(backend_id, frontend_id, denial)

    return "failed", "", f"grant_permission failed: {denial}"


# The folders a realm writes on its own frontend at runtime: extension bundles under ``/ext/``, its branding images
# under ``/custom/``. A website deploy (Casals) replaces every file the new bundle does not hold; the realm's asset
# canister (ic-frontend) keeps what is under a pinned prefix. The realm holds Commit there and pins them itself
# (its ``frontend_pin`` operation); the installer asks it to, then reads the frontend's list to check.
PINNED_PREFIXES = ("/ext/", "/custom/")


def pinned_prefixes(decoded: str) -> list:
    """The prefixes in a decoded ``list_pinned_directories`` reply, e.g. ``(vec { "/ext/"; "/custom/" })``."""
    out, rest = [], decoded if isinstance(decoded, str) else ""
    while '"' in rest:
        _, _, rest = rest.partition('"')
        text, _, rest = rest.partition('"')
        out.append(text)
    return out


def pin_folders_outcome(pin_error: str, listed: list) -> tuple:
    """What the installer records after asking the realm to pin its folders: ``(pinned, warning)``.

    ``pinned`` is True when the frontend lists every one of ``PINNED_PREFIXES``, whatever the realm answered (a realm
    pinned by another route is as safe). Otherwise ``warning`` says why: a realm release without ``frontend_pin``, a
    frontend that cannot pin, or one that did not keep them. The realm works either way, so this never fails the
    deployment; a website deploy before the folders are pinned would delete its extensions' screens.
    """
    missing = [p for p in PINNED_PREFIXES if p not in (listed or [])]
    if not missing:
        return True, ""
    err = (pin_error or "").strip()
    if "frontend_pin" in err and ("no operation" in err.lower() or "unknown" in err.lower()):
        why = "this realm release has no frontend_pin operation"
    elif err:
        why = f"the realm could not pin them: {err[:300]}"
    else:
        why = "the realm answered, but the frontend does not list them"
    return False, (f"{', '.join(missing)} not pinned on the realm's frontend ({why}): a website deploy would "
                   "delete the files the realm wrote there; pin them before one")
