"""Tests for the installer's caller checks."""

import ast
from types import SimpleNamespace

import pytest

from installer_sim import in_order, installer_source
from manifest_access import (  # noqa: E402
    is_registry_or_controller,
    can_report_on_job,
    can_view_deployment_manifest,
    canisters_of_other_requesters,
    canisters_of_requester,
    names_only_own_canisters,
)
from stand_create_args import new_job_id, public_job_label, stand_for_new_job  # noqa: E402


REGISTRY = "registry-principal"
CASALS = "casals-principal"
ANONYMOUS = "2vxsx-fae"


@pytest.mark.parametrize("caller,is_controller,allowed", [
    ("other-principal", True, True), ("owner-principal", False, True), ("other-principal", False, False),
])
def test_only_the_owner_and_a_controller_view_a_manifest(caller, is_controller, allowed):
    seen = can_view_deployment_manifest(caller=caller, owner="owner-principal", is_controller=is_controller)
    assert bool(seen) is allowed


@pytest.mark.parametrize("check,service,configured,others", [
    (is_registry_or_controller, "registry_principal", REGISTRY, ["some-user", ANONYMOUS]),
    (can_report_on_job, "casals_principal", CASALS, ["job-owner", ANONYMOUS, REGISTRY]),
])
def test_only_the_configured_service_and_a_controller_enqueue_or_report(check, service, configured, others):
    def may(caller, principal=configured, is_controller=False):
        return check(caller=caller, is_controller=is_controller, **{service: principal})

    assert may(configured)
    assert may("a-controller", is_controller=True)
    assert [caller for caller in others if may(caller)] == []
    # Nobody but a controller while the service is not configured.
    assert not may(ANONYMOUS, principal="")
    assert not may("", principal="")
    assert may("a-controller", principal="", is_controller=True)


def _endpoint_source(name: str) -> str:
    return installer_source(f"def {name}(", "\n@")


def test_every_guarded_endpoint_checks_the_caller():
    for name in ("report_deployment_failure", "report_canister_ready",
                 "report_frontend_verified", "take_pre_upgrade_snapshot"):
        assert "_caller_may_report()" in _endpoint_source(name), name
    for name in ("enqueue_deployment", "cancel_deployment"):
        assert "_caller_is_registry_or_controller()" in _endpoint_source(name), name
    assert "ic.is_controller(ic.caller())" in _endpoint_source("get_pending_deployments")


@pytest.mark.parametrize("named,allowed", [
    ({}, True),  # a new deployment names no canisters
    (None, True),
    ({"backend": "", "frontend": " "}, True),
    ({"backend": "victim-backend"}, False),
    ({"backend": "my-backend", "frontend": "victim-frontend"}, False),
    ({"backend": "my-backend", "frontend": "my-frontend"}, True),  # an upgrade of the requester's own realm
])
def test_a_deployment_names_only_the_requesters_own_canisters(named, allowed):
    own = names_only_own_canisters(named_ids=named, own_canister_ids={"my-backend", "my-frontend"})
    assert bool(own) is allowed
    if not any((named or {}).values()):
        assert names_only_own_canisters(named_ids=named, own_canister_ids=set())


def test_enqueue_checks_named_canisters_unless_a_controller_files_the_job():
    source = _endpoint_source("enqueue_deployment")
    assert "names_only_own_canisters(" in source
    assert "not caller_is_controller and not names_only_own_canisters(" in source
    assert "caller_is_controller = ic.is_controller(ic.caller())" in source


def test_a_job_whose_extension_task_could_not_be_created_is_failed_not_registered():
    tree = ast.parse(installer_source())
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_start_extensions_for_job")
    handler = next(n for n in ast.walk(fn) if isinstance(n, ast.ExceptHandler))
    called = {n.func.id for n in ast.walk(handler) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
    assert "_fail_job" in called
    assert "schedule_registration" not in called


def _job(caller, backend, frontend):
    return SimpleNamespace(caller_principal=caller, backend_canister_id=backend, frontend_canister_id=frontend)


VICTIM_JOB = _job("victim", "victim-backend", "victim-frontend")


def test_a_realm_backend_upgrading_itself_owns_its_own_pair():
    jobs = [VICTIM_JOB, _job("someone-else", "other-backend", "other-frontend")]
    own = canisters_of_requester(jobs, "victim-backend")
    assert names_only_own_canisters(
        named_ids={"backend": "victim-backend", "frontend": "victim-frontend"}, own_canister_ids=own,
    )


def test_a_canister_cannot_pair_itself_with_a_foreign_frontend():
    own = canisters_of_requester([VICTIM_JOB], "attacker-canister")
    assert not names_only_own_canisters(
        named_ids={"backend": "attacker-canister", "frontend": "victim-frontend"}, own_canister_ids=own,
    )


def test_canisters_of_other_requesters_excludes_the_requesters_own_jobs():
    jobs = [VICTIM_JOB, _job("attacker", "attacker-backend", "attacker-frontend")]
    assert canisters_of_other_requesters(jobs, "attacker") == {"victim-backend", "victim-frontend"}
    assert canisters_of_other_requesters(jobs, "victim") == {"attacker-backend", "attacker-frontend"}


def test_a_stand_of_another_requesters_job_is_detected():
    """What the provisioning pass checks before it records a stand's ids on its job."""
    jobs = [VICTIM_JOB, _job("attacker", "", "")]
    stand_ids = {"victim-backend", "victim-frontend"}
    assert stand_ids & canisters_of_other_requesters(jobs, "attacker")
    assert not stand_ids & canisters_of_other_requesters(jobs, "victim")


def test_provisioning_fails_the_job_before_recording_ids_of_a_foreign_stand():
    body = installer_source("def _provision_via_casals_body", "def _provision_ok_for_job")
    recorded = "job.backend_canister_id = backend_id"
    assert in_order(body, "canisters_of_other_requesters(", "belongs to another requester", recorded)
    refused = body[body.index("canisters_of_other_requesters("):body.index(recorded)]
    assert "return _provision_ok_for_job(job_id, job)" in refused


def test_a_new_job_gets_its_own_stand_whatever_the_manifest_says():
    kwargs = dict(requested="victim-realm", realm_slug="victim-realm", enqueuer_is_controller=False)
    first = stand_for_new_job(job_id="job_20261031120000_ab12", **kwargs)
    second = stand_for_new_job(job_id="job_20261031120001_ab12", **kwargs)
    assert first != "victim-realm" and first != second
    assert first.startswith("victim-realm-")


def test_a_controller_may_name_the_stand():
    kwargs = dict(realm_slug="x", job_id="job_1_ab12", enqueuer_is_controller=True)
    assert stand_for_new_job(requested="platform", **kwargs) == "platform"
    assert stand_for_new_job(requested="", **kwargs) == "x-1-ab12"


def test_enqueue_stores_the_chosen_stand_so_every_later_pass_finds_it():
    assert in_order(_endpoint_source("enqueue_deployment"), "stand_for_new_job(", "manifest_json = json.dumps(manifest",
                    "manifest_json=manifest_json[:8190]")


def test_enqueue_refuses_a_job_id_that_already_exists_right_before_creating_the_job():
    # No await may sit between the check and the creation, or another enqueue could take the id.
    assert in_order(
        _endpoint_source("enqueue_deployment"),
        "_cycles_preflight_gen(",
        "if any(public_job_label(job.name or \"\") == label for job in DeploymentJob.instances()):",
        "_create_job(",
    )


def test_two_requesters_with_the_same_realm_name_and_second_get_different_public_labels():
    secret = bytes(16)
    first = new_job_id(timestamp="20261031120000", realm_name="Casals", requester="aaaaa-aa", secret=secret)
    second = new_job_id(timestamp="20261031120000", realm_name="Casals", requester="bbbbb-bb", secret=secret)
    assert public_job_label(first) != public_job_label(second)
