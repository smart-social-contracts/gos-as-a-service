"""The installer leaves a realm's marketplace approval on, and a founding install that fails fails the job.

No step of a deployment sends a trust policy that switches marketplace approval off: a founding install names the
digest of the package it installs instead. A package step of a deployment with a list of packages is one of the
realm's founding installs, so when one fails (the realm refuses the digest, the list does not name the package, the
realm cannot check checksums) the job fails and the credits held for it are given back, as for any failed job.

Runs of the installer's real main.py on a simulated IC (``installer_sim``).
"""

import json

import pytest

from installer_sim import DEPLOYMENT_COST, FOUNDER, STARTING_CREDITS, simulate
from realm_installer import packages_lock
from test_installer_packages_lock import (
    DIGEST,
    ORDER,
    installs,
    lock_bytes,
    package_steps,
    ref_for,
    run,
)

FLAGS = {"test_flags": {"test_mode": True, "ii_bypass": True}}


def approval_switched_off(sim):
    """Every realm call whose arguments turn marketplace approval off."""
    found = []
    for call in sim.calls:
        if call.method not in ("run", "read") or len(call.args) < 2:
            continue
        try:
            args = json.loads(call.args[1])
        except (TypeError, ValueError):
            continue
        if _off(args):
            found.append((call.args[0], args))
    return found


def _off(value):
    if isinstance(value, dict):
        return any(
            (k == "require_marketplace_approval" and v is not True) or _off(v)
            for k, v in value.items()
        )
    if isinstance(value, list):
        return any(_off(v) for v in value)
    return False


def balance():
    from realm_registry_backend.api.credits import get_user_credits

    return int(get_user_credits(f"{FOUNDER}-0")["credits"]["balance"])


@pytest.mark.parametrize(
    "deployment", ["with a list", "without a list or a package", "with test flags"]
)
def test_no_step_switches_marketplace_approval_off(installer, deployment):
    if deployment == "without a list or a package":
        sim = simulate(installer, realms=1)
    elif deployment == "with test flags":
        data = lock_bytes()
        sim = simulate(
            installer,
            realms=1,
            realm_fields=ORDER,
            manifest_fields={
                packages_lock.MANIFEST_KEY: ref_for(data),
                "can_test_mode": True,
                **FLAGS,
            },
            before=lambda sim: sim.files.__setitem__(
                packages_lock.location("0.8.3"), data
            ),
        )
    else:
        sim = run(installer, deps=["ext-dep"])

    (job,) = installer.DeploymentJob.instances()
    assert job.status == "completed"
    assert [
        c for c in sim.calls if c.method == "run" and c.args[0] == "setup_step"
    ]  # the setup steps ran
    assert approval_switched_off(sim) == []
    assert not [
        c
        for c in sim.calls
        if c.method == "run"
        and c.args[0] == "setup_step"
        and json.loads(c.args[1]).get("step") == "trust_policy"
        and "require_marketplace_approval" in json.loads(c.args[1])
    ]


def test_a_retried_job_switches_approval_off_in_no_step_either(installer):
    refusing = {"on": True}
    sim = run(
        installer,
        realm_refuses=lambda call: "the file registry did not answer"
        if refusing["on"] and call.args[0] == "codex_install"
        else None,
    )
    (job,) = installer.DeploymentJob.instances()
    refusing["on"] = False
    sim.caller_id = job.caller_principal
    sim.run(installer.retry_deployment(job.name))
    sim.run_until(sim.t + 600)

    assert approval_switched_off(sim) == []


def test_a_realm_that_refuses_a_founding_installs_digest_fails_the_job_and_gives_the_credits_back(
    installer,
):
    refusal = f"ext/ext-a/2.0.0 is sha256:{'1' * 64}, not the {DIGEST['ext-a']} the call names: nothing was installed"
    sim = run(
        installer,
        realm_refuses=lambda call: refusal
        if call.args[0] == "extension_install"
        else None,
    )

    (job,) = installer.DeploymentJob.instances()
    assert job.status == "failed"
    assert job.error.startswith("founding installs failed") and refusal in job.error
    assert sim.settlements[job.name] == ["failed"]
    assert balance() == STARTING_CREDITS
    assert not [c for c in sim.calls if c.method == "register_realm"]


def test_a_package_the_list_does_not_name_fails_the_job(installer):
    def gain_a_dependency(
        sim,
    ):  # after the request and the check before the stand: only the steps can see it
        sim.at(
            20,
            lambda: sim.manifests.__setitem__(
                ("codex-a", "1.0.0"),
                {"id": "codex-a", "version": "1.0.0", "dependencies": ["ext-b"]},
            ),
        )

    sim = run(installer, prepare=gain_a_dependency)

    (job,) = installer.DeploymentJob.instances()
    assert job.status == "failed"
    assert "ext-b is not in the list of packages of GOS 0.8.3" in job.error
    assert sim.settlements[job.name] == ["failed"]
    assert balance() == STARTING_CREDITS


@pytest.mark.parametrize(
    "world, message",
    [
        ({"realm_checks_checksums": False}, "does not check a package's checksum"),
        ({"realm_version": "v0.7.0"}, "runs Realms GOS v0.7.0, not the 0.8.3"),
    ],
)
def test_a_realm_that_cannot_take_the_lists_packages_fails_the_job(
    installer, world, message
):
    sim = run(installer, **world)

    (job,) = installer.DeploymentJob.instances()
    assert job.status == "failed"
    assert message in job.error
    assert sim.settlements[job.name] == ["failed"]
    assert installs(sim) == []


def test_a_deployment_whose_founding_installs_all_ran_is_charged(installer):
    sim = run(installer)

    (job,) = installer.DeploymentJob.instances()
    assert job.status == "completed"
    assert sim.settlements[job.name] == ["succeeded"]
    assert balance() == STARTING_CREDITS - DEPLOYMENT_COST
    assert all(
        step.status == "completed" for step in package_steps(installer, job).values()
    )
