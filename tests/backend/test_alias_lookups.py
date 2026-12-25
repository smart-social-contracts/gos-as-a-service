"""A record named by its alias (a slug, a realm or listing id, a principal, a job id) is found by that name only.

ic-python-db's ``Type[key]`` tries ``key`` as the internal row number first, so a name made of digits would resolve to
whichever record holds that row. The canisters look such records up with ``Type["<alias field>", key]``.
"""

import ast
from pathlib import Path

import _cdk as basilisk
import pytest
from ic_python_db import Database

from realm_registry_backend.api.credits import add_user_credits, get_user_credits
from realm_registry_backend.api.listings import caller_may_manage
from realm_registry_backend.api.registry import register_realm_by_caller
from realm_registry_backend.api.slugs import (
    claim_slug_by_caller,
    mark_pretty_hostname_status,
    resolve_slug,
)
from realm_registry_backend.core.env_config import apply_env_config, get_installer_id
from realm_registry_backend.core.models import RealmRecord, SlugRecord, UserCredits

SRC = Path(__file__).resolve().parents[2] / "src"
CANISTERS = ("realm_registry_backend", "realm_installer")
INSTALLER = "installer-principal"
mock_ic = basilisk.ic


def _next_row(type_name: str) -> int:
    """The row number the next record of ``type_name`` gets."""
    return Database.get_instance().max_id(type_name) + 1


@pytest.fixture
def clean_registry():
    previous_installer, previous_caller = (
        get_installer_id(),
        mock_ic.caller.return_value,
    )
    apply_env_config(
        {"portal_url": "https://portal.example", "installer_id": INSTALLER}
    )
    yield
    for model in (SlugRecord, RealmRecord, UserCredits):
        for row in list(model.instances()):
            row.delete()
    apply_env_config({"installer_id": previous_installer})
    mock_ic.caller.return_value = previous_caller


# Each realm's frontend: a canister id of its own.
FRONTENDS = {
    "backend-first": "ryjl3-tyaaa-aaaaa-aaaba-cai",
    "backend-second": "rrkah-fqaaa-aaaaa-aaaaq-cai",
    "backend-owner": "r7inp-6aaaa-aaaaa-aaabq-cai",
}


def _register(backend_id: str):
    mock_ic.caller.return_value = backend_id
    assert register_realm_by_caller(
        "Realm", frontend_canister_id=FRONTENDS[backend_id]
    )["success"]


def _claim(slug: str, backend_id: str) -> dict:
    mock_ic.caller.return_value = INSTALLER
    return claim_slug_by_caller(slug, FRONTENDS[backend_id], backend_id)


def test_a_slug_of_digits_keeps_its_realm_once_that_row_number_exists(clean_registry):
    _register("backend-first")
    _register("backend-second")
    digits = str(_next_row("SlugRecord") + 1)  # the row the second claim below creates

    assert _claim(digits, "backend-first")["success"]
    assert _claim("second-realm", "backend-second")["success"]
    assert SlugRecord["slug", "second-realm"]._id == digits

    resolved = resolve_slug(digits)
    assert resolved["realm_id"] == "backend-first"
    assert resolved["frontend_canister_id"] == FRONTENDS["backend-first"]
    mark_pretty_hostname_status(digits, "live", is_controller=True)
    assert SlugRecord["slug", "second-realm"].pretty_hostname_status == "pending"


def test_a_digits_principal_reads_its_own_credits_not_another_accounts(clean_registry):
    row = str(_next_row("UserCredits"))
    add_user_credits("someone-else", 40)

    credits = get_user_credits(row)["credits"]
    assert credits["principal_id"] == row
    assert credits["balance"] == 0


def test_a_listing_id_of_digits_is_not_another_realms_listing(clean_registry):
    row = str(_next_row("RealmRecord"))
    _register("backend-owner")

    assert not caller_may_manage(row, "backend-owner", is_controller=False)
    assert caller_may_manage("backend-owner", "backend-owner", is_controller=False)


def test_a_job_id_of_digits_is_not_another_job(installer):
    from installer_sim import simulate

    simulate(installer, realms=1)
    (job,) = installer.DeploymentJob.instances()

    assert "Err" in installer.get_deployment_job_status(str(job._id))
    assert "Ok" in installer.get_deployment_job_status(job.name)


def _aliased_types(tree: ast.Module) -> set:
    return {
        node.name
        for node in ast.walk(tree)
        if isinstance(node, ast.ClassDef)
        and any(
            isinstance(stmt, ast.Assign)
            and any(getattr(t, "id", None) == "__alias__" for t in stmt.targets)
            for stmt in node.body
        )
    }


def test_the_canisters_look_records_up_by_their_alias_field():
    trees = {
        path: ast.parse(path.read_text())
        for c in CANISTERS
        for path in (SRC / c).rglob("*.py")
    }
    aliased = set().union(*(_aliased_types(tree) for tree in trees.values()))
    assert {"SlugRecord", "RealmRecord", "UserCredits", "DeploymentJob"} <= aliased

    by_row_or_alias = [
        f"{path.relative_to(SRC)}:{node.lineno}"
        for path, tree in trees.items()
        for node in ast.walk(tree)
        if isinstance(node, ast.Subscript)
        and getattr(node.value, "id", None) in aliased
        and not isinstance(node.slice, ast.Tuple)
    ]
    assert by_row_or_alias == []
