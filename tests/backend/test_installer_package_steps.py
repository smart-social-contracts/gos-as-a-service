"""A package step installs only while the realm is in setup, on its first pass and on a retry alike.

The installer holds every permission on a realm it creates. Once the founder has launched the realm, its governance
decides which packages it installs, so a job retried after launch installs none of its order's packages.

Runs of the installer's real main.py on a simulated IC (``installer_sim``).
"""

from installer_sim import simulate

# A codex block is what makes the installer install packages; the extension comes along with it.
ORDER = {"codex": {"package": "codex-a", "version": "1.0.0"}, "extensions": [{"id": "ext-a", "version": "1.0.0"}]}


def _installs(sim, since=0):
    return [call for call in sim.calls[since:]
            if call.method == "run" and call.args[0] in ("extension_install", "codex_install")]


def _package_steps(installer, job):
    task = installer.DeployTask["name", job.ext_deploy_task_id]
    return sorted((s for s in task.steps if s.kind in ("extension", "codex")), key=lambda s: s.kind)


def test_a_founding_install_runs_while_the_realm_is_in_setup(installer):
    sim = simulate(installer, realms=1, realm_fields=ORDER)

    assert [call.args[0] for call in _installs(sim)] == ["extension_install", "codex_install"]
    (job,) = installer.DeploymentJob.instances()
    assert job.status == "completed"
    assert [step.status for step in _package_steps(installer, job)] == ["completed", "completed"]


def test_a_retry_after_launch_installs_no_package(installer):
    def refuse(call):
        if call.method != "run":
            return None
        if call.args[0] in ("extension_install", "codex_install"):
            return "the file registry did not answer"
        if call.args[0] == "setup_step" and '"infrastructure"' in call.args[1]:
            return "the file registry did not answer"
        return None

    sim = simulate(installer, realms=1, realm_fields=ORDER, realm_refuses=refuse)
    (job,) = installer.DeploymentJob.instances()
    assert job.status == "failed"
    assert len(_installs(sim)) == 2  # the first pass tried both, while the realm was in setup

    sim.realm_refuses = None
    sim.realm_status = "alpha"  # the founder launched the realm
    sim.caller_id = job.caller_principal
    before = len(sim.calls)
    sim.run(installer.retry_deployment(job.name))
    sim.run_until(sim.t + 600)

    assert [c.args[0] for c in sim.calls[before:] if c.method == "run" and c.args[0] == "setup_step"]  # it did retry
    assert _installs(sim, before) == []
    for step in _package_steps(installer, job):
        assert step.status == "failed"
        assert "launched" in step.error
