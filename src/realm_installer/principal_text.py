"""Whether a text is a principal in its canonical text form: the only form the installer writes into Candid text."""

from basilisk import Principal


def is_canonical_principal(text) -> bool:
    """True when ``text`` parses as a principal and reads back as the same text."""
    if not isinstance(text, str) or not text:
        return False
    try:
        return Principal.from_str(text).to_str() == text
    except Exception:
        return False
