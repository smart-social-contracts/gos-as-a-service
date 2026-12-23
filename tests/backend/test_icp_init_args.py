"""Every canister whose candid declares init arguments needs an ``init_args``.

The Basilisk canisters declare ``service : (text) -> {…}`` because their ``@init``
takes a config JSON string, so an install without an argument fails ("Expected
arguments but found none" is how the CI integration job once died). Their entry
in icp.yaml needs the argument spelled out.
"""

import os
import re

import yaml

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))

# ``service : (text) -> {`` (init args) vs ``service : {`` (none).
_SERVICE_WITH_INIT = re.compile(r"^service\s*:\s*\(([^)]*)\)\s*->", re.MULTILINE)

# Where each canister built here keeps its candid (icp.yaml does not name it).
_CANDID = {
    "realm_registry_backend": "src/realm_registry_backend/realm_registry_backend.did",
    "realm_installer": "src/realm_installer/realm_installer.did",
}


def _icp_yaml() -> dict:
    with open(os.path.join(_REPO_ROOT, "icp.yaml"), encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def _local_candid_canisters():
    """(name, config, candid path) for the canisters built here."""
    for config in _icp_yaml().get("canisters") or []:
        candid = _CANDID.get(config["name"])
        if candid:
            yield config["name"], config, os.path.join(_REPO_ROOT, candid)


def _init_params(candid_path: str) -> str:
    with open(candid_path, encoding="utf-8") as fh:
        match = _SERVICE_WITH_INIT.search(fh.read())
    return (match.group(1).strip() if match else "")


def test_canisters_with_init_params_declare_an_init_arg():
    missing = []
    for name, config, path in _local_candid_canisters():
        if not _init_params(path):
            continue
        if not config.get("init_args"):
            missing.append(name)
    assert not missing, (
        "the install will fail with 'Expected arguments but found none' for: "
        f"{', '.join(missing)} — add init_args to icp.yaml"
    )


def test_the_basilisk_backends_are_covered_by_that_rule():
    """Guard the guard: these two are the ones that broke CI."""
    covered = {
        name: _init_params(path)
        for name, _config, path in _local_candid_canisters()
    }
    assert covered.get("realm_registry_backend") == "text"
    assert covered.get("realm_installer") == "text"


def test_declared_init_args_are_candid_text_tuples():
    for name, config, path in _local_candid_canisters():
        init_arg = (config.get("init_args") or "").strip()
        if not init_arg:
            continue
        assert init_arg.startswith("(") and init_arg.endswith(")"), (
            f"{name}: init_args must be a candid tuple, got {init_arg!r}"
        )
        if _init_params(path) == "text":
            assert '"' in init_arg, f"{name}: init_args must carry a text value"
