"""The message in the portal's top bar, which a controller may change without a new portal build.

A controller sets it with ``set_bar_message``; the portal reads it in ``get_runtime_flags``:

- ``{"en": "…", "es": "…"}``: this message, by language, instead of the portal's own. It replaces the whole setting.
- ``{}``: the portal's own message again.

The portal shows it as plain text. The word before it (Alpha, Staging, Demo) and the links after it are not part of the
setting: the word comes from the portal's environment, so no message can make staging or the demo pass for production.
"""

from core.models import RegistryConfig

# The portal's languages (src/realm_registry_frontend/src/lib/i18n/locales).
LANGUAGES = ("en", "de", "es", "fr", "it", "zh-CN")
# One RegistryConfig row per language, whose value holds at most 256 characters (core/models.py).
MAX_LENGTH = 256


def _key(language: str) -> str:
    return f"env:bar_message:{language}"


def parse_bar_message(value) -> dict:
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


def store_bar_message(messages: dict) -> None:
    """Replace the stored setting with *messages*, as ``parse_bar_message`` returns it."""
    for language in LANGUAGES:
        row, text = RegistryConfig[_key(language)], messages.get(language)
        if text and row:
            row.value = text
        elif text:
            RegistryConfig(key=_key(language), value=text)
        elif row:
            row.delete()


def get_bar_message() -> dict:
    """The message by language, ``{}`` for the portal's own."""
    rows = {language: RegistryConfig[_key(language)] for language in LANGUAGES}
    return {language: row.value for language, row in rows.items() if row and row.value}
