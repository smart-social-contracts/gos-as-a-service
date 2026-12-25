"""The network a realm records, for an order no controller made: a production name (ic, production or none) or the
name of the platform the installer is configured as (gos_environment). Any other is the platform's own name on demo,
test and local, and ic on production and staging. Without a configured platform the order's stays, and a
controller's order keeps its own. The job keeps the network its realm records.

Runs of the installer's real main.py on a simulated IC (``installer_sim``).
"""

import json

import pytest

from installer_sim import REGISTRY_ID, simulate


def _installed(sim):
    """The setup_step install the realm was sent."""
    (install,) = [
        json.loads(c.args[1])
        for c in sim.calls
        if c.method == "run"
        and c.args[0] == "setup_step"
        and '"step": "install"' in c.args[1]
    ]
    return install


def _deploy(installer, platform, network, controller=False, **fields):
    def configure(sim):
        installer.apply_installer_config({"gos_environment": platform})
        if controller:
            sim.is_controller = lambda principal: str(principal) == REGISTRY_ID

    sim = simulate(
        installer,
        realms=1,
        manifest_fields={"network": network, **fields},
        before=configure,
    )
    (job,) = installer.DeploymentJob.instances()
    assert job.status == "completed", job.error
    return sim, job


@pytest.mark.parametrize(
    "platform, named, kept, recorded",
    [
        ("production", "test", "ic", "ic"),
        ("production", "staging", "ic", "ic"),
        ("production", "demo", "ic", "ic"),
        ("production", "local", "ic", "ic"),
        ("production", "ic", "ic", "ic"),
        ("staging", "staging", "staging", "staging"),
        ("staging", "local", "ic", "ic"),
        (
            "demo",
            "ic",
            "ic",
            "demo",
        ),  # a production name: the demo platform's realms are demo realms
        ("demo", "test", "demo", "demo"),
        ("test", "local", "test", "test"),
    ],
)
def test_the_network_of_an_ordinary_order_is_a_production_name_or_the_platforms(
    installer, platform, named, kept, recorded
):
    sim, job = _deploy(installer, platform, named)

    assert job.network == kept
    assert json.loads(job.manifest_json)["network"] == kept
    assert _installed(sim)["network"] == recorded


def test_without_a_configured_platform_the_orders_network_stays(installer):
    sim, job = _deploy(installer, "", "local")

    assert job.network == "local" and _installed(sim)["network"] == "local"


def test_a_controllers_order_keeps_its_network(installer):
    sim, job = _deploy(installer, "production", "local", controller=True)

    assert job.network == "local" and _installed(sim)["network"] == "local"


@pytest.mark.parametrize("platform", ["demo", "test"])
@pytest.mark.parametrize("named", ["ic", "the platform's"])
def test_a_can_test_mode_order_on_demo_and_test_records_the_platform_and_takes_test_settings(
    installer, platform, named
):
    sim, job = _deploy(
        installer,
        platform,
        "ic" if named == "ic" else platform,
        can_test_mode=True,
        test_flags={"test_mode": True, "ii_bypass": True},
    )

    install = _installed(sim)
    assert (install["network"], install["can_test_mode"]) == (platform, True)
    flags = [
        json.loads(c.args[1])
        for c in sim.calls
        if c.method == "run"
        and c.args[0] == "setup_step"
        and '"test_mode": true' in c.args[1]
    ]
    assert flags and flags[0]["test_flags"] == {"test_mode_ii_bypass": True}
