"""The words of the portal's Alpha box, which a controller may change without a new portal build.

A controller sets it with ``set_alpha_notice``; the portal reads it in ``get_runtime_flags``:

- ``{"en": {"title": "…", "body": "…"}, "es": {…}}``: these words instead of the portal's own. ``what`` (the first
  line), ``title`` and ``body`` may be set, each optional. It replaces the whole setting, it does not add to it.
- ``{}``: the portal's own words again.
- ``false``: no box on the home page.

The portal shows the words as plain text. The button, its link and the privacy line are not part of the setting.
"""

from core.models import RegistryConfig

# The portal's languages (src/realm_registry_frontend/src/lib/i18n/locales).
LANGUAGES = ("en", "de", "es", "fr", "it", "zh-CN")
FIELDS = ("what", "title", "body")
# One RegistryConfig row per text, whose value holds at most 256 characters (core/models.py).
MAX_TEXT_LENGTH = 256

_OFF_KEY = "env:alpha_notice_off"


def _text_key(language: str, field: str) -> str:
    return f"env:alpha_notice:{language}:{field}"


def parse_alpha_notice(value):
    """The setting a controller sends, checked and stripped. Raises ValueError before anything is stored."""
    if value is False:
        return False
    if not isinstance(value, dict):
        raise ValueError(
            'alpha_notice must be texts by language, like {"en": {"title": "…", "body": "…"}}, or false for no box'
        )
    notice = {}
    for language, texts in value.items():
        if language not in LANGUAGES:
            raise ValueError(f"alpha_notice: {language!r} is not one of {', '.join(LANGUAGES)}")
        if not isinstance(texts, dict):
            raise ValueError(f"alpha_notice.{language} must be an object of {', '.join(FIELDS)}")
        for field, text in texts.items():
            if field not in FIELDS:
                raise ValueError(f"alpha_notice.{language}: {field!r} is not one of {', '.join(FIELDS)}")
            text = text.strip() if isinstance(text, str) else ""
            if not text:
                raise ValueError(f"alpha_notice.{language}.{field} must be a text; leave it out for the portal's own")
            if len(text) > MAX_TEXT_LENGTH:
                raise ValueError(f"alpha_notice.{language}.{field} is at most {MAX_TEXT_LENGTH} characters")
            notice.setdefault(language, {})[field] = text
    return notice


def store_alpha_notice(notice) -> None:
    """Replace the stored setting with *notice*, as ``parse_alpha_notice`` returns it."""
    rows = {_OFF_KEY: "true"} if notice is False else {}
    for language, texts in (notice or {}).items():
        for field, text in texts.items():
            rows[_text_key(language, field)] = text
    for key in [_OFF_KEY, *(_text_key(la, f) for la in LANGUAGES for f in FIELDS)]:
        row = RegistryConfig[key]
        if key not in rows:
            if row:
                row.delete()
        elif row:
            row.value = rows[key]
        else:
            RegistryConfig(key=key, value=rows[key])


def get_alpha_notice():
    """The setting as a controller sent it: ``False`` for no box, else the texts by language (``{}`` when none)."""
    if RegistryConfig[_OFF_KEY]:
        return False
    notice = {}
    for language in LANGUAGES:
        for field in FIELDS:
            row = RegistryConfig[_text_key(language, field)]
            if row and row.value:
                notice.setdefault(language, {})[field] = row.value
    return notice
