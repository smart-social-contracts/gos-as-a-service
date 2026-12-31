"""Of basilisk's built-in methods, the registry and the installer offer only `__shell__`, which answers controllers."""

import ast
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[2] / "src"
CANISTERS = ["realm_registry_backend", "realm_installer"]


def _features(canister: str) -> list:
    """The `__basilisk_features__` list in the canister's main.py, as basilisk reads it."""
    tree = ast.parse((SRC / canister / "main.py").read_text())
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            getattr(t, "id", None) == "__basilisk_features__" for t in node.targets
        ):
            return ast.literal_eval(node.value)
    return []


@pytest.mark.parametrize("canister", CANISTERS)
def test_shell_is_the_only_built_in_feature(canister):
    assert _features(canister) == ["shell"]


@pytest.mark.parametrize("canister", CANISTERS)
def test_the_candid_interface_has_no_browse_method(canister):
    assert "__browse__" not in (SRC / canister / f"{canister}.did").read_text()


def test_the_registry_keeps_no_second_copy_of_what_it_writes(registry):
    assert registry.database_init.call_args.kwargs["audit_enabled"] is False
