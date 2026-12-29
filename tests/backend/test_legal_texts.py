"""The platform's legal texts: a controller sets them, and the portal, the realms and realmsgos.org read them with
``get_legal_text``, so none is in the code."""

import json

import pytest

from core.legal_texts import DOCS, MAX_BYTES, blocks

FIRST = "# Terms of Use\n\n## 1. Who we are\nWe are us."
SCREEN = "# Welcome\n**This is a test.** Be kind.\n☐ I accept the [Terms of Use](https://example.org/terms).\nButton: Go on"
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
    reply = json.loads(registry.get_legal_text(json.dumps({"doc": doc, **version})))
    if reply["success"]:
        assert reply.pop("blocks") == blocks(reply["text"])
    return reply


def test_there_is_no_text_until_a_controller_sets_one(platform):
    for doc in DOCS:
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
    assert json.loads(platform.set_signin_screen(SCREEN))["doc"] == "signin"
    assert json.loads(platform.set_join_screen(SCREEN))["doc"] == "join"
    assert json.loads(platform.set_developer_terms(SCREEN))["doc"] == "developer"
    assert {_read(platform, doc)["text"] for doc in ("signin", "join", "developer")} == {SCREEN}
    assert _read(platform)["text"] == FIRST


def test_the_same_text_again_is_no_new_version(platform):
    platform.set_terms(FIRST)
    again = json.loads(platform.set_terms("\r\n" + FIRST.replace("\n", "\r\n") + "\n\n"))
    assert again == {"success": True, "doc": "terms", "version": 1, "set_at": 1_798_000_000}
    platform.set_terms(SECOND)
    assert json.loads(platform.set_terms(FIRST))["version"] == 3


def test_only_a_controller_may_change_them(platform):
    platform.ic.is_controller.return_value = False
    for change in (platform.set_terms, platform.set_privacy, platform.set_signin_screen, platform.set_join_screen,
                   platform.set_developer_terms):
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


def test_a_text_copied_from_google_docs_as_markdown_is_read_as_it_looks_there():
    text = """# **Before you join**

**This is a test.** Don't use *real* money \\[yet\\] at 5 \\* 2 ** 3 [a] (b).

## **What we collect**

- **Form:** write to [contact@example.org](mailto:contact@example.org).

☐ I accept the [**Terms** of Use](https://example.org/terms), which **can [change](https://example.org/c)**.

Button: Go on"""
    assert blocks(text) == [
        {"kind": "title", "text": "Before you join"},
        {"kind": "text", "runs": [{"text": "This is a test.", "bold": True},
                                  {"text": " Don't use *real* money [yet] at 5 * 2 ** 3 [a] (b)."}]},
        {"kind": "heading", "text": "What we collect"},
        {"kind": "text", "runs": [{"text": "- "}, {"text": "Form:", "bold": True}, {"text": " write to "},
                                  {"text": "contact@example.org", "href": "mailto:contact@example.org"}, {"text": "."}]},
        {"kind": "box", "runs": [{"text": "I accept the "}, {"text": "Terms of Use", "href": "https://example.org/terms"},
                                 {"text": ", which "}, {"text": "can ", "bold": True},
                                 {"text": "change", "bold": True, "href": "https://example.org/c"}, {"text": "."}]},
        {"kind": "button", "text": "Go on"}]


def test_an_address_may_hold_brackets():
    assert blocks("See [A (b)](https://example.org/A_(b)), [c](https://example.org/(d")[0]["runs"] == [
        {"text": "See "}, {"text": "A (b)", "href": "https://example.org/A_(b)"}, {"text": ", [c](https://example.org/(d"}]


@pytest.mark.parametrize("doc, text, why", [
    ("signin", FIRST, "the box to tick"), ("developer", FIRST, "the box to tick"),
    ("developer", FIRST + "\n☐ ****", "the box has no words"), ("signin", FIRST + "\n☐ [](https://a.b)", "the box has no words"),
    ("join", SCREEN + "\nButton: ** **", "the button has no words"), ("terms", "# ****\nBe kind.", "the title has no words"),
    ("signin", SCREEN + "\nButton: ", "the button has no words"), ("developer", FIRST + "\n☐", "the box has no words"),
    ("join", SCREEN + "\n☐ And this.", "the box to tick"),
    ("terms", SCREEN, "no box to tick"), ("terms", FIRST + " [x](javascript:alert(1))", "must start with https://"),
    ("join", SCREEN.replace("https://example.org/terms", "http://example.org"), "must start with https://")])
def test_a_screen_has_one_box_a_page_none_and_a_link_is_safe(platform, doc, text, why):
    setter = getattr(platform, {"signin": "set_signin_screen", "join": "set_join_screen", "terms": "set_terms",
                                "developer": "set_developer_terms"}[doc])
    reply = json.loads(setter(text))
    assert reply["success"] is False and why in reply["error"]
    assert _read(platform, doc)["versions"] == []
