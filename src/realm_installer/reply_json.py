"""JSON text another canister sent, read so that nothing decoded from it holds a surrogate code point.

A \\uD800-\\uDFFF escape is the form Python's json.dumps and JavaScript give a character outside the Basic
Multilingual Plane, or a lone surrogate. The canister's json decodes an escaped pair into two surrogate code points,
not the one character it stands for, and a lone escape into a lone surrogate; a str holding one cannot leave the
canister's Python as UTF-8: a reply holding it traps once the method has returned, and storing or writing it raises.
``loads`` reads an escaped pair as the character it stands for and a lone one as U+FFFD before json reads the text, so
it reads the same on every runtime. The same functions as Casals' (``paired`` and ``loads``, src/model.py).
"""

import json

HEX = frozenset("0123456789abcdefABCDEF")


def _unit(text, i):
    """The UTF-16 code unit of a ``\\uXXXX`` escape at ``text[i]``, or None."""
    digits = text[i + 2 : i + 6]
    return (
        int(digits, 16)
        if text.startswith("\\u", i) and len(digits) == 4 and set(digits) <= HEX
        else None
    )


def paired(text):
    """JSON text with each escaped surrogate pair written as the character it stands for and each lone escaped
    surrogate as U+FFFD. Any other escape, an escaped backslash among them, is passed over whole."""
    out, start, i = [], 0, text.find("\\")
    while i >= 0:
        unit = _unit(text, i)
        if unit is not None and 0xD800 <= unit <= 0xDFFF:
            low = _unit(text, i + 6) if unit <= 0xDBFF else None
            if low is not None and 0xDC00 <= low <= 0xDFFF:
                out += [
                    text[start:i],
                    chr(0x10000 + ((unit - 0xD800) << 10) + low - 0xDC00),
                ]
                start = i + 12
            else:
                out += [text[start:i], "\ufffd"]
                start = i + 6
            i = start
        else:
            i += 6 if unit is not None else 2
        i = text.find("\\", i)
    return "".join(out) + text[start:]


def loads(text):
    """json.loads of text somebody else wrote (a canister's reply, a file another canister serves): an escaped
    surrogate pair is read as the character it stands for and a lone one as U+FFFD, so that no text with a lone
    surrogate, which no stable map can keep, comes out of it, whatever the runtime's json does with them."""
    if isinstance(text, (bytes, bytearray)):
        text = bytes(text).decode("utf-8")
    if "\\u" in text:
        text = paired(text)
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:  # a lone surrogate as it is, which no Candid text carries but a str can
        text = "".join("\ufffd" if "\ud800" <= ch <= "\udfff" else ch for ch in text)
    return json.loads(text)
