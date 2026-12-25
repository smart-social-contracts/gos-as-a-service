"""What another canister answers is read without the canister's json trap: a \\uD800-\\uDFFF escape, which that json
cannot read (the message traps when it ends, whatever catches the error), is refused as not JSON before it is read.
The readers of other canisters' answers then treat such an answer as unreadable."""

import hashlib
import json
import os
import sys

import pytest

_SRC = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "src"))
sys.path.insert(0, os.path.join(_SRC, "realm_installer"))

import reply_json  # noqa: E402  (the installer's copy)

PAIR = '{"ok": true, "name": "\\ud83d\\ude00"}'
REFUSED = [
    PAIR,
    '"\\ud800"',
    '"\\udfff"',
    '"\\uD83D\\uDE00"',
    '["x\\udc00"]',
    '{"\\ud83d\\ude00": 1}',
    '"\\\\\\ud83d"',
]
READ = [
    '"\\\\ud83d"',
    '"\\u00e9"',
    '"\\ucfff"',
    '"\U0001F600"',
    '{"a": "\\\\"}',
    '"\\ue000"',
]


def test_the_two_canisters_carry_the_same_module():
    with open(os.path.join(_SRC, "realm_installer", "reply_json.py"), "rb") as a, open(
        os.path.join(_SRC, "realm_registry_backend", "core", "reply_json.py"), "rb"
    ) as b:
        assert a.read() == b.read()


@pytest.mark.parametrize("text", REFUSED)
def test_a_surrogate_escape_is_refused_as_not_json(text):
    assert reply_json.surrogate_escape_at(text) >= 0
    with pytest.raises(json.JSONDecodeError):
        reply_json.loads(text)
    with pytest.raises(json.JSONDecodeError):
        reply_json.loads(text.encode())


@pytest.mark.parametrize("text", READ)
def test_other_json_reads_as_json_does(text):
    assert reply_json.surrogate_escape_at(text) == -1
    assert reply_json.loads(text) == json.loads(text)


def test_a_realm_answer_with_one_is_unreadable():
    from bootstrap import realm_reply

    reply, error = realm_reply(PAIR)
    assert reply == {} and error.startswith("unreadable realm reply")


def test_the_installers_readers_of_casals_and_the_registry_refuse_one():
    import installer_sim

    installer = installer_sim.load_installer()
    with pytest.raises(json.JSONDecodeError):
        installer._casals_ok({"Ok": PAIR})
    with pytest.raises(json.JSONDecodeError):
        installer._registry_accepted({"Ok": '{"success": true, "error": "\\ud83d"}'})
    with pytest.raises(json.JSONDecodeError):
        installer._parse_ic_text_json(PAIR)


def test_a_cycles_report_with_one_is_empty():
    from cycles_preflight import (
        parse_cycles_report,
    )  # the simulation replaces the installer's own name for it

    assert parse_cycles_report(PAIR) == {}


def test_a_packages_list_with_one_is_not_json():
    import packages_lock

    data = PAIR.encode()
    ref = {"gos_version": "0.8.3", "sha256": hashlib.sha256(data).hexdigest()}
    with pytest.raises(packages_lock.ListError, match="is not JSON"):
        packages_lock.read(data, ref)


def test_the_activity_poll_keeps_no_answer_with_one():
    from api import activity_poll

    with pytest.raises(ValueError):
        activity_poll.parse_answer(
            "status",
            {"Ok": '{"ok": true, "version": "1", "status": "\\ud83d", "name": "x"}'},
        )

    def read(realm_id, name):
        return "call"

    asking = activity_poll._ask(read, "realm-1", "status")
    assert next(asking) == "call"
    with pytest.raises(StopIteration) as done:
        asking.send(
            {
                "Ok": '{"ok": true, "version": "1", "status": "\\ud83d\\ude00", "name": "x"}'
            }
        )
    assert done.value.value == (None, False)
