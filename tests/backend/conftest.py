"""Fixtures for the tests that call the canisters' real main.py: the registry's endpoints, and the installer on a
simulated IC (``installer_sim``)."""

import importlib.util
import os
from unittest import mock

import pytest

import installer_sim
from ic_python_db import Database

_REGISTRY_MAIN = os.path.join(os.path.dirname(__file__), "..", "..", "src", "realm_registry_backend", "main.py")


@pytest.fixture(scope="session")
def registry():
    """The registry's real main.py as a plain module (Basilisk is only a stub here), so a test calls an endpoint as
    the IC would. Its rows live in the tests' mock database (tests/conftest.py); the test empties what it uses."""
    spec = importlib.util.spec_from_file_location("realm_registry_main", _REGISTRY_MAIN)
    module = importlib.util.module_from_spec(spec)
    # main.py opens the canister's stable storage on import; the mock database is already open, and so is the
    # credit histories' map (tests/conftest.py), which the canister's stub map must not replace.
    from api import credits

    history = credits._history
    with mock.patch.object(Database, "init"):
        spec.loader.exec_module(module)
    credits.init_history(history)
    return module


@pytest.fixture
def installer():
    """The installer's real main.py, with every installer and registry row removed around the test."""
    module = installer_sim.load_installer()
    installer_sim.empty_databases(module)
    yield module
    installer_sim.empty_databases(module)
    installer_sim.real_principals()
