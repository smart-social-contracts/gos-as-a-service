"""JSON text another canister sent, read so that a callback keeps what it does after its await.

The canister's json cannot read a \\uD800-\\uDFFF escape, the form Python's json.dumps and JavaScript give a character
outside the Basic Multilingual Plane or a lone surrogate: the message then traps when it ends, whatever catches the
error, and a callback loses everything it did after its await. ``loads`` refuses such text as not JSON before reading
it. The canister's own json.dumps writes these characters as they are, so the answers of a Basilisk canister pass.
"""

import json

_SURROGATE_SECOND = "89abcdefABCDEF"


def surrogate_escape_at(text: str) -> int:
    """The index of a \\uD800-\\uDFFF escape in ``text``, or -1. An escaped backslash before ``u`` starts none."""
    i = text.find("\\u")
    while i != -1:
        start = i
        while start > 0 and text[start - 1] == "\\":
            start -= 1
        digits = text[i + 2 : i + 6]
        if (
            (i - start) % 2 == 0
            and len(digits) == 4
            and digits[0] in "dD"
            and digits[1] in _SURROGATE_SECOND
        ):
            return i
        i = text.find("\\u", i + 2)
    return -1


def loads(text):
    """``json.loads(text)`` for a str or UTF-8 bytes; a \\uD800-\\uDFFF escape raises json.JSONDecodeError."""
    if isinstance(text, (bytes, bytearray)):
        text = bytes(text).decode("utf-8")
    if isinstance(text, str):
        at = surrogate_escape_at(text)
        if at >= 0:
            raise json.JSONDecodeError(
                "a \\uD800-\\uDFFF escape, which this canister cannot read", text, at
            )
    return json.loads(text)
