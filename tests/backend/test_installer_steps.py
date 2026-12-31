"""The steps of a deploy task on the realm, and the registration after them: what each asks, and how each failure ends.

The installer holds every permission on a realm it creates. Once the founder has launched the realm, its governance
decides which packages it installs, so a package step installs only while the realm is in setup, on its first pass and
on a retry alike. The installer holds no Commit on a realm's frontend, so the realm, which does, pins its own folders
there, ``/ext/`` (extension bundles) and ``/custom/`` (branding images), and the installer checks the frontend's own
list: a website deploy would delete what is not pinned.

Runs of the installer's real main.py on a simulated IC (``installer_sim``).
"""

import json
from unittest import mock

import pytest

from access_tables import drive
from installer_sim import (
    CASALS_ID, FILE_REGISTRY_ID, REGISTRY_ID, in_turn, refused, said, simulate,
)
from realm_installer import packages_lock
from test_installer_packages_lock import DIGEST, GOS, installs, lock_bytes, package_steps, ref_for, run

BACKEND, FRONTEND, FOUNDER = "realm-s-backend", "realm-s-frontend", "founder-principal-0"
REALM = {"backend_canister_id": BACKEND}
PAIR = {**REALM, "frontend_canister_id": FRONTEND}
ENTER = {**REALM, "creator_principal": FOUNDER, "realm_registry_canister_id": REGISTRY_ID, "environment": "local"}
NAMED = {"realm": {"name": "Steps"}, "federation": {"slug": "steps"}, "founder": FOUNDER, "network": "local"}
CASALS = {"conductor_canister_id": CASALS_ID, "casals_stand": "realm-s"}
PINS = {**REALM, **ref_for(lock_bytes())}
PACKAGE = {"id": "ext-a", "version": "2.0.0", "checksum": DIGEST["ext-a"], "gos_version": GOS}
LAUNCHED = said(status="alpha")
REJECTED = {"Err": "IC0503: the canister trapped"}
HOLDS_COMMIT, HOLDS_NOTHING = {"Ok": f'(vec {{ principal "{BACKEND}" }})'.encode()}, {"Ok": "(vec {})"}


def asked(sim, name):
    """The arguments of every call of ``name``: a canister's method, or an operation of the realm."""
    return [c.args for c in sim.calls if name in (c.method, c.args[0] if c.args else None)]


# -- runs of whole deployments -----------------------------------------------------------------------------------------


def test_a_founding_install_runs_while_the_realm_is_in_setup(installer):
    sim = run(installer)

    assert [op for op, _args in installs(sim)] == ["extension_install", "codex_install"]
    (job,) = installer.DeploymentJob.instances()
    assert job.status == "completed"
    assert {name: step.status for name, step in package_steps(installer, job).items()} == {
        "ext-a": "completed", "codex-a": "completed"}


def test_a_retry_after_launch_installs_no_package(installer):
    def refuse(call):
        install = call.args[0] in ("extension_install", "codex_install")
        infrastructure = call.args[0] == "setup_step" and '"infrastructure"' in call.args[1]
        return "the file registry did not answer" if call.method == "run" and (install or infrastructure) else None

    sim = run(installer, realm_refuses=refuse)
    (job,) = installer.DeploymentJob.instances()
    assert job.status == "failed"
    assert len(installs(sim)) == 2  # the first pass tried both, while the realm was in setup

    sim.realm_refuses = None
    sim.realm_status = "alpha"  # the founder launched the realm
    sim.caller_id = job.caller_principal
    before = len(sim.calls)
    sim.run(installer.retry_deployment(job.name))
    sim.run_until(sim.t + 600)

    assert [c for c in sim.calls[before:] if c.method == "run" and c.args[0] == "setup_step"]  # it did retry
    assert installs(sim, before) == []
    steps = package_steps(installer, job)
    assert set(steps) == {"ext-a", "codex-a"}
    for step in steps.values():
        assert step.status == "failed"
        assert "launched" in step.error


def grant_step(installer):
    (step,) = [s for s in installer.DeployStep.instances() if s.kind == "grant_frontend_access"]
    return step, json.loads(step.result_json or "{}")


def test_a_new_realm_pins_its_folders_and_the_installer_checks_the_frontend_s_list(installer):
    sim = simulate(installer, realms=1, heartbeat_phase_s=600)
    (job,) = installer.DeploymentJob.instances()
    pinning = [(c.target, c.method) for c in sim.calls
               if (c.method == "run" and c.args[0] == "frontend_pin") or c.method == "list_pinned_directories"]
    assert [m for _, m in pinning] == ["run", "list_pinned_directories"]
    assert pinning[0][0].endswith("-backend") and pinning[1][0].endswith("-frontend")
    step, result = grant_step(installer)
    assert step.status == "completed" and result["folders_pinned"] is True and "pin_warning" not in result
    assert job.status == "completed"


def test_a_realm_release_without_frontend_pin_still_deploys_with_a_warning_that_says_so(installer):
    sim = simulate(installer, realms=1, heartbeat_phase_s=600,
                   realm_refuses=lambda call: "unknown operation 'frontend_pin'"
                   if call.method == "run" and call.args[0] == "frontend_pin" else None)
    (job,) = installer.DeploymentJob.instances()
    step, result = grant_step(installer)
    assert step.status == "completed" and job.status == "completed"
    assert result["folders_pinned"] is False
    assert "no frontend_pin operation" in result["pin_warning"] and "/ext/" in result["pin_warning"]
    assert sim.settlements[job.name] == ["succeeded"]


# -- one step ----------------------------------------------------------------------------------------------------------


def one_step(installer, kind, args, script=None, task_id="deploy_steps"):
    """A task of one step on the realm, and the simulated IC whose calls ``script`` answers."""
    sim = simulate(installer, realms=0, run_s=0)
    sim.files[packages_lock.location(GOS)] = lock_bytes()
    sim.script = dict(script or {})
    task = installer.DeployTask(name=task_id, target_canister_id=BACKEND, registry_canister_id=FILE_REGISTRY_ID)
    step = installer.DeployStep(task=task, idx=0, kind=kind, label=kind, args_json=json.dumps(args))
    return sim, task, step


def executed(installer, kind, args, script=None):
    sim, task, step = one_step(installer, kind, args, script)
    drive(installer._execute_step(task, step), sim._answer)
    assert int(step.completed_at) == installer.now_s()
    return sim, step


FAILURES = [
    ("setup_infrastructure", REALM, {}, "missing backend_canister_id or frontend_canister_id"),
    ("extension", {}, {}, "extension step names no package"),
    ("codex", {"id": "codex-a", "version": "1.0.0"}, {}, f"codex-a: {packages_lock.NO_LIST}"),
    ("trust_pins", PINS, {"status": LAUNCHED}, "the realm has launched"),
    ("trust_pins", PINS, {"status": refused("no such read")}, "status failed: no such read"),
    ("trust_pins", {**PINS, "sha256": "0" * 64}, {}, "published for GOS"),
    ("trust_pins", PINS, {"get_file_chunk_icc": REJECTED}, "packages.lock.json: inter-canister Err: IC0503"),
    ("trust_pins", PINS, {"get_file_chunk_icc": said(content_b64="A" * packages_lock.BYTES_MAX * 2)}, "is larger than"),
    ("trust_pins", PINS, {"setup_state": refused("not yours")}, "which approvers the realm trusts: not yours"),
    ("trust_pins", PINS, {"setup_step": said(realm={"trusted_approvers": []})}, "the realm did not keep every pin"),
    ("enter_setup", {}, {}, "missing backend_canister_id"),
    ("enter_setup", REALM, {}, "missing creator_principal"),
    ("enter_setup", ENTER, {"enter_setup": REJECTED}, "enter_setup failed: IC0503"),
    ("enter_setup", ENTER, {"enter_setup": {"Ok": b'{"success": false}'}}, "enter_setup failed: realm call"),
    ("grant_frontend_access", REALM, {}, "missing backend_canister_id or frontend_canister_id"),
    ("grant_frontend_access", PAIR, {"list_permitted": HOLDS_NOTHING, "grant_permission": {"Err": "out of cycles"}},
     "grant_permission failed: out of cycles"),
    ("grant_frontend_access", PAIR, {"list_permitted": REJECTED, "grant_permission": {"Err": "not authorized"}},
     "does not hold Commit"),
    ("mystery", {}, {}, "unknown kind: mystery"),
]


@pytest.mark.parametrize("kind,args,script,error", FAILURES, ids=[f"{k}-{e[:40]}" for k, _a, _s, e in FAILURES])
def test_a_step_that_cannot_be_done_fails_and_says_why(installer, kind, args, script, error):
    _sim, step = executed(installer, kind, args, script)
    assert step.status == "failed"
    assert error in step.error


COMPLETED = [
    ("setup_install", REALM, {"setup_step": REJECTED}, {"done_by": "the registration"}),
    ("founder_admin", REALM, {"role_assign": REJECTED}, {"done_by": "the registration"}),
    ("enter_setup", ENTER, {"enter_setup": {"Err": "the realm is already in setup"}}, {"already_done": True}),
    ("enter_setup", ENTER, {"enter_setup": {"Ok": b'("{\\"success\\": true}")'}},
     {"creator_principal": FOUNDER, "realm_registry_canister_id": REGISTRY_ID}),
    ("grant_frontend_access", PAIR, {"list_permitted": HOLDS_COMMIT},
     {"granted_by": "already granted by the platform provisioner"}),
    ("grant_frontend_access", PAIR, {"list_permitted": HOLDS_NOTHING, "grant_permission": {"Ok": "()"}},
     {"granted_by": "granted by the installer", "folders_pinned": True}),
    ("grant_frontend_access", PAIR,
     {"list_permitted": in_turn(HOLDS_NOTHING, HOLDS_COMMIT), "grant_permission": {"Err": "not authorized"}},
     {"granted_by": "already granted by the platform provisioner"}),
    ("grant_frontend_access", PAIR, {"frontend_pin": REJECTED}, {"folders_pinned": False}),
    ("grant_frontend_access", PAIR, {"list_pinned_directories": {"Ok": b'(vec { "/ext/"; "/custom/" })'}},
     {"folders_pinned": True}),
]


@pytest.mark.parametrize("kind,args,script,result", COMPLETED, ids=[f"{c[0]}-{i}" for i, c in enumerate(COMPLETED)])
def test_a_step_that_is_done_records_how(installer, kind, args, script, result):
    _sim, step = executed(installer, kind, args, script)
    assert step.status == "completed", step.error
    assert result.items() <= json.loads(step.result_json).items()


def test_a_realm_that_predates_the_casals_fields_gets_its_infrastructure_without_them(installer):
    refusal = refused("setup_step infrastructure cannot configure 'casals_stand'")
    sim, step = executed(installer, "setup_infrastructure", {**PAIR, **CASALS},
                         {"setup_step": in_turn(refusal, said())})
    sent = [json.loads(args) for _name, args in asked(sim, "setup_step")]
    known = {"frontend_canister_id": FRONTEND}
    assert sent == [{"step": "infrastructure", **known, **CASALS}, {"step": "infrastructure", **known}]
    assert step.status == "completed" and json.loads(step.result_json) == known


# -- the task ----------------------------------------------------------------------------------------------------------


def job_of(installer, status="extensions", **fields):
    return installer._create_job(**{
        "name": "job_steps", "status": status, "manifest_json": json.dumps(NAMED),
        "caller_principal": FOUNDER, "ext_deploy_task_id": "deploy_steps", "backend_canister_id": BACKEND,
        "frontend_canister_id": FRONTEND, "registry_canister_id": REGISTRY_ID, "enqueued_by_controller": 1, **fields,
    })


def run_task(installer, sim, task):
    installer._schedule_step_runner(task.name)
    sim.run_until(sim.t + 60)
    assert sim.traps == []


def test_an_extension_that_no_list_names_fails_alone_and_the_realm_is_registered(installer):
    """A step of a job kept from before the lists: not one of the founding installs a list names."""
    sim, task, _step = one_step(installer, "extension", {"id": "ext-old"})
    installer.DeployStep(task=task, idx=1, kind="setup_infrastructure", label="infra", args_json=json.dumps(PAIR))
    job = job_of(installer)
    warnings = []
    sim.script["register_realm"] = lambda _call: warnings.append(job.error) or {"Ok": "registered"}

    run_task(installer, sim, task)

    assert task.status == "partial"
    assert warnings == [f"partial extension install (1 failed): extension: ext-old: {packages_lock.NO_LIST}"]
    assert (job.status, job.error) == ("completed", "")


@pytest.mark.parametrize("status,backend", [("cancelled", BACKEND), ("extensions", "realm-other-backend")])
def test_a_task_changes_no_job_that_has_ended_or_is_another_realms(installer, status, backend):
    sim, task, _step = one_step(installer, "setup_infrastructure", PAIR)
    job = job_of(installer, status, backend_canister_id=backend)
    run_task(installer, sim, task)
    assert task.status == "completed"
    assert job.status == status and asked(sim, "register_realm") == []


def test_a_task_that_has_ended_is_not_run_again(installer):
    sim, task, step = one_step(installer, "setup_infrastructure", PAIR)
    task.status = "cancelled"
    run_task(installer, sim, task)
    assert sim.calls == [] and step.status == "pending"


@pytest.mark.parametrize("broken,status", [("_next_pending", "failed"), ("failed_bootstrap_step_kinds", "completed")])
def test_an_error_of_the_installers_own_ends_the_task_and_leaves_its_job(installer, monkeypatch, broken, status):
    sim, task, _step = one_step(installer, "setup_infrastructure", PAIR)
    job = job_of(installer)
    monkeypatch.setattr(installer, broken, mock.Mock(side_effect=RuntimeError("no memory")))
    run_task(installer, sim, task)
    assert (task.status, task.error or "") == (status, "no memory" if status == "failed" else "")
    assert job.status == "extensions"


# -- registration ------------------------------------------------------------------------------------------------------

def register(installer, script=None, config=None, status="registering", manifest=NAMED, **fields):
    sim = simulate(installer, realms=0, run_s=0)
    sim.script = dict(script or {})
    installer.apply_installer_config(config or {})
    job = job_of(installer, status, manifest_json=json.dumps(manifest), **fields)
    installer.schedule_registration(job.name)
    sim.run_until(60)
    assert sim.traps == []
    return sim, job


@pytest.mark.parametrize("script,fields,error", [
    ({}, {"registry_canister_id": ""}, "missing registry_canister_id"),
    ({}, {"manifest": {}}, "the realm has no name"),
    ({"setup_step": refused("the name is taken")}, {}, "setup_step realm (name) failed: the name is taken"),
    ({"register_realm": REJECTED}, {}, "inter-canister Err: IC0503"),
])
def test_a_realm_that_cannot_be_registered_fails_its_job(installer, script, fields, error):
    sim, job = register(installer, script, **fields)
    assert job.status == "failed" and error in job.error
    assert asked(sim, "claim_slug") == []


def test_a_job_that_ended_before_its_registration_is_not_registered(installer):
    sim, job = register(installer, status="cancelled")
    assert sim.calls == [] and job.status == "cancelled"


def test_a_slug_that_is_not_claimed_leaves_the_realm_registered(installer):
    sim, job = register(installer, {"claim_slug": REJECTED})
    assert job.status == "completed"
    assert len(asked(sim, "register_realm")) == len(asked(sim, "claim_slug")) == 1


@pytest.mark.parametrize("done", [True, False])
def test_the_realm_gets_the_platforms_tokens_and_the_founders_logo_and_the_directory_shows_it(installer, done):
    branding = {"namespace": "upload", "files": {"/custom/logo.png": "logo.png"}}
    ledgers = {"ckBTC": {"ledger": "ledger-principal"}}
    logo = f"https://{FILE_REGISTRY_ID}.icp0.io/upload/logo.png"
    sim, job = register(
        installer,
        {"setup_step": in_turn(said(), said() if done else REJECTED, said() if done else refused("no"), said())},
        {"nft_canister_id": "nft-principal", "shared_tokens": ledgers}, manifest={**NAMED, "branding": branding})

    _name, *sent, _install = [json.loads(args) for _op, args in asked(sim, "setup_step")]
    assert sent == [
        {"step": "tokens", "nft_canister_id": "nft-principal", "shared_tokens_json": ledgers},
        {"step": "branding", "logo_url": logo},
    ]
    ((_realm, _url, shown, _backend, _ids),) = asked(sim, "register_realm")
    assert shown == (logo if done else "logo.png")
    assert job.status == "completed"


FLAGS = {"test_mode": True, "ii_bypass": True}
INSTALL = {"step": "install", "network": "local", "can_test_mode": False, "founder": FOUNDER}


def handed_over(sim):
    """What the realm was asked from the call that names its founder on."""
    calls = [(c.args[0], json.loads(c.args[1])) for c in sim.calls if c.method == "run"]
    return calls[calls.index(("setup_step", INSTALL)):] if ("setup_step", INSTALL) in calls else []


@pytest.mark.parametrize("answer", [said(), REJECTED, refused("not this one")])
def test_the_realm_learns_its_founder_last_and_nothing_fails_the_job_after_that(installer, answer):
    def setup_step(call):
        after = '"test_flags"' in call.args[1] or '"open_registration": true' in call.args[1]
        return answer if after else said()

    sim, job = register(installer, {"setup_step": setup_step, "host_registry": answer, "role_assign": answer},
                        manifest={**NAMED, "realm": {"name": "Steps", "open_registration": True}, "test_flags": FLAGS,
                                  "realm_registry_canister_id": "registry-named"})

    assert (job.status, job.error) == ("completed", "")
    assert handed_over(sim) == [
        ("setup_step", INSTALL), ("host_registry", {"registry": "registry-named"}),
        *[("role_assign", {"user": FOUNDER, "profile": "admin"})] * (3 if answer == REJECTED else 1),
        ("setup_step", {"step": "realm", "test_mode": True, "test_flags": {"test_mode_ii_bypass": True}}),
        ("setup_step", {"step": "realm", "open_registration": True}),
    ]
    name = json.loads(asked(sim, "setup_step")[0][1])
    assert (name["name"], name["open_registration"]) == ("Steps", False)
    methods = [c.method for c in sim.calls]
    assert max(methods.index("register_realm"), methods.index("claim_slug")) < methods.index("run", 2)


@pytest.mark.parametrize("manifest,install,status,error", [
    (NAMED, [refused("the install facts are set once, by the installer")], "completed", ""),
    (NAMED, [REJECTED, REJECTED, said()], "completed", ""),
    (NAMED, [refused("not in setup")], "failed", "setup_step install failed: not in setup"),
    (NAMED, [REJECTED] * 3, "failed", "IC0503"),
    ({**NAMED, "founder": ""}, [], "failed", "setup_step install failed: no founder"),
])
def test_a_job_ends_as_the_naming_of_its_founder_does(installer, manifest, install, status, error):
    sim, job = register(installer, {"setup_step": in_turn(said(), *install)}, manifest=manifest)
    assert job.status == status and error in job.error
    assert len(asked(sim, "role_assign")) == (status == "completed")


def test_a_job_that_ends_during_its_registration_names_no_founder(installer):
    def ends(call):
        (job,) = installer.DeploymentJob.instances()
        installer._fail_job(job, "failed by an operator")
        return {"Ok": "claimed"}

    sim, job = register(installer, {"claim_slug": ends})
    assert (job.status, job.error) == ("failed", "failed by an operator")
    assert handed_over(sim) == []
