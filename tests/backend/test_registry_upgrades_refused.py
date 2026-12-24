"""Upgrades asked for by a realm are not available yet.

``request_upgrade`` refuses everyone but a controller in one sentence, before any credit is looked at or held and
before the installer is asked: who asks, who pays, and whether Casals or the installer upgrades a realm are still to
be designed.
"""

import json

from realm_registry_backend.core.models import CreditTransaction, DeploymentCreditHold

REALM = "rrkah-fqaaa-aaaaa-aaaeq-cai"


def test_a_realm_asking_for_an_upgrade_is_refused_before_anything_else(
    registry, monkeypatch
):
    asked = []
    monkeypatch.setattr(
        registry, "get_user_credits", lambda *a: asked.append(a) or {"success": True}
    )
    monkeypatch.setattr(
        registry,
        "get_registered_realm",
        lambda *a: asked.append(a) or {"success": True},
    )
    registry.ic.caller.return_value = REALM
    registry.ic.is_controller.return_value = False
    holds_before = len(list(DeploymentCreditHold.instances()))
    history_before = len(list(CreditTransaction.instances()))

    run = registry.request_upgrade(
        json.dumps(
            {
                "backend_canister_id": REALM,
                "reported_cycles": 10**13,
                "current_version": "0.8.2",
                "network": "ic",
            }
        )
    )
    try:
        run.send(None)
        raise AssertionError("it asked another canister")
    except StopIteration as done:
        reply = json.loads(done.value)

    assert reply == {"success": False, "error": registry.UPGRADES_REFUSED}
    assert reply["error"] == (
        "Upgrades asked for by a realm are not available yet: "
        "only a controller may start one for now."
    )
    assert asked == []
    assert len(list(DeploymentCreditHold.instances())) == holds_before
    assert len(list(CreditTransaction.instances())) == history_before
