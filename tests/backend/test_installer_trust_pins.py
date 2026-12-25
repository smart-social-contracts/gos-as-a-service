"""The installer pins the digests of the deployment's list in the realm's trust policy, while the realm is in setup.

The setup wizard inside the realm installs the founder's codex and its extensions after the installer is done, with
marketplace approval on: it installs the list's packages because their digests are pinned in ``trusted_approvers``.
``setup_step trust_policy`` replaces the list it is sent, so the installer reads the approvers the realm has first and
keeps them, the list's digests after them. A realm that has them all is left as it is, so a retried job changes
nothing. When the pins cannot be set the job fails and the credits held for it are given back.

Runs of the installer's real main.py on a simulated IC (``installer_sim``).
"""

import json

from installer_sim import simulate
from test_installer_approval_on import approval_switched_off, balance
from installer_sim import STARTING_CREDITS
from test_installer_packages_lock import DIGEST, ORDER, run

LIST_DIGESTS = [
    DIGEST["codex-a"],
    DIGEST["ext-a"],
    DIGEST["ext-dep"],
]  # in the list's order


def trust_policy_calls(sim, since=0):
    return [
        json.loads(c.args[1])
        for c in sim.calls[since:]
        if c.method == "run"
        and c.args[0] == "setup_step"
        and json.loads(c.args[1]).get("step") == "trust_policy"
    ]


def backend(installer):
    (job,) = installer.DeploymentJob.instances()
    return job, job.backend_canister_id


def test_every_digest_of_the_list_is_pinned_also_of_the_packages_the_installer_did_not_install(
    installer,
):
    sim = run(
        installer
    )  # the order installs codex-a and ext-a; the list also names ext-dep

    job, realm = backend(installer)
    assert job.status == "completed"
    assert sim.trusted_approvers[realm] == LIST_DIGESTS
    assert trust_policy_calls(sim) == [
        {"step": "trust_policy", "trusted_approvers": LIST_DIGESTS}
    ]


def test_a_deployment_that_installs_no_package_still_pins_the_list(installer):
    sim = run(
        installer, order={}
    )  # the portal leaves codex and extensions to the setup wizard

    job, realm = backend(installer)
    assert job.status == "completed"
    assert sim.trusted_approvers[realm] == LIST_DIGESTS


def test_the_approvers_the_realm_has_are_kept_and_the_lists_digests_come_after_them(
    installer,
):
    held = ["approver-principal", DIGEST["ext-a"]]

    class Held(dict):
        def get(self, key, default=None):
            return dict.get(self, key, list(held))

    sim = run(installer, trusted_approvers=Held())

    _job, realm = backend(installer)
    assert sim.trusted_approvers[realm] == held + [DIGEST["codex-a"], DIGEST["ext-dep"]]


def test_a_retried_job_leaves_pins_the_realm_has_as_they_are(installer):
    refusing = {"on": True}
    sim = run(
        installer,
        realm_refuses=lambda call: "the file registry did not answer"
        if refusing["on"] and call.args[0] == "codex_install"
        else None,
    )
    job, realm = backend(installer)
    assert job.status == "failed"
    assert sim.trusted_approvers[realm] == LIST_DIGESTS
    sent = len(trust_policy_calls(sim))

    refusing["on"] = False
    sim.caller_id = job.caller_principal
    sim.run(installer.retry_deployment(job.name))
    sim.run_until(sim.t + 600)

    assert sim.trusted_approvers[realm] == LIST_DIGESTS
    assert len(trust_policy_calls(sim)) == sent  # nothing to add, so nothing was sent


def test_a_pins_step_run_again_after_the_realm_kept_them_sends_nothing_more(installer):
    world = {}

    def reply_lost_once(call):
        if (
            call.args[0] == "setup_step"
            and '"trust_policy"' in call.args[1]
            and not world.get("lost")
        ):
            world["lost"] = True
            world["sim"].trusted_approvers[call.target] = json.loads(call.args[1])[
                "trusted_approvers"
            ]
            return "Rejection code 2: the reply was lost"  # the realm kept them; the step runner tries again
        return None

    sim = run(
        installer,
        realm_refuses=reply_lost_once,
        prepare=lambda sim: world.update(sim=sim),
    )

    job, realm = backend(installer)
    assert job.status == "completed"
    assert sim.trusted_approvers[realm] == LIST_DIGESTS
    assert len(trust_policy_calls(sim)) == 1


def test_pins_that_cannot_be_set_fail_the_job_and_give_the_credits_back(installer):
    def refuse(call):
        if call.args[0] == "setup_step" and '"trust_policy"' in call.args[1]:
            return "trusted_approvers is above 65536 characters"
        return None

    sim = run(installer, realm_refuses=refuse)

    job, _realm = backend(installer)
    assert job.status == "failed"
    assert job.error.startswith("realm bootstrap failed") and "trust_pins" in job.error
    assert "65536" in job.error
    assert sim.settlements[job.name] == ["failed"]
    assert balance() == STARTING_CREDITS


def test_pins_carry_no_trust_policy_setting_but_the_approvers(installer):
    sim = run(installer)

    assert all(
        set(call) == {"step", "trusted_approvers"} for call in trust_policy_calls(sim)
    )
    assert approval_switched_off(sim) == []


def test_without_a_list_nothing_is_pinned(installer):
    sim = simulate(installer, realms=1)  # neither a list nor a package

    (job,) = installer.DeploymentJob.instances()
    assert job.status == "completed"
    assert trust_policy_calls(sim) == []
    assert sim.trusted_approvers == {}
