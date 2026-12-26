"""Tests for immediate Casals provision kick scheduling and in-progress lock."""

from types import SimpleNamespace

import pytest

from installer_sim import in_order, installer_source
from provision_kick import (
    HEARTBEAT_RETRY_STATUSES,
    PROVISION_ACTIVE_STALE_S,
    PROVISION_HEARTBEAT_INTERVAL_S,
    ProvisionAlreadyInProgress,
    claim_provision_lock,
    clear_provision_lock,
    provision_kick_runner,
    provision_lock_is_fresh,
    provisioning_job_ids_for_heartbeat,
    schedule_provision_kick,
    should_kick_provision_on_enqueue,
)


NOW = 1_700_000_000


def _job(name="job_x", status="provisioning", active_at=0):
    return SimpleNamespace(name=name, status=status, provision_active_at=active_at)


def _kick(job_id, *passes):
    """Run one timer pass of the job: ``passes`` are called in it. Returns the failures marked and the lines logged."""
    failed, logs = [], []

    def run_gen(_job_id):
        for step in passes:
            step()
        yield

    list(provision_kick_runner(
        job_id,
        run_gen=run_gen,
        mark_failed=lambda jid, reason: failed.append((jid, reason)),
        log_info=lambda msg: logs.append(("info", msg)),
        log_error=lambda msg: logs.append(("error", msg)),
    ))
    return failed, logs


def test_should_kick_when_casals_manifest_and_flag_enabled():
    assert should_kick_provision_on_enqueue(casals_manifest=True, provision_via_casals=True)
    assert not should_kick_provision_on_enqueue(casals_manifest=True, provision_via_casals=False)
    assert not should_kick_provision_on_enqueue(casals_manifest=False, provision_via_casals=True)


def test_schedule_provision_kick_uses_zero_delay_timer():
    timer_calls = []
    ran = []

    def fake_set_timer(duration, callback):
        timer_calls.append((duration, callback))

    def fake_runner(job_id: str):
        ran.append(job_id)
        if False:
            yield

    schedule_provision_kick(
        "job_test_1",
        set_timer=fake_set_timer,
        duration=lambda s: s,
        delay_s=0,
        runner=fake_runner,
    )

    assert len(timer_calls) == 1
    duration, callback = timer_calls[0]
    assert duration == 0
    list(callback())
    assert ran == ["job_test_1"]


def test_heartbeat_interval_is_ten_minutes():
    assert PROVISION_HEARTBEAT_INTERVAL_S == 600


def test_the_heartbeat_kicks_waiting_jobs_without_a_fresh_lock():
    jobs = [
        _job("job_a", active_at=NOW - 60),
        _job("job_b", "pending"),
        _job("job_c", "extensions"),
        _job("job_d"),
        _job("job_e", active_at=NOW - PROVISION_ACTIVE_STALE_S - 1),
    ]
    ids = provisioning_job_ids_for_heartbeat(jobs, terminal_statuses=("failed", "completed"), now_s=NOW)
    assert ids == ["job_b", "job_d", "job_e"]


def test_heartbeat_never_reopens_a_failed_job():
    """A failed deploy is terminal.

    Re-kicking one replayed the whole bootstrap against a stand that already
    existed: `enter_setup` and `configure_canister_ids` failed on replay, and
    the failure that actually mattered (no ManagePermissions on the asset
    canister) sat behind "Retrying automatically". Recovery is an explicit
    retry_deployment, which resumes from the failed step.
    """
    terminal = ("failed", "failed_verification", "completed", "cancelled")
    jobs = [_job(f"job_{status}", status) for status in terminal]
    assert provisioning_job_ids_for_heartbeat(jobs, terminal_statuses=terminal, now_s=NOW) == []
    assert set(HEARTBEAT_RETRY_STATUSES) == {"pending", "provisioning"}


def test_claim_provision_lock_rejects_concurrent_pass():
    job = _job()
    claim_provision_lock(job, now_s=NOW)
    assert job.provision_active_at == NOW
    with pytest.raises(ProvisionAlreadyInProgress):
        claim_provision_lock(job, now_s=NOW + 5)
    assert job.provision_active_at == NOW


def test_claim_provision_lock_allows_stale_lock_takeover():
    job = _job(active_at=1_000)
    now = 1_000 + PROVISION_ACTIVE_STALE_S + 1
    claim_provision_lock(job, now_s=now)
    assert job.provision_active_at == now


def test_clear_provision_lock_resets_field():
    job = _job(active_at=99)
    clear_provision_lock(job)
    assert job.provision_active_at == 0
    assert not provision_lock_is_fresh(job, now_s=100)


def test_provision_kick_runner_marks_real_failures():
    def boom():
        raise RuntimeError("casals boom")

    failed, logs = _kick("job_fail", boom)
    assert failed == [("job_fail", "casals boom")]
    assert logs == [("error", "provision kick failed: casals boom")]


def test_concurrent_pass_first_claims_second_benign():
    """Two near-simultaneous kicks: the second pass is benign while the first holds the lock."""
    job = _job("job_race")
    claim_provision_lock(job, now_s=NOW)

    failed, logs = _kick("job_race", lambda: claim_provision_lock(job, now_s=NOW + 1))

    assert failed == []
    assert [level for level, _msg in logs] == ["info"]
    assert "already in progress" in logs[0][1]
    assert job.provision_active_at == NOW


PASS = "def _provision_via_casals_gen", "def _provision_via_casals_body"


def test_the_pass_gives_the_lock_back_whether_it_succeeds_or_fails():
    assert "    finally:\n        clear_provision_lock(" in installer_source(*PASS)


def test_provisioning_pass_does_not_reopen_a_failed_job():
    """Only pending/provisioning jobs are driven; a failed job needs an explicit retry."""
    gen = installer_source(*PASS)
    assert 'if status not in ("pending", "provisioning"):' in gen
    assert 'if status == "failed":' not in gen


def test_retry_keeps_error_and_resumes_instead_of_reprovisioning():
    """Retry must not wipe job.error — the portal shows it — and must resume."""
    retry = installer_source("def retry_deployment", "def provision_via_casals")
    assert 'job.error = ""' not in retry
    assert 'job.status = "provisioning"' in retry

    gen = installer_source(*PASS)
    assert "bootstrap_already_started" in gen
    assert "_resume_deploy_task" in gen


def test_cycles_preflight_skipped_once_stand_is_declared():
    """Re-kicks while the stand builds must not demand the creation cost again."""
    body = installer_source("def _provision_via_casals_body", "def _provision_ok_for_job")
    assert in_order(body, "if not stand_declared(tree, stand):", "_cycles_preflight_gen(manifest, cfg)",
                    "casals.stand_create(", "stand_build_gate(")
    assert body.index("casals.stand_create(") < body.rindex("casals.orchestra_get(") < body.index("stand_build_gate(")


def test_the_installer_reads_its_stand_not_the_whole_orchestra():
    """Conductor list ops are paged; the installer asks for its one stand and the file-registry row."""
    src = installer_source()
    assert 'casals.orchestra_get("{}")' not in src and 'casals.cycles_get("{}")' not in src
    assert src.count('casals.orchestra_get(json.dumps({"stand": stand}))') == 2
    # One cycles check, at enqueue and before the stand alike (_cycles_preflight_gen).
    assert src.count('casals.cycles_get(json.dumps({"canister": FILE_REGISTRY_CANISTER_NAME}))') == 1
    assert src.count("yield from _cycles_preflight_gen(manifest, cfg)") == 2


def test_deploy_task_id_is_not_minted_from_the_clock():
    """Wall-clock task ids collided across stands provisioned in the same round."""
    assert '"deploy_%d" % ic.time()' not in installer_source()
    start = installer_source("def _start_extensions_for_job")
    assert "task_id = deploy_task_id(job.name)" in start
    assert "if _resume_deploy_task(job):" in start
