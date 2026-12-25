"""The message in the portal's Alpha bar, the same on production, staging and the demo, which a controller may change without a new portal build.

A controller sets it with ``set_alpha_message``; the portal reads it in ``get_runtime_flags``:

- ``{"en": "…", "es": "…"}``: this message, by language, instead of the portal's own. It replaces the whole setting.
- ``{}``: the portal's own message again.

The portal shows it as plain text. The word "Alpha" and the links after it are not part of the setting, nor is the second
bar of staging and the demo: no message can make either pass for production.
"""

from core.models import RegistryConfig

# The portal's languages (src/realm_registry_frontend/src/lib/i18n/locales).
LANGUAGES = ("en", "de", "es", "fr", "it", "zh-CN")
# One RegistryConfig row per language, whose value holds at most 256 characters (core/models.py).
MAX_LENGTH = 256


def _key(language: str) -> str:
    return f"env:alpha_message:{language}"


def parse_alpha_message(value) -> dict:
    """The setting a controller sends, checked and stripped. Raises ValueError before anything is stored."""
    if not isinstance(value, dict):
        raise ValueError('the message must be a text by language, like {"en": "…", "es": "…"}')
    messages = {}
    for language, text in value.items():
        if language not in LANGUAGES:
            raise ValueError(f"{language!r} is not one of {', '.join(LANGUAGES)}")
        text = text.strip() if isinstance(text, str) else ""
        if not text:
            raise ValueError(f"{language}: write a text, or leave the language out")
        if len(text) > MAX_LENGTH:
            raise ValueError(f"{language}: at most {MAX_LENGTH} characters")
        messages[language] = text
    return messages


def store_alpha_message(messages: dict) -> None:
    """Replace the stored setting with *messages*, as ``parse_alpha_message`` returns it."""
    for language in LANGUAGES:
        row, text = RegistryConfig[_key(language)], messages.get(language)
        if text and row:
            row.value = text
        elif text:
            RegistryConfig(key=_key(language), value=text)
        elif row:
            row.delete()


def get_alpha_message() -> dict:
    """The message by language, ``{}`` for the portal's own."""
    rows = {language: RegistryConfig[_key(language)] for language in LANGUAGES}
    return {language: row.value for language, row in rows.items() if row and row.value}
