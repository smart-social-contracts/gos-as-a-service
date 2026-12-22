"""The installer has a new realm pin its own folders on its frontend, ``/ext/`` (extension bundles) and ``/custom/``
(branding images), so that a website deploy keeps them, and checks the frontend's own list (main._pin_realm_folders).

The installer holds no Commit on a realm's frontend, so the realm, which does, pins them (its ``frontend_pin``
operation). Staging's realm made through the portal on 20 Dec 2026 had none pinned (list_pinned_directories was
``vec {}``) while serving 24 extensions: a website upgrade would have deleted every extension screen. Run on the
simulated IC with the installer's real code (installer_sim)."""

import json

from installer_sim import simulate


def grant_step(installer):
    (step,) = [s for s in installer.DeployStep.instances() if s.kind == "grant_frontend_access"]
    return step, json.loads(step.result_json or "{}")


def test_a_new_realm_pins_its_folders_and_the_installer_checks_the_frontend_s_list(installer):
    sim = simulate(installer, realms=1, heartbeat_phase_s=600)
    (job,) = installer.DeploymentJob.instances()
    asked = [(c.target, c.method, c.args[0] if c.args else None) for c in sim.calls
             if (c.method == "run" and c.args and c.args[0] == "frontend_pin") or c.method == "list_pinned_directories"]
    assert [m for _, m, _ in asked] == ["run", "list_pinned_directories"]
    assert asked[0][0].endswith("-backend") and asked[1][0].endswith("-frontend")
    step, result = grant_step(installer)
    assert step.status == "completed" and result["folders_pinned"] is True and "pin_warning" not in result
    assert job.status == "completed"


def test_a_realm_release_without_frontend_pin_still_deploys_with_a_warning_that_says_so(installer):
    sim = simulate(installer, realms=1, heartbeat_phase_s=600,
                   realm_refuses=lambda call: "unknown operation 'frontend_pin'"
                   if call.method == "run" and call.args and call.args[0] == "frontend_pin" else None)
    (job,) = installer.DeploymentJob.instances()
    step, result = grant_step(installer)
    assert step.status == "completed" and job.status == "completed"
    assert result["folders_pinned"] is False
    assert "no frontend_pin operation" in result["pin_warning"] and "/ext/" in result["pin_warning"]
    assert sim.settlements[job.name] == ["succeeded"]
