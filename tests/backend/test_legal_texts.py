"""The Terms of Use and the Privacy Policy: a controller changes them with ``set_terms`` and ``set_privacy``, and the
portal reads them with ``get_legal_text``, so no new portal build is needed."""

import json

import pytest

from core.legal_texts import MAX_BYTES

FIRST = "# Terms of Use\n\n## 1. Who we are\nWe are us."
SECOND = '# Terms of Use\n\n## 1. Who we are\nWe are "us", in València.'


@pytest.fixture
def platform(registry, monkeypatch):
    previous = registry.ic.is_controller.return_value
    registry.ic.is_controller.return_value = True
    clock = iter(range(1_798_000_000, 1_798_000_100))
    monkeypatch.setattr(registry, "_now_s", lambda: next(clock))
    yield registry
    registry.ic.is_controller.return_value = previous


def _read(registry, doc="terms", **version):
    return json.loads(registry.get_legal_text(json.dumps({"doc": doc, **version})))


def test_the_portal_uses_its_own_text_until_a_controller_sets_one(platform):
    for doc in ("terms", "privacy"):
        assert _read(platform, doc) == {"success": True, "doc": doc, "version": 0, "text": "", "versions": []}


def test_a_new_text_is_the_next_version_and_the_earlier_ones_stay(platform):
    assert json.loads(platform.set_terms(FIRST)) == {
        "success": True, "doc": "terms", "version": 1, "set_at": 1_798_000_000}
    assert json.loads(platform.set_terms(SECOND))["version"] == 2

    dates = [1_798_000_000, 1_798_000_001]
    assert _read(platform) == {"success": True, "doc": "terms", "version": 2, "text": SECOND, "versions": dates}
    assert _read(platform, version=1)["text"] == FIRST
    assert _read(platform, version=0)["text"] == ""
    assert _read(platform, "privacy")["versions"] == []


def test_each_document_has_its_own_versions(platform):
    platform.set_terms(FIRST)
    assert json.loads(platform.set_privacy("# Privacy Policy\nWe keep little."))["version"] == 1
    assert _read(platform, "privacy")["text"] == "# Privacy Policy\nWe keep little."
    assert _read(platform)["text"] == FIRST


def test_the_same_text_again_is_no_new_version(platform):
    platform.set_terms(FIRST)
    again = json.loads(platform.set_terms("\r\n" + FIRST.replace("\n", "\r\n") + "\n\n"))
    assert again == {"success": True, "doc": "terms", "version": 1, "set_at": 1_798_000_000}
    platform.set_terms(SECOND)
    assert json.loads(platform.set_terms(FIRST))["version"] == 3


def test_only_a_controller_may_change_them(platform):
    platform.ic.is_controller.return_value = False
    for change in (platform.set_terms, platform.set_privacy):
        assert json.loads(change(FIRST)) == {"success": False, "error": "Only controllers can change the legal texts"}
    assert _read(platform)["versions"] == _read(platform, "privacy")["versions"] == []


@pytest.mark.parametrize(
    "text", ["", "  \n", "Terms of Use\nBe kind.", "#\nBe kind.", "# Terms of Use", "# Terms of Use\n## 1. Who we are",
             "# Terms of Use\n# 1. Who we are\nUs.", "# Terms of Use\nUs.\n  # 2. You\nYou.",
             "# T\n" + "é" * (MAX_BYTES // 2)])
def test_a_text_without_a_title_or_a_body_or_too_long_is_refused_and_the_old_one_stays(platform, text):
    platform.set_terms(FIRST)
    reply = json.loads(platform.set_terms(text))
    assert reply["success"] is False and reply["error"]
    assert _read(platform)["text"] == FIRST and len(_read(platform)["versions"]) == 1


def test_the_longest_text_is_stored_whole(platform):
    text = "# T\n" + "x" * (MAX_BYTES - 4)
    assert json.loads(platform.set_privacy(text))["success"] is True
    assert _read(platform, "privacy")["text"] == text


@pytest.mark.parametrize("args", ["", "[]", "{}", '{"doc": "cookies"}', '{"doc": "terms", "version": 2}',
                                  '{"doc": "terms", "version": -1}', '{"doc": "terms", "version": "1"}'])
def test_a_text_that_is_not_there_is_an_error(platform, args):
    platform.set_terms(FIRST)
    reply = json.loads(platform.get_legal_text(args))
    assert reply["success"] is False and reply["error"]
