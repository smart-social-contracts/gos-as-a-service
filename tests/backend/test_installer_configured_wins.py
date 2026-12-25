"""What the installer has configured wins over what an order no controller made names: the marketplace, the realm
registry (at the top level and under ``infra``) and the portal of ``federation.portal_url``. The manifest's value is
kept only where nothing is configured, and a controller's order keeps its own.

Runs of the installer's real main.py on a simulated IC (``installer_sim``).
"""

import json

from installer_sim import REGISTRY_ID, simulate

MARKETPLACE = "marketplace-configured"
PORTAL = "https://portal.configured"
NAMED = {
    "marketplace_canister_id": "marketplace-named",
    "realm_registry_canister_id": "registry-named",
    "infra": {
        "marketplace_canister_id": "marketplace-named",
        "realm_registry_canister_id": "registry-named",
    },
    "federation": {
        "slug": "quiet-cove",
        "portal_url": "https://elsewhere.example/r/quiet-cove",
    },
}


def _configure(installer, **values):
    return lambda sim: installer.apply_installer_config(values)


def _setup_steps(sim, step):
    return [
        json.loads(c.args[1])
        for c in sim.calls
        if c.method == "run"
        and c.args[0] == "setup_step"
        and f'"step": "{step}"' in c.args[1]
    ]


def _told_registry(sim):
    return [
        json.loads(c.args[1])["registry"]
        for c in sim.calls
        if c.method == "run" and c.args[0] == "host_registry"
    ]


def _slug_claims(sim):
    return [
        c.args for c in sim.calls if c.method == "claim_slug"
    ]  # call_raw: its Candid text


def test_what_the_installer_has_configured_wins_over_what_an_ordinary_order_names(
    installer,
):
    sim = simulate(
        installer,
        realms=1,
        manifest_fields=json.loads(json.dumps(NAMED)),
        before=_configure(installer, marketplace_id=MARKETPLACE, portal_url=PORTAL),
    )

    (job,) = installer.DeploymentJob.instances()
    assert job.status == "completed", job.error
    (infrastructure,) = _setup_steps(sim, "infrastructure")
    assert infrastructure["marketplace_canister_id"] == MARKETPLACE
    assert _told_registry(sim) == [REGISTRY_ID]
    (claim,) = _slug_claims(sim)
    assert f'"{PORTAL}"' in claim and "elsewhere.example" not in claim
    stored = json.loads(job.manifest_json)
    assert (
        stored["marketplace_canister_id"],
        stored["realm_registry_canister_id"],
    ) == (MARKETPLACE, REGISTRY_ID)
    assert stored["infra"] == {}
    assert stored["federation"]["portal_url"] == f"{PORTAL}/r/quiet-cove"


def test_the_manifests_value_is_kept_where_nothing_is_configured(installer):
    sim = simulate(installer, realms=1, manifest_fields=json.loads(json.dumps(NAMED)))

    (job,) = installer.DeploymentJob.instances()
    assert job.status == "completed", job.error
    (infrastructure,) = _setup_steps(sim, "infrastructure")
    assert infrastructure["marketplace_canister_id"] == "marketplace-named"
    assert _told_registry(sim) == [
        REGISTRY_ID
    ]  # the registry is configured whenever the registry orders
    (claim,) = _slug_claims(sim)
    assert '"https://elsewhere.example"' in claim


def test_a_controllers_order_keeps_what_it_names_and_is_still_checked(installer):
    def controller_orders(sim):
        installer.apply_installer_config(
            {"marketplace_id": MARKETPLACE, "portal_url": PORTAL}
        )
        sim.is_controller = lambda principal: str(principal) == REGISTRY_ID

    sim = simulate(
        installer,
        realms=1,
        manifest_fields=json.loads(json.dumps(NAMED)),
        before=controller_orders,
    )

    (job,) = installer.DeploymentJob.instances()
    assert job.status == "completed", job.error
    (infrastructure,) = _setup_steps(sim, "infrastructure")
    assert infrastructure["marketplace_canister_id"] == "marketplace-named"
    assert _told_registry(sim) == ["registry-named"]

    sim = simulate(
        installer,
        realms=1,
        manifest_fields={"realm_registry_canister_id": 1},
        before=controller_orders,
    )
    assert any(
        "realm_registry_canister_id is not text: nothing was built" in m
        for m in sim.refused
    ), sim.refused
