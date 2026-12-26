"""Tests for the "wait until the conductor installed the stand" readiness helper."""

import json

from installer_sim import FOUNDER, simulate
from stand_readiness import (
    installed_stand_canisters,
    stand_baton_id,
    stand_build_gate,
    stand_declared,
    stand_of_canister,
    stand_readiness,
    stand_required_members,
)


def test_stand_of_canister_follows_a_rename():
    tree = {"canisters": [{"name": "valencia-backend", "canister_id": "b-id", "stand": "valencia"}]}
    assert stand_of_canister(tree, "b-id") == "valencia"
    assert stand_of_canister(tree, "other") == ""
    assert stand_of_canister(tree, "") == ""
    assert stand_of_canister({}, "b-id") == ""


def test_stand_declared():
    assert stand_declared(_tree("alpha", []), "alpha") is True
    assert stand_declared(_tree("alpha", []), "beta") is False
    assert stand_declared({}, "alpha") is False


def _tree(stand: str, canisters: list[dict], built_at: int = 0, build_error: str = "") -> dict:
    """An ``orchestra_get`` reply: canisters carry their stand; stands their build state."""
    return {
        "canisters": [{"name": "file-registry", "canister_id": "fr-1", "status": "ready", "stand": "platform"},
                      *({**c, "stand": stand} for c in canisters)],
        "stands": [{"name": "platform", "built_at": 1, "build_error": ""},
                   {"name": stand, "built_at": built_at, "build_error": build_error}],
    }


def test_required_members_are_backend_and_frontend():
    assert stand_required_members("alpha") == ["alpha-backend", "alpha-frontend"]


def test_created_but_not_installed_is_not_ready():
    tree = _tree("alpha", [
        {"name": "alpha-baton", "canister_id": "b-1", "status": "installed"},
        {"name": "alpha-backend", "canister_id": "be-1", "status": "created"},
        {"name": "alpha-frontend", "canister_id": "", "status": "pending"},
    ])
    ready, missing = stand_readiness(tree, "alpha", stand_required_members("alpha"))
    assert ready == {"alpha-baton": "b-1"}
    assert missing == ["alpha-backend", "alpha-frontend"]


def test_ready_when_every_required_member_is_installed():
    tree = _tree("alpha", [
        {"name": "alpha-baton", "canister_id": "b-1", "status": "installed"},
        {"name": "alpha-backend", "canister_id": "be-1", "status": "installed"},
        {"name": "alpha-frontend", "canister_id": "fe-1", "status": "installed"},
    ])
    ready, missing = stand_readiness(tree, "alpha", stand_required_members("alpha"))
    assert missing == []
    assert ready["alpha-backend"] == "be-1"
    assert ready["alpha-frontend"] == "fe-1"


def test_token_is_not_a_required_stand_member():
    canisters = [
        {"name": "alpha-backend", "canister_id": "be-1", "status": "installed"},
        {"name": "alpha-frontend", "canister_id": "fe-1", "status": "installed"},
        {"name": "alpha-token", "canister_id": "tk-1", "status": "installed"},
    ]
    ready, missing = stand_readiness(_tree("alpha", canisters), "alpha",
                                     stand_required_members("alpha"))
    assert missing == []
    assert "alpha-token" not in stand_required_members("alpha")
    assert ready["alpha-token"] == "tk-1"


def _built_tree(stand: str, built: bool, build_error: str = "") -> dict:
    return _tree(stand, [
        {"name": f"{stand}-backend", "canister_id": "be-1", "status": "installed"},
        {"name": f"{stand}-frontend", "canister_id": "fe-1", "status": "ready"},
    ], built_at=1700000000 if built else 0, build_error=build_error)


def test_installed_wasm_is_not_ready_while_assets_are_still_uploading():
    gate, detail = stand_build_gate(_built_tree("alpha", built=False), "alpha")
    assert gate == "waiting"
    assert "being built" in detail


def test_build_error_fails_the_stand():
    gate, detail = stand_build_gate(
        _built_tree("alpha", built=False, build_error="not built after 12 rounds"),
        "alpha",
    )
    assert gate == "failed"
    assert detail == "not built after 12 rounds"


def test_built_stand_with_no_error_is_ready():
    gate, detail = stand_build_gate(_built_tree("alpha", built=True), "alpha")
    assert gate == "ready"
    assert detail == ""


def test_other_stands_and_missing_stand_are_ignored():
    tree = _tree("beta", [
        {"name": "beta-backend", "canister_id": "be-2", "status": "installed"},
    ])
    assert installed_stand_canisters(tree, "alpha") == {}
    assert installed_stand_canisters({}, "alpha") == {}
    _, missing = stand_readiness(tree, "alpha", stand_required_members("alpha"))
    assert missing == ["alpha-backend", "alpha-frontend"]


def test_stand_baton_id_names_the_stand_baton():
    ready = {"alpha-backend": "be-1", "alpha-frontend": "fe-1", "alpha-baton": "bt-1"}
    assert stand_baton_id("alpha", ready) == "bt-1"
    assert stand_baton_id("alpha", {"alpha-frontend": "fe-1"}) == ""
    assert stand_baton_id("beta", ready) == ""


# -- what the installer does with each answer --------------------------------------------------------------------------


def _deployed(installer, change):
    """One realm requested, with ``change(sim, tree)`` applied to every tree the conductor answers with a stand in."""

    def before(sim):
        def answer(call):
            tree = sim._casals(call)
            if tree["canisters"]:
                change(sim, tree)
            return {"Ok": json.dumps(tree)}

        sim.script["orchestra_get"] = answer

    sim = simulate(installer, realms=1, heartbeat_phase_s=600, before=before)
    return sim, next(j for j in installer.DeploymentJob.instances() if j.caller_principal == f"{FOUNDER}-0")


def test_a_stand_whose_build_stopped_fails_the_job_with_the_conductors_reason(installer):
    sim, job = _deployed(installer, lambda _sim, tree: tree["stands"][0].update(build_error="index.html: no space"))
    assert job.status == "failed" and job.error.endswith("did not finish: index.html: no space")
    assert (job.assets_verified, job.backend_canister_id or "") == (0, "")
    assert sim.settlements[job.name] == ["failed"]


def test_a_stand_still_being_built_is_waited_for(installer):
    sim, job = _deployed(installer, lambda sim, tree: sim.t < 300 and tree["stands"][0].update(built_at=0))
    assert job.status == "completed"
    assert next(when for when, status in sim.history[job.name] if status == "extensions") >= 300


def test_the_canisters_of_another_requesters_job_are_never_recorded(installer):
    theirs = {f"realm-theirs-{kind}" for kind in ("backend", "frontend")}
    installer._create_job(name="job_theirs", status="completed", caller_principal="someone-else",
                          backend_canister_id="realm-theirs-backend", frontend_canister_id="realm-theirs-frontend")

    def answer_theirs(_sim, tree):
        for canister in tree["canisters"]:
            canister["canister_id"] = f"realm-theirs-{canister['name'].rsplit('-', 1)[1]}"

    sim, job = _deployed(installer, answer_theirs)
    assert job.status == "failed" and "belongs to another requester" in job.error
    assert not job.backend_canister_id and not job.frontend_canister_id
    assert [call for call in sim.calls if call.target in theirs] == []
