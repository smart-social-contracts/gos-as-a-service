"""What another canister answers is read so that nothing decoded from it holds a surrogate code point: an escaped
surrogate pair, which the canister's json decodes into two surrogate code points instead of the one character it
stands for, is read as that character, and a lone escaped half as U+FFFD, before json reads the text. The readers of
other canisters' answers then keep the character."""

import hashlib
import json
import os
import sys

import pytest

_SRC = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "src"))
sys.path.insert(0, os.path.join(_SRC, "realm_installer"))

import reply_json  # noqa: E402  (the installer's copy)
from core import reply_json as registry_reply_json  # noqa: E402

both_copies = pytest.mark.parametrize("reader", [reply_json, registry_reply_json])

EMOJI = "\U0001F600"
PAIR = '{"ok": true, "name": "x\\ud83d\\ude00y"}'  # as Python's json.dumps writes {"name": "x😀y"}


def test_the_two_canisters_carry_the_same_module():
    with open(os.path.join(_SRC, "realm_installer", "reply_json.py"), "rb") as a, open(
        os.path.join(_SRC, "realm_registry_backend", "core", "reply_json.py"), "rb"
    ) as b:
        assert a.read() == b.read()


@both_copies
@pytest.mark.parametrize(
    "text, read",
    [
        (PAIR, {"ok": True, "name": "x" + EMOJI + "y"}),
        ('"\\uD83D\\uDE00"', EMOJI),
        ('"\\ud800"', "\ufffd"),
        ('"\\udc00x"', "\ufffdx"),
        ('"\\ude00\\ud83d"', "\ufffd\ufffd"),  # a low half before a high one is no pair
        ('{"\\ud83d\\ude00": 1}', {EMOJI: 1}),
        ('"\\\\ud83d"', "\\ud83d"),  # an escaped backslash, then text
        ('"\\\\\\ud83d\\ude00"', "\\" + EMOJI),
        ('"\\u00e9 \\n \\""', 'é \n "'),
        ('"' + EMOJI + '"', EMOJI),
    ],
)
def test_text_reads_as_the_characters_it_stands_for(reader, text, read):
    assert reader.loads(text) == read
    assert reader.loads(text.encode()) == read
    reader.loads(text).__repr__().encode("utf-8")  # nothing a stable map or a reply cannot carry


@both_copies
def test_a_lone_surrogate_as_it_is_reads_as_the_replacement_character(reader):
    assert reader.loads('"a\ud800b"') == "a\ufffdb"


def test_a_realm_answer_keeps_the_character():
    from bootstrap import realm_reply

    reply, error = realm_reply(PAIR)
    assert error == "" and reply["name"] == "x" + EMOJI + "y"


def test_the_installers_readers_of_casals_and_the_registry_keep_the_character():
    import installer_sim

    installer = installer_sim.load_installer()
    assert installer._casals_ok({"Ok": PAIR})["name"] == "x" + EMOJI + "y"
    installer._registry_accepted({"Ok": '{"success": true, "note": "\\ud83d\\ude00"}'})
    assert installer._parse_ic_text_json(PAIR)["name"] == "x" + EMOJI + "y"


def test_a_cycles_report_keeps_the_character():
    from cycles_preflight import parse_cycles_report  # the simulation replaces the installer's own name for it

    assert parse_cycles_report(PAIR)["name"] == "x" + EMOJI + "y"


def test_a_packages_list_with_one_is_read():
    import packages_lock

    data = b'{"format": "another", "note": "\\ud83d\\ude00"}'
    ref = {"gos_version": "0.8.3", "sha256": hashlib.sha256(data).hexdigest()}
    with pytest.raises(packages_lock.ListError, match="is in format 'another'"):  # read, then its format refused
        packages_lock.read(data, ref)


def test_the_activity_poll_reads_the_character():
    from api import activity_poll

    answer = activity_poll.parse_answer(
        "status", {"Ok": '{"ok": true, "version": "1", "status": "alpha", "name": "Arts \\ud83c\\udfa8"}'}
    )
    assert answer["name"] == "Arts \U0001F3A8"
