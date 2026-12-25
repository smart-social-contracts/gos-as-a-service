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


class _MemoryMap:
    """A stable map's interface, in memory: what the listing details and the activity poller read and write."""

    def __init__(self):
        self.data = {}

    def get(self, key):
        return self.data.get(key)

    def insert(self, key, value):
        self.data[key] = value

    def remove(self, key):
        self.data.pop(key, None)

    def items(self):
        return list(self.data.items())

    def len(self):
        return len(self.data)


@pytest.fixture(autouse=True)
def _registry_maps():
    """Every test starts with the listing details and the activity poller on empty maps of their own. Once
    ``registry`` has imported main.py, both hold the canister's stable maps, which work only on the canister: a test
    that registers or removes a realm must not depend on which tests ran before it. A test that sets maps of its own
    does so after this."""
    from api import activity_poll, listings

    listings.init_details(_MemoryMap())
    activity_poll.init_poll(_MemoryMap(), _MemoryMap())
    activity_poll._in_flight.clear()
    yield


@pytest.fixture
def installer():
    """The installer's real main.py, with every installer and registry row removed around the test."""
    module = installer_sim.load_installer()
    installer_sim.empty_databases(module)
    yield module
    installer_sim.empty_databases(module)
    installer_sim.real_principals()
