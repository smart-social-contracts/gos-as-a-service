"""An upgrade to this code is accepted wherever a released version runs: a field added since then has a default.

A canister keeps the layout of its records at each upgrade, and refuses the next one when it adds a field without a
default to a record with no ``migrate()``. A canister only installed keeps none, so a fresh install never shows it.
``released_schemas.json`` holds the layouts of v0.5.0, v0.8.0-rc5 and v0.8.0 (production and staging since December
2026), by version and canister.
Add a release's layouts when it is deployed.
"""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from ic_python_db import Entity
from ic_python_db.schema import SchemaIncompatibleError, check_upgrade_compatibility

from realm_registry_backend.core import models

RELEASED = json.loads(Path(__file__).with_name("released_schemas.json").read_text())


def upgrade(schema, *modules):
    records = {
        name: value
        for module in modules
        for name, value in vars(module).items()
        if isinstance(value, type) and issubclass(value, Entity) and value is not Entity
    }
    db = SimpleNamespace(load=lambda *_: schema, save=lambda *_: None, _entity_types=records)
    return check_upgrade_compatibility(db)


@pytest.mark.parametrize("version", RELEASED)
def test_the_registry_accepts_the_upgrade(version):
    upgrade(RELEASED[version]["realm_registry_backend"], models)


@pytest.mark.parametrize("version", RELEASED)
def test_the_installer_accepts_the_upgrade(version, installer):
    upgrade(RELEASED[version]["realm_installer"], installer)


def test_a_new_field_without_a_default_is_refused():
    class Record(Entity):
        added = models.String()

    with pytest.raises(SchemaIncompatibleError, match="Record.added"):
        upgrade({"Record": {"version": 1, "fields": {}, "relationships": {}}}, SimpleNamespace(Record=Record))
