"""Tests for resuming a failed deploy instead of replaying the whole bootstrap.

Live failure this covers (job_20260828152332_870e, test.gos.earth): the first
pass created both canisters and completed the two setup steps (then
``enter_setup`` + ``configure_canister_ids``; ``setup_install`` +
``setup_infrastructure`` now), then failed ``grant_frontend_access`` because the
installer holds no ManagePermissions on the asset canister. The heartbeat
re-kicked the job, a brand-new deploy task was minted with every step pending,
and all three bootstrap steps failed on replay — with the task id colliding
with another realm's task on top.
"""

import json
from types import SimpleNamespace
from unittest import mock

import pytest

from deploy_resume import (
    BOOTSTRAP_STEP_KINDS,
    EXTENSIONS_STALL_S,
    STALE_RUNNING_S,
    best_owned_task,
    bootstrap_already_started,
    coerce_realm_json,
    completed_step_kinds,
    completed_step_signatures,
    deploy_task_id,
    describe_resume,
    extensions_stall_reason,
    failed_bootstrap_step_kinds,
    failed_listed_installs,
    plan_resume,
    realm_json_response_failed,
    step_already_satisfied,
    steps_satisfied_by_prior_task,
    steps_to_reset,
    task_belongs_to_job,
    task_has_progress,
    task_owner_job,
)
from installer_sim import STARTING_CREDITS, empty, installer_source, simulate
from test_installer_approval_on import balance

NOW = 1_787_932_000


TEST8_BACKEND = "pxip5-cyaaa-aaaae-ag3dq-cai"
REALMTEST2_BACKEND = "xzc4e-4aaaa-aaaae-agzza-cai"
COLLIDED_TASK = "deploy_1787932135117151676"


def _steps(*steps, **fields):
    """Steps in order, each a ``(kind, status)`` or, for one named by a package, ``(kind, status, label)``."""
    return [
        SimpleNamespace(idx=idx, kind=kind, status=status, label=label[0] if label else kind, started_at=0, **fields)
        for idx, (kind, status, *label) in enumerate(steps)
    ]


def _task(name, target, status, steps, started_at=0):
    return SimpleNamespace(name=name, target_canister_id=target, status=status, steps=steps, started_at=started_at)


def _job(name, backend, created_at):
    return SimpleNamespace(
        name=name, backend_canister_id=backend, ext_deploy_task_id=COLLIDED_TASK, created_at=created_at
    )


def _bootstrap_steps(install, infrastructure, grant):
    return _steps(
        ("setup_install", install), ("setup_infrastructure", infrastructure), ("grant_frontend_access", grant)
    )


def _live_failure_steps():
    """The three bootstrap steps as job_20260828152332_870e left them."""
    return _bootstrap_steps("completed", "completed", "failed")


# ── Task ids must be unique per job ────────────────────────────────────

def test_task_id_is_derived_from_the_job_id():
    assert deploy_task_id("job_20260828152332_870e") == "deploy_job_20260828152332_870e"


def test_task_ids_never_collide_across_jobs():
    """Two stands provisioned in the same IC round used to share one task id.

    IC time is identical for every message in a round, so "deploy_%d" % ic.time()
    minted the same name twice and the second job adopted the first realm's steps.
    """
    ids = {
        deploy_task_id("job_20260828152332_870e"),
        deploy_task_id("job_20260828152332_1a2b"),
        deploy_task_id("job_20260828152333_870e"),
    }
    assert len(ids) == 3


def test_task_id_stays_within_the_entity_field_limit():
    long_job = "job_" + "9" * 60
    task_id = deploy_task_id(long_job)
    assert len(task_id) <= 64
    assert task_id != deploy_task_id("job_" + "8" * 60)


def test_task_id_is_stable_so_a_second_pass_finds_the_same_task():
    assert deploy_task_id("job_x") == deploy_task_id("job_x")
    assert deploy_task_id("") == ""


# ── A completed setup_install is never re-run ──────────────────────────

def test_completed_bootstrap_steps_are_not_reset():
    steps = _live_failure_steps()
    plan = plan_resume(steps, now_s=NOW)
    assert plan["resume"] is True
    assert plan["reset_idx"] == [2]
    assert plan["keep_completed"] == ["setup_install", "setup_infrastructure"]
    assert "setup_install" not in [steps[i].kind for i in plan["reset_idx"]]


def test_steps_to_reset_covers_failed_only():
    steps = _steps(("setup_install", "completed"), ("grant_frontend_access", "failed"), ("extension", "pending"))
    assert steps_to_reset(steps, now_s=NOW) == [1]


@pytest.mark.parametrize("age,reset", [(60, []), (STALE_RUNNING_S + 1, [0])])
def test_running_step_is_left_alone_until_its_runner_is_provably_gone(age, reset):
    steps = _steps(("setup_install", "running"))
    steps[0].started_at = NOW - age
    assert steps_to_reset(steps, now_s=NOW) == reset


def test_resume_of_a_finished_task_resets_nothing():
    plan = plan_resume(_bootstrap_steps("completed", "completed", "completed"), now_s=NOW)
    assert plan["resume"] is True
    assert plan["reset_idx"] == []
    assert plan["has_progress"] is True


def test_no_task_steps_means_build_a_fresh_task():
    plan = plan_resume([], now_s=NOW)
    assert plan["resume"] is False
    assert task_has_progress([]) is False


def test_completed_step_kinds_are_reported_in_step_order():
    steps = list(reversed(_live_failure_steps()))
    assert completed_step_kinds(steps) == ["setup_install", "setup_infrastructure"]


def test_describe_resume_names_what_is_skipped():
    summary = describe_resume(plan_resume(_live_failure_steps(), now_s=NOW))
    assert "setup_install" in summary
    assert "2" in summary


# ── Provisioning is not re-driven when the canisters exist ─────────────

def test_existing_canisters_and_task_mean_resume_not_reprovision():
    assert bootstrap_already_started("pxip5-cyaaa-aaaae-ag3dq-cai", "deploy_job_x") is True


def test_a_job_that_never_got_canisters_still_provisions():
    assert bootstrap_already_started("", "deploy_job_x") is False
    assert bootstrap_already_started("pxip5-cyaaa-aaaae-ag3dq-cai", "") is False


def test_a_collided_task_from_another_realm_is_never_resumed():
    """A task id minted by the old clock scheme could belong to another realm."""
    ours = "pxip5-cyaaa-aaaae-ag3dq-cai"
    theirs = "icuo5-5aaaa-aaaac-bfrxa-cai"
    assert task_belongs_to_job(ours, ours) is True
    assert task_belongs_to_job(theirs, ours) is False
    assert task_belongs_to_job("", ours) is False


# ── A broken bootstrap is a failure, not a partial success ─────────────

@pytest.mark.parametrize("steps,failed", [
    (_live_failure_steps(), ["grant_frontend_access"]),
    (_steps(("setup_install", "completed"), ("extension", "failed")), []),
    (_steps(("setup_install", "completed"), ("founder_admin", "failed")), ["founder_admin"]),
    (
        _bootstrap_steps("completed", "completed", "completed")
        + _steps(("codex", "failed"), ("extension", "completed")),
        ["codex"],
    ),
    (_steps(("setup_install", "failed"), ("setup_infrastructure", "failed"), ("extension", "failed")),
     ["setup_install", "setup_infrastructure"]),
])
def test_a_failed_step_fails_the_bootstrap_unless_it_is_an_extension(steps, failed):
    assert failed_bootstrap_step_kinds(steps) == failed


@pytest.mark.parametrize("args_json,failed", [
    ('{"checksum": "sha256:aa"}', ["vault"]), ('{"not_listed": true}', ["vault"]), ("{}", []), ("not json", []),
])
def test_a_failed_package_step_is_a_founding_install_only_when_a_list_names_or_refuses_it(args_json, failed):
    steps = _steps(("extension", "failed", " vault "), ("codex", "completed"), args_json=args_json)
    assert failed_listed_installs(steps) == failed


def test_bootstrap_kinds_cover_one_shot_and_requested_codex_steps():
    assert BOOTSTRAP_STEP_KINDS == (
        "enter_setup",
        "setup_install",
        "founder_admin",
        "setup_infrastructure",
        "grant_frontend_access",
        "codex",
        "trust_pins",
    )


# ── Idempotence when the step record was lost ──────────────────────────

@pytest.mark.parametrize("kind,error,satisfied", [
    # realm_backend setup_step: "the install facts are set once, by the installer".
    ("setup_install", "the install facts are set once, by the installer", True),
    ("setup_install", "", False),
    ("setup_install", "setup_step needs realm.configure", False),
    ("setup_install", "the realm has launched: configuration is governed now", False),
    ("setup_install", "Couldn't send message", False),
    # A retry whose first pass assigned admin but lost the step record.
    ("founder_admin", "ojzmw-37yik already has admin", True),
    ("founder_admin", "ojzmw-37yik already has founder", False),
    ("founder_admin", "role.assign needs a permission you do not hold", False),
    ("codex", "agora@3.0.0 is already active", True),
    ("codex", "this realm runs codex API 2, not 1", False),
    # A marker belongs to its step kind.
    ("setup_install", "ojzmw-37yik already has admin", False),
    ("extension", "agora@3.0.0 is already active", False),
    ("setup_infrastructure", "the install facts are set once", False),
    ("codex", "the install facts are set once", False),
    # Monad GOS.
    ("enter_setup", "Realm already in setup", True),
    ("enter_setup", "realm already_in_setup", True),
    ("enter_setup", "founder already registered", True),
    ("enter_setup", "", False),
    ("enter_setup", "unauthorized", False),
    ("enter_setup", "Rejection code 4, caller is not permitted", False),
    ("enter_setup", "Couldn't send message", False),
])
def test_a_rejection_counts_as_done_only_when_the_realm_already_is_where_the_step_wanted_it(kind, error, satisfied):
    assert step_already_satisfied(kind, error) is satisfied


def test_a_resume_keeps_a_completed_founder_admin_step():
    steps = _steps(
        ("setup_install", "completed"), ("founder_admin", "completed"), ("setup_infrastructure", "failed")
    )
    plan = plan_resume(steps, now_s=NOW)
    assert plan["keep_completed"] == ["setup_install", "founder_admin"]
    assert plan["reset_idx"] == [2]


@pytest.mark.parametrize("reply,failure", [
    ({"ok": False, "error": "unauthorized"}, (True, "unauthorized")),
    (json.dumps({"ok": False, "error": "unauthorized"}), (True, "unauthorized")),
    ({"success": False}, (True, "realm call rejected")),
    ({"Err": "no such method"}, (True, "no such method")),
    ({"ok": True}, (False, "")),
    ('({"ok": true})', (False, "")),
    ("not-json", (False, "")),
])
def test_realm_json_response_fails_on_an_explicit_rejection_only(reply, failure):
    assert realm_json_response_failed(reply) == failure


@pytest.mark.parametrize("raw,parsed", [
    ('({"ok": true})', {"ok": True}),
    (['{"ok": true}'], {"ok": True}),
    (b'{"ok": true}', {"ok": True}),
    (b"\xff", b"\xff"),
    (None, None),
    ("  ", None),
    (7, 7),
    ("{broken", "{broken"),
    ("({broken})", "({broken})"),
])
def test_coerce_realm_json_unwraps_what_it_can_and_leaves_the_rest(raw, parsed):
    assert coerce_realm_json(raw) == parsed


# ── One task name, two realms (the live collision) ────────────────────
#
# The installer DB on test.gos.earth holds two DeployTask rows both named
# deploy_1787932135117151676: one targeting pxip5 (RealmsTest8, left `queued`
# and unreachable because the name alias resolves to the later writer) and one
# targeting xzc4e (RealmTest2, `failed`). RealmTest2's 0/3 was served on
# RealmsTest8's card, and RealmsTest8's job sat in `extensions` for hours.

def _collided_rows():
    test8_own = _task(
        COLLIDED_TASK, TEST8_BACKEND, "queued", _bootstrap_steps("pending", "pending", "pending"), started_at=100
    )
    test8_first_pass = _task(
        "deploy_1787931723064146992", TEST8_BACKEND, "partial", _live_failure_steps(), started_at=50
    )
    realmtest2 = _task(
        COLLIDED_TASK, REALMTEST2_BACKEND, "failed", _bootstrap_steps("failed", "failed", "failed"), started_at=110
    )
    return test8_own, test8_first_pass, realmtest2


def test_a_finished_task_settles_the_job_that_owns_it():
    _own, _first, realmtest2 = _collided_rows()
    test8_job = _job("job_20260828152332_870e", TEST8_BACKEND, 200)
    realmtest2_job = _job("job_20260810100322_57c3", REALMTEST2_BACKEND, 100)
    later_job = _job("job_20260811100322_57c3", REALMTEST2_BACKEND, 150)
    task = realmtest2.name, realmtest2.target_canister_id

    owner = task_owner_job([test8_job, realmtest2_job], *task)
    assert owner is realmtest2_job, "RealmTest2's failure must not land on the Test8 job"
    assert task_owner_job([later_job, test8_job, realmtest2_job], *task) is later_job
    assert task_owner_job([test8_job], *task) is None, "a task no job owns touches nothing"


def test_a_realm_finds_its_own_task_among_the_collided_rows():
    own, first, realmtest2 = _collided_rows()
    picked = best_owned_task([own, first, realmtest2], TEST8_BACKEND)
    assert picked is first, "the row that got furthest for this realm wins"
    assert best_owned_task([own, first, realmtest2], REALMTEST2_BACKEND) is realmtest2
    assert best_owned_task([own, first, realmtest2], "") is None


def test_a_rebuild_carries_over_what_this_realm_already_completed():
    _own, first, _realmtest2 = _collided_rows()
    signatures = completed_step_signatures(first.steps)
    assert signatures == [
        ("setup_install", "setup_install"),
        ("setup_infrastructure", "setup_infrastructure"),
    ]

    rebuilt = _bootstrap_steps("pending", "pending", "pending")
    assert steps_satisfied_by_prior_task(rebuilt, signatures) == [0, 1]


def test_carry_over_matches_extensions_by_label_not_just_kind():
    prior = _steps(("extension", "completed", "ext-a"), ("extension", "failed", "ext-b"))
    rebuilt = _steps(("extension", "pending", "ext-a"), ("extension", "pending", "ext-b"))
    assert steps_satisfied_by_prior_task(rebuilt, completed_step_signatures(prior)) == [0]


# ── Jobs stranded in `extensions` are reported, never re-driven ────────

def _stall_reason(task, recorded=None, idle_s=EXTENSIONS_STALL_S + 1):
    return extensions_stall_reason(
        task=task,
        backend_canister_id=TEST8_BACKEND,
        recorded_task_id=task.name if recorded is None else recorded,
        now_s=NOW + idle_s,
        last_activity_s=NOW,
    )


def test_a_foreign_task_strands_the_job_and_says_so():
    reason = _stall_reason(_collided_rows()[2])
    assert "belongs to another realm" in reason
    assert REALMTEST2_BACKEND in reason and TEST8_BACKEND in reason


def test_a_job_whose_task_is_gone_finished_or_never_started_is_stranded():
    own, first, _realmtest2 = _collided_rows()
    assert "no longer exists" in _stall_reason(None, COLLIDED_TASK)
    assert "no deploy task recorded" in _stall_reason(None, "")
    assert "finished as 'partial'" in _stall_reason(first)
    assert "never started" in _stall_reason(own)


def test_a_recent_or_running_extensions_job_is_left_alone():
    assert _stall_reason(_collided_rows()[0], idle_s=60) == ""
    running = _task("deploy_job_x", TEST8_BACKEND, "running", _steps(("setup_install", "running")))
    assert _stall_reason(running) == ""


# ── Wiring in the canister module (not importable without basilisk) ────

@pytest.mark.parametrize("start,end,present,absent", [
    # Resume refuses a task that targets another realm; completed steps are only ever reset through the plan's list.
    ("def _resume_deploy_task", "def _start_extensions_for_job",
     ["task_belongs_to_job", 'step.status = "pending"', "plan_resume"], []),
    # A broken bootstrap fails the job; its job is found by owner, not by "first job that records this task id".
    ("def _check_job_after_extensions", "def _schedule_step_runner",
     ["failed_bootstrap_step_kinds", "and not broken_bootstrap", "task_owner_job("],
     ["for job in DeploymentJob.instances():"]),
    # The status query never serves another realm's steps. Operators paste the task id they see on the card; resolve
    # it, don't answer "unknown job_id" as if the record were gone.
    ("def get_deploy_task_status", "def get_deployment_manifest",
     ["task_belongs_to_job", '"foreign"', 'DeployTask["name", job_id]'], []),
    ("def _reconcile_stranded_extension_jobs", "def _arm_provision_heartbeat",
     ["extensions_stall_reason", "_mark_provision_failed"], ["_schedule_provision_kick", "_resume_deploy_task"]),
    ("def _arm_provision_heartbeat", "def _provision_via_casals_gen", ["_reconcile_stranded_extension_jobs()"], []),
    ("def _start_extensions_for_job", "", ["_carry_over_completed_steps(job, task)"], []),
    ("def _execute_grant_frontend_access", "def _finalize_task",
     ["_frontend_commit_permitted", "grant_frontend_access_outcome"], []),
    # Every step kind has an executor.
    ("def _execute_step", "def _fail_step",
     ['step.kind in ("setup_install", "founder_admin")', 'step.kind == "setup_infrastructure"',
      'step.kind == "enter_setup"',
      'step.kind == "grant_frontend_access"', 'step.kind in ("extension", "codex")', "unknown kind"], []),
])
def test_the_canister_uses_the_resume_rules(start, end, present, absent):
    source = installer_source(start, end)
    assert [part for part in present if part not in source] == []
    assert [part for part in absent if part in source] == []


def test_codex_steps_are_bootstrap_fatal_kinds():
    assert "codex" in BOOTSTRAP_STEP_KINDS
    assert "codex_init" not in BOOTSTRAP_STEP_KINDS  # codex_install runs init itself


# ── A retry on the simulated IC, by the state the first pass left its task in ────


def _failed_at_infrastructure(installer):
    """A realm whose every step was done but one, ``setup_infrastructure``, which the realm refused."""
    sim = simulate(installer, realms=1, realm_refuses=lambda call: "the realm did not answer"
                   if call.args[0] == "setup_step" and '"infrastructure"' in call.args[1] else None)
    (job,), (task,) = installer.DeploymentJob.instances(), installer.DeployTask.instances()
    assert job.status == "failed" and task.name == job.ext_deploy_task_id == deploy_task_id(job.name)
    sim.realm_refuses = None
    return sim, job, task


def _times_pinned(sim):
    """How often the other step, ``grant_frontend_access``, ran."""
    return len([c for c in sim.calls if c.args[:1] == ("frontend_pin",)])


def _retried(sim, installer, job):
    sim.caller_id = job.caller_principal
    sim.run(installer.retry_deployment(job.name))
    sim.run_until(sim.t + 600)
    assert sim.traps == []


OWN_OLD_TASK = "deploy_1787932135117151675"


def _shadow(installer, job, task, **steps_were):
    """The job's steps in a row its name does not reach: the name on the job is another realm's (``COLLIDED_TASK``)."""
    own = installer.DeployTask(name=OWN_OLD_TASK, target_canister_id=task.target_canister_id, status=task.status)
    for step in list(task.steps):
        step.task = own
        for field, value in steps_were.items():
            setattr(step, field, value)
    task.delete()
    installer.DeployTask(name=COLLIDED_TASK, target_canister_id=REALMTEST2_BACKEND, status="completed")
    job.ext_deploy_task_id = COLLIDED_TASK


@pytest.mark.parametrize("damage,pins", [
    (lambda installer, job, task: None, 1),  # the task is there: only what failed runs again
    (_shadow, 1),
    (lambda installer, job, task: _shadow(installer, job, task, label="another step"), 2),
    (lambda installer, job, task: _shadow(installer, job, task, status="failed"), 2),
    (lambda installer, job, task: setattr(job, "ext_deploy_task_id", ""), 2),
    (lambda installer, job, task: empty(installer.DeployStep, installer.DeployTask), 2),
    (lambda installer, job, task: empty(installer.DeployStep), 2),
], ids=["task kept", "shadowed", "shadowed, other steps", "shadowed, none done", "unrecorded", "gone", "without steps"])
def test_a_retry_keeps_the_steps_it_finds_done_and_runs_the_others(installer, damage, pins):
    sim, job, task = _failed_at_infrastructure(installer)
    damage(installer, job, task)
    _retried(sim, installer, job)
    assert job.status == "completed"
    assert _times_pinned(sim) == pins


def test_a_step_carried_over_says_which_task_completed_it(installer):
    sim, job, task = _failed_at_infrastructure(installer)
    _shadow(installer, job, task)
    _retried(sim, installer, job)
    rebuilt = {s.kind: json.loads(s.result_json) for s in installer.DeployTask["name", job.ext_deploy_task_id].steps}
    carried = {kind for kind, result in rebuilt.items() if result.get("already_completed_by_task") == OWN_OLD_TASK}
    assert carried == {"grant_frontend_access"}


def test_a_retry_that_cannot_read_the_older_tasks_runs_every_step(installer, monkeypatch):
    sim, job, task = _failed_at_infrastructure(installer)
    _shadow(installer, job, task)
    monkeypatch.setattr(installer, "best_owned_task", mock.Mock(side_effect=RuntimeError("no memory")))
    _retried(sim, installer, job)
    assert job.status == "completed" and _times_pinned(sim) == 2


@pytest.mark.parametrize("error", ["could not create the extension task: ValueError: too long", "no file registry: "])
def test_a_task_that_cannot_be_built_fails_the_job_and_gives_the_credits_back(installer, monkeypatch, error):
    if "too long" in error:
        monkeypatch.setattr(installer, "_build_steps", mock.Mock(side_effect=ValueError("too long")))
    unset = {} if "too long" in error else {"file_registry_id": ""}
    sim = simulate(installer, realms=1, setup=lambda sim: sim.at(50, lambda: installer.apply_installer_config(unset)))
    (job,) = installer.DeploymentJob.instances()
    assert job.status == "failed" and job.error.startswith(error)
    assert sim.settlements[job.name] == ["failed"] and balance() == STARTING_CREDITS
