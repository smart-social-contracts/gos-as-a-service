"""Caller checks for the installer's job endpoints."""

from stand_create_args import public_job_label


def can_view_deployment_manifest(*, caller: str, owner: str, is_controller: bool) -> bool:
    if is_controller:
        return True
    return (owner or "") == (caller or "")


def can_follow_job(*, job_id: str, caller: str, owner: str, is_controller: bool) -> bool:
    """Whoever holds a job id may follow the job (its status and its deploy task), as the id ends in a random part no
    one can guess. An id made before it had one is no secret: only the job's owner or a controller follow that job."""
    if public_job_label(job_id) != (job_id or ""):
        return True
    return can_view_deployment_manifest(caller=caller, owner=owner, is_controller=is_controller)


def is_registry_or_controller(*, caller: str, registry_principal: str, is_controller: bool) -> bool:
    """Only the configured registry (which checked the invitation and held the credits) may file or cancel jobs."""
    if is_controller:
        return True
    return bool(registry_principal) and caller == registry_principal


def can_report_on_job(*, caller: str, casals_principal: str, is_controller: bool) -> bool:
    """Only Casals drives a job's progress; the job's owner must not name its own canisters."""
    if is_controller:
        return True
    return bool(casals_principal) and caller == casals_principal


def _job_canisters(job) -> set:
    return {cid for cid in (job.backend_canister_id, job.frontend_canister_id) if cid}


def canisters_of_requester(jobs, requester: str) -> set:
    """Canisters of the jobs ``requester`` filed, plus those of the job that deployed ``requester``.

    The second part is a realm backend upgrading itself: the registry files that
    job as the backend, so its frontend is vouched for by the job that created both.
    """
    own = set()
    for job in jobs:
        if (job.caller_principal or "") == requester or (job.backend_canister_id or "") == requester:
            own |= _job_canisters(job)
    own.add(requester)
    return own


def canisters_of_other_requesters(jobs, requester: str) -> set:
    held = set()
    for job in jobs:
        if (job.caller_principal or "") != requester:
            held |= _job_canisters(job)
    return held


def names_only_own_canisters(*, named_ids: dict, own_canister_ids: set) -> bool:
    """A manifest may name canisters only to upgrade a realm its requester deployed.

    Registration writes to the realm named by ``canister_ids.backend`` (name,
    frontend, slug), so a new deployment must never point at someone else's.
    """
    named = {(cid or "").strip() for cid in (named_ids or {}).values()}
    named.discard("")
    return named <= own_canister_ids
