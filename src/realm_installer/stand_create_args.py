"""Pure helpers for Casals stand_create JSON arguments (no IC/basilisk imports)."""

import hashlib


def casals_placement_from_cfg(casals_cfg: dict) -> tuple[str, str]:
    subnet = (casals_cfg.get("subnet") or "").strip()
    subnet_type = (casals_cfg.get("subnet_type") or "").strip()
    return subnet, subnet_type


# The random part of a job id, in hex digits: 128 bits from the management canister's raw_rand.
JOB_SECRET_HEX = 32


def new_job_id(*, timestamp: str, realm_name: str, requester: str, secret: bytes) -> str:
    """``job_<timestamp>_<suffix>_<secret>``.

    Whoever holds a job id may follow the job (get_deployment_job_status, get_deploy_task_status), so the id ends in
    128 random bits that cannot be guessed. The suffix covers the requester and the realm name; with the timestamp it
    names the job in public (``public_job_label``): its stand and its log lines.
    """
    if len(secret) * 2 < JOB_SECRET_HEX:
        raise ValueError("a job id needs 128 random bits")
    suffix = hashlib.sha256(f"{requester}|{realm_name}".encode()).hexdigest()[:4]
    return f"job_{timestamp}_{suffix}_{secret.hex()[:JOB_SECRET_HEX]}"


def public_job_label(name: str) -> str:
    """A job id, or a deploy task id made from one, without its random part: what stands and log lines show.

    Ids made before the random part existed have none and come back unchanged.
    """
    head, sep, tail = (name or "").rpartition("_")
    if sep and len(tail) == JOB_SECRET_HEX and all(c in "0123456789abcdef" for c in tail):
        return head
    return name or ""


def stand_for_new_job(*, requested: str, realm_slug: str, job_id: str, enqueuer_is_controller: bool) -> str:
    """The stand a new job provisions into.

    Casals' ``stand_create`` hands back an existing stand whoever owns it, so a
    stand name taken from a user's manifest could land on another requester's
    canisters. Only a controller may name its stand; everyone else gets one that
    no other job can share.
    """
    requested = (requested or "").strip()
    if enqueuer_is_controller and requested:
        return requested
    return f"{realm_slug}-{public_job_label(job_id).split('_', 1)[-1].replace('_', '-')}"


def build_stand_create_args(
    section: str,
    stand: str,
    description: str,
    subnet: str = "",
    subnet_type: str = "",
) -> dict:
    args = {"section": section, "name": stand, "description": description}
    if subnet:
        args["subnet"] = subnet
    elif subnet_type:
        args["subnet"] = f"type:{subnet_type}"
    return args
