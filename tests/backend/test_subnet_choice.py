"""The founder's choice of subnet is kept or refused, never dropped.

An ordinary request may ask for a subnet type the installer offers (``allowed_subnet_types``, by default "european",
what the portal's wizard offers) or a subnet the conductor lists (``subnet_list``, and its ``creatable_subnets`` too
when it gives them). Anything else is refused when the deployment is requested, before credits are held and before
anything counts as a failed job; if the conductor cannot be read, the refusal says to try again in a minute. Of a
request's ``casals`` block only the placement stays: the section is the configured one, the stand the job's own.

Runs of the installer's real main.py on a simulated IC (``installer_sim``).
"""

import json

import pytest

from installer_sim import REGISTRY_ID, simulate
from test_installer_packages_lock import stand_creates


def placement(sim):
    (args,) = {
        json.dumps(json.loads(c.args[0]), sort_keys=True) for c in stand_creates(sim)
    }
    return json.loads(args).get("subnet", "")


@pytest.mark.parametrize("casals, asked, subnets", [
    ({"subnet_type": "european"}, "type:european", None),
    ({"subnet": "subnet-eu-1"}, "subnet-eu-1", ["subnet-app-1", " subnet-eu-1 "]),
    # A conductor that lists its subnets as records, and an entry that names none.
    ({"subnet": "subnet-eu-1"}, "subnet-eu-1", [7, {"id": 7, "name": "?"}, {"id": 7, "principal": " subnet-eu-1 "}]),
    ({}, "", None),
])
def test_a_placement_the_platform_offers_is_kept(installer, casals, asked, subnets):
    sim = simulate(installer, realms=1, manifest_fields={"casals": {"section": "Deployments", **casals}},
                   before=lambda sim: setattr(sim, "subnets", subnets))

    (job,) = installer.DeploymentJob.instances()
    assert job.status == "completed"
    assert placement(sim) == asked


@pytest.mark.parametrize(
    "casals, world, message",
    [
        (
            {"subnet_type": "fiduciary"},
            {},
            "subnet type 'fiduciary' is not offered here: choose Automatic or european",
        ),
        (
            {"subnet": "subnet-elsewhere"},
            {},
            "subnet subnet-elsewhere is not one the platform places realms on",
        ),
        ({"subnet": 7}, {}, "the subnet is not a subnet id"),
        (
            {"subnet": "subnet-eu-1"},
            {"subnets": None},
            "the list of subnets could not be read; try again in a minute",
        ),
        (
            {"subnet": "subnet-eu-1"},
            {"script": {"subnet_list": {"Err": "IC0504: out of cycles"}}},
            "the list of subnets could not be read; try again in a minute",
        ),
    ],
)
def test_a_placement_it_does_not_offer_is_refused_before_anything_is_held_or_counted(
    installer, casals, world, message
):
    def set_world(sim):
        for key, value in world.items():
            setattr(sim, key, value)

    sim = simulate(
        installer,
        realms=1,
        manifest_fields={"casals": {"section": "Deployments", **casals}},
        before=set_world,
    )

    assert [m for m in sim.refused if message in m], sim.refused
    assert (
        list(installer.DeploymentJob.instances()) == []
    )  # nothing stored, so no failed job counts
    assert stand_creates(sim) == [] and sim.settlements == {}


def test_with_no_subnet_type_offered_european_is_refused(installer):
    def none_offered(sim):
        installer.apply_installer_config({"allowed_subnet_types": []})

    sim = simulate(
        installer,
        realms=1,
        manifest_fields={"casals": {"subnet_type": "european"}},
        before=none_offered,
    )

    assert [m for m in sim.refused if "not offered here: choose Automatic" in m]


def test_a_subnet_the_conductor_cannot_create_on_is_refused(installer):
    def creatable_too(sim):
        real = sim._casals

        def casals(call):
            answer = real(call)
            if call.method == "subnet_list":
                answer["creatable_subnets"] = ["subnet-app-1"]
            return answer

        sim._casals = casals

    sim = simulate(
        installer,
        realms=1,
        manifest_fields={"casals": {"subnet": "subnet-eu-1"}},
        before=creatable_too,
    )

    assert [
        m
        for m in sim.refused
        if "subnet subnet-eu-1 is not one the platform places realms on" in m
    ]


def test_only_the_placement_stays_of_a_requests_casals_block(installer):
    simulate(
        installer,
        realms=1,
        manifest_fields={
            "casals": {
                "section": "Infra",
                "stand": "realm-registry",
                "subnet_type": "european",
                "members": ["x"],
                "baton": "b",
            }
        },
    )

    (job,) = installer.DeploymentJob.instances()
    kept = json.loads(job.manifest_json)["casals"]
    assert set(kept) == {"section", "stand", "subnet_type"}
    assert kept["section"] == "Deployments" and kept["subnet_type"] == "european"


def test_a_controllers_placement_is_its_own(installer):
    sim = simulate(installer, realms=0, run_s=0)
    sim.is_controller, sim.caller_id = (lambda _principal: True), "controller-principal"
    manifest = {
        "network": "local",
        "realm": {"name": "Ops"},
        "registry_canister_id": REGISTRY_ID,
        "requesting_principal": "controller-principal",
        "founder": "controller-principal",
        "casals": {
            "section": "Deployments",
            "stand": "ops",
            "subnet": "a-subnet-only-ops-knows",
        },
    }

    def go():
        yield from installer.enqueue_deployment(json.dumps(manifest))

    sim.run(go())
    sim.run_until(900)
    assert not [c for c in sim.calls if c.method == "subnet_list"]
    assert placement(sim) == "a-subnet-only-ops-knows"


def test_the_offered_types_are_a_setting_with_european_for_an_installer_configured_before(
    installer,
):
    from ic_python_db import Database

    installer._config().casals_section = "Deployments"
    storage = Database.get_instance()._db_storage.data
    (key,) = [k for k, v in storage.items() if '"allowed_subnet_types_json"' in str(v)]
    row = json.loads(storage[key])
    del row["allowed_subnet_types_json"]
    storage[key] = json.dumps(row)
    Database.get_instance().clear_registry()
    assert installer.installer_config_payload()["allowed_subnet_types"] == ["european"]

    with pytest.raises(ValueError):
        installer.apply_installer_config({"allowed_subnet_types": "european"})
    installer.apply_installer_config(
        {"allowed_subnet_types": ["european", "application"]}
    )
    assert installer.installer_config_payload()["allowed_subnet_types"] == [
        "application",
        "european",
    ]
