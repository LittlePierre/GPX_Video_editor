from __future__ import annotations

import gettext
from pathlib import Path

DOMAIN = "gpx_video_editor"
LOCALE_DIRECTORY = Path(__file__).with_name("locale")
SUPPORTED_LANGUAGES = {
    "en": "English",
    "fr": "Français",
    "es": "Español",
    "de": "Deutsch",
}

_translation: gettext.NullTranslations = gettext.translation(
    DOMAIN,
    localedir=LOCALE_DIRECTORY,
    languages=["en"],
    fallback=True,
)
_current_language = "en"


def configure_language(language: str) -> None:
    if language not in SUPPORTED_LANGUAGES:
        raise ValueError(f"Unsupported language: {language}")
    global _translation, _current_language
    _translation = gettext.translation(
        DOMAIN,
        localedir=LOCALE_DIRECTORY,
        languages=[language],
        fallback=True,
    )
    _current_language = language


def get_language() -> str:
    return _current_language


def _(message: str) -> str:
    return _translation.gettext(message)
