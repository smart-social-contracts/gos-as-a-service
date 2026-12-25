"""Shared mock database setup for backend unit tests."""

import os
import sys
import time
from unittest.mock import MagicMock

import pytest

# Match Basilisk import resolution (repo root + canister package root).
_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(_REPO_ROOT, "src"))
sys.path.insert(0, os.path.join(_REPO_ROOT, "src/realm_registry_backend"))

import _cdk as basilisk  # noqa: E402

mock_ic = MagicMock()
mock_ic.time.return_value = int(time.time() * 1_000_000_000)
basilisk.ic = mock_ic

from ic_python_db import Database  # noqa: E402


class MockStorage:
    def __init__(self):
        self.data = {}

    def get(self, key):
        return self.data.get(key)

    def insert(self, key, value):
        self.data[key] = value

    def remove(self, key):
        self.data.pop(key, None)

    def items(self):
        return self.data.items()

    def keys(self):
        return self.data.keys()

    def len(self):  # StableBTreeMap.len
        return len(self.data)


@pytest.fixture(scope="session", autouse=True)
def _mock_database():
    try:
        Database.init(db_storage=MockStorage(), audit_enabled=False)
    except RuntimeError:
        pass
    from api import activity_poll

    activity_poll.init_poll(MockStorage(), MockStorage())
    # Tests import the credits module under both names (api.credits, realm_registry_backend.api.credits): one map.
    import importlib

    history = MockStorage()
    for name in ("api.credits", "realm_registry_backend.api.credits"):
        importlib.import_module(name).init_history(history)
    yield


def _load_build_variant(variant):
    """``scripts/build_variants/<variant>.py`` as a module of its own, apart from the checked-in one."""
    import importlib.util

    path = os.path.join(_REPO_ROOT, "scripts", "build_variants", f"{variant}.py")
    spec = importlib.util.spec_from_file_location(f"_registry_build_variant_{variant}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def registry_test_build(monkeypatch):
    """Run the registry code as its test build (AGENTS.md, "Build variants").

    The checked-in ``core/build_variant.py`` is the production variant, so a plain import is the production
    build. A test that needs ``can_test_mode`` or test flags asks for this fixture, which swaps in the functions of
    ``scripts/build_variants/test.py`` for the duration of the test."""
    from core import build_variant

    test_variant = _load_build_variant("test")
    for name in ("BUILD_VARIANT", "honours_test_settings", "test_flags_allowed"):
        monkeypatch.setattr(build_variant, name, getattr(test_variant, name))
    yield test_variant
