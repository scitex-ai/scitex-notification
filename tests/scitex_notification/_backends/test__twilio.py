"""The spoken text of a phone call; nothing is called."""

import xml.etree.ElementTree as ET

import pytest

from scitex_notification._backends._twilio import _say_twice


@pytest.mark.parametrize("language", ["en-US", "ja-JP"])
def test_message_is_read_twice_in_the_language_and_cannot_add_markup(language):
    # Arrange
    message = '会議 <Dial>+100</Dial> & "x"'
    # Act
    said = ET.fromstring(_say_twice(message, language)).findall("Say")
    # Assert
    assert [(s.get("language"), s.text, len(s)) for s in said] == [
        (language, message, 0)
    ] * 2


def test_english_calls_sound_as_before():
    # Arrange
    say = '<Say voice="alice" language="en-US">Hi &amp; bye</Say>'
    # Act
    twiml = _say_twice("Hi & bye", "en-US")
    # Assert
    assert twiml == f'<Response>{say}<Pause length="2"/>{say}</Response>'


def test_japanese_uses_a_voice_that_speaks_japanese():
    # Arrange
    text = "会議です"
    # Act
    said = ET.fromstring(_say_twice(text, "ja-JP")).find("Say")
    # Assert
    assert said.get("voice") == "Polly.Kazuha-Neural"


def test_language_without_a_known_voice_is_refused_before_the_call():
    # Arrange
    language = "fr-FR"
    # Act
    call = lambda: _say_twice("Bonjour", language)  # noqa: E731
    # Assert
    with pytest.raises(ValueError, match="name a Twilio voice"):
        call()
