"""realm_installer — realm deployment orchestrator and on-chain verifier.

Manages deployment queue, WASM verification, extension/codex installation,
and realm registration. The off-chain realms-deployer polls for pending jobs,
deploys, and reports back.
"""

# Only "shell", which answers controllers alone: the stored rows are read through the canister's own methods,
# which check the caller.
__basilisk_features__ = ["shell"]

import base64
import json
import traceback
from typing import Tuple

from cycles_preflight import (
    FILE_REGISTRY_CANISTER_NAME,
    check_cycles_preflight,
    estimate_conductor_cycles_required,
    parse_cycles_report,
    resolve_file_registry_id,
)
from provision_kick import (
    PROVISION_HEARTBEAT_INTERVAL_S,
    JobNotProvisioning,
    ProvisionSkipped,
    claim_provision_lock,
    clear_provision_lock,
    provision_kick_runner,
    provision_lock_is_fresh,
    provisioning_job_ids_for_heartbeat,
    HEARTBEAT_RETRY_STATUSES,
    schedule_provision_kick as _schedule_provision_kick_impl,
    should_kick_provision_on_enqueue,
)
from asset_permissions import (
    grant_frontend_access_outcome,
    grant_permission_candid,
    list_permitted_candid,
    pin_folders_outcome,
    pinned_prefixes,
    principal_in_candid_vec,
)
from deploy_resume import (
    best_owned_task,
    bootstrap_already_started,
    completed_step_signatures,
    deploy_task_id,
    describe_resume,
    coerce_realm_json,
    realm_json_response_failed,
    extensions_stall_reason,
    failed_bootstrap_step_kinds,
    failed_listed_installs,
    plan_resume,
    step_already_satisfied,
    steps_satisfied_by_prior_task,
    task_belongs_to_job,
    task_owner_job,
)
from claim_args import build_claim_slug_args
from stand_create_args import (
    build_stand_create_args, casals_placement_from_cfg, new_job_id, public_job_label, stand_for_new_job,
)
from stand_readiness import (
    stand_baton_id,
    stand_build_gate,
    stand_declared,
    stand_of_canister,
    stand_readiness,
    stand_required_members,
)
from manifest_access import (
    is_registry_or_controller,
    can_follow_job,
    can_report_on_job,
    can_view_deployment_manifest,
    names_only_own_canisters,
    canisters_of_requester,
    canisters_of_other_requesters,
)
from bootstrap import (
    branding_payload,
    configured_over_manifest,
    federation_slug,
    named_realm,
    registered_name,
    problem_before_build,
    build_enter_setup_candid,
    enter_setup_args,
    founder_admin_args,
    founder_admin_payload,
    founder_error,
    manifest_has_codex_block,
    needs_enter_setup_step,
    package_install_call,
    realm_identity_payload,
    realm_unlisted_payload,
    registration_ids_json,
    realm_reply,
    resolve_legacy_install_lists,
    setup_entry_kind,
    setup_infrastructure_args,
    setup_infrastructure_payload,
    CASALS_FIELDS,
    setup_install_args,
    setup_install_payload,
    step_args_for_log,
    realm_test_mode_payload,
    tokens_payload,
    uses_realms_bootstrap,
    _resolve_file_registry_canister_id,
    _resolve_marketplace_canister_id,
)
from version_http import version_http_response
import packages_lock
import reply_json
from installer_config import (
    configured_gos_environment,
    configured_subnet_types,
    InstallerConfig,
    apply_installer_config,
    configured_cycle_threshold_cycles,
    configured_file_registry_id,
    configured_marketplace_id,
    configured_nft_canister_id,
    configured_shared_tokens,
    get_config,
    installer_config_payload,
    require_casals_for_destroy,
)

from basilisk import (
    Async, CallResult, Duration, Opt, Principal, Record, Service,
    StableBTreeMap, Variant, Vec, blob, ic, init, int8, nat, nat16,
    nat32, nat64, post_upgrade, query, service_query, service_update,
    text, update,
)
from basilisk.canisters.management import management_canister
from ic_python_db import (
    Database, Entity, Integer, ManyToOne, OneToMany, String, TimestampedMixin,
)
from ic_python_logging import get_canister_logs as _get_canister_logs, get_logger as _get_logger

_log = _get_logger("realm_installer")

# ── Storage ────────────────────────────────────────────────────────────

_db_storage = StableBTreeMap[str, str](memory_id=1, max_key_size=200, max_value_size=10000)
try:
    Database.init(db_storage=_db_storage, audit_enabled=False)
except RuntimeError:
    pass

# ── Inter-canister services ────────────────────────────────────────────

class RealmTargetService(Service):
    """A Realms GOS backend: every operation by name, with JSON text arguments and reply.

    ``read`` for the operations flagged read, ``run`` for the others.
    """
    _arg_types = {"run": "text", "read": "text"}
    @service_update
    def run(self, name: text, args: text) -> text: ...
    @service_query
    def read(self, name: text, args: text) -> text: ...

class RealmRegistryService(Service):
    @service_update
    def register_realm(self, name: text, url: text, logo: text, backend_url: text, canister_ids_json: text) -> text: ...
    @service_update
    def remove_realm(self, realm_id: text) -> text: ...
    @service_update
    def deployment_failed(self, job_id: text, reason: text, caller_principal: text) -> text: ...
    @service_update
    def deployment_succeeded(self, job_id: text, caller_principal: text) -> text: ...
    @service_update
    def deployment_retried(self, job_id: text, caller_principal: text) -> text: ...

class FileRegistryService(Service):
    @service_query
    def get_extension_manifest(self, args: text) -> text: ...
    @service_query
    def get_file_chunk_icc(self, namespace: text, path: text, offset: text, length: text) -> text: ...

class CasalsService(Service):
    """The Casals conductor: JSON text in, JSON text out ({"ok": true, ...} | {"ok": false, "error": …}).
    The installer only declares a stand (`stand_create`) and waits for the
    conductor to build it from the section's template (`orchestra_get`)."""
    @service_query
    def orchestra_get(self, args: text) -> text: ...
    @service_query
    def cycles_get(self, args: text) -> text: ...
    @service_query
    def subnet_list(self, args: text) -> text: ...
    @service_update
    def stand_create(self, args: text) -> text: ...
    @service_update
    def stand_destroy(self, args: text) -> text: ...

# ── Entities ───────────────────────────────────────────────────────────

class DeployTask(Entity, TimestampedMixin):
    __alias__ = "name"
    name = String(max_length=64)
    status = String(max_length=32, default="queued")
    started_at = Integer(default=0)
    completed_at = Integer(default=0)
    target_canister_id = String(max_length=64)
    registry_canister_id = String(max_length=64)
    manifest_json = String(max_length=8192)
    error = String(max_length=2000)
    steps = OneToMany("DeployStep", "task")

class DeployStep(Entity, TimestampedMixin):
    task = ManyToOne("DeployTask", "steps")
    idx = Integer(default=0)
    kind = String(max_length=32)
    label = String(max_length=200)
    args_json = String(max_length=2000)
    status = String(max_length=32, default="pending")
    started_at = Integer(default=0)
    completed_at = Integer(default=0)
    result_json = String(max_length=2000)
    error = String(max_length=2000)

_JOB_TERMINAL_STATUSES = ("completed", "failed", "failed_verification", "cancelled")
NOT_CHECKED = 2  # a wasm whose module hash was not compared (DeploymentJob.wasm_verified)
# Failed terminal jobs the owner may remove from their dashboard.
_JOB_DELETABLE_STATUSES = ("failed", "failed_verification", "cancelled")
# Jobs reserved for on-chain Casals provisioning — invisible to the off-chain worker.
_CASALS_RESERVED_STATUSES = ("provisioning",)

class DeploymentJob(Entity, TimestampedMixin):
    __alias__ = "name"
    name = String(max_length=64)
    # Indexed so the heartbeat can ask for the few jobs in flight instead of loading every job ever run.
    status = String(max_length=32, default="pending", indexed=True)
    realm_name = String(max_length=128, default="")
    caller_principal = String(max_length=64)
    manifest_json = String(max_length=8192)
    network = String(max_length=32)
    backend_canister_id = String(max_length=64)
    frontend_canister_id = String(max_length=64)
    expected_wasm_hash = String(max_length=128)
    expected_assets_hash = String(max_length=128)
    expected_frontend_wasm_hash = String(max_length=128)
    actual_wasm_hash = String(max_length=128)
    actual_assets_hash = String(max_length=128)
    actual_frontend_wasm_hash = String(max_length=128)
    # wasm_verified / frontend_wasm_verified: 1 when the module hash was compared and is the expected one, -1 when it
    # is not, NOT_CHECKED when no hash was compared (the installer is no controller of a Casals stand's canisters, so
    # it cannot read their module hash), 0 until then.
    wasm_verified = Integer(default=0)
    assets_verified = Integer(default=0)
    frontend_wasm_verified = Integer(default=0)
    ext_deploy_task_id = String(max_length=64)
    expected_step_count = Integer(default=0)
    registry_canister_id = String(max_length=64)
    offchain_deployer_principal = String(max_length=64)
    settlement_notified = Integer(default=0)
    # Settlements the registry did not accept; reset by retry_deployment.
    settlement_attempts = Integer(default=0)
    # 1 from the moment a settlement of the job's current run is armed until the registry accepts it or the installer
    # gives up on it (_settlement_pending).
    settlement_due = Integer(default=0)
    # 1 when the job failed and the realm it built had launched by the first try to settle that: its credits are kept.
    realm_launched = Integer(default=0)
    # How many times the job was retried. A settlement belongs to the run it was armed for, and never touches a later one.
    retries = Integer(default=0)
    # 1 when a controller enqueued the job: no credits are held for it, so it is never settled with the registry.
    enqueued_by_controller = Integer(default=0)
    # Whose stand this is, for a job of an ordinary requester: "pending" until its own stand_create answers that it
    # created the stand, then "created". Only then are the stand's canisters recorded as the job's. "" for a job a
    # controller enqueued, which may name a stand that exists, and for jobs stored before this was kept.
    stand_claim = String(max_length=16, default="")
    snapshot_id = String(max_length=200, default="")
    snapshot_taken = Integer(default=0)
    skip_snapshot = Integer(default=0)
    provision_active_at = Integer(default=0)
    # When the stand-ready re-check this job has armed is due; the heartbeat leaves the job to it until then.
    provision_recheck_at = Integer(default=0)
    error = String(max_length=2000)
    created_at = Integer(default=0)
    completed_at = Integer(default=0)


class DeletedJob(Entity):
    """A job its owner deleted, by its public label: when it failed, for the limit on failed jobs a day (deleting a
    job does not give its turn back), and its stand, which nothing removes, for an operator (``list_abandoned_stands``).
    """
    __alias__ = "name"
    name = String(max_length=64)
    requester = String(max_length=64, default="")
    status = String(max_length=32, default="")
    stand = String(max_length=128, default="")
    backend_canister_id = String(max_length=64, default="")
    failed_at = Integer(default=0)
    deleted_at = Integer(default=0)


class DeploymentJobRef(Entity):
    """Lightweight index for listing jobs without scanning full manifests."""
    __alias__ = "name"
    name = String(max_length=64)
    caller_principal = String(max_length=64)
    created_at = Integer(default=0)

def _config() -> InstallerConfig:
    return get_config()

# ── Candid types ───────────────────────────────────────────────────────

class _CA:
    def __getattr__(self, n):
        if n.startswith("_"): raise AttributeError(n)
        try: return self[n]
        except KeyError: raise AttributeError(n) from None

class InstallerError(Record, _CA):
    message: text
    traceback: text

class DeploymentJobView(Record, _CA):
    job_id: text
    status: text
    realm_name: text
    caller_principal: text
    network: text
    backend_canister_id: text
    frontend_canister_id: text
    expected_wasm_hash: text
    actual_wasm_hash: text
    wasm_verified: int8
    assets_verified: int8
    frontend_wasm_verified: int8
    ext_deploy_task_id: text
    expected_step_count: nat32
    registry_canister_id: text
    error: text
    created_at: nat64
    completed_at: nat64

class DeployStepView(Record, _CA):
    idx: nat32
    kind: text
    label: text
    status: text
    error: text

class DeployTaskView(Record, _CA):
    task_id: text
    status: text
    steps: Vec[DeployStepView]
    completed_count: nat32
    total_count: nat32

class ResultDeployTaskStatus(Variant, total=False):
    Ok: DeployTaskView
    Err: InstallerError

class PendingJobEntry(Record, _CA):
    job: DeploymentJobView
    manifest: text

class PendingJobsOk(Record, _CA):
    jobs: Vec[PendingJobEntry]
    count: nat32

class ResultPendingJobs(Variant, total=False):
    Ok: PendingJobsOk
    Err: InstallerError

class JobsListOk(Record, _CA):
    jobs: Vec[DeploymentJobView]
    count: nat32

class ResultJobsList(Variant, total=False):
    Ok: JobsListOk
    Err: InstallerError

class EnqueueOk(Record, _CA):
    job_id: text
    status: text
    realm_name: text
    network: text

class ResultEnqueue(Variant, total=False):
    Ok: EnqueueOk
    Err: InstallerError

class ResultJobIdStatus(Variant, total=False):
    Ok: DeploymentJobView
    Err: InstallerError

class ResultJobManifest(Variant, total=False):
    Ok: text
    Err: InstallerError

class JobStatusAck(Record, _CA):
    job_id: text
    prev_status: text
    status: text
    noop: bool

class ResultJobCancel(Variant, total=False):
    Ok: JobStatusAck
    Err: InstallerError

class ResultReportFailure(Variant, total=False):
    Ok: JobStatusAck
    Err: InstallerError

class ReportReadyOk(Record, _CA):
    job_id: text
    status: text
    wasm_verified: bool
    actual_wasm_hash: text
    extensions_started: bool
    expected_wasm_hash: text
    failed_verification: bool

class ResultReportReady(Variant, total=False):
    Ok: ReportReadyOk
    Err: InstallerError

class ReportFrontendOk(Record, _CA):
    job_id: text
    status: text
    actual_assets_hash: text
    assets_verified: int8
    actual_frontend_wasm_hash: text
    frontend_wasm_verified: bool
    failed_verification: bool

class ResultReportFrontend(Variant, total=False):
    Ok: ReportFrontendOk
    Err: InstallerError

class PublicLogEntry(Record, _CA):
    timestamp: nat
    level: text
    logger_name: text
    message: text
    id: nat

class HealthView(Record, _CA):
    ok: bool
    canister: text

class StatusRecord(Record, _CA):
    version: text
    commit: text
    commit_datetime: text
    status: text

class GetStatusResult(Variant, total=False):
    Ok: StatusRecord
    Err: text

# HTTP interface types (GET /version — gos-as-a-service#39)
Header = Tuple[str, str]

class HttpRequest(Record, _CA):
    method: text
    url: text
    headers: Vec["Header"]
    body: blob

class HttpResponseIncoming(Record, _CA):
    status_code: nat16
    headers: Vec["Header"]
    body: blob
    streaming_strategy: Opt[text]
    upgrade: Opt[bool]

class TakeSnapshotOk(Record, _CA):
    job_id: text
    snapshot_id: text
    skipped: bool

class ResultTakeSnapshot(Variant, total=False):
    Ok: TakeSnapshotOk
    Err: InstallerError

class ProvisionOk(Record, _CA):
    job_id: text
    status: text
    stand: text
    backend_canister_id: text
    frontend_canister_id: text

class ResultProvision(Variant, total=False):
    Ok: ProvisionOk
    Err: InstallerError

class CasalsConfigView(Record, _CA):
    provision_via_casals: bool
    casals_canister_id: text
    casals_section: text
    registry_principal: text

class ResultCasalsConfig(Variant, total=False):
    Ok: CasalsConfigView
    Err: InstallerError

# ── Helpers ────────────────────────────────────────────────────────────

def jlog(job_id: str):
    """The log of a job or its deploy task, named without the id's random part: logs are not where ids are handed out."""
    return _get_logger(public_job_label(job_id))


def now_s() -> int:
    return int(round(ic.time() / 1e9))


def ie(message: str, tb: str = ""):
    return InstallerError(message=message, traceback=tb or "")


def unwrap_call_result(result):
    if result is None:
        return None
    if isinstance(result, (str, bytes)):
        return result
    if isinstance(result, dict):
        if "Err" in result and result["Err"] is not None:
            raise RuntimeError(f"inter-canister Err: {result['Err']}")
        if "Ok" in result:
            return result["Ok"]
        return result
    if hasattr(result, "Err") and getattr(result, "Err", None):
        raise RuntimeError(f"inter-canister Err: {result.Err}")
    if hasattr(result, "Ok"):
        return result.Ok
    return result


def _realm_call(backend_id: str, name: str, args: dict, query: bool = False):
    """Generator: run operation ``name`` on a Realms GOS backend; returns ``(reply, error)``.

    ``error`` is "" only when the realm did it. A rejected inter-canister call
    raises, so the step runner sees the rejection code and can retry.
    """
    target = RealmTargetService(Principal.from_str(backend_id))
    method = target.read if query else target.run
    result: CallResult = yield method(name, json.dumps(args))
    return realm_reply(unwrap_call_result(result))


def _realm_setup_step_logged(job_id_val: str, backend_id: str, payload: dict, what: str):
    """Generator: one ``setup_step`` whose failure is logged, not fatal. Returns True when it ran."""
    try:
        _reply, error = yield from _realm_call(backend_id, "setup_step", payload)
    except Exception as e:
        error = str(e)
    if error:
        jlog(job_id_val).error(f"setup_step {payload.get('step')} ({what}) failed: {error[:300]}")
        return False
    jlog(job_id_val).info(f"setup_step {payload.get('step')}: {what}")
    return True


def _set_job_status(job, status: str) -> bool:
    """Move ``job`` to ``status``, unless it already reads a terminal one. True when it moved.

    A client stops polling at ``failed``/``completed``/``cancelled``, so a
    terminal status never changes afterwards. Provisioning, the deploy task and
    registration each run as async passes that began before the job ended; a late
    write from one of them used to turn a ``failed`` job into ``registering`` and
    then ``completed``. ``retry_deployment`` is the one door back, and it is an
    explicit act that writes its own status.
    """
    current = job.status or "pending"
    if current in _JOB_TERMINAL_STATUSES:
        jlog(job.name).warning(f"job is already {current}; not moving it to {status}")
        return False
    job.status = status
    return True


# A settlement the registry refuses or never answers is retried this many times,
# 60 s apart and doubling, then reported and left (about 15 minutes in all).
_SETTLEMENT_MAX_ATTEMPTS = 5
_SETTLEMENT_RETRY_BASE_S = 60


def _registry_accepted(call_result) -> None:
    """Raise unless the registry answered ``{"success": true}`` to a settlement call.

    The registry reports a refusal ("Hold already released", "Insufficient
    credits") as a successful call whose JSON says ``success: false``, so a call
    that returned is not a call that settled.
    """
    reply = reply_json.loads(unwrap_call_result(call_result) or "{}")
    if not (isinstance(reply, dict) and reply.get("success")):
        raise RuntimeError(str((reply or {}).get("error") or "the registry refused"))


def _settlement_pending(job) -> bool:
    """True from the moment a settlement of the job's current run is armed until the registry has accepted it or the
    installer has given up on it. A job stored before ``settlement_due`` was kept counts while it is retried."""
    if int(job.settlement_notified or 0):
        return False
    attempts = int(job.settlement_attempts or 0)
    return bool(int(job.settlement_due or 0)) or 0 < attempts < _SETTLEMENT_MAX_ATTEMPTS


def _settles(job, success: bool, run: int) -> bool:
    """Whether a settlement armed for ``run`` still settles ``job``: the job is on that run, and in the status it
    settles (completed for a success; failed, failed_verification or cancelled for a failure)."""
    statuses = ("completed",) if success else _JOB_DELETABLE_STATUSES
    return int(job.retries or 0) == run and (job.status or "") in statuses


def _built_a_launched_realm(job):
    """Generator: whether the realm on the stand this job built says it has launched. A lost read is tried again."""
    if (job.stand_claim or "") != "created" or not job.backend_canister_id:
        return False
    for _ in range(3):
        try:
            reply, error = yield from _realm_call(job.backend_canister_id, "status", {}, query=True)
            launched = not error and (reply.get("status") or "setup") != "setup"
            jlog(job.name).info(f"the job failed and its realm {'has' if launched else 'has not'} launched")
            return launched
        except Exception as e:
            jlog(job.name).warning(f"could not read whether the realm has launched: {e}")
    return False


def schedule_registry_settlement(job_id: str, success: bool, reason: str = "", delay_s: int = 0, run=None):
    """Settle ``job_id``'s credits with the registry: its current run's settlement, pending from now until the registry
    accepts it, or with ``run`` a retry of one armed before. Once the job has moved to another run or out of the
    status it settles, the settlement is dropped and changes nothing. A failed job whose realm has launched by the
    first try is settled as a success: the realm is in use, so its credits are captured."""
    if run is None:
        job = DeploymentJob["name", job_id]
        if job is None:
            return
        run = int(job.retries or 0)
        if not int(job.settlement_notified or 0):
            job.settlement_due = 1

    def _cb():
        try:
            job = DeploymentJob["name", job_id]
            if job is None or not _settles(job, success, run):
                return
            if int(job.settlement_notified or 0) == 1:
                job.settlement_due = 0
                return
            if int(job.enqueued_by_controller or 0):
                job.settlement_notified, job.settlement_due = 1, 0  # a controller enqueued it: no credits are held
                jlog(job_id).info("no settlement: a controller enqueued this job, so no credits are held for it")
                return
            reg_id = (job.registry_canister_id or "").strip()
            if not reg_id:
                job.settlement_due = 0  # no registry holds its credits
                return
            caller = (job.caller_principal or "").strip()
            registry = RealmRegistryService(Principal.from_str(reg_id))
            if not (success or int(job.settlement_attempts or 0) or int(job.realm_launched or 0)):
                job.realm_launched = int((yield from _built_a_launched_realm(job)))
            if success or int(job.realm_launched or 0):
                result = yield registry.deployment_succeeded(job_id, caller)
            else:
                msg = (reason or job.error or "deployment failed")[:1900]
                result = yield registry.deployment_failed(job_id, msg, caller)
            _registry_accepted(result)
            jlog(job_id).info(f"settlement {'success' if success else 'failure'} callback done")
            job = DeploymentJob["name", job_id]
            if job and _settles(job, success, run):
                job.settlement_notified, job.settlement_due = 1, 0
                if success and int(job.snapshot_taken or 0) == 1 and (job.snapshot_id or "").strip():
                    _schedule_snapshot_delete(job_id)
        except Exception as e:
            _settlement_not_accepted(job_id, success, reason, e, run)

    ic.set_timer(Duration(int(delay_s)), _cb)


def _settlement_not_accepted(job_id: str, success: bool, reason: str, error: Exception, run: int) -> None:
    """Count a settlement of ``run`` the registry did not accept, and try again or give up."""
    try:
        job = DeploymentJob["name", job_id]
        if job is None or not _settles(job, success, run):
            return
        attempts = int(job.settlement_attempts or 0) + 1
        job.settlement_attempts = attempts
        if attempts >= _SETTLEMENT_MAX_ATTEMPTS:
            # No longer pending: the owner or a controller may retry the job, and the registry decides what it holds.
            job.settlement_due = 0
            jlog(job_id).error(f"settlement not accepted after {attempts} attempts; giving up: {error}")
            return
        delay = _SETTLEMENT_RETRY_BASE_S * 2 ** (attempts - 1)
        jlog(job_id).error(
            f"settlement not accepted ({error}); attempt {attempts} of {_SETTLEMENT_MAX_ATTEMPTS}, "
            f"trying again in {delay} s"
        )
        schedule_registry_settlement(job_id, success, reason, delay_s=delay, run=run)
    except Exception as e:
        jlog(job_id).error(f"settlement retry could not be scheduled: {e}")


def _resume_pending_settlements() -> None:
    """After an upgrade the timers are gone: arm one for every settlement still pending."""
    try:
        for job in DeploymentJob.instances():
            if (job.status or "") in _JOB_TERMINAL_STATUSES and _settlement_pending(job):
                schedule_registry_settlement(job.name, (job.status or "") == "completed", job.error or "")
    except Exception as e:
        _log.error(f"_resume_pending_settlements: {e}")


def _schedule_snapshot_rollback(job_id: str):
    """Load a previously taken canister snapshot to roll back a failed upgrade."""
    def _rollback_cb():
        try:
            list(DeploymentJob.instances())
            job = DeploymentJob["name", job_id]
            if job is None:
                return
            snap_hex = (job.snapshot_id or "").strip()
            backend_id = (job.backend_canister_id or "").strip()
            if not snap_hex or not backend_id:
                jlog(job_id).warning("rollback skipped: missing snapshot_id or backend_canister_id")
                return
            snap_bytes = bytes.fromhex(snap_hex)
            jlog(job_id).info(f"loading snapshot {snap_hex} onto {backend_id}")
            yield management_canister.load_canister_snapshot(
                {"canister_id": Principal.from_str(backend_id),
                 "snapshot_id": snap_bytes})
            jlog(job_id).info("snapshot rollback completed")
        except Exception as e:
            jlog(job_id).error(f"snapshot rollback failed: {e}")

    ic.set_timer(Duration(0), _rollback_cb)


def _schedule_snapshot_delete(job_id: str):
    """Delete a canister snapshot after a successful deployment."""
    def _delete_cb():
        try:
            list(DeploymentJob.instances())
            job = DeploymentJob["name", job_id]
            if job is None:
                return
            snap_hex = (job.snapshot_id or "").strip()
            backend_id = (job.backend_canister_id or "").strip()
            if not snap_hex or not backend_id:
                return
            snap_bytes = bytes.fromhex(snap_hex)
            jlog(job_id).info(f"deleting snapshot {snap_hex} from {backend_id}")
            yield management_canister.delete_canister_snapshot(
                {"canister_id": Principal.from_str(backend_id),
                 "snapshot_id": snap_bytes})
            jlog(job_id).info("snapshot deleted")
        except Exception as e:
            jlog(job_id).warning(f"snapshot delete failed (non-fatal): {e}")

    ic.set_timer(Duration(0), _delete_cb)


def _grant_frontend_commit(frontend_id: str, to_principal: str):
    """Grant Commit on a certified-assets frontend canister (idempotent).

    Requires ManagePermissions (or control) on that canister. On the Casals
    path the installer has neither — see ``_frontend_commit_permitted``.
    """
    grant_result: CallResult = yield ic.call_raw(
        Principal.from_str(frontend_id), "grant_permission",
        ic.candid_encode(grant_permission_candid(to_principal)), 0,
    )
    return grant_result


def _frontend_commit_permitted(frontend_id: str, principal_id: str, job_id_val: str):
    """Generator: True when ``principal_id`` already holds Commit on the frontend.

    Reads the asset canister's own permission list, so the installer can tell
    "Casals already granted this" from "nobody did" without holding
    ManagePermissions itself. An unreadable list is reported as "not granted"
    — callers then try the grant and report what actually happened.
    """
    try:
        res: CallResult = yield ic.call_raw(
            Principal.from_str(frontend_id), "list_permitted",
            ic.candid_encode(list_permitted_candid()), 0,
        )
        if isinstance(res, dict) and res.get("Err") is not None:
            jlog(job_id_val).info(f"list_permitted unavailable: {res['Err']}")
            return False
        raw = unwrap_call_result(res)
        if isinstance(raw, (bytes, bytearray)):
            raw = ic.candid_decode(bytes(raw))
        return principal_in_candid_vec(raw if isinstance(raw, str) else str(raw), principal_id)
    except Exception as e:
        jlog(job_id_val).info(f"list_permitted probe failed: {e}")
        return False


def _pin_realm_folders(job_id_val: str, backend_id: str, frontend_id: str):
    """Generator: have the realm pin ``/ext/`` and ``/custom/`` on its frontend, then read the frontend's own list.

    The installer holds no Commit on the frontend, so the realm (which does) pins them, through its ``frontend_pin``
    operation. Returns ``(pinned, warning)`` from ``pin_folders_outcome``; never raises, never fails the step.
    """
    pin_error = ""
    try:
        _reply, pin_error = yield from _realm_call(backend_id, "frontend_pin", {})
    except Exception as e:
        pin_error = str(e)
    listed = []
    try:
        res: CallResult = yield ic.call_raw(Principal.from_str(frontend_id), "list_pinned_directories",
                                            ic.candid_encode("()"), 0)
        if not (isinstance(res, dict) and res.get("Err") is not None):
            raw = unwrap_call_result(res)
            if isinstance(raw, (bytes, bytearray)):
                raw = ic.candid_decode(bytes(raw))
            listed = pinned_prefixes(raw if isinstance(raw, str) else str(raw))
    except Exception as e:
        pin_error = pin_error or f"list_pinned_directories failed: {e}"
    pinned, warning = pin_folders_outcome(pin_error or "", listed)
    if pinned:
        jlog(job_id_val).info(f"frontend {frontend_id} keeps {', '.join(listed)} through website deploys")
    else:
        jlog(job_id_val).error(warning[:400])
    return pinned, warning


def schedule_registration(job_id_val: str):
    def _register_cb():
        try:
            list(DeploymentJob.instances())
            j = DeploymentJob["name", job_id_val]
            if j is None or (j.status or "") in _JOB_TERMINAL_STATUSES:
                return
            reg_id = j.registry_canister_id
            if not reg_id:
                j.status = "failed"
                j.error = "missing registry_canister_id"
                j.completed_at = now_s()
                return
            manifest = json.loads(j.manifest_json or "{}")
            realm_info = manifest.get("realm", {})
            realm_name = registered_name(manifest)
            manifest_ids = manifest.get("canister_ids", {})
            backend_id = j.backend_canister_id or manifest_ids.get("backend", "")
            frontend_id = j.frontend_canister_id or manifest_ids.get("frontend", "")
            url = f"https://{frontend_id}.icp0.io" if frontend_id else ""
            backend_url = f"https://{backend_id}.icp0.io" if backend_id else ""
            logo = "logo.png"
            canister_ids = registration_ids_json(frontend_id, backend_id, realm_info)

            # /canister_ids.js and .ic-assets.json5 are the sheet's business:
            # the frontend template declares the file and the realm dist ships
            # its CSP, so nothing is written to the asset canister from here.

            # The founder finishes setup in the wizard and launches the realm.
            # The wizard never asks for the name, and launch refuses a nameless
            # realm, so naming it here is part of the install: a failure stops
            # registration and the credit settlement.
            # Tokens, branding and the slug are the wizard's to finish, so those
            # stay warnings, whatever the manifest holds. The founder and the
            # canister ids were set by the deploy task's setup_install /
            # setup_infrastructure steps.
            if backend_id and uses_realms_bootstrap(manifest):
                identity = realm_identity_payload(named_realm(manifest))
                if not (identity.get("name") or "").strip():
                    raise RuntimeError(
                        "the realm has no name (realm.display_name, realm.name, "
                        "or manifest name); the founder cannot open a nameless realm"
                    )
                _reply, name_error = yield from _realm_call(backend_id, "setup_step", identity)
                if name_error:
                    raise RuntimeError(f"setup_step realm (name) failed: {name_error[:500]}")
                jlog(job_id_val).info(f"setup_step realm: name={identity.get('name')}")
                realm_name = identity.get("name") or realm_name
                unlisted = realm_unlisted_payload(realm_info)
                if unlisted:
                    yield from _realm_setup_step_logged(
                        job_id_val, backend_id, unlisted,
                        "unlisted (if this release refuses it, the registry still leaves the realm out)",
                    )

                try:
                    tokens = tokens_payload(configured_nft_canister_id(), configured_shared_tokens())
                except Exception as e:
                    jlog(job_id_val).error(f"tokens not set (non-fatal): {e}")
                    tokens = {}
                if tokens:
                    yield from _realm_setup_step_logged(
                        job_id_val, backend_id, tokens,
                        f"nft={tokens.get('nft_canister_id') or '–'}, "
                        f"shared tokens={sorted(tokens.get('shared_tokens_json') or {})}",
                    )

                # The portal uploaded the user's logo/background straight into
                # the file registry (signed by the user's II); the realm links
                # to them where the registry serves them.
                try:
                    branding = branding_payload(
                        manifest.get("branding") or {}, _resolve_file_registry_canister_id(manifest),
                    )
                except Exception as e:  # a job stored before its manifest's branding was checked
                    jlog(job_id_val).error(f"branding not set (non-fatal): {e}")
                    branding = {}
                if branding:
                    done = yield from _realm_setup_step_logged(
                        job_id_val, backend_id, branding, "branding from the file registry",
                    )
                    if done and branding.get("logo_url"):
                        # Surface the user's logo in the realm directory listing.
                        logo = branding["logo_url"]

            registry = RealmRegistryService(Principal.from_str(reg_id))
            result: CallResult = yield registry.register_realm(
                realm_name, url, logo, backend_url, canister_ids,
            )
            raw = unwrap_call_result(result)
            jlog(job_id_val).info(f"registered realm: {raw}")

            # Claim the federation slug so the portal page in the injected
            # portal_url resolves (portal-first login depends on it). Must run
            # after register_realm — claim_slug requires the RealmRecord.
            slug = federation_slug(manifest)
            if slug and backend_id and frontend_id:
                try:
                    claim_arg = build_claim_slug_args(
                        slug, frontend_id, backend_id, manifest,
                    )
                    claim_result: CallResult = yield ic.call_raw(
                        Principal.from_str(reg_id), "claim_slug",
                        ic.candid_encode(claim_arg), 0,
                    )
                    if isinstance(claim_result, dict) and "Err" in claim_result:
                        jlog(job_id_val).warning(
                            f"claim_slug '{slug}' failed (non-fatal): {claim_result['Err']}"
                        )
                    else:
                        jlog(job_id_val).info(f"federation slug claimed: {slug}")
                except Exception as slug_err:
                    jlog(job_id_val).warning(f"claim_slug error (non-fatal): {slug_err}")

            j = DeploymentJob["name", job_id_val]
            if j and _set_job_status(j, "completed"):
                # Dashboard treats any leftover error string as "not finished".
                j.error = ""
                j.completed_at = now_s()
                schedule_registry_settlement(job_id_val, success=True)
        except Exception as e:
            jlog(job_id_val).error(f"registration failed: {e}")
            try:
                j = DeploymentJob["name", job_id_val]
                if j:
                    _fail_job(j, str(e))
            except Exception:
                pass

    ic.set_timer(Duration(0), _register_cb)


# ── Task runner ───────────────────────────────────────────────────────

_TERMINAL_TASK_STATUSES = ("completed", "partial", "failed", "cancelled")
_RETRYABLE_PATTERNS = ("Rejection code 2", "Couldn't send message", "IC0515", "IC0504")
_MAX_RETRIES = 5
_RETRY_BASE_S = 10
_retry_counts: dict = {}


def _count_expected_steps(manifest: dict, backend_id: str = "", frontend_id: str = "") -> int:
    """Mirror ``_build_steps`` counts for progress UI before the task exists."""
    count = 0
    deploy_scope = (manifest.get("deploy_scope") or "both").strip()
    has_pair = bool((backend_id or "").strip() and (frontend_id or "").strip())
    if needs_enter_setup_step(manifest, backend_id):
        count += 2 if uses_realms_bootstrap(manifest) else 1  # + founder_admin
    if uses_realms_bootstrap(manifest) and (has_pair or deploy_scope == "both"):
        count += 2  # setup_infrastructure + grant_frontend_access
        if manifest.get(packages_lock.MANIFEST_KEY):
            count += 1  # trust_pins
    if not manifest_has_codex_block(manifest):
        return count
    realm_info = manifest.get("realm") or {}
    for ext in (realm_info.get("extensions") or []):
        if isinstance(ext, str) and ext.strip():
            count += 1
        elif isinstance(ext, dict) and (ext.get("id") or "").strip():
            count += 1
    count += 1  # codex_install (it runs the codex's init hook itself)
    return count


def _build_steps(task, manifest: dict) -> list:
    steps = []
    idx = 0

    frontend_id = manifest.get("frontend_canister_id", "")
    backend_id = manifest.get("target_canister_id", "")
    if needs_enter_setup_step(manifest, backend_id):
        kind = setup_entry_kind(manifest)
        args = (setup_install_args(manifest, backend_id) if kind == "setup_install"
                else enter_setup_args(manifest, backend_id))
        _log.info(f"[{public_job_label(task.name)}] step {idx}: {kind} backend={backend_id}")
        steps.append(DeployStep(
            task=task, idx=idx, kind=kind, label=kind,
            args_json=json.dumps(args),
            status="pending",
        ))
        idx += 1
        if uses_realms_bootstrap(manifest):
            _log.info(f"[{public_job_label(task.name)}] step {idx}: founder_admin backend={backend_id}")
            steps.append(DeployStep(
                task=task, idx=idx, kind="founder_admin", label="founder_admin",
                args_json=json.dumps(founder_admin_args(manifest, backend_id)),
                status="pending",
            ))
            idx += 1
    if uses_realms_bootstrap(manifest) and frontend_id and backend_id:
        _log.info(f"[{public_job_label(task.name)}] step {idx}: setup_infrastructure frontend={frontend_id}")
        steps.append(DeployStep(
            task=task, idx=idx, kind="setup_infrastructure", label="setup_infrastructure",
            args_json=json.dumps(setup_infrastructure_args(manifest, backend_id, frontend_id)),
            status="pending",
        ))
        idx += 1
        _log.info(f"[{public_job_label(task.name)}] step {idx}: grant_frontend_access backend={backend_id} frontend={frontend_id}")
        steps.append(DeployStep(
            task=task, idx=idx, kind="grant_frontend_access", label="grant_frontend_access",
            args_json=json.dumps({"backend_canister_id": backend_id, "frontend_canister_id": frontend_id}),
            status="pending",
        ))
        idx += 1

    for ext in (manifest.get("extensions") or []):
        ext_id = ext.get("id")
        if not ext_id:
            _log.warning(f"skipping extension with no id: {ext}")
            continue
        ext_id = str(ext_id)
        _log.info(f"[{public_job_label(task.name)}] step {idx}: extension '{ext_id}'")
        steps.append(DeployStep(
            task=task, idx=idx, kind="extension", label=ext_id,
            args_json=json.dumps({"id": ext_id, "version": ext.get("version"), **_listed_args(ext)}),
            status="pending",
        ))
        idx += 1
    for cdx in (manifest.get("codices") or []):
        cdx_id = cdx.get("id")
        if not cdx_id:
            _log.warning(f"skipping codex with no id: {cdx}")
            continue
        cdx_id = str(cdx_id)
        _log.info(f"[{public_job_label(task.name)}] step {idx}: codex '{cdx_id}'")
        steps.append(DeployStep(
            task=task, idx=idx, kind="codex", label=cdx_id,
            args_json=json.dumps({"id": cdx_id, "version": cdx.get("version"), **_listed_args(cdx)}),
            status="pending",
        ))
        idx += 1
    lock = manifest.get(packages_lock.MANIFEST_KEY)
    if lock and uses_realms_bootstrap(manifest) and frontend_id and backend_id:
        _log.info(f"[{public_job_label(task.name)}] step {idx}: trust_pins backend={backend_id}")
        steps.append(DeployStep(
            task=task, idx=idx, kind="trust_pins", label="trust_pins",
            args_json=json.dumps({"backend_canister_id": backend_id, **lock}),
            status="pending",
        ))
        idx += 1
    _log.info(f"[{public_job_label(task.name)}] built {len(steps)} total steps")
    return steps


# What a package step of a deployment with a list of packages carries besides its id and version: the digest it names
# as ``checksum`` and the list's GOS version, or why the list does not let it be installed.
_LISTED_KEYS = ("checksum", "gos_version", "not_listed")


def _listed_args(package: dict) -> dict:
    return {k: package[k] for k in _LISTED_KEYS if package.get(k)}


def _next_pending(task):
    pending = [s for s in task.steps if s.status == "pending"]
    return sorted(pending, key=lambda s: int(s.idx or 0))[0] if pending else None


def _execute_step(task, step):
    step.status = "running"
    step.started_at = now_s()
    jlog(task.name).info(f"step {step.idx} ({step.kind} '{step.label}') starting → target={task.target_canister_id}")
    try:
        args = json.loads(step.args_json or "{}")
        jlog(task.name).info(f"step {step.idx} args: {json.dumps(step_args_for_log(args))[:200]}")

        if step.kind == "setup_install":
            yield from _execute_setup_install(task, step, args)
            return

        if step.kind == "founder_admin":
            yield from _execute_founder_admin(task, step, args)
            return

        if step.kind == "setup_infrastructure":
            yield from _execute_setup_infrastructure(task, step, args)
            return

        if step.kind == "enter_setup":
            yield from _execute_enter_setup(task, step, args)
            return

        if step.kind == "grant_frontend_access":
            yield from _execute_grant_frontend_access(task, step, args)
            return

        if step.kind in ("extension", "codex"):
            yield from _execute_package_install(task, step, args)
            return

        if step.kind == "trust_pins":
            yield from _execute_trust_pins(task, step, args)
            return

        step.error = f"unknown kind: {step.kind}"
        step.status = "failed"
    except Exception as e:
        step.error = f"{type(e).__name__}: {e}"[:1990]
        step.status = "failed"
        jlog(task.name).error(f"step {step.idx} ({step.label}) exception: {step.error[:300]}")
    step.completed_at = now_s()
    return False


def _fail_step(task, step, message: str):
    step.error = message[:1990]
    step.status = "failed"
    step.completed_at = now_s()
    jlog(task.name).error(f"step {step.idx} ({step.label}) failed: {step.error[:300]}")


def _finish_realm_step(task, step, error: str, result: dict):
    """Record how a realm-facing step ended.

    A rejection that means an earlier pass already did this step (its record
    was lost, so resume could not skip it) completes the step; the result says
    this pass was not the one that did it. Every other rejection fails it.
    """
    if error and step_already_satisfied(step.kind, error):
        step.status = "completed"
        step.result_json = json.dumps({"already_done": True, "detail": error[:300]})[:1990]
        step.completed_at = now_s()
        jlog(task.name).info(
            f"step {step.idx} ({step.label}) already done by an earlier pass: {error[:200]}"
        )
        return
    if error:
        _fail_step(task, step, f"{step.kind} failed: {error}")
        return
    step.status = "completed"
    step.result_json = json.dumps(result)[:1990]
    step.completed_at = now_s()
    jlog(task.name).info(f"step {step.idx} ({step.label}) completed OK")


def _tell_realm_its_registry(job_id_val: str, backend_id: str, registry: str):
    """Generator: tell the realm which registry lists it (``host_registry``), so that the realm keeps its listing there
    (its members, its stage) up to date: the registry lets only the realm change them. Not fatal, as the realm is
    listed without it: a realm built before the operation existed refuses it."""
    if not registry:
        return
    try:
        _reply, error = yield from _realm_call(backend_id, "host_registry", {"registry": registry})
    except Exception as e:
        error = str(e)
    if error:
        jlog(job_id_val).warning(f"host_registry on {backend_id} failed (non-fatal): {error[:300]}")
    else:
        jlog(job_id_val).info(f"host_registry: {backend_id} keeps its listing in {registry}")


def _execute_setup_install(task, step, args):
    """``setup_step`` install: the realm's network, test-mode permission and founder, set once.

    The founder gets the realm's founder profile, which lets them run the
    setup wizard and launch the realm.
    """
    backend_id = (args.get("backend_canister_id") or "").strip()
    payload = setup_install_payload(args)
    problem = "missing backend_canister_id" if not backend_id else founder_error(payload["founder"])
    if problem:
        _fail_step(task, step, problem)
        return
    jlog(task.name).info(
        f"setup_step install on {backend_id}: "
        f"network={payload['network'] or '–'}, can_test_mode={payload['can_test_mode']}"
    )
    _reply, error = yield from _realm_call(backend_id, "setup_step", payload)
    if not error:
        yield from _tell_realm_its_registry(task.name, backend_id, (args.get("registry") or "").strip())
    _finish_realm_step(task, step, error, {k: v for k, v in payload.items() if k != "step"})


def _execute_founder_admin(task, step, args):
    """``role_assign``: the founder becomes the realm's administrator.

    The realm gives the founder only the setup-time ``founder`` profile, which
    launching the realm removes. The installer holds every permission on the
    realm, so it can assign ``admin`` while the realm is still in setup.
    """
    backend_id = (args.get("backend_canister_id") or "").strip()
    payload = founder_admin_payload(args)
    problem = "missing backend_canister_id" if not backend_id else founder_error(payload["user"])
    if problem:
        _fail_step(task, step, problem)
        return
    problem = yield from _setup_stage_problem(backend_id)
    if problem:
        _fail_step(task, step, problem)
        return
    jlog(task.name).info(f"role_assign {payload['profile']} to the founder on {backend_id}")
    _reply, error = yield from _realm_call(backend_id, "role_assign", payload)
    _finish_realm_step(task, step, error, payload)


def _setup_stage_problem(backend_id: str):
    """Generator: why the realm is not in setup, or "".

    The installer holds every permission, so it acts on a realm only while the
    realm is in setup. Once it has launched, its governance decides who
    administers it and which packages it installs.
    """
    _status, problem = yield from _realm_status_in_setup(backend_id)
    return problem


def _realm_status_in_setup(backend_id: str):
    """Generator: ``(status, problem)``, the realm's ``status`` read and why the realm is not in setup, or ""."""
    reply, error = yield from _realm_call(backend_id, "status", {}, query=True)
    if error:
        return reply, f"status failed: {error}"
    if reply.get("status") != "setup":
        return reply, "the realm has launched: its governance decides this now"
    return reply, ""


def _execute_setup_infrastructure(task, step, args):
    """Tell the realm its canisters and test flags before any package install. The realm's trust policy stays as it
    is: marketplace approval on, so a founding install names the digest of the package it installs."""
    backend_id = (args.get("backend_canister_id") or "").strip()
    frontend_id = (args.get("frontend_canister_id") or "").strip()
    if not backend_id or not frontend_id:
        _fail_step(task, step, "missing backend_canister_id or frontend_canister_id")
        return

    payload = setup_infrastructure_payload(args)
    jlog(task.name).info(
        f"setup_step infrastructure on {backend_id}: "
        + ", ".join(f"{k}={v}" for k, v in payload.items() if k != "step")
    )
    _reply, error = yield from _realm_call(backend_id, "setup_step", payload)
    if error and "cannot configure" in str(error) and any(k in payload for k in CASALS_FIELDS):
        payload = {k: v for k, v in payload.items() if k not in CASALS_FIELDS}
        jlog(task.name).info(f"{backend_id} predates the Casals fields; infrastructure again without them")
        _reply, error = yield from _realm_call(backend_id, "setup_step", payload)
    if error:
        _finish_realm_step(task, step, error, {})
        return
    result = {k: v for k, v in payload.items() if k != "step"}

    flags = realm_test_mode_payload(args.get("test_flags"))
    if flags:
        _reply, flags_error = yield from _realm_call(backend_id, "setup_step", flags)
        if flags_error:
            # A realm without its test switches still works; failing the
            # deploy over them would not.
            result["test_flags_error"] = flags_error[:300]
            jlog(task.name).warning(f"test flags not applied: {flags_error[:300]}")
        else:
            result["test_mode"] = flags["test_mode"]
            jlog(task.name).info(f"test flags applied: test_mode={flags['test_mode']}, {flags['test_flags']}")

    _finish_realm_step(task, step, "", result)


def _execute_package_install(task, step, args):
    """``extension_install`` / ``codex_install`` from the realm's file registry (``ext/<id>/<version>``).

    The step installs the version the deployment's list of packages names and names the list's digest as
    ``checksum``: the realm installs the package only if it has that digest, and only if the realm checks the
    checksum and runs the list's GOS version. A package the list does not name fails its step, and so does a step
    that names no digest: there is no other way to install a package. ``codex_install`` runs the codex's init hook
    itself. Only while the realm is in setup: a retried job never
    installs on a launched realm.
    """
    package_id = str(args.get("id") or "").strip()
    if not package_id:
        _fail_step(task, step, f"{step.kind} step names no package")
        return
    if args.get("not_listed"):
        _fail_step(task, step, str(args["not_listed"]))
        return
    status, problem = yield from _realm_status_in_setup(task.target_canister_id)
    if problem:
        _fail_step(task, step, problem)
        return
    version = str(args.get("version") or "").strip()
    checksum = str(args.get("checksum") or "")
    if not (checksum and version):
        _fail_step(task, step, f"{package_id}: {packages_lock.NO_LIST}")
        return
    problem = packages_lock.realm_problem(status, str(args.get("gos_version") or ""))
    if problem:
        _fail_step(task, step, problem)
        return
    op, payload = package_install_call(step.kind, package_id, version, checksum)
    jlog(task.name).info(f"step {step.idx} calling {op} {package_id}@{version}" + (f" {checksum}" if checksum else ""))
    reply, error = yield from _realm_call(task.target_canister_id, op, payload)
    _finish_realm_step(task, step, error, {**reply, "version": version, **({"checksum": checksum} if checksum else {})})


def _execute_trust_pins(task, step, args):
    """Pin the digest of every package of the deployment's list in the realm's ``trusted_approvers``, while the realm
    is in setup, so that the setup wizard installs the list's packages, and only those, with approval on.

    ``setup_step trust_policy`` replaces the approvers the realm has, so they are read first (``setup_state``) and
    kept, the list's digests after them; a realm that has them all is left as it is. The list is read again and
    used only when its bytes still have the SHA-256 the deployment names.
    """
    backend_id = (args.get("backend_canister_id") or "").strip()
    try:
        ref = packages_lock.requested({packages_lock.MANIFEST_KEY: {k: args.get(k) for k in ("gos_version", "sha256")}})
        problem = yield from _setup_stage_problem(backend_id)
        if problem:
            _fail_step(task, step, problem)
            return
        namespace, path = packages_lock.location(ref["gos_version"])
        data = yield from _read_registry_file(task.registry_canister_id, namespace, path, packages_lock.BYTES_MAX)
        digests = [entry["digest"] for entry in packages_lock.read(data, ref).values()]
    except packages_lock.ListError as e:
        _fail_step(task, step, str(e))
        return
    state, error = yield from _realm_call(backend_id, "setup_state", {})
    have = (state.get("realm") or {}).get("trusted_approvers") if not error else None
    if error or not isinstance(have, list):
        _fail_step(task, step, f"setup_state did not say which approvers the realm trusts: {error or state}"[:600])
        return
    pins = have + [d for d in digests if d not in have]
    if pins == have:
        _finish_realm_step(task, step, "", {"pinned": 0, "trusted_approvers": len(have)})
        return
    jlog(task.name).info(f"setup_step trust_policy: {len(pins) - len(have)} digests of the list of GOS "
                         f"{ref['gos_version']} pinned after the {len(have)} approvers the realm trusts")
    reply, error = yield from _realm_call(
        backend_id, "setup_step", {"step": "trust_policy", "trusted_approvers": pins})
    kept = (reply.get("realm") or {}).get("trusted_approvers")
    if not error and isinstance(kept, list) and any(p not in kept for p in pins):
        error = "the realm did not keep every pin it was sent"
    _finish_realm_step(task, step, error, {"pinned": len(pins) - len(have), "trusted_approvers": len(pins)})


def _execute_enter_setup(task, step, args):
    """Put a new Monad GOS realm into in-realm setup (founding citizen + registry link)."""
    backend_id = (args.get("backend_canister_id") or "").strip()
    creator = (args.get("creator_principal") or "").strip()
    registry_id = (args.get("realm_registry_canister_id") or "").strip()
    if not backend_id:
        step.error = "missing backend_canister_id"
        step.status = "failed"
        step.completed_at = now_s()
        return
    if not creator:
        step.error = "missing creator_principal"
        step.status = "failed"
        step.completed_at = now_s()
        return

    jlog(task.name).info(
        f"entering setup on backend {backend_id}: registry={registry_id or '–'}"
    )
    environment = (args.get("environment") or "").strip()
    setup_arg = build_enter_setup_candid(creator, registry_id, environment)
    setup_result: CallResult = yield ic.call_raw(
        Principal.from_str(backend_id), "enter_setup",
        ic.candid_encode(setup_arg), 0,
    )
    if isinstance(setup_result, dict) and "Err" in setup_result:
        _finish_realm_step(task, step, str(setup_result["Err"]) or "rejected", {})
        return

    try:
        raw = unwrap_call_result(setup_result)
        if isinstance(raw, (bytes, bytearray)):
            try:
                raw = ic.candid_decode(raw)
            except Exception:
                raw = raw.decode("utf-8", errors="replace")
        failed, message = realm_json_response_failed(coerce_realm_json(raw))
    except Exception as exc:
        failed, message = True, str(exc) or type(exc).__name__
    _finish_realm_step(
        task, step, message if failed else "",
        {"creator_principal": creator, "realm_registry_canister_id": registry_id or None},
    )


def _execute_grant_frontend_access(task, step, args):
    """Ensure the realm backend holds Commit on the frontend asset canister.

    Verify first: on the Casals path the platform provisioner grants Commit to
    the paired stand backend when it provisions the frontend bundle, and the
    installer holds no ManagePermissions there, so its own grant would be both
    redundant and impossible. Only when the permission is genuinely absent and
    the installer cannot add it does this step fail — with the real reason,
    rather than a rejection that reads like a transient error.
    """
    backend_id = args.get("backend_canister_id", "")
    frontend_id = args.get("frontend_canister_id", "")
    if not backend_id or not frontend_id:
        step.error = "missing backend_canister_id or frontend_canister_id"
        step.status = "failed"
        step.completed_at = now_s()
        return

    permitted_before = yield from _frontend_commit_permitted(frontend_id, backend_id, task.name)
    grant_error = ""
    permitted_after = False
    if permitted_before:
        jlog(task.name).info(
            f"backend {backend_id} already holds Commit on frontend {frontend_id}"
        )
    else:
        jlog(task.name).info(f"granting Commit on frontend {frontend_id} to backend {backend_id}")
        grant_result = yield from _grant_frontend_commit(frontend_id, backend_id)
        if isinstance(grant_result, dict) and "Err" in grant_result:
            grant_error = str(grant_result["Err"])
            permitted_after = yield from _frontend_commit_permitted(
                frontend_id, backend_id, task.name
            )

    status, note, error = grant_frontend_access_outcome(
        permitted_before=permitted_before,
        grant_error=grant_error,
        permitted_after=permitted_after,
        backend_id=backend_id,
        frontend_id=frontend_id,
    )
    step.status = status
    if status == "completed":
        result = {"granted_by": note, "backend": backend_id, "frontend": frontend_id}
        pinned, warning = yield from _pin_realm_folders(task.name, backend_id, frontend_id)
        result["folders_pinned"] = pinned
        if warning:
            result["pin_warning"] = warning[:600]
        step.result_json = json.dumps(result)[:1990]
        jlog(task.name).info(f"step {step.idx} frontend Commit permission in place ({note})")
    else:
        step.error = error[:1990]
        jlog(task.name).error(f"step {step.idx} grant_frontend_access failed: {step.error[:400]}")
    step.completed_at = now_s()


def _finalize_task(task):
    statuses = [s.status for s in task.steps]
    n_ok = sum(1 for s in statuses if s == "completed")
    n_fail = sum(1 for s in statuses if s == "failed")
    n = len(statuses)
    task.status = "completed" if n == 0 or n_ok == n else ("failed" if n_fail == n else "partial")
    task.completed_at = now_s()
    jlog(task.name).info(f"task → {task.status} ({n_ok}/{n} ok, {n_fail} failed)")
    _check_job_after_extensions(task)


def _check_job_after_extensions(task):
    try:
        list(DeploymentJob.instances())
        broken_bootstrap = failed_bootstrap_step_kinds(list(task.steps))
        broken_installs = failed_listed_installs(list(task.steps))
        # By owner, not by the first job that happens to record this task id:
        # two jobs that shared a task name had one realm's failure applied to
        # the other realm's job (and its credits settled).
        job = task_owner_job(
            DeploymentJob.instances(), task.name, task.target_canister_id,
        )
        if job is None:
            jlog(task.name).error(
                f"task finished as '{task.status}' but no job owns it "
                f"(target {task.target_canister_id or '–'}); leaving every job untouched"
            )
            return
        if task.status in ("completed", "partial") and not broken_bootstrap and not broken_installs:
            if not _set_job_status(job, "registering"):
                return
            if task.status == "partial":
                failed_steps = [s for s in task.steps if s.status == "failed"]
                warnings = "; ".join(
                    f"{s.label}: {s.error}" for s in failed_steps[:10]
                )
                job.error = f"partial extension install ({len(failed_steps)} failed): {warnings}"[:1990]
                jlog(job.name).warning(job.error)
            schedule_registration(job.name)
        else:
            failed_steps = [s for s in task.steps if s.status == "failed"]
            phase = ("realm bootstrap" if broken_bootstrap
                     else "founding installs" if broken_installs else "extension install")
            _fail_job(job, _steps_failed_error(phase, [(s.label, s.error) for s in failed_steps]))
    except Exception as e:
        jlog(task.name).error(f"_check_job_after_extensions: {e}")


def _fail_job(job, error: str):
    if not _set_job_status(job, "failed"):
        return
    job.error = error[:1990]
    job.completed_at = now_s()
    schedule_registry_settlement(job.name, success=False, reason=job.error)


def _schedule_step_runner(task_id: str, delay_s: int = 0):
    def _cb():
        try:
            list(DeployStep.instances())
            list(DeployTask.instances())
            task = DeployTask["name", task_id]
            if not task or (task.status or "queued") in _TERMINAL_TASK_STATUSES:
                return
            if (task.status or "queued") == "queued":
                task.status = "running"
                task.started_at = now_s()
            while True:
                step = _next_pending(task)
                if step is None:
                    _finalize_task(task)
                    return
                stop = yield from _execute_step(task, step)
                if stop:
                    return
                if step.status == "failed" and any(p in (step.error or "") for p in _RETRYABLE_PATTERNS):
                    rk = f"{task_id}_{step.idx}"
                    count = _retry_counts.get(rk, 0)
                    if count < _MAX_RETRIES:
                        _retry_counts[rk] = count + 1
                        step.status = "pending"
                        step.error = ""
                        _schedule_step_runner(task_id, delay_s=_RETRY_BASE_S * (2 ** count))
                        return
        except Exception as e:
            jlog(task_id).error(f"runner fatal: {e}")
            try:
                t = DeployTask["name", task_id]
                if t and (t.status or "queued") not in _TERMINAL_TASK_STATUSES:
                    t.status = "failed"
                    t.error = str(e)[:1990]
                    t.completed_at = now_s()
            except Exception:
                pass

    ic.set_timer(Duration(int(delay_s)), _cb)


def _read_registry_file(registry_id: str, namespace: str, path: str, limit: int):
    """Generator: the bytes of ``namespace/path`` in the file registry, read in chunks; a ListError when the registry
    does not answer with them or the file is larger than ``limit`` bytes."""
    registry = FileRegistryService(Principal.from_str(registry_id))
    data = b""
    while True:
        try:
            result: CallResult = yield registry.get_file_chunk_icc(namespace, path, str(len(data)), "")
            reply = reply_json.loads(unwrap_call_result(result))
        except Exception as e:
            raise packages_lock.ListError(
                f"the file registry did not send {namespace}/{path}: {str(e)[:200]}; nothing was installed")
        if not isinstance(reply, dict) or "content_b64" not in reply:
            detail = reply.get("error") if isinstance(reply, dict) else reply
            raise packages_lock.ListError(
                f"the file registry did not send {namespace}/{path}: {str(detail)[:200]}; nothing was installed")
        chunk = base64.b64decode(reply["content_b64"])
        data += chunk
        if len(data) > limit:
            raise packages_lock.ListError(f"{namespace}/{path} is larger than {limit} bytes: nothing was installed")
        if reply.get("eof") or not chunk:
            return data


def _order_against_list(manifest: dict, registry_id: str):
    """Generator: ``(lock_ref, packages, ext_list, codex_list)``, the list the deployment names (both None without one)
    and its order as the installer installs it: every entry with the version and digest the list names, or
    ``not_listed``, why it is not installed, and the dependencies of every codex the list names added as extensions.
    A ListError when the list cannot be used.

    The one reading of a deployment against its list: before the stand is declared, to refuse an order that can never
    be installed, and after, to build its package steps."""
    lock_ref = packages_lock.requested(manifest)
    packages = None
    if lock_ref is None and manifest_has_codex_block(manifest):
        raise packages_lock.ListError(packages_lock.NO_LIST)
    if lock_ref is not None:
        namespace, path = packages_lock.location(lock_ref["gos_version"])
        data = yield from _read_registry_file(registry_id, namespace, path, packages_lock.BYTES_MAX)
        packages = packages_lock.read(data, lock_ref)
    if not manifest_has_codex_block(manifest):
        return lock_ref, packages, [], []
    ext_list, codex_list = resolve_legacy_install_lists(manifest.get("realm") or {})
    for package in ext_list + codex_list:  # only the list names a digest, never the order
        for key in _LISTED_KEYS:
            package.pop(key, None)
    seen = {str(e.get("id")) for e in ext_list if e.get("id")}
    for cdx in codex_list:
        cdx_id = (cdx.get("id") or "").strip()
        if not cdx_id:
            continue
        if packages is not None and not _pin_to_list(packages, lock_ref, "codex", cdx):
            continue  # not installed, so neither are its dependencies
        deps = yield from _fetch_codex_dependency_ids(registry_id, cdx_id, cdx.get("version"))
        for dep in deps:
            if dep not in seen:
                ext_list.append({"id": dep})
                seen.add(dep)
    if packages is not None:
        for ext in ext_list:
            if ext.get("id"):
                _pin_to_list(packages, lock_ref, "extension", ext)
    return lock_ref, packages, ext_list, codex_list


def _steps_failed_error(phase: str, failures: list) -> str:
    """A failed job's error: ``phase``, and the label and error of each of ``failures`` (the first ten)."""
    errors = "; ".join(f"{label}: {error}" for label, error in failures[:10])
    return f"{phase} failed ({len(failures)} failed): {errors}"


def _order_problem(manifest: dict):
    """Generator: why a deployment with a list can never be installed as the list stands, or "": the list cannot be
    read or used, or does not name an ordered package or a dependency (at the version the order names, as that kind),
    in the words the job fails with once its stand exists. Checked before any canister is created. A deployment
    without a list installs no package: one that orders packages can never be installed, and one that orders none
    has nothing for a list to decide."""
    if manifest.get(packages_lock.MANIFEST_KEY) is None:
        return packages_lock.NO_LIST if manifest_has_codex_block(manifest) else ""
    registry_id = _resolve_file_registry_canister_id(manifest)
    if not registry_id:
        return "no file registry to read the list of packages from: nothing was installed"
    try:
        _ref, _packages, ext_list, codex_list = yield from _order_against_list(manifest, registry_id)
    except packages_lock.ListError as e:
        return str(e)
    refused = [(p.get("id") or "", p["not_listed"]) for p in ext_list + codex_list if p.get("not_listed")]
    return _steps_failed_error("founding installs", refused) if refused else ""


def _pin_to_list(packages: dict, ref: dict, kind: str, package: dict) -> bool:
    """Give ``package`` (an install list entry) the version and digest the list names, or the reason it is not
    installed. True when the list names it."""
    try:
        version, digest = packages_lock.pinned(packages, ref["gos_version"], kind, package.get("id"),
                                              package.get("version"))
    except packages_lock.ListError as e:
        package["not_listed"] = str(e)
        return False
    package.update(version=version, checksum=digest, gos_version=ref["gos_version"])
    return True


def _fetch_codex_dependency_ids(registry_id: str, codex_id: str, version=None) -> Async[list]:
    """Resolve codex package dependencies from the file registry manifest."""
    reg = (registry_id or "").strip()
    cid = (codex_id or "").strip()
    if not reg or not cid:
        return []
    try:
        registry = FileRegistryService(Principal.from_str(reg))
        call_result: CallResult = yield registry.get_extension_manifest(json.dumps({
            "ext_id": cid,
            "version": version or None,
        }))
        raw = unwrap_call_result(call_result)
        data = reply_json.loads(raw) if isinstance(raw, str) else raw
        if not isinstance(data, dict) or data.get("error"):
            return []
        raw_deps = data.get("dependencies") or []
        if isinstance(raw_deps, dict):
            return [str(k) for k in raw_deps if k]
        if isinstance(raw_deps, list):
            return [str(d) for d in raw_deps if d]
        return []
    except Exception as e:
        _log.warning(f"codex dependency lookup failed for {cid}: {e}")
        return []

def _discard_stale_deploy_task(task_id: str, job_id_val: str) -> None:
    """Drop a task record an aborted build left behind, so a rebuild starts clean.

    Task ids are derived from the job id, so a rebuild reuses the name; without
    this the new task would inherit the half-built steps of the aborted one.
    """
    try:
        list(DeployStep.instances())
        list(DeployTask.instances())
        stale = DeployTask["name", task_id]
        if stale is None:
            return
        for step in list(stale.steps):
            step.delete()
        stale.delete()
        jlog(job_id_val).warning(f"discarded incomplete deploy task {public_job_label(task_id)} before rebuilding")
    except Exception as e:
        jlog(job_id_val).warning(f"could not discard deploy task {public_job_label(task_id)}: {e}")


def _carry_over_completed_steps(job, task) -> None:
    """Mark freshly built steps that a previous task of this realm completed.

    Reached when the recorded task was lost or shadowed by a task-id collision.
    The realm keeps whatever already ran, so replaying it fails: this looks up
    the realm's own prior task rows (still enumerable even when the name alias
    points elsewhere) and carries their completed steps across.
    """
    try:
        prior = best_owned_task(
            [t for t in DeployTask.instances() if (t.name or "") != (task.name or "")],
            job.backend_canister_id,
        )
        if prior is None:
            return
        signatures = completed_step_signatures(list(prior.steps))
        if not signatures:
            return
        satisfied = set(steps_satisfied_by_prior_task(list(task.steps), signatures))
        if not satisfied:
            return
        carried = []
        for step in task.steps:
            if int(step.idx or 0) not in satisfied:
                continue
            step.status = "completed"
            step.result_json = json.dumps(
                {"already_completed_by_task": prior.name, "kind": step.kind}
            )[:1990]
            step.completed_at = now_s()
            carried.append(step.kind)
        jlog(job.name).info(
            f"carried {len(carried)} completed step(s) over from task {prior.name}: "
            f"{', '.join(carried)}"
        )
    except Exception as e:
        jlog(job.name).warning(f"could not carry completed steps over: {e}")


def _resume_deploy_task(job) -> bool:
    """Re-drive this job's existing deploy task from its first unfinished step.

    Returns True when a prior task was resumed, in which case no new task is
    built. Completed steps keep their status: ``setup_install`` (``enter_setup``
    on Monad GOS) is one-shot on a live stand, so replaying it would fail on a
    realm the first pass already configured.
    """
    task_id = (job.ext_deploy_task_id or "").strip()
    if not task_id:
        return False
    list(DeployStep.instances())
    list(DeployTask.instances())
    task = DeployTask["name", task_id]
    if task is None:
        jlog(job.name).warning(f"deploy task {public_job_label(task_id)} recorded on the job is missing; rebuilding")
        return False
    if not task_belongs_to_job(task.target_canister_id, job.backend_canister_id):
        # Left by the old wall-clock task ids: another job in the same round
        # minted this name, and the alias resolves to whichever wrote last, so
        # this job's own row became unreachable by name. Never re-drive the
        # other realm's steps; rebuild and carry over what this realm did.
        jlog(job.name).warning(
            f"deploy task {public_job_label(task_id)} targets {task.target_canister_id or '–'}, not this job's "
            f"backend {job.backend_canister_id or '–'} (task id collision); rebuilding"
        )
        return False

    steps = list(task.steps)
    plan = plan_resume(steps, now_s=now_s())
    if not plan["resume"]:
        return False

    reset = set(plan["reset_idx"])
    for step in steps:
        if int(step.idx or 0) in reset:
            step.status = "pending"
            step.error = ""
            step.started_at = 0
            step.completed_at = 0
    task.status = "queued"
    task.error = ""
    task.completed_at = 0
    job.expected_step_count = len(steps)
    jlog(job.name).info(f"resuming deploy task {public_job_label(task_id)}: {describe_resume(plan)}")
    _schedule_step_runner(task_id, 0)
    return True


def _start_extensions_for_job(job, manifest: dict, baton_canister_id: str = "", conductor_canister_id: str = "",
                              casals_stand: str = "") -> Async[None]:
    if _resume_deploy_task(job):
        return

    realm_info = manifest.get("realm", {})
    network = (manifest.get("network") or "").strip()
    # Use the shared resolver: callers (realms new, the wizard) put the live id
    # under manifest.infra, and reading only the top-level key sent this step to
    # whatever the installer's own config held — historically a stale default.
    registry_id = _resolve_file_registry_canister_id(manifest)
    if not registry_id:
        raise RuntimeError(
            "no file registry: manifest carries no file_registry_canister_id and the "
            "installer has none configured (the sheet's `configure` row sets file_registry_id "
            "on `casals up`; or call configure with file_registry_id) — refusing to install "
            "packages from nowhere"
        )
    realm_registry_id = (
        (manifest.get("realm_registry_canister_id") or manifest.get("registry_canister_id") or "").strip()
    )

    jlog(job.name).info(f"starting extension install: network={network}, file_registry={registry_id}")
    jlog(job.name).info(f"realm_info keys: {list(realm_info.keys())}")
    raw_exts = realm_info.get("extensions") or []
    raw_codex = realm_info.get("codex")
    jlog(job.name).info(f"raw extensions: {len(raw_exts)} items, codex: {type(raw_codex).__name__}={raw_codex}")

    # The realm refuses packages that carry no approval from an approver it
    # trusts, and its default approver is its marketplace. A realm that does
    # not know its marketplace yet trusts nobody, so this has to reach the
    # backend before the first install rather than at registration.
    marketplace_id = _resolve_marketplace_canister_id(manifest)
    if not marketplace_id:
        jlog(job.name).warning(
            "no marketplace in manifest: the realm will trust no approver and "
            "refuse every package until one is configured"
        )

    ext_manifest = {
        "target_canister_id": job.backend_canister_id,
        "frontend_canister_id": job.frontend_canister_id or "",
        "registry_canister_id": registry_id,
        "file_registry_canister_id": registry_id,
        "realm_registry_canister_id": realm_registry_id,
        "infra": manifest.get("infra") or {},
        "marketplace_canister_id": marketplace_id,
        "installer_canister_id": ic.id().to_str(),
        "baton_canister_id": (baton_canister_id or "").strip(),
        "conductor_canister_id": (conductor_canister_id or "").strip(),
        "casals_stand": (casals_stand or "").strip(),
        "network": network,
        "can_test_mode": bool(manifest.get("can_test_mode")),
        "test_flags": manifest.get("test_flags") or {},
        "founder": (manifest.get("founder") or "").strip(),
        "requesting_principal": (manifest.get("requesting_principal") or "").strip(),
        "federation": manifest.get("federation") or {},
    }
    gos = manifest.get("gos")
    if isinstance(gos, dict) and gos:
        ext_manifest["gos"] = gos
    try:
        lock_ref, packages, ext_list, codex_list = yield from _order_against_list(manifest, registry_id)
    except packages_lock.ListError as e:
        jlog(job.name).error(str(e))
        _fail_job(job, str(e))
        return
    if lock_ref is not None:
        ext_manifest[packages_lock.MANIFEST_KEY] = lock_ref
        jlog(job.name).info(
            f"list of packages of GOS {lock_ref['gos_version']}: {len(packages)} packages, sha256 {lock_ref['sha256']}")
    has_codex_block = manifest_has_codex_block(manifest)
    if has_codex_block:
        jlog(job.name).info(f"resolved {len(ext_list)} extensions with dependencies")

        codex = realm_info.get("codex")
        if codex and isinstance(codex, dict) and not codex_list:
            jlog(job.name).error(
                f"realm.codex has no 'package' field (keys: {sorted(codex.keys())}) — "
                "the realm will deploy WITHOUT a codex or its dependency extensions"
            )
        elif codex and not isinstance(codex, dict):
            jlog(job.name).error(
                f"realm.codex is a {type(codex).__name__}, expected dict with 'package' — "
                "the realm will deploy WITHOUT a codex or its dependency extensions"
            )
        if codex_list:
            ext_manifest["codices"] = codex_list
        if ext_list:
            ext_manifest["extensions"] = ext_list
    else:
        jlog(job.name).info(
            "no realm.codex block; skipping codex/extension installs (bootstrap only)"
        )

    jlog(job.name).info(f"resolved {len(codex_list)} codices, {len(ext_list)} extension steps")

    try:
        # Derived from the job id: stable across passes and unique per job.
        # A wall-clock id collided (IC time is identical for every message in a
        # round), so two stands provisioned together shared one task.
        task_id = deploy_task_id(job.name)
        _discard_stale_deploy_task(task_id, job.name)
        jlog(job.name).info(
            f"creating deploy task {public_job_label(task_id)} with {len(ext_list)} ext + {len(codex_list)} codex")
        task = DeployTask(
            name=task_id, status="queued", target_canister_id=job.backend_canister_id,
            registry_canister_id=registry_id, manifest_json=json.dumps(ext_manifest)[:8190], error="",
        )
        _build_steps(task, ext_manifest)
        _carry_over_completed_steps(job, task)
        steps = list(task.steps)
        jlog(job.name).info(f"built {len(steps)} steps for task {public_job_label(task_id)}")
        job.ext_deploy_task_id = task_id
        job.expected_step_count = len(steps)
        _schedule_step_runner(task_id, 0)
        jlog(job.name).info(f"extension task {public_job_label(task_id)} scheduled")
    except Exception as e:
        jlog(job.name).error(f"failed to create extension task: {type(e).__name__}: {e}")
        jlog(job.name).error(f"ext_manifest keys: {list(ext_manifest.keys())}, ext_list sample: {ext_list[:3]}")
        # Nothing was installed, so registering would publish a realm that is not set up.
        _fail_job(job, f"could not create the extension task: {type(e).__name__}: {e}")


def _realm_name_from_manifest(job: DeploymentJob) -> str:
    """Read realm.name from a job's manifest JSON (legacy jobs)."""
    try:
        manifest = json.loads(job.manifest_json or "{}")
        return ((manifest.get("realm") or {}).get("name") or "").strip()
    except Exception:
        return ""


def _resolve_job_realm_name(job: DeploymentJob) -> str:
    """Return the human-readable realm name, backfilling legacy jobs from manifest."""
    stored = (job.realm_name or "").strip()
    job_id = (job.name or "").strip()
    if stored and stored != job_id:
        return stored
    from_manifest = _realm_name_from_manifest(job)
    if from_manifest:
        if stored != from_manifest:
            job.realm_name = from_manifest[:128]
        return from_manifest
    return job_id


def _serialize_job(job: DeploymentJob) -> dict:
    realm_name = _resolve_job_realm_name(job)
    return {
        "job_id": job.name, "status": job.status or "",
        "realm_name": realm_name, "caller_principal": job.caller_principal or "",
        "network": job.network or "",
        "backend_canister_id": job.backend_canister_id or "",
        "frontend_canister_id": job.frontend_canister_id or "",
        "expected_wasm_hash": job.expected_wasm_hash or "",
        "actual_wasm_hash": job.actual_wasm_hash or "",
        "expected_frontend_wasm_hash": job.expected_frontend_wasm_hash or "",
        "actual_frontend_wasm_hash": job.actual_frontend_wasm_hash or "",
        "wasm_verified": int(job.wasm_verified or 0),
        "assets_verified": int(job.assets_verified or 0),
        "frontend_wasm_verified": int(job.frontend_wasm_verified or 0),
        "ext_deploy_task_id": job.ext_deploy_task_id or "",
        "expected_step_count": int(job.expected_step_count or 0),
        "registry_canister_id": job.registry_canister_id or "",
        "error": job.error or "",
        "created_at": int(job.created_at or 0),
        "completed_at": int(job.completed_at or 0),
    }


def _job_to_view(job: DeploymentJob) -> DeploymentJobView:
    s = _serialize_job(job)
    return DeploymentJobView(
        job_id=s["job_id"],
        status=s["status"],
        realm_name=s["realm_name"],
        caller_principal=s["caller_principal"],
        network=s["network"],
        backend_canister_id=s["backend_canister_id"],
        frontend_canister_id=s["frontend_canister_id"],
        expected_wasm_hash=s["expected_wasm_hash"],
        actual_wasm_hash=s["actual_wasm_hash"],
        wasm_verified=int8(s["wasm_verified"]),
        assets_verified=int8(s["assets_verified"]),
        frontend_wasm_verified=int8(s["frontend_wasm_verified"]),
        ext_deploy_task_id=s["ext_deploy_task_id"],
        expected_step_count=nat32(s["expected_step_count"]),
        registry_canister_id=s["registry_canister_id"],
        error=s["error"],
        created_at=nat64(s["created_at"]),
        completed_at=nat64(s["completed_at"]),
    )


def _serialize_deploy_task(task: DeployTask) -> DeployTaskView:
    steps = sorted(task.steps, key=lambda s: int(s.idx or 0))
    step_views = []
    completed = 0
    for step in steps:
        st = step.status or "pending"
        if st == "completed":
            completed += 1
        step_views.append(DeployStepView(
            idx=nat32(int(step.idx or 0)),
            kind=str(step.kind or ""),
            label=str(step.label or ""),
            status=st,
            error=str(step.error or "")[:500],
        ))
    total = len(step_views)
    return DeployTaskView(
        task_id=str(task.name or ""),
        status=str(task.status or "queued"),
        steps=step_views,
        completed_count=nat32(completed),
        total_count=nat32(total),
    )


def _upsert_job_ref(job: DeploymentJob) -> None:
    if job is None or not (job.name or "").strip():
        return
    ref = DeploymentJobRef["name", job.name]
    if ref is None:
        ref = DeploymentJobRef(name=job.name)
    ref.caller_principal = job.caller_principal or ""
    ref.created_at = int(job.created_at or 0)


def _delete_job_ref(job_id: text) -> None:
    ref = DeploymentJobRef["name", (job_id or "").strip()]
    if ref is not None:
        ref.delete()


_backfill_job_ref_resume = ""


def _backfill_job_refs_batch(schedule_next: bool = True) -> None:
    """Populate DeploymentJobRef rows in small batches (post-upgrade / timer)."""
    global _backfill_job_ref_resume
    resume = (_backfill_job_ref_resume or "").strip()
    passed = not resume
    processed = 0
    last_id = ""
    for job in DeploymentJob.instances():
        jid = job.name or ""
        if not jid:
            continue
        if not passed:
            if jid == resume:
                passed = True
            continue
        if DeploymentJobRef["name", jid] is None:
            _upsert_job_ref(job)
        _resolve_job_realm_name(job)
        last_id = jid
        processed += 1
        if processed >= 25:
            break
    if processed >= 25:
        _backfill_job_ref_resume = last_id
        if schedule_next:
            ic.set_timer(Duration(1), _backfill_job_refs_batch)
    else:
        _backfill_job_ref_resume = ""
        _log.info("job ref backfill complete")


def _schedule_job_ref_backfill() -> None:
    ic.set_timer(Duration(0), _backfill_job_refs_batch)


@update
def backfill_job_refs_batch() -> text:
    """Controller-only: advance one job-ref backfill batch (for migration)."""
    if not ic.is_controller(ic.caller()):
        return '{"ok":false,"error":"controller only"}'
    _backfill_job_refs_batch(schedule_next=False)
    done = not (_backfill_job_ref_resume or "")
    return json.dumps({"ok": True, "done": done, "resume": _backfill_job_ref_resume or ""})

# ── Endpoints ──────────────────────────────────────────────────────────

@init
def _on_init(config_json: text = "") -> None:
    if config_json and config_json.strip():
        try:
            apply_installer_config(json.loads(config_json))
            _log.info(f"init installer config: {installer_config_payload()}")
        except Exception as e:
            _log.error(f"init installer config failed: {e}")
    _reindex_job_status()
    _arm_provision_heartbeat()
    _log.info("init")

@post_upgrade
def _on_post_upgrade() -> None:
    _log.info("post_upgrade — resuming in-flight deploys")
    _reindex_job_status()
    _resume_pending_settlements()  # before the interrupted retries, which arm their own
    _end_interrupted_retries()
    _resume_in_flight()
    _schedule_job_ref_backfill()
    _arm_provision_heartbeat()

@query
def status() -> GetStatusResult:
    return {"Ok": StatusRecord(
        version="VERSION_PLACEHOLDER", commit="COMMIT_HASH_PLACEHOLDER",
        commit_datetime="COMMIT_DATETIME_PLACEHOLDER", status="ok",
    )}

@query
def http_request(req: HttpRequest) -> HttpResponseIncoming:
    """Upgrade to an update call so the /version response is certified."""
    return {
        "status_code": 200,
        "headers": [],
        "body": b"",
        "streaming_strategy": None,
        "upgrade": True,
    }

@update
def http_request_update(req: HttpRequest) -> HttpResponseIncoming:
    """Serve GET /version (build provenance) over the IC HTTP interface."""
    return version_http_response(req)

@query
def health() -> HealthView:
    return HealthView(ok=True, canister="realm_installer")

def _cycles_preflight_gen(manifest: dict, cfg: InstallerConfig):
    """Query conductor + file_registry balances and return a preflight error or None."""
    casals_id = (cfg.casals_canister_id or "").strip()
    if not casals_id:
        return None

    casals = CasalsService(Principal.from_str(casals_id))
    cycles_res: CallResult = yield casals.cycles_get(json.dumps({"canister": FILE_REGISTRY_CANISTER_NAME}))
    cycles_report = parse_cycles_report(unwrap_call_result(cycles_res))

    network = (manifest.get("network") or "").strip()
    file_registry_id = resolve_file_registry_id(
        manifest,
        network=network,
        configured_id=(cfg.file_registry_id or "").strip() or configured_file_registry_id(network),
    )
    file_registry_cycles = None
    if file_registry_id:
        try:
            status_call: CallResult = yield management_canister.canister_status(
                {"canister_id": Principal.from_str(file_registry_id)})
            status_data = unwrap_call_result(status_call)
            if isinstance(status_data, dict) and status_data.get("cycles") is not None:
                file_registry_cycles = int(status_data["cycles"])
        except Exception as e:
            _log.warning(
                f"cycles preflight: canister_status for file_registry {file_registry_id} "
                f"unavailable ({e}); falling back to Casals cached report"
            )
    else:
        _log.info("cycles preflight: no file_registry id in manifest/config; skipping direct balance read")

    return check_cycles_preflight(
        cycles_report,
        casals_canister_id=casals_id,
        required_conductor_cycles=estimate_conductor_cycles_required(manifest),
        file_registry_cycles=file_registry_cycles,
        file_registry_id=file_registry_id,
        file_registry_min_cycles=configured_cycle_threshold_cycles(),
    )


_DAY_S = 86_400
_DELETED_JOBS_KEPT = 1000  # the newest; the oldest go first
# A failed job whose retry waits for the registry to take its credits again (retry_deployment).
RETRYING = "retrying"


def _subnet_id(entry) -> str:
    """A subnet's id from an entry of the conductor's ``subnet_list``: the id, or a record that names it."""
    if isinstance(entry, str):
        return entry.strip()
    if isinstance(entry, dict):
        for key in ("id", "subnet_id", "subnet", "principal"):
            if isinstance(entry.get(key), str):
                return entry[key].strip()
    return ""


def _placement_problem(casals_block):
    """Generator: why the placement an ordinary request asks for (``casals.subnet_type``, ``casals.subnet``) is
    refused, or "". The choice is the founder's, so it is kept or refused, never dropped: a subnet type must be one
    the installer offers (``allowed_subnet_types``), and a subnet one the conductor lists (``subnet_list``, and its
    ``creatable_subnets`` too when it gives them)."""
    cas = casals_block if isinstance(casals_block, dict) else {}
    subnet_type, subnet = cas.get("subnet_type"), cas.get("subnet")
    if subnet_type not in (None, ""):
        offered = configured_subnet_types()
        if not isinstance(subnet_type, str) or subnet_type.strip() not in offered:
            choose = f"Automatic or {', '.join(offered)}" if offered else "Automatic"
            return f"subnet type {subnet_type!r} is not offered here: choose {choose}"
    if subnet in (None, ""):
        return ""
    if not isinstance(subnet, str):
        return "the subnet is not a subnet id: choose Automatic or a subnet the wizard lists"
    unread = "the list of subnets could not be read; try again in a minute"
    casals_id = (_config().casals_canister_id or "").strip()
    if not casals_id:
        return unread
    try:
        reply = reply_json.loads(unwrap_call_result(
            (yield CasalsService(Principal.from_str(casals_id)).subnet_list("{}"))))
    except Exception:
        return unread
    if not isinstance(reply, dict) or reply.get("ok") is False or not isinstance(reply.get("subnets"), list):
        return unread
    listed = {_subnet_id(e) for e in reply["subnets"]}
    creatable = reply.get("creatable_subnets")
    if subnet.strip() not in listed or (isinstance(creatable, list)
                                        and subnet.strip() not in {_subnet_id(e) for e in creatable}):
        return f"subnet {subnet.strip()} is not one the platform places realms on: choose Automatic or a subnet the wizard lists"
    return ""


def _end_interrupted_retries() -> None:
    """After an upgrade no retry is still waiting for the registry: each job left "retrying" is failed again, and its
    credits, which the registry may have taken again, are given back."""
    for job in list(DeploymentJob.instances()):
        if (job.status or "") == RETRYING:
            job.status = "failed"
            job.settlement_notified = 0
            job.settlement_attempts = 0
            jlog(job.name).warning("its retry was interrupted by an upgrade: failed again, its credits given back")
            schedule_registry_settlement(job.name, success=False, reason="the retry was interrupted by an upgrade")


def _recorded_stand(canister_ids: dict) -> str:
    """The stand of the deployment that built the realm whose backend ``canister_ids`` names, as its job keeps it, or
    "" when no job of this installer built it."""
    backend = ((canister_ids or {}).get("backend") or "").strip()
    if not backend:
        return ""
    for job in DeploymentJob.instances():
        if (job.backend_canister_id or "") == backend and (job.status or "") == "completed":
            try:
                return ((json.loads(job.manifest_json or "{}").get("casals") or {}).get("stand") or "").strip()
            except ValueError:
                return ""
    return ""


def _stand_of_job(job) -> str:
    """The Casals stand the job provisions into, as its manifest keeps it, or ""."""
    try:
        return str((json.loads(job.manifest_json or "{}").get("casals") or {}).get("stand") or "")
    except ValueError:
        return ""


def _remember_deleted_job(job) -> None:
    """Keep what the limit and an operator need of ``job`` before its row goes (``DeletedJob``)."""
    label = public_job_label(job.name or "")
    if DeletedJob["name", label] is None:
        DeletedJob(name=label, requester=(job.caller_principal or "")[:64], status=(job.status or "")[:32],
                   stand="" if int(job.realm_launched or 0) else _stand_of_job(job)[:128],
                   backend_canister_id=(job.backend_canister_id or "")[:64],
                   failed_at=int(job.completed_at or job.created_at or 0), deleted_at=now_s())
    kept = sorted(DeletedJob.instances(), key=lambda d: int(d.deleted_at or 0))
    for old in kept[:max(0, len(kept) - _DELETED_JOBS_KEPT)]:
        old.delete()


def _failed_in_the_last_day(requester: str) -> list:
    """When ``requester``'s jobs failed in the last day, oldest first: the jobs that are there and the ones deleted."""
    since = now_s() - _DAY_S
    times = [int(j.completed_at or j.created_at or 0) for j in DeploymentJob.instances()
             if (j.caller_principal or "") == requester and (j.status or "") in ("failed", "failed_verification")]
    times += [int(d.failed_at or 0) for d in DeletedJob.instances()
              if (d.requester or "") == requester and (d.status or "") in ("failed", "failed_verification")]
    return sorted(t for t in times if t > since)


def _requester_limit_problem(requester: str, new_job: bool) -> str:
    """Why ``requester`` may not start a deployment now, or "": a job of theirs is in progress (``max_jobs_in_progress``
    at once), or, for a new job (never a retry), ``max_failed_jobs_per_day`` of theirs failed in the last day. A
    controller of the installer is not limited."""
    requester = (requester or "").strip()
    try:
        if requester and ic.is_controller(Principal.from_str(requester)):
            return ""
    except Exception:
        pass
    cfg = _config()
    mine = [j for j in DeploymentJob.instances() if (j.caller_principal or "") == requester]
    in_progress = [j for j in mine if (j.status or "pending") not in _JOB_TERMINAL_STATUSES]
    most = int(cfg.max_jobs_in_progress or 0)
    if most and len(in_progress) >= most:
        return (f"you have {len(in_progress)} deployment{'s' if len(in_progress) > 1 else ''} in progress; "
                f"wait until {'they finish' if len(in_progress) > 1 else 'it finishes'}, then try again")
    most_failed = int(cfg.max_failed_jobs_per_day or 0)
    if new_job and most_failed:
        failed = _failed_in_the_last_day(requester)
        if len(failed) >= most_failed:
            wait_h = max(1, -(-(failed[-most_failed] + _DAY_S - now_s()) // 3600))
            return (f"{len(failed)} of your deployments failed in the last day: retry one of them from your "
                    f"dashboard, or start a new one in about {wait_h} hour{'s' if wait_h > 1 else ''}")
    return ""


def _caller_may_report() -> bool:
    return can_report_on_job(
        caller=str(ic.caller()),
        casals_principal=(_config().casals_canister_id or "").strip(),
        is_controller=ic.is_controller(ic.caller()),
    )


def _caller_is_registry_or_controller() -> bool:
    return is_registry_or_controller(
        caller=str(ic.caller()),
        registry_principal=(_config().registry_principal or "").strip(),
        is_controller=ic.is_controller(ic.caller()),
    )


@update
def enqueue_deployment(manifest_json: text) -> Async[ResultEnqueue]:
    try:
        if not _caller_is_registry_or_controller():
            return ResultEnqueue(Err=ie("unauthorized: controller or configured registry only"))
        manifest = json.loads(manifest_json)
        network = manifest.get("network", "")
        realm_name = (manifest.get("realm") or {}).get("name", "unknown")
        registry_id = (manifest.get("registry_canister_id") or "").strip()
        requester = (manifest.get("requesting_principal") or str(ic.caller())).strip()
        canister_ids = manifest.get("canister_ids", {})
        caller_is_controller = ic.is_controller(ic.caller())
        if not caller_is_controller:
            # Before any call: the packages' list, the packages, the cycles check and the realm's own setting all read
            # the installer's file registry, never a canister an ordinary request names.
            for block in (manifest, manifest.get("infra") if isinstance(manifest.get("infra"), dict) else {}):
                block.pop("file_registry_canister_id", None)
            cfg = _config()
            configured_over_manifest(
                manifest, marketplace_id=configured_marketplace_id(), registry_id=(cfg.registry_principal or "").strip(),
                portal_url=(cfg.portal_url or "").strip().rstrip("/"), platform=configured_gos_environment(),
            )
            network = manifest.get("network", "")  # the job keeps the network its realm records
        if not caller_is_controller and not names_only_own_canisters(
            named_ids=canister_ids,
            own_canister_ids=canisters_of_requester(list(DeploymentJob.instances()), requester),
        ):
            return ResultEnqueue(Err=ie("canister_ids may only name canisters of your own realms"))

        # An order its list does not allow is refused here, so request_deployment answers with the reason before it
        # holds any credits and no job is stored; the check runs again before the stand and after it.
        problem = packages_lock.order_problem(manifest)
        if not problem and not caller_is_controller:
            problem = _requester_limit_problem(requester, new_job=True)
        if not problem and not caller_is_controller:
            problem = yield from _placement_problem(manifest.get("casals"))
        if not problem:
            problem = yield from _order_problem(manifest)
        if problem:
            return ResultEnqueue(Err=ie(problem))

        realm_info = manifest.get("realm", {})
        ext_count = len(realm_info.get("extensions") or [])
        codex_info = realm_info.get("codex")
        _log.info(f"enqueue: realm='{realm_name}' network={network} manifest_len={len(manifest_json)} extensions={ext_count} codex={bool(codex_info)}")
        _log.info(f"enqueue: realm_info keys={list(realm_info.keys())}")

        # The job id's random part, before anything is stored: whoever holds the id may follow the job.
        try:
            secret = unwrap_call_result((yield management_canister.raw_rand()))
        except Exception as e:
            _log.error(f"enqueue: raw_rand failed: {e}")
            secret = None
        if not isinstance(secret, (bytes, bytearray, list)) or len(secret) < 16:
            return ResultEnqueue(Err=ie("no random bytes for a job id; nothing was stored, try again"))

        epoch_s = ic.time() // 1_000_000_000
        # Manual UTC datetime from epoch — no stdlib time/datetime needed
        s = epoch_s
        DAYS_PER_400Y = 146097
        days = s // 86400
        rem = s % 86400
        hh = rem // 3600
        mm = (rem % 3600) // 60
        ss = rem % 60
        days += 719468  # shift epoch from 1970 to 0000-03-01
        era = days // DAYS_PER_400Y
        doe = days - era * DAYS_PER_400Y
        yoe = (doe - doe // 1460 + doe // 36524 - doe // 146096) // 365
        y = yoe + era * 400
        doy = doe - (365 * yoe + yoe // 4 - yoe // 100)
        mp = (5 * doy + 2) // 153
        d = doy - (153 * mp + 2) // 5 + 1
        m = mp + (3 if mp < 10 else -9)
        if m <= 2:
            y += 1
        ts = "%04d%02d%02d%02d%02d%02d" % (y, m, d, hh, mm, ss)
        job_id = new_job_id(timestamp=ts, realm_name=realm_name, requester=requester, secret=bytes(secret))
        expected_hashes = manifest.get("expected_hashes", {})
        cfg = _config()
        cas = manifest.get("casals") if isinstance(manifest.get("casals"), dict) else None
        if not caller_is_controller:
            # Every job of an ordinary requester gets a stand of its own, in the configured section: one the job
            # names, or one without a casals block (named after the realm), could be the platform's or another's.
            # Of the block a request sends, only the founder's placement stays: a subnet or a subnet type, which
            # _placement_problem checked. The section is the configured one and the stand is the job's own.
            cas = {k: v for k, v in (cas or {}).items() if k in ("subnet", "subnet_type") and v}
            cas["section"] = (cfg.casals_section or "Deployments").strip()
            if (manifest.get("deploy_mode") or "").strip() == "upgrade":
                cas["stand"] = _recorded_stand(canister_ids)
                if not cas["stand"]:
                    return ResultEnqueue(Err=ie(
                        "no deployment of this installer built these canisters, so it has no stand to upgrade"))
            else:
                cas["stand"] = stand_for_new_job(requested="", realm_slug=_slugify(realm_name), job_id=job_id,
                                                 enqueuer_is_controller=False)
            manifest["casals"] = cas
        elif cas is not None:
            # Stored with the job so every later pass (re-kick, retry, destroy) finds the same stand.
            cas["stand"] = stand_for_new_job(requested=cas.get("stand"), realm_slug=_slugify(realm_name),
                                             job_id=job_id, enqueuer_is_controller=True)
        casals_manifest = bool(manifest.get("casals"))
        manifest_json = json.dumps(manifest, separators=(",", ":"))
        problem = problem_before_build(manifest, manifest_json)
        if problem:
            return ResultEnqueue(Err=ie(problem))
        canister_ids = manifest.get("canister_ids") or {}
        expected_steps = _count_expected_steps(
            manifest,
            canister_ids.get("backend", ""),
            canister_ids.get("frontend", ""),
        )
        provision_via_casals = bool(int(cfg.provision_via_casals or 0))

        preflight_err = None
        if casals_manifest and provision_via_casals:
            preflight_err = yield from _cycles_preflight_gen(manifest, cfg)
            if preflight_err:
                jlog(job_id).error(f"cycles preflight rejected: {preflight_err}")

        # Checked after the preflight awaits, with none before the job is created. Jobs of the same requester
        # and realm name in the same second share a public label, and so a stand (stand_for_new_job): the
        # second waits, as when they shared an id.
        label = public_job_label(job_id)
        if any(public_job_label(job.name or "") == label for job in DeploymentJob.instances()):
            return ResultEnqueue(Err=ie("a deployment with this job id already exists; retry in a second"))
        # Again here, with no await before the job is stored: requests sent together all passed the first check.
        busy = "" if caller_is_controller else _requester_limit_problem(requester, new_job=True)
        if busy:
            return ResultEnqueue(Err=ie(busy))

        if preflight_err:
            initial_status = "failed"
            _create_job(
                name=job_id, status=initial_status, realm_name=realm_name[:128],
                caller_principal=requester,
                manifest_json=manifest_json[:8190], network=network,
                backend_canister_id=canister_ids.get("backend", ""),
                frontend_canister_id=canister_ids.get("frontend", ""),
                registry_canister_id=registry_id,
                expected_wasm_hash=expected_hashes.get("backend_wasm", ""),
                expected_frontend_wasm_hash=expected_hashes.get("frontend_wasm", ""),
                expected_step_count=expected_steps,
                error=preflight_err[:1990],
                created_at=now_s(),
                completed_at=now_s(),
                enqueued_by_controller=1 if caller_is_controller else 0,
                stand_claim="" if caller_is_controller else "pending",
            )
            _upsert_job_ref(DeploymentJob["name", job_id])
            schedule_registry_settlement(job_id, success=False, reason=preflight_err)
            return ResultEnqueue(Ok=EnqueueOk(
                job_id=job_id, status=initial_status, realm_name=realm_name, network=network,
            ))

        initial_status = "provisioning" if casals_manifest else "pending"
        _create_job(
            name=job_id, status=initial_status, realm_name=realm_name[:128],
            caller_principal=requester,
            manifest_json=manifest_json[:8190], network=network,
            backend_canister_id=canister_ids.get("backend", ""),
            frontend_canister_id=canister_ids.get("frontend", ""),
            registry_canister_id=registry_id,
            expected_wasm_hash=expected_hashes.get("backend_wasm", ""),
            expected_frontend_wasm_hash=expected_hashes.get("frontend_wasm", ""),
            expected_step_count=expected_steps,
            created_at=now_s(),
            enqueued_by_controller=1 if caller_is_controller else 0,
            stand_claim="" if caller_is_controller else "pending",
        )
        _upsert_job_ref(DeploymentJob["name", job_id])
        has_hashes = bool(expected_hashes.get("backend_wasm") or expected_hashes.get("frontend_wasm"))
        jlog(job_id).info(f"enqueued for '{realm_name}' on {network} (extensions={ext_count}, codex={bool(codex_info)}, cli_hashes={has_hashes})")
        if should_kick_provision_on_enqueue(
            casals_manifest=casals_manifest,
            provision_via_casals=provision_via_casals,
        ):
            _schedule_provision_kick(job_id, 0)
            jlog(job_id).info("immediate Casals provision kick scheduled")
        return ResultEnqueue(Ok=EnqueueOk(
            job_id=job_id, status=initial_status, realm_name=realm_name, network=network,
        ))
    except Exception as e:
        return ResultEnqueue(Err=ie(str(e), traceback.format_exc()[-1500:]))

@update
def take_pre_upgrade_snapshot(args: text) -> Async[ResultTakeSnapshot]:
    """Take an IC canister snapshot before upgrading the backend WASM.

    Called by Casals or a controller before the backend WASM is installed.
    The snapshot is stored on the job so it can be loaded on failure or
    deleted on success. The ``backend_canister_id`` it is given is taken as the
    job's, unchecked, because only Casals or a controller may call this.
    """
    try:
        params = json.loads(args)
        job_id = (params.get("job_id") or "").strip()
        backend_id = (params.get("backend_canister_id") or "").strip()
        if not job_id:
            return ResultTakeSnapshot(Err=ie("job_id required"))
        if not backend_id:
            return ResultTakeSnapshot(Err=ie("backend_canister_id required"))

        if not _caller_may_report():
            return ResultTakeSnapshot(Err=ie("unauthorized: controller or Casals only"))
        list(DeploymentJob.instances())
        job = DeploymentJob["name", job_id]
        if job is None:
            return ResultTakeSnapshot(Err=ie(f"unknown job_id: {job_id}"))
        if (job.status or "pending") != "pending":
            return ResultTakeSnapshot(Err=ie(f"job in '{job.status}', expected 'pending'"))

        manifest = json.loads(job.manifest_json or "{}")
        if manifest.get("skip_snapshot"):
            job.skip_snapshot = 1
            jlog(job_id).info("snapshot skipped per manifest flag")
            return ResultTakeSnapshot(Ok=TakeSnapshotOk(
                job_id=job_id, snapshot_id="", skipped=True,
            ))

        jlog(job_id).info(f"taking pre-upgrade snapshot of {backend_id}")
        snapshot_result: CallResult = yield management_canister.take_canister_snapshot(
            {"canister_id": Principal.from_str(backend_id)})
        inner = unwrap_call_result(snapshot_result)

        snap_id_raw = inner.get("id") if isinstance(inner, dict) else getattr(inner, "id", None)
        if snap_id_raw is None:
            return ResultTakeSnapshot(Err=ie("snapshot response missing id"))

        if isinstance(snap_id_raw, bytes):
            snap_id_hex = snap_id_raw.hex()
        elif isinstance(snap_id_raw, list):
            snap_id_hex = bytes(snap_id_raw).hex()
        else:
            snap_id_hex = str(snap_id_raw).replace("0x", "")

        job.snapshot_id = snap_id_hex
        job.snapshot_taken = 1
        jlog(job_id).info(f"snapshot taken: {snap_id_hex}")

        return ResultTakeSnapshot(Ok=TakeSnapshotOk(
            job_id=job_id, snapshot_id=snap_id_hex, skipped=False,
        ))
    except Exception as e:
        _log.error(f"take_pre_upgrade_snapshot error: {e}")
        return ResultTakeSnapshot(Err=ie(str(e), traceback.format_exc()[-1500:]))

@query
def get_pending_deployments() -> ResultPendingJobs:
    """Pending jobs with their manifests (controller only: manifests are not public)."""
    try:
        if not ic.is_controller(ic.caller()):
            return ResultPendingJobs(Err=ie("unauthorized: controller only"))
        list(DeploymentJob.instances())
        pending = []
        for job in DeploymentJob.instances():
            if (job.status or "pending") == "pending":
                pending.append(PendingJobEntry(job=_job_to_view(job), manifest=job.manifest_json or "{}"))
        pending.sort(key=lambda e: int(e.job.created_at))
        return ResultPendingJobs(Ok=PendingJobsOk(jobs=pending, count=nat32(len(pending))))
    except Exception as e:
        return ResultPendingJobs(Err=ie(str(e)))

def _caller_may_follow(job) -> bool:
    """``can_follow_job`` for the caller. A job the caller may not follow is answered as unknown."""
    return can_follow_job(job_id=job.name or "", caller=str(ic.caller()), owner=job.caller_principal or "",
                          is_controller=ic.is_controller(ic.caller()))


@query
def get_deployment_job_status(job_id: text) -> ResultJobIdStatus:
    try:
        job = DeploymentJob["name", job_id]
        if job is None or not _caller_may_follow(job):
            return ResultJobIdStatus(Err=ie(f"unknown job_id: {job_id}"))
        return ResultJobIdStatus(Ok=_job_to_view(job))
    except Exception as e:
        return ResultJobIdStatus(Err=ie(str(e)))

def _job_of_task(task):
    """The job ``task`` belongs to (``task_owner_job``): the one it was made from, or for a task id of the old
    wall-clock kind, for a controller only, the one found among every job."""
    own = DeploymentJob["name", task.name[len("deploy_"):]] if (task.name or "").startswith("deploy_") else None
    if own is not None:
        return task_owner_job([own], task.name, task.target_canister_id)
    if ic.is_controller(ic.caller()):
        return task_owner_job(DeploymentJob.instances(), task.name, task.target_canister_id)
    return None


@query
def get_deploy_task_status(job_id: text) -> ResultDeployTaskStatus:
    """Return the bootstrap/extension steps of a deployment job (if started).

    Takes a **job id**. A deploy task id is accepted too, since operators reach
    for the id they see on the card; it is resolved back to its owning job, the
    job it was made from (``deploy_task_id``). A task id of the old wall-clock
    kind names no job: only for a controller is every job searched for its owner.
    """
    try:
        job = DeploymentJob["name", job_id]
        if job is None:
            direct = DeployTask["name", job_id]
            if direct is not None:
                job = _job_of_task(direct)
        if job is None or not _caller_may_follow(job):
            return ResultDeployTaskStatus(Err=ie(f"unknown job_id: {job_id}"))
        task_id = (job.ext_deploy_task_id or "").strip()
        expected = int(job.expected_step_count or 0)
        if not task_id:
            return ResultDeployTaskStatus(Ok=DeployTaskView(
                task_id="",
                status="none",
                steps=[],
                completed_count=nat32(0),
                total_count=nat32(expected),
            ))
        task = DeployTask["name", task_id]
        if task is None:
            return ResultDeployTaskStatus(Ok=DeployTaskView(
                task_id=task_id,
                status="missing",
                steps=[],
                completed_count=nat32(0),
                total_count=nat32(expected),
            ))
        if not task_belongs_to_job(task.target_canister_id, job.backend_canister_id):
            # Two jobs once shared a task name and this card showed the other
            # realm's failed steps. Report the mismatch instead of the lie.
            return ResultDeployTaskStatus(Ok=DeployTaskView(
                task_id=task_id,
                status="foreign",
                steps=[],
                completed_count=nat32(0),
                total_count=nat32(expected),
            ))
        return ResultDeployTaskStatus(Ok=_serialize_deploy_task(task))
    except Exception as e:
        return ResultDeployTaskStatus(Err=ie(str(e)))

@query
def get_deployment_manifest(job_id: text) -> ResultJobManifest:
    """Return the deployment manifest JSON for a job (owner or controller)."""
    try:
        caller = str(ic.caller())
        job = DeploymentJob["name", job_id]
        if job is None:
            return ResultJobManifest(Err=ie(f"unknown job_id: {job_id}"))
        if not can_view_deployment_manifest(
            caller=caller,
            owner=job.caller_principal or "",
            is_controller=ic.is_controller(ic.caller()),
        ):
            return ResultJobManifest(Err=ie("only the job owner or a controller may view the manifest"))
        return ResultJobManifest(Ok=job.manifest_json or "{}")
    except Exception as e:
        return ResultJobManifest(Err=ie(str(e)))

_LIST_JOBS_MAX = 50


@query
def list_deployment_jobs(offset: Opt[nat32] = None, limit: Opt[nat32] = None) -> ResultJobsList:
    """Return deployment jobs for the caller.

    Non-controllers receive only their own jobs. Results are capped at 50 per
    call; controllers may page via optional offset/limit.
    """
    try:
        caller = str(ic.caller())
        is_admin = ic.is_controller(ic.caller())
        off = int(offset or 0) if offset is not None else 0
        page_size = int(limit or _LIST_JOBS_MAX) if limit is not None else _LIST_JOBS_MAX
        if page_size > _LIST_JOBS_MAX:
            page_size = _LIST_JOBS_MAX
        if off < 0:
            off = 0

        matched = []
        for ref in DeploymentJobRef.instances():
            if not is_admin and (ref.caller_principal or "") != caller:
                continue
            matched.append(ref)

        matched.sort(key=lambda r: int(r.created_at or 0), reverse=True)
        total = len(matched)
        matched = matched[off:off + page_size]

        jobs = []
        for ref in matched:
            job = DeploymentJob["name", ref.name]
            if job is not None:
                jobs.append(_job_to_view(job))
        return ResultJobsList(Ok=JobsListOk(jobs=jobs, count=nat32(total)))
    except Exception as e:
        return ResultJobsList(Err=ie(str(e)))

@update
def cancel_deployment(job_id: text) -> ResultJobCancel:
    try:
        if not _caller_is_registry_or_controller():
            return ResultJobCancel(Err=ie("unauthorized: controller or configured registry only"))
        list(DeploymentJob.instances())
        job = DeploymentJob["name", job_id]
        if job is None:
            return ResultJobCancel(Err=ie(f"unknown job_id: {job_id}"))
        prev = job.status or "pending"
        if prev in _JOB_TERMINAL_STATUSES:
            return ResultJobCancel(Ok=JobStatusAck(job_id=job_id, prev_status=prev, status=prev, noop=True))
        if prev not in ("pending", "provisioning"):
            return ResultJobCancel(Err=ie(f"cannot cancel '{prev}' job"))
        job.status = "cancelled"
        job.error = "cancelled"
        job.completed_at = now_s()
        schedule_registry_settlement(job_id, success=False, reason="cancelled")
        return ResultJobCancel(Ok=JobStatusAck(job_id=job_id, prev_status=prev, status="cancelled", noop=False))
    except Exception as e:
        return ResultJobCancel(Err=ie(str(e)))


@query
def list_abandoned_stands() -> text:
    """Controller-only: the stands no finished realm uses, newest first (``stand``, ``job``, ``requester``,
    ``status``, ``backend_canister_id``, ``failed_at``, ``deleted_at``): those of jobs their owners deleted, and those
    a failed or cancelled job built for itself (``deleted_at`` 0), whose realm may hold its founder's rights while
    the job's credits were given back. Nothing removes such a stand; a retry that completes takes it off the list. The
    stand of a failed job whose realm had launched is in use, so it is not listed."""
    if not ic.is_controller(ic.caller()):
        return json.dumps({"success": False, "error": "unauthorized: controller only"})
    rows = [
        {"stand": d.stand or "", "job": d.name or "", "requester": d.requester or "", "status": d.status or "",
         "backend_canister_id": d.backend_canister_id or "", "failed_at": int(d.failed_at or 0),
         "deleted_at": int(d.deleted_at or 0)}
        for d in DeletedJob.instances() if d.stand
    ]
    rows += [
        {"stand": _stand_of_job(j), "job": public_job_label(j.name or ""), "requester": j.caller_principal or "",
         "status": j.status or "", "backend_canister_id": j.backend_canister_id or "",
         "failed_at": int(j.completed_at or j.created_at or 0), "deleted_at": 0}
        for j in _jobs_with_status(*_JOB_DELETABLE_STATUSES)
        if (j.stand_claim or "") == "created" and not int(j.realm_launched or 0)
    ]
    rows.sort(key=lambda r: r["deleted_at"] or r["failed_at"], reverse=True)
    return json.dumps({"success": True, "stands": rows})


@update
def finalize_deployment(job_id: text) -> ResultJobCancel:
    """Controller-only: mark a job completed and clear residual step errors.

    Use when the realm is already registered (slug claimed) but the job is
    stuck in ``registering`` or ``completed`` with an error string — the
    portal treats any error as unfinished.
    """
    try:
        if not ic.is_controller(ic.caller()):
            return ResultJobCancel(Err=ie("unauthorized: controller only"))
        list(DeploymentJob.instances())
        job = DeploymentJob["name", job_id]
        if job is None:
            return ResultJobCancel(Err=ie(f"unknown job_id: {job_id}"))
        prev = job.status or "pending"
        job.status = "completed"
        job.error = ""
        if not int(job.completed_at or 0):
            job.completed_at = now_s()
        schedule_registry_settlement(job_id, success=True)
        jlog(job_id).info(f"finalized by controller (was {prev})")
        return ResultJobCancel(Ok=JobStatusAck(
            job_id=job_id, prev_status=prev, status="completed", noop=prev == "completed",
        ))
    except Exception as e:
        return ResultJobCancel(Err=ie(str(e)))

@update
def delete_deployment_job(job_id: text) -> ResultJobCancel:
    """Remove a terminal failed deployment record. Only the job owner may delete."""
    try:
        caller = str(ic.caller())
        job = DeploymentJob["name", job_id]
        if job is None:
            return ResultJobCancel(Err=ie(f"unknown job_id: {job_id}"))
        if (job.caller_principal or "") != caller:
            return ResultJobCancel(Err=ie("only the job owner may delete this deployment"))
        prev = job.status or "pending"
        if prev not in _JOB_DELETABLE_STATUSES:
            return ResultJobCancel(Err=ie(f"cannot delete job with status '{prev}'"))
        if _settlement_pending(job):  # its credits would never be given back
            return ResultJobCancel(Err=ie("the failure is still being settled with the registry; "
                                          "delete it in a few minutes"))
        _remember_deleted_job(job)
        job.delete()
        _delete_job_ref(job_id)
        jlog(job_id).info("deleted by its owner")
        return ResultJobCancel(Ok=JobStatusAck(job_id=job_id, prev_status=prev, status="deleted", noop=False))
    except Exception as e:
        return ResultJobCancel(Err=ie(str(e)))


def _parse_registry_remove_result(raw) -> None:
    """Raise on registry remove_realm failure (Ok/Err variant or JSON text)."""
    if raw is None:
        raise RuntimeError("empty registry response")
    if isinstance(raw, dict):
        if raw.get("Err"):
            raise RuntimeError(str(raw["Err"]))
        if raw.get("Ok") is not None:
            return
        if raw.get("success") is False:
            raise RuntimeError(str(raw.get("error") or "registry remove failed"))
        return
    if isinstance(raw, (bytes, bytearray)):
        raw = raw.decode("utf-8", errors="replace")
    if isinstance(raw, str):
        try:
            data = reply_json.loads(raw)
            if isinstance(data, dict) and data.get("success") is False:
                raise RuntimeError(str(data.get("error") or "registry remove failed"))
        except json.JSONDecodeError:
            pass
        return
    if hasattr(raw, "Err") and getattr(raw, "Err", None):
        raise RuntimeError(str(raw.Err))
    return


def _parse_ic_text_json(raw) -> dict:
    """Parse JSON returned from another canister's ``text`` endpoint via ``call_raw``."""
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, (bytes, bytearray)):
        raw = ic.candid_decode(raw)
    if isinstance(raw, (list, tuple)) and raw:
        raw = raw[0]
    s = str(raw or "").strip()
    if s.startswith("(") and ")" in s:
        inner = s[1:s.rfind(")")].strip().rstrip(",").strip()
        if inner.startswith('"') and inner.endswith('"'):
            try:
                inner_text = reply_json.loads(inner)
                if isinstance(inner_text, str):
                    s = inner_text
            except json.JSONDecodeError:
                pass
    return reply_json.loads(s or "{}")


def _method_missing(error) -> bool:
    text = str(error)
    return "no update method" in text or "no query method" in text or "method not found" in text.lower()


def _fetch_realm_stage_gen(backend_id: text, manifest: dict):
    """The realm's lifecycle stage: its ``status`` from ``read("realm_info")`` on Realms GOS,
    ``realm_stage`` from ``get_runtime_flags`` on Monad GOS."""
    # A backend without the method is a half-destroyed sweep shell from an
    # aborted destroy (or a pre-stage build): alpha.
    if uses_realms_bootstrap(manifest):
        try:
            reply, error = yield from _realm_call(backend_id, "realm_info", {}, query=True)
        except Exception as e:
            if _method_missing(e):
                return "alpha"
            raise
        if error:
            raise RuntimeError(f"failed to read realm stage: {error}")
        return ((reply.get("realm") or {}).get("status") or "alpha").strip().lower()

    flags_res: CallResult = yield ic.call_raw(
        Principal.from_str(backend_id), "get_runtime_flags",
        ic.candid_encode("()"), 1,
    )
    try:
        raw = unwrap_call_result(flags_res)
    except Exception as e:
        if _method_missing(e):
            return "alpha"
        raise
    data = _parse_ic_text_json(raw)
    if not data.get("success", True):
        raise RuntimeError(data.get("error") or "failed to read realm stage")
    return (data.get("realm_stage") or "alpha").strip().lower()


def _destroy_realm_canisters_gen(job, job_id: text, backend_id: text, frontend_id: text):
    """Tear down realm canisters via Casals so cycles are drained back into its
    treasury before deletion. Refuses when Casals is unset — the IC burns a
    deleted canister's remaining cycles, so raw delete is never used."""
    manifest = json.loads(job.manifest_json or "{}")
    cfg = _config()
    casals_id = require_casals_for_destroy(cfg.casals_canister_id)

    cas = manifest.get("casals", {}) or {}
    realm_info = manifest.get("realm", {}) or {}
    realm_name = realm_info.get("name") or job.name or ""
    stand = (cas.get("stand") or _slugify(realm_name)).strip()

    casals = CasalsService(Principal.from_str(casals_id))
    tree = _casals_ok((yield casals.orchestra_get(json.dumps({}))))
    stand = stand_of_canister(tree, backend_id) or stand
    payload = {
        "stand": stand,
        "backend_canister_id": backend_id,
        "frontend_canister_id": frontend_id,
    }
    destroy_res: CallResult = yield casals.stand_destroy(json.dumps(payload))
    parsed = _casals_ok(destroy_res)
    errors = parsed.get("errors") or []
    reclaimed = int(parsed.get("total_cycles_reclaimed") or 0)
    jlog(job_id).info(
        f"casals stand_destroy stand={stand} "
        f"total_cycles_reclaimed={reclaimed} "
        f"canisters={len(parsed.get('destroyed') or [])} failed={len(errors)}"
    )
    if errors:
        raise RuntimeError(f"casals could not destroy all canisters: {errors}")


# What the owner of a realm reads when the conductor will not destroy its stand: the installer holds no stand.delete,
# and the stand's canisters belong to its baton once built. Nothing has changed by then.
DESTROY_UNAVAILABLE = "Deleting a realm isn't available yet. Nothing was changed."
_CONDUCTOR_KEEPS_THE_STAND = ("needs stand.delete", "not the conductor; the conductor cannot destroy it")


@update
def destroy_realm_job(job_id: text) -> Async[ResultJobCancel]:
    """Destroy an alpha-stage realm owned by the caller.

    Deregisters the realm from the registry (including federation slugs) and
    destroys backend/frontend canisters via Casals when configured so cycles
    return to the Casals treasury. Only completed deployments still in the alpha
    lifecycle stage qualify.
    """
    try:
        caller = str(ic.caller())
        job = DeploymentJob["name", job_id]
        if job is None:
            return ResultJobCancel(Err=ie(f"unknown job_id: {job_id}"))
        if (job.caller_principal or "") != caller:
            return ResultJobCancel(Err=ie("only the job owner may destroy this realm"))
        prev = job.status or "pending"
        if prev != "completed":
            return ResultJobCancel(Err=ie(f"cannot destroy job with status '{prev}'"))

        backend_id = (job.backend_canister_id or "").strip()
        if not backend_id:
            return ResultJobCancel(Err=ie("deployment has no backend canister id"))

        stage = yield from _fetch_realm_stage_gen(backend_id, json.loads(job.manifest_json or "{}"))
        if stage != "alpha":
            return ResultJobCancel(Err=ie(
                f"cannot destroy realm in '{stage}' stage; only alpha realms can be destroyed"
            ))

        frontend_id = (job.frontend_canister_id or "").strip()
        try:
            yield from _destroy_realm_canisters_gen(job, job_id, backend_id, frontend_id)
        except RuntimeError as e:
            if not any(reason in str(e) for reason in _CONDUCTOR_KEEPS_THE_STAND):
                raise
            jlog(job_id).warning(f"destroy refused by the conductor: {str(e)[:300]}")
            return ResultJobCancel(Err=ie(DESTROY_UNAVAILABLE))

        reg_id = (job.registry_canister_id or "").strip()
        if reg_id:
            registry = RealmRegistryService(Principal.from_str(reg_id))
            remove_res: CallResult = yield registry.remove_realm(backend_id)
            _parse_registry_remove_result(unwrap_call_result(remove_res))

        job.delete()
        _delete_job_ref(job_id)
        jlog(job_id).info("destroyed alpha realm at its owner's request")
        return ResultJobCancel(Ok=JobStatusAck(
            job_id=job_id, prev_status=prev, status="destroyed", noop=False,
        ))
    except Exception as e:
        return ResultJobCancel(Err=ie(str(e), traceback.format_exc()[-1500:]))

@update
def report_deployment_failure(args: text) -> ResultReportFailure:
    try:
        params = json.loads(args)
        job_id = (params.get("job_id") or "").strip()
        err = (params.get("error") or "deployment failed")[:1990]
        if not job_id:
            return ResultReportFailure(Err=ie("job_id required"))
        if not _caller_may_report():
            return ResultReportFailure(Err=ie("unauthorized: controller or Casals only"))
        list(DeploymentJob.instances())
        job = DeploymentJob["name", job_id]
        if job is None:
            return ResultReportFailure(Err=ie(f"unknown: {job_id}"))
        prev = job.status or "pending"
        if prev in _JOB_TERMINAL_STATUSES:
            return ResultReportFailure(Ok=JobStatusAck(job_id=job_id, prev_status=prev, status=prev, noop=True))
        job.status = "failed"
        job.error = err
        job.completed_at = now_s()
        reg_id = (params.get("registry_canister_id") or "").strip()
        if reg_id and not (job.registry_canister_id or "").strip():
            job.registry_canister_id = reg_id

        if int(job.snapshot_taken or 0) == 1 and (job.snapshot_id or "").strip():
            _schedule_snapshot_rollback(job_id)

        schedule_registry_settlement(job_id, success=False, reason=err)
        return ResultReportFailure(Ok=JobStatusAck(job_id=job_id, prev_status=prev, status="failed", noop=False))
    except Exception as e:
        return ResultReportFailure(Err=ie(str(e)))

# ── On-chain provisioning via Casals (opt-in) ──────────────────────────

# unicodedata is not compiled into the Basilisk canister build, so accents are folded by hand.
_ASCII_FOLD = str.maketrans({
    **{c: "a" for c in "àáâãäåāăą"}, **{c: "c" for c in "çćĉċč"}, **{c: "e" for c in "èéêëēĕėęě"},
    **{c: "i" for c in "ìíîïĩīĭįı"}, **{c: "n" for c in "ñńņňŉ"}, **{c: "o" for c in "òóôõöøōŏő"},
    **{c: "u" for c in "ùúûüũūŭůűų"}, **{c: "y" for c in "ýÿŷ"}, **{c: "s" for c in "śŝşšß"},
    **{c: "z" for c in "źżž"}, **{c: "g" for c in "ĝğġģ"}, **{c: "l" for c in "ĺļľŀł"},
    **{c: "r" for c in "ŕŗř"}, **{c: "d" for c in "ďđ"}, **{c: "t" for c in "ţťŧ"},
    "æ": "ae", "œ": "oe", "·": "",
})


def _slugify(name: str) -> str:
    out = []
    for ch in (name or "").lower().translate(_ASCII_FOLD):
        if ch.isascii() and ch.isalnum():
            out.append(ch)
        elif ch in (" ", "_", "-") and out and out[-1] != "-":
            out.append("-")
    s = "".join(out).strip("-")
    return s or "realm"


def _casals_ok(call_result):
    """Unwrap a CasalsService CallResult into its parsed JSON dict, raising on a
    transport error or a Casals-level {"ok": false}."""
    text_resp = unwrap_call_result(call_result)
    data = reply_json.loads(text_resp if isinstance(text_resp, str) else json.dumps(text_resp))
    if isinstance(data, dict) and data.get("ok") is False:
        raise RuntimeError(f"casals: {data.get('error', 'unknown error')}")
    return data


def _casals_find_canister(tree: dict, stand: str, canister_name: str) -> str:
    """Look up an existing Casals canister id by stand + logical name."""
    for sec in tree.get("sections") or []:
        for st in sec.get("stands") or []:
            if (st.get("name") or "").strip() != stand:
                continue
            for c in st.get("canisters") or []:
                if (c.get("name") or "").strip() == canister_name:
                    return (c.get("canister_id") or "").strip()
    return ""


@update
def configure(args: text) -> text:
    """Controller-only descriptor config: registry_backend_id, file_registry_id,
    casals_canister_id, casals_section, portal_url, provision_via_casals."""
    try:
        if not ic.is_controller(ic.caller()):
            return json.dumps({"success": False, "error": "Only controllers can configure the installer"})
        params = json.loads(args) if args else {}
        apply_installer_config(params)
        payload = installer_config_payload()
        _log.info(f"configure: {payload}")
        return json.dumps(payload)
    except Exception as e:
        return json.dumps({"success": False, "error": str(e)})


@query
def get_installer_config() -> text:
    try:
        return json.dumps(installer_config_payload())
    except Exception as e:
        return json.dumps({"success": False, "error": str(e)})


@update
def set_casals_config(args: text) -> ResultCasalsConfig:
    """Controller-only. Configure (and enable/disable) the on-chain Casals
    provisioning path. Args (JSON):
    {provision_via_casals?: bool, casals_canister_id?, casals_section?,
     registry_principal?}."""
    try:
        if not ic.is_controller(ic.caller()):
            return ResultCasalsConfig(Err=ie("unauthorized: controller only"))
        params = json.loads(args) if args else {}
        apply_installer_config(params)
        cfg = _config()
        return ResultCasalsConfig(Ok=_casals_config_view(cfg))
    except Exception as e:
        return ResultCasalsConfig(Err=ie(str(e), traceback.format_exc()[-1500:]))


def _casals_config_view(cfg) -> CasalsConfigView:
    return CasalsConfigView(
        provision_via_casals=bool(cfg.provision_via_casals),
        casals_canister_id=cfg.casals_canister_id or "",
        casals_section=cfg.casals_section or "Deployments",
        registry_principal=cfg.registry_principal or "",
    )


@query
def get_casals_config() -> ResultCasalsConfig:
    try:
        return ResultCasalsConfig(Ok=_casals_config_view(_config()))
    except Exception as e:
        return ResultCasalsConfig(Err=ie(str(e)))


def _mark_provision_failed(job_id: str, reason: str):
    try:
        j = DeploymentJob["name", job_id]
        if j:
            _fail_job(j, reason or "deployment failed")
    except Exception:
        pass


def _schedule_provision_kick(job_id: str, delay_s: int = 0):
    def _kick_runner(kick_job_id: str):
        yield from provision_kick_runner(
            kick_job_id,
            run_gen=_provision_via_casals_gen,
            mark_failed=_mark_provision_failed,
            log_info=lambda msg: jlog(kick_job_id).info(msg),
            log_error=lambda msg: jlog(kick_job_id).error(msg),
        )

    _schedule_provision_kick_impl(
        job_id,
        set_timer=ic.set_timer,
        duration=Duration,
        delay_s=delay_s,
        runner=_kick_runner,
    )


def _job_last_activity_s(job) -> int:
    return max(int(job.completed_at or 0), int(job.created_at or 0))


def _reconcile_stranded_extension_jobs() -> None:
    """Fail jobs stuck in ``extensions`` that nothing can advance any more.

    Not a retry — the opposite. A job whose deploy task is gone, belongs to
    another realm (a task-id collision), or finished without ever settling this
    job cannot progress, yet its card animates as if it were working. Marking
    it failed with the reason releases the credit hold, tells the user the
    truth, and makes an explicit ``retry_deployment`` possible, which resumes.
    """
    try:
        for job in _jobs_with_status("extensions"):
            if provision_lock_is_fresh(job, now_s=now_s()):
                continue
            recorded = (job.ext_deploy_task_id or "").strip()
            reason = extensions_stall_reason(
                task=DeployTask["name", recorded] if recorded else None,
                backend_canister_id=job.backend_canister_id or "",
                recorded_task_id=recorded,
                now_s=now_s(),
                last_activity_s=_job_last_activity_s(job),
            )
            if not reason:
                continue
            jlog(job.name).error(f"stranded in extensions: {reason}")
            _mark_provision_failed(job.name, reason)
    except Exception as e:
        _log.error(f"extensions reconcile: {e}")


_job_status_index_ready = False


def _reindex_job_status() -> bool:
    """Index the jobs that predate the status index; True once every job is in it.

    Resumable batches, idempotent. Runs at init and after every upgrade, before the heartbeat is armed.
    """
    global _job_status_index_ready
    try:
        cursor = 1
        while cursor:
            cursor = DeploymentJob.rebuild_field_index("status", from_id=cursor)
        _job_status_index_ready = True
    except Exception as e:
        _log.error(f"job status index: {e}")
    return _job_status_index_ready


def _create_job(**fields) -> DeploymentJob:
    """Store a new job and put it in the status index.

    ic-python-db indexes a property when it changes, and a status equal to the
    property's default ("pending") is not a change, so the constructor alone
    would leave a new pending job out of the index the heartbeat reads.
    """
    job = DeploymentJob(**fields)
    DeploymentJob.db().field_index_add(
        DeploymentJob.get_full_type_name(), "status", str(job.status), job._id,
    )
    return job


def _jobs_with_status(*statuses: str) -> list:
    """The jobs whose status is one of ``statuses``.

    Read through the status index, so the cost follows the jobs in flight, not
    the table: the heartbeat used to load every job, task and step ever run,
    every 10 minutes, on every environment. If the index cannot be built, fall
    back to that full scan rather than leave jobs unattended.
    """
    if not (_job_status_index_ready or _reindex_job_status()):
        return [job for job in DeploymentJob.instances() if (job.status or "pending") in statuses]
    found = []
    for status in statuses:
        cursor = 1
        while cursor:
            page, cursor = DeploymentJob.find_by("status", status, from_id=cursor, count=50)
            found.extend(page)
    return found


def _arm_provision_heartbeat(delay_s: int = 0):
    """Periodic fallback: re-kick any job still in ``pending``/``provisioning``."""
    interval = int(delay_s) if delay_s else PROVISION_HEARTBEAT_INTERVAL_S

    def _tick():
        try:
            cfg = _config()
            if int(cfg.provision_via_casals or 0):
                for job_id in provisioning_job_ids_for_heartbeat(
                    _jobs_with_status(*HEARTBEAT_RETRY_STATUSES),
                    terminal_statuses=_JOB_TERMINAL_STATUSES,
                    now_s=now_s(),
                ):
                    _schedule_provision_kick(job_id, 0)
            _reconcile_stranded_extension_jobs()
        except Exception as e:
            _log.error(f"provision heartbeat: {e}")
        _arm_provision_heartbeat()

    ic.set_timer(Duration(interval), _tick)


def _provision_via_casals_gen(job_id: str):
    """Internal Casals provisioning generator (no caller auth — timer/heartbeat only)."""
    cfg = _config()
    if not int(cfg.provision_via_casals or 0):
        raise RuntimeError("on-chain Casals provisioning is disabled")
    casals_id = (cfg.casals_canister_id or "").strip()
    if not casals_id:
        raise RuntimeError("casals_canister_id not configured")

    list(DeploymentJob.instances())
    job = DeploymentJob["name", job_id]
    if job is None:
        raise RuntimeError(f"unknown job_id: {job_id}")
    status = job.status or "pending"
    if status not in ("pending", "provisioning"):
        # A failed job stays failed. Reopening it here is what let the
        # heartbeat replay a whole bootstrap against an already-created stand.
        # ``retry_deployment`` is the one door in, and it resumes. A job that
        # has moved on (extensions, registering, completed) was taken by another
        # pass; arriving late is not a failure of the job.
        raise JobNotProvisioning(f"job in '{job.status}', expected 'pending' or 'provisioning'")

    claim_provision_lock(job, now_s=now_s())
    try:
        # The stand is declared and built before the deploy task exists, so an
        # existing task id means the provisioning half already succeeded:
        # resume the bootstrap instead of going back to Casals.
        if bootstrap_already_started(job.backend_canister_id, job.ext_deploy_task_id):
            if _resume_deploy_task(job):
                job.status = "extensions"
                jlog(job_id).info(
                    "canisters already provisioned; resumed the deploy task without "
                    "re-running Casals provisioning"
                )
                return _provision_ok_for_job(job_id, job)
        result = yield from _provision_via_casals_body(job_id, job, cfg, casals_id)
        return result
    finally:
        clear_provision_lock(job)


_STAND_READY_RECHECK_S = 30


def _provision_via_casals_body(job_id: str, job: DeploymentJob, cfg: InstallerConfig, casals_id: str):
    """Declare the realm stand and, once the conductor has built it, bootstrap it.

    Every canister of a stand (baton, backend, frontend) is
    declared by the section's ``stand_template`` in the sheet — WASMs, install
    args, controllers, ``/canister_ids.js``, commanders. The installer's whole
    Casals interaction is ``stand_create`` plus reading ``orchestra_get`` until the
    members it needs are installed; the conductor converges on its own timer.
    """
    manifest = json.loads(job.manifest_json or "{}")
    cas = manifest.get("casals", {}) or {}
    realm_info = manifest.get("realm", {}) or {}
    realm_name = realm_info.get("name") or job.name
    network = (manifest.get("network") or "").strip()

    section = (cas.get("section") or cfg.casals_section or "Deployments").strip()
    stand = (cas.get("stand") or _slugify(realm_name)).strip()
    subnet, subnet_type = casals_placement_from_cfg(cas)

    casals = CasalsService(Principal.from_str(casals_id))

    tree_res: CallResult = yield casals.orchestra_get(json.dumps({"stand": stand}))
    tree = _casals_ok(tree_res)
    # Once declared, the stand's creation cost is already spent; re-checking it on every re-kick fails healthy jobs.
    if not stand_declared(tree, stand):
        # The check enqueue_deployment ran, on the same file registry: the stored manifest names one only when a
        # controller enqueued the job.
        preflight_err = yield from _cycles_preflight_gen(manifest, cfg)
        if preflight_err:
            raise RuntimeError(preflight_err)
        # What the list and the order decide is checked before a canister exists; the same check runs again once the
        # stand is built (_start_extensions_for_job), for a list that stopped being readable and for a resumed job.
        problem = yield from _order_problem(manifest)
        if problem:
            jlog(job_id).error(problem)
            _fail_job(job, problem)
            return _provision_ok_for_job(job_id, job)

    # 1. Declare the stand. Idempotent: on an existing stand this is a member
    # union and answers created=false, so a re-kick converges instead of failing.
    # The job is read again first: it may have been cancelled or failed during the awaits above, and then nothing
    # is built for it.
    current = DeploymentJob["name", job_id]
    if current is None or (current.status or "pending") not in ("pending", "provisioning"):
        jlog(job_id).info(f"job is {current.status if current else 'gone'}: no stand is declared for it")
        return _provision_ok_for_job(job_id, current or job)
    stand_args = build_stand_create_args(section, stand, f"realm {realm_name}", subnet, subnet_type)
    stand_res: CallResult = yield casals.stand_create(json.dumps(stand_args))
    created = _casals_ok(stand_res).get("created")
    jlog(job_id).info(
        f"stand '{stand}' declared in '{section}' (created={created}, "
        f"subnet={subnet or '–'}, subnet_type={subnet_type or '–'})"
    )
    owner = DeploymentJob["name", job_id] or job
    if (owner.stand_claim or "") == "pending":
        if created is True:
            owner.stand_claim = "created"
        else:
            reason = f"stand '{stand}' existed before this job; it is not this job's: nothing was recorded"
            _fail_job(owner, reason)
            jlog(job_id).error(reason)
            return _provision_ok_for_job(job_id, owner)

    # 2. Wait until the conductor has installed the canisters and finished
    # uploading the frontend. ``installed`` is only the wasm. ``built`` is
    # the plan with nothing left, including /index.html.
    # Re-read: stand_create above clears a stopped build's error and re-arms it.
    tree_res = yield casals.orchestra_get(json.dumps({"stand": stand}))
    tree = _casals_ok(tree_res)
    required = stand_required_members(stand)
    ready, missing = stand_readiness(tree, stand, required)
    if not missing:
        gate, detail = stand_build_gate(tree, stand)
        if gate == "failed":
            job.assets_verified = 0
            reason = f"stand '{stand}' did not finish: {detail}"
            _fail_job(job, reason)
            jlog(job_id).error(reason)
            return _provision_ok_for_job(job_id, job)
        if gate == "waiting":
            missing = [detail]
    if missing:
        jlog(job_id).info(
            f"stand '{stand}' not ready yet (waiting for {', '.join(missing)}); "
            f"re-checking in {_STAND_READY_RECHECK_S}s"
        )
        if _set_job_status(job, "provisioning"):
            job.provision_recheck_at = now_s() + _STAND_READY_RECHECK_S
            _schedule_provision_kick(job_id, _STAND_READY_RECHECK_S)
        return _provision_ok_for_job(job_id, job)

    backend_id = ready[f"{stand}-backend"]
    frontend_id = ready[f"{stand}-frontend"]
    held_by_others = canisters_of_other_requesters(list(DeploymentJob.instances()), job.caller_principal or "")
    if {backend_id, frontend_id} & held_by_others:
        # Never record another requester's canisters: registration and "own realm" checks trust the job's ids.
        _fail_job(job, f"stand '{stand}' belongs to another requester")
        jlog(job_id).error(job.error)
        return _provision_ok_for_job(job_id, job)
    job.backend_canister_id = backend_id
    job.frontend_canister_id = frontend_id
    # Reached only after stand_build_gate says built, so the frontend files
    # including /index.html have been synced. The modules are the sheet's; their hashes are not compared here.
    job.wasm_verified = NOT_CHECKED
    job.frontend_wasm_verified = NOT_CHECKED
    job.assets_verified = 1
    job.registry_canister_id = job.registry_canister_id or (manifest.get("registry_canister_id") or "").strip()
    jlog(job_id).info(
        f"stand '{stand}' installed: backend={backend_id} frontend={frontend_id}"
    )

    # 3. Domain tail: bootstrap (setup_install, setup_infrastructure with the
    # stand's baton, grant_frontend_access) then optional codex/extension
    # installs, then registration.
    if not _set_job_status(job, "extensions"):
        return _provision_ok_for_job(job_id, job)  # ended while the stand was being read
    jlog(job_id).info("entering bootstrap/extensions phase (casals path)")
    yield from _start_extensions_for_job(job, manifest, stand_baton_id(stand, ready), casals_id, stand)

    return ProvisionOk(
        job_id=job_id, status=job.status or "", stand=stand,
        backend_canister_id=backend_id, frontend_canister_id=frontend_id,
    )


def _provision_ok_for_job(job_id: str, job: DeploymentJob) -> ProvisionOk:
    manifest = json.loads(job.manifest_json or "{}")
    cas = manifest.get("casals", {}) or {}
    realm_info = manifest.get("realm", {}) or {}
    stand = (cas.get("stand") or _slugify(realm_info.get("name") or job.name)).strip()
    return ProvisionOk(
        job_id=job_id,
        status=job.status or "",
        stand=stand,
        backend_canister_id=job.backend_canister_id or "",
        frontend_canister_id=job.frontend_canister_id or "",
    )


@update
def retry_deployment(job_id: text) -> Async[ResultProvision]:
    """Resume a failed deployment job (owner or controller).

    The pass picks up where the job stopped: canisters that exist are reused,
    completed bootstrap steps are kept, and only the steps that failed run
    again. It cannot fix a failure that needs someone else to act first (a
    missing asset-canister permission grant, say) — it will fail the same way,
    which is the honest outcome.

    The failure refunded the credit hold, so the registry takes it again first
    (and refuses when the balance is short). A retry that succeeds is then
    charged once, like a first attempt; one that fails is refunded again.
    """
    try:
        caller = str(ic.caller())
        job = DeploymentJob["name", job_id]
        if job is None:
            return ResultProvision(Err=ie(f"unknown job_id: {job_id}"))
        is_owner = (job.caller_principal or "") == caller
        if not (ic.is_controller(ic.caller()) or is_owner):
            return ResultProvision(Err=ie("unauthorized: controller or job owner only"))
        prev = (job.status or "pending").lower()
        if prev != "failed":
            return ResultProvision(Err=ie(f"cannot retry job with status '{prev}'"))
        if not ic.is_controller(ic.caller()):
            busy = _requester_limit_problem(job.caller_principal or "", new_job=False)
            if busy:
                return ResultProvision(Err=ie(busy))
        if _settlement_pending(job):
            # The failure's refund may still arrive after the hold is taken again.
            return ResultProvision(Err=ie("the failure is still being settled with the registry; retry in a few minutes"))
        # The turn is the job's before the registry is asked: "retrying" counts as in progress, the heartbeat does not
        # pick it up, and the job is neither deleted nor retried again until the registry has answered. So nothing
        # refuses the retry once the registry has taken the credits again. A new run starts: a settlement armed for an
        # earlier one changes nothing from now on.
        job.status = RETRYING
        job.retries = int(job.retries or 0) + 1
        reg_id = (job.registry_canister_id or "").strip()
        if reg_id and not int(job.enqueued_by_controller or 0):  # a controller's job holds no credits
            registry = RealmRegistryService(Principal.from_str(reg_id))
            try:
                result = yield registry.deployment_retried(job_id, (job.caller_principal or "").strip())
                reply = reply_json.loads(unwrap_call_result(result) or "{}")
            except Exception as e:
                # No answer: the registry may have taken the credits again. The job fails again and its failure is
                # settled, which gives them back if it did and does nothing if it did not.
                back = DeploymentJob["name", job_id]
                if back is not None and (back.status or "") == RETRYING:
                    back.status = "failed"
                    back.settlement_notified = 0
                    back.settlement_attempts = 0
                    schedule_registry_settlement(job_id, success=False,
                                                 reason="the retry got no answer from the registry")
                return ResultProvision(Err=ie(f"the registry did not answer the retry ({str(e)[:200]}); "
                                              "nothing was retried, and any credits it took are given back unless the "
                                              "realm has launched"))
            if not (isinstance(reply, dict) and reply.get("success")):
                back = DeploymentJob["name", job_id]
                if back is not None and (back.status or "") == RETRYING:
                    back.status = "failed"  # the registry refused and took nothing: the job is as it was
                return ResultProvision(Err=ie(str((reply or {}).get("error") or "the registry refused")))
        job = DeploymentJob["name", job_id]
        if job is None or (job.status or "") != RETRYING:  # a controller acted on it meanwhile
            return ResultProvision(Err=ie("the job changed while the retry was being settled; look again"))
        # The next outcome settles again. Same job_id; keep last error so the
        # card can show auto/manual retry.
        job.settlement_notified = 0
        job.settlement_attempts = 0
        job.settlement_due = 0
        job.status = "provisioning"
        _schedule_provision_kick(job_id, 0)
        return ResultProvision(Ok=_provision_ok_for_job(job_id, job))
    except Exception as e:
        return ResultProvision(Err=ie(str(e)))


@update
def provision_via_casals(job_id: text) -> Async[ResultProvision]:
    """Drive on-chain provisioning of a pending job through Casals: declare the
    realm stand (``stand_create``) and, once the conductor has built it from the
    section's ``stand_template``, hand off to the same domain tail as the
    off-chain path (bootstrap -> extensions/codices -> registration -> credit
    settlement). While the stand is still being built the job stays in
    ``provisioning`` and re-checks itself every 30 s.

    Opt-in: returns Err unless InstallerConfig.provision_via_casals is set.
    The manifest's optional `casals` block is {section?, stand?, subnet?, subnet_type?}.
    """
    try:
        cfg = _config()
        caller = str(ic.caller())
        reg_principal = (cfg.registry_principal or "").strip()
        if not (ic.is_controller(ic.caller()) or (reg_principal and caller == reg_principal)):
            return ResultProvision(Err=ie("unauthorized: controller or configured registry only"))
        result = yield from _provision_via_casals_gen(job_id)
        return ResultProvision(Ok=result)
    except ProvisionSkipped as e:
        return ResultProvision(Err=ie(str(e)))
    except Exception as e:
        _mark_provision_failed(job_id, str(e))
        return ResultProvision(Err=ie(str(e), traceback.format_exc()[-1500:]))

@update
def report_canister_ready(args: text) -> Async[ResultReportReady]:
    job_id = ""
    try:
        params = json.loads(args)
        job_id = params.get("job_id", "")
        if not job_id:
            return ResultReportReady(Err=ie("job_id required"))
        if not _caller_may_report():
            return ResultReportReady(Err=ie("unauthorized: controller or Casals only"))
        list(DeploymentJob.instances())
        job = DeploymentJob["name", job_id]
        if job is None:
            return ResultReportReady(Err=ie(f"unknown: {job_id}"))
        if (job.status or "pending") != "pending":
            return ResultReportReady(Err=ie(f"job in '{job.status}', expected 'pending'"))

        backend_id = params.get("backend_canister_id", "")
        frontend_id = params.get("frontend_canister_id", "")

        manifest = json.loads(job.manifest_json or "{}")
        deploy_scope = manifest.get("deploy_scope", "both")

        if deploy_scope == "both" and (not backend_id or not frontend_id):
            return ResultReportReady(Err=ie("canister IDs required"))
        if deploy_scope == "backend_only" and not backend_id:
            return ResultReportReady(Err=ie("backend_canister_id required"))
        if deploy_scope == "frontend_only" and not frontend_id:
            return ResultReportReady(Err=ie("frontend_canister_id required"))

        if backend_id:
            job.backend_canister_id = backend_id
        if frontend_id:
            job.frontend_canister_id = frontend_id
        job.registry_canister_id = params.get("registry_canister_id", job.registry_canister_id or "")
        job.status = "verifying"

        deployer_hash = params.get("actual_wasm_hash", "")
        if deployer_hash and not job.expected_wasm_hash:
            _log.warning("No CLI-provided expected_wasm_hash; falling back to deployer-reported hash")
            job.expected_wasm_hash = deployer_hash

        wasm_verified = False
        if deploy_scope == "frontend_only" or not backend_id:
            job.wasm_verified = NOT_CHECKED  # no backend to compare
        else:
            try:
                status_call: CallResult = yield management_canister.canister_status(
                    {"canister_id": Principal.from_str(backend_id)})
                status_data = unwrap_call_result(status_call)
                mh = (status_data or {}).get("module_hash") if isinstance(status_data, dict) else None
                if mh is not None:
                    actual = mh.hex() if isinstance(mh, bytes) else (bytes(mh).hex() if isinstance(mh, list) else str(mh).replace("0x", ""))
                    job.actual_wasm_hash = actual
                    expected = (job.expected_wasm_hash or "").lower()
                    if expected and expected != actual.lower():
                        job.wasm_verified = -1
                        if _set_job_status(job, "failed_verification"):  # unless it ended during the read
                            job.error = f"WASM mismatch: expected {expected}, got {actual}"
                            job.completed_at = now_s()
                            schedule_registry_settlement(job_id, success=False, reason=job.error)
                        return ResultReportReady(Ok=ReportReadyOk(
                            job_id=job_id, status="failed_verification", wasm_verified=False,
                            actual_wasm_hash=actual, extensions_started=False,
                            expected_wasm_hash=expected, failed_verification=True,
                        ))
                    job.wasm_verified = 1
                    wasm_verified = True
                else:
                    job.wasm_verified = NOT_CHECKED  # no module hash to compare
            except Exception:
                job.wasm_verified = NOT_CHECKED  # its status could not be read: nothing was compared

        return ResultReportReady(Ok=ReportReadyOk(
            job_id=job_id, status=job.status, wasm_verified=wasm_verified,
            actual_wasm_hash=job.actual_wasm_hash or "",
            extensions_started=False, expected_wasm_hash=job.expected_wasm_hash or "",
            failed_verification=False,
        ))
    except Exception as e:
        if job_id:
            try:
                j = DeploymentJob["name", job_id]
                if j and (j.status or "") not in _JOB_TERMINAL_STATUSES:
                    j.status = "failed"
                    j.error = str(e)[:1990]
                    j.completed_at = now_s()
                    schedule_registry_settlement(job_id, success=False, reason=j.error)
            except Exception:
                pass
        return ResultReportReady(Err=ie(str(e), traceback.format_exc()[-1500:]))

@update
def report_frontend_verified(args: text) -> Async[ResultReportFrontend]:
    try:
        params = json.loads(args)
        job_id = params.get("job_id", "")
        assets_hash = (params.get("assets_hash") or "").strip().lower()
        frontend_wasm_hash = (params.get("frontend_wasm_hash") or "").strip().lower()
        if not job_id:
            return ResultReportFrontend(Err=ie("job_id required"))
        if not _caller_may_report():
            return ResultReportFrontend(Err=ie("unauthorized: controller or Casals only"))
        list(DeploymentJob.instances())
        job = DeploymentJob["name", job_id]
        if job is None:
            return ResultReportFrontend(Err=ie(f"unknown: {job_id}"))
        if (job.status or "") in _JOB_TERMINAL_STATUSES:
            return ResultReportFrontend(Err=ie(f"job terminal: {job.status}"))

        failed = False

        # --- Verify frontend canister WASM module hash ---
        if frontend_wasm_hash and not job.expected_frontend_wasm_hash:
            _log.warning("No CLI-provided expected_frontend_wasm_hash; falling back to deployer-reported hash")
            job.expected_frontend_wasm_hash = frontend_wasm_hash
        frontend_id = job.frontend_canister_id or ""
        fe_wasm_verified = False
        if frontend_id:
            try:
                status_call: CallResult = yield management_canister.canister_status(
                    {"canister_id": Principal.from_str(frontend_id)})
                status_data = unwrap_call_result(status_call)
                mh = (status_data or {}).get("module_hash") if isinstance(status_data, dict) else None
                if mh is not None:
                    actual_fe = mh.hex() if isinstance(mh, bytes) else (bytes(mh).hex() if isinstance(mh, list) else str(mh).replace("0x", ""))
                    job.actual_frontend_wasm_hash = actual_fe
                    expected_fe = (job.expected_frontend_wasm_hash or "").lower()
                    if expected_fe and expected_fe != actual_fe.lower():
                        job.frontend_wasm_verified = -1
                        if _set_job_status(job, "failed_verification"):  # unless it ended during the read
                            job.error = f"frontend WASM mismatch: expected {expected_fe}, got {actual_fe}"[:1990]
                            job.completed_at = now_s()
                            schedule_registry_settlement(job_id, success=False, reason=job.error)
                        failed = True
                    else:
                        job.frontend_wasm_verified = 1
                        fe_wasm_verified = True
                else:
                    job.frontend_wasm_verified = NOT_CHECKED  # no module hash to compare
            except Exception as fe_err:
                jlog(job_id).error(f"frontend WASM not checked: {fe_err}")
                job.frontend_wasm_verified = NOT_CHECKED

        # --- Verify assets hash ---
        if not failed:
            job.actual_assets_hash = assets_hash
            expected = (job.expected_assets_hash or "").strip().lower()
            if expected and assets_hash and expected != assets_hash:
                job.assets_verified = -1
                if _set_job_status(job, "failed_verification"):  # unless it ended while the frontend was read
                    job.error = f"assets mismatch: expected {expected}, got {assets_hash}"[:1990]
                    job.completed_at = now_s()
                    schedule_registry_settlement(job_id, success=False, reason=job.error)
                failed = True
            else:
                job.assets_verified = 1
                manifest = json.loads(job.manifest_json or "{}")
                realm_info = manifest.get("realm", {})
                has_codex = manifest_has_codex_block(manifest)
                jlog(job_id).info(
                    f"frontend verified: has_codex_block={has_codex}, "
                    f"realm_info keys={list(realm_info.keys())}"
                )
                # The job may have ended while its frontend was read: a terminal status is final.
                if _set_job_status(job, "extensions"):
                    jlog(job_id).info("entering bootstrap/extensions phase")
                    yield from _start_extensions_for_job(job, manifest)

        return ResultReportFrontend(Ok=ReportFrontendOk(
            job_id=job_id, status=job.status or "",
            actual_assets_hash=assets_hash, assets_verified=int8(int(job.assets_verified or 0)),
            actual_frontend_wasm_hash=job.actual_frontend_wasm_hash or "",
            frontend_wasm_verified=fe_wasm_verified,
            failed_verification=failed,
        ))
    except Exception as e:
        return ResultReportFrontend(Err=ie(str(e), traceback.format_exc()[-1500:]))

@query
def get_canister_logs(from_entry: Opt[nat] = None, max_entries: Opt[nat] = None,
                      min_level: Opt[text] = None, logger_name: Opt[text] = None) -> Vec[PublicLogEntry]:
    """The installer's application log, for controllers. Anyone else gets an empty list: the type has no error."""
    if not ic.is_controller(ic.caller()):
        return []
    return [PublicLogEntry(timestamp=l["timestamp"], level=l["level"],
                           logger_name=l["logger_name"], message=l["message"], id=l["id"])
            for l in _get_canister_logs(from_entry=from_entry, max_entries=max_entries,
                                         min_level=min_level, logger_name=logger_name)]

# ── Lifecycle: resume in-flight deploys after upgrade ──────────────────

def _resume_in_flight():
    try:
        list(DeployStep.instances())
        by_target = {}
        for t in DeployTask.instances():
            if (t.status or "queued") in ("waiting", "queued", "running"):
                by_target.setdefault(t.target_canister_id, []).append(t)
        for tid, tasks in by_target.items():
            tasks.sort(key=lambda t: (0 if (t.status or "") in ("queued", "running") else 1, int(t.started_at or 0)))
            head = tasks[0]
            for s in head.steps:
                if s.status == "running":
                    s.status = "pending"
                    s.started_at = 0
            head.status = "queued"
            _schedule_step_runner(head.name, 0)
            for t in tasks[1:]:
                    t.status = "waiting"
    except Exception as e:
        _log.error(f"_resume_in_flight: {e}")
