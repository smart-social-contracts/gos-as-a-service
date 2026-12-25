"""scripts/audit_slugs.py: flags the slugs whose frontend no deployment job recorded."""

import contextlib
import importlib.util
import io
import json
import subprocess
from pathlib import Path

from realm_registry_backend.core.models import SlugRecord

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "audit_slugs.py"
spec = importlib.util.spec_from_file_location("audit_slugs", SCRIPT)
audit_slugs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit_slugs)


def _job(backend: str, frontend: str, caller: str = "") -> dict:
    return {"backend_canister_id": backend, "frontend_canister_id": frontend, "caller_principal": caller}


def test_slug_with_an_unknown_frontend_is_flagged():
    slugs = [
        {"slug": "mine", "realm_id": "backend-a", "frontend_canister_id": "frontend-a"},
        {"slug": "hijacked", "realm_id": "backend-b", "frontend_canister_id": "attacker-frontend"},
    ]
    jobs = [_job("backend-a", "frontend-a"), _job("backend-b", "frontend-b")]
    assert audit_slugs.unverified_slugs(slugs, jobs) == [slugs[1]]


def test_slug_pairing_a_real_frontend_with_another_realm_is_flagged():
    slugs = [{"slug": "swapped", "realm_id": "attacker-backend", "frontend_canister_id": "frontend-a"}]
    assert audit_slugs.unverified_slugs(slugs, [_job("backend-a", "frontend-a")]) == slugs


def test_every_slug_is_flagged_when_there_are_no_jobs():
    slugs = [{"slug": "mine", "realm_id": "backend-a", "frontend_canister_id": "frontend-a"}]
    assert audit_slugs.unverified_slugs(slugs, []) == slugs


def _run_like_shell(code: str) -> dict:
    """Run *code* as `__shell__` does, in a namespace of its own, and decode what it printed."""
    printed = io.StringIO()
    with contextlib.redirect_stdout(printed):
        exec(code, {"__builtins__": __builtins__})
    return json.loads(printed.getvalue())


def test_entities_pages_through_every_row_of_the_type_with_only_the_asked_fields(monkeypatch):
    for slug in list(SlugRecord.instances()):
        slug.delete()
    for name in ("one", "two", "three"):
        SlugRecord(slug=name, realm_id=f"backend-{name}", frontend_canister_id="f", claimed_by="c", portal_url="p")
    calls = []

    def fake_shell(canister, code, network, identity):
        calls.append(canister)
        return _run_like_shell(code)

    monkeypatch.setattr(audit_slugs, "PAGE_SIZE", 2)
    monkeypatch.setattr(audit_slugs, "shell", fake_shell)
    try:
        found = audit_slugs.entities("registry", "SlugRecord", ("slug", "realm_id"), "ic", "controller")
    finally:
        for slug in list(SlugRecord.instances()):
            slug.delete()
    assert found == [
        {"slug": "one", "realm_id": "backend-one"},
        {"slug": "two", "realm_id": "backend-two"},
        {"slug": "three", "realm_id": "backend-three"},
    ]
    assert calls == ["registry", "registry"]


def test_the_audit_reads_through_the_controller_only_shell(monkeypatch):
    commands = []

    def fake_run(cmd, **kwargs):
        commands.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps(json.dumps({"rows": []})), stderr="")

    monkeypatch.setattr(audit_slugs.subprocess, "run", fake_run)
    assert audit_slugs.entities("registry", "SlugRecord", ("slug",), "ic", "controller") == []
    assert commands[0][4] == "__shell__"
    assert "--query" not in commands[0]
    assert commands[0][commands[0].index("--identity") + 1] == "controller"


def test_a_canister_recorded_by_two_requesters_is_listed():
    jobs = [_job("backend-a", "frontend-a", "alice"), _job("backend-a", "frontend-x", "mallory")]
    assert audit_slugs.shared_canisters(jobs) == {"backend-a": ["alice", "mallory"]}


def test_one_requesters_repeat_jobs_are_not_shared():
    jobs = [_job("backend-a", "frontend-a", "alice"), _job("backend-a", "frontend-a", "alice")]
    assert audit_slugs.shared_canisters(jobs) == {}


def test_a_self_job_naming_a_victims_frontend_lists_that_frontend():
    jobs = [_job("backend-v", "frontend-v", "victim"), _job("backend-c", "frontend-v", "backend-c")]
    jobs.insert(0, _job("backend-c", "frontend-c", "mallory"))
    assert audit_slugs.shared_canisters(jobs) == {"frontend-v": ["mallory", "victim"]}


def test_a_realm_upgrading_itself_is_not_a_second_requester():
    jobs = [_job("backend-a", "frontend-a", "alice"), _job("backend-a", "frontend-a", "backend-a")]
    assert audit_slugs.shared_canisters(jobs) == {}
