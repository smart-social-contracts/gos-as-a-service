"""The message in the portal's Alpha bar: a controller changes it with ``set_alpha_message``, and the portal reads it from
``get_runtime_flags``, so no new portal build is needed.
"""

import json
import os

import pytest

from realm_registry_backend.core.alpha_message import LANGUAGES, get_alpha_message, store_alpha_message

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_LOCALES = os.path.join(_REPO_ROOT, "src/realm_registry_frontend/src/lib/i18n/locales")


@pytest.fixture
def platform(registry):
    previous = registry.ic.is_controller.return_value
    store_alpha_message({})
    registry.ic.is_controller.return_value = True
    yield registry
    store_alpha_message({})
    registry.ic.is_controller.return_value = previous


def _set(registry, messages):
    return json.loads(registry.set_alpha_message(json.dumps(messages)))


def _shown(registry):
    """What the portal reads."""
    return json.loads(registry.get_runtime_flags())["alpha_message"]


def test_the_portal_uses_its_own_message_until_a_controller_sets_another(platform):
    assert _shown(platform) == {}


def test_a_controller_changes_it_and_a_new_setting_replaces_the_old_one_whole(platform):
    messages = {"en": "Maintenance tonight.", "zh-CN": "今晚维护"}
    assert _set(platform, messages) == {"success": True, "alpha_message": messages}
    assert _shown(platform) == messages

    _set(platform, {"en": "Back to normal."})
    assert _shown(platform) == {"en": "Back to normal."}

    _set(platform, {})
    assert _shown(platform) == {}


def test_only_a_controller_may_change_it(platform):
    platform.ic.is_controller.return_value = False
    assert _set(platform, {"en": "Mine now"})["success"] is False
    assert _shown(platform) == {}


@pytest.mark.parametrize(
    "messages",
    [None, False, "Hello", ["en"], {"pt": "Olá"}, {"en": ""}, {"en": 7}, {"en": "x" * 257}, {"es": "Hola", "en": None}],
)
def test_anything_else_is_refused_and_the_message_stays(platform, messages):
    _set(platform, {"en": "Kept"})
    reply = _set(platform, messages)
    assert reply["success"] is False and reply["error"]
    assert _shown(platform) == {"en": "Kept"}


def test_a_call_that_is_not_json_is_refused(platform):
    for args in ("", "Maintenance tonight."):
        assert json.loads(platform.set_alpha_message(args))["success"] is False
    assert _shown(platform) == {}


def test_the_longest_message_is_stored_whole_in_every_language(platform):
    messages = {language: "é" * 256 for language in LANGUAGES}
    assert _set(platform, messages)["success"] is True
    assert get_alpha_message() == messages


def test_the_languages_are_the_portals():
    assert sorted(LANGUAGES) == sorted(name[: -len(".json")] for name in os.listdir(_LOCALES))


def test_the_log_names_the_languages_set_and_not_their_words(platform, monkeypatch):
    lines = []
    monkeypatch.setattr(platform.logger, "info", lambda line, *args, **kwargs: lines.append(line))
    _set(platform, {"es": "Mantenimiento esta noche.", "en": "Maintenance tonight."})
    _set(platform, {})
    assert lines == ["Alpha message set for: en, es", "Alpha message set for: none, the portal shows its own"]
