"""The Terms of Use and the Privacy Policy, which a controller may change without a new portal build.

A controller sets one with ``set_terms`` or ``set_privacy``, and the portal's page reads it with ``get_legal_text``. Until
then the portal shows its own text (src/realm_registry_frontend/src/lib/legal). A text is plain: the first line is
``# `` and the title, a line that starts with ``## `` is a heading, one with ``> `` a notice shown under the title, any
other a paragraph.

Every version stays with its date, so that anyone can see which text applied on a day.
"""

import json

DOCS = ("terms", "privacy")
MAX_BYTES = 60_000  # of one text, in UTF-8: the map's max_value_size (main.py)

_texts = None


def init_legal_texts(storage) -> None:
    """Use *storage* (a StableBTreeMap[str, str] on the canister): ``<doc>`` holds the seconds each version was set at,
    as a JSON list, and ``<doc>:<n>`` the text of version n, from 1."""
    global _texts
    _texts = storage


def _dates(doc: str) -> list:
    return json.loads(_texts.get(doc) or "[]")


def set_legal_text(doc: str, text: str, now: int) -> dict:
    """Make *text* the next version of *doc*; the text it already has changes nothing. Raises ValueError before anything
    is stored."""
    text = "\n".join(text.splitlines()).strip()
    lines = [line for line in text.split("\n") if line.strip()]
    if not lines or not lines[0].startswith("# ") or not lines[0][2:].strip():
        raise ValueError('the first line must be the title, like "# Terms of Use"')
    if any(line.lstrip().startswith("# ") for line in lines[1:]):
        raise ValueError('only the title starts with "# ": start a heading with "## "')
    if all(line.startswith("#") for line in lines):
        raise ValueError("there is no text under the title")
    if len(text.encode("utf-8")) > MAX_BYTES:
        raise ValueError(f"a text holds at most {MAX_BYTES:,} bytes")
    dates = _dates(doc)
    if not dates or _texts.get(f"{doc}:{len(dates)}") != text:
        dates.append(now)
        _texts.insert(f"{doc}:{len(dates)}", text)
        _texts.insert(doc, json.dumps(dates))
    return {"doc": doc, "version": len(dates), "set_at": dates[-1]}


def get_legal_text(doc: str, version=None) -> dict:
    """*doc* as of *version*, the latest unless given, and in ``versions`` the second each one was set at. Version 0, with
    no text, is the portal's own."""
    if doc not in DOCS:
        raise ValueError(f"doc is one of {', '.join(DOCS)}")
    dates = _dates(doc)
    version = len(dates) if version is None else version
    if type(version) is not int or not 0 <= version <= len(dates):
        raise ValueError(f"{doc} has no version {version}")
    return {"doc": doc, "version": version, "text": _texts.get(f"{doc}:{version}") or "", "versions": dates}
