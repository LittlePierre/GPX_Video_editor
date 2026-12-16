from gpx_video_editor.i18n import _, configure_language, get_language


def test_catalogs_provide_the_supported_languages():
    expected = {
        "en": "Play",
        "fr": "Lire",
        "es": "Reproducir",
        "de": "Wiedergabe",
    }

    try:
        for language, translation in expected.items():
            configure_language(language)
            assert _("Play") == translation
    finally:
        configure_language("en")


def test_translated_formatted_messages_keep_their_arguments():
    try:
        configure_language("en")
        message = _("Points: {count} | Duration: {duration}").format(
            count=12,
            duration="10.0 s",
        )
        assert message == "Points: 12 | Duration: 10.0 s"
    finally:
        configure_language("en")


def test_default_language_is_english():
    assert get_language() == "en"
    assert _("Play") == "Play"
