"""The words of the portal's Alpha box: a controller changes them with ``set_alpha_notice``, and the portal reads them from
``get_runtime_flags``, so no new portal build is needed.
"""

import json
import os

import pytest

from realm_registry_backend.core.alpha_notice import FIELDS, LANGUAGES, get_alpha_notice, store_alpha_notice

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_LOCALES = os.path.join(_REPO_ROOT, "src/realm_registry_frontend/src/lib/i18n/locales")


@pytest.fixture
def platform(registry):
    previous = registry.ic.is_controller.return_value
    store_alpha_notice({})
    registry.ic.is_controller.return_value = True
    yield registry
    store_alpha_notice({})
    registry.ic.is_controller.return_value = previous


def _set(registry, notice):
    return json.loads(registry.set_alpha_notice(json.dumps(notice)))


def _shown(registry):
    """What the portal reads."""
    return json.loads(registry.get_runtime_flags())["alpha_notice"]


def test_the_portal_uses_its_own_words_until_a_controller_sets_others(platform):
    assert _shown(platform) == {}


def test_a_controller_changes_the_words(platform):
    words = {"en": {"title": "We are in Alpha", "body": "New text."}, "zh-CN": {"title": "测试版"}}

    assert _set(platform, words) == {"success": True, "alpha_notice": words}
    assert _shown(platform) == words


def test_a_new_setting_replaces_the_old_one_whole(platform):
    _set(platform, {"en": {"title": "One", "body": "Two"}, "es": {"title": "Uno"}})
    _set(platform, {"en": {"title": "Three"}})
    assert _shown(platform) == {"en": {"title": "Three"}}


def test_false_takes_the_box_away_and_an_empty_object_brings_it_back_with_the_portals_words(platform):
    _set(platform, {"en": {"title": "One"}})
    _set(platform, False)
    assert _shown(platform) is False
    _set(platform, {})
    assert _shown(platform) == {}


def test_another_setting_leaves_the_words_alone(platform):
    _set(platform, {"en": {"title": "Kept"}})
    platform.configure(json.dumps({"min_realms_gos_version": "0.8.1"}))
    assert _shown(platform) == {"en": {"title": "Kept"}}


def test_only_a_controller_may_change_them(platform):
    platform.ic.is_controller.return_value = False
    assert _set(platform, {"en": {"title": "Mine now"}})["success"] is False
    assert _shown(platform) == {}


@pytest.mark.parametrize(
    "notice",
    [
        None,
        True,
        "We are in Alpha",
        ["en"],
        {"pt": {"title": "Olá"}},
        {"en": "We are in Alpha"},
        {"en": {"button": "Go"}},
        {"en": {"title": ""}},
        {"en": {"title": 7}},
        {"en": {"title": "x" * 257}},
    ],
)
def test_anything_else_is_refused_and_the_words_stay(platform, notice):
    _set(platform, {"en": {"title": "Kept"}})
    reply = _set(platform, notice)
    assert reply["success"] is False and reply["error"]
    assert _shown(platform) == {"en": {"title": "Kept"}}


def test_a_call_that_is_not_json_is_refused(platform):
    for args in ("", "We are in Alpha"):
        assert json.loads(platform.set_alpha_notice(args))["success"] is False
    assert _shown(platform) == {}


def test_every_text_of_the_longest_length_is_stored_whole(platform):
    words = {la: {f: "é" * 256 for f in FIELDS} for la in LANGUAGES}
    assert _set(platform, words)["success"] is True
    assert get_alpha_notice() == words


def test_the_languages_are_the_portals():
    assert sorted(LANGUAGES) == sorted(name[: -len(".json")] for name in os.listdir(_LOCALES))
