"""The one sender, and subjects compared after decoding."""

from __future__ import annotations

from email.header import Header

import pytest

from scitex_notification._client_mail._headers import (
    clean,
    normalise_words,
    read_fields,
    single_sender,
    subject_of,
)


@pytest.mark.parametrize(
    "value, address",
    [
        ("a@client.example.com", "a@client.example.com"),
        ("Name <A@Client.example.com>", "a@client.example.com"),
        ('"a@client.example.com" <b@attacker.example>', "b@attacker.example"),
        ("a@client.example.com <b@attacker.example>", None),
        ("a@client.example.com, b@attacker.example", None),
        ("<a@client.example.com> <b@attacker.example>", None),
        ("nobody", None),
        ("", None),
    ],
)
def test_the_sender_is_the_one_real_address(value, address):
    # Arrange
    fields = read_fields(f"From: {value}\r\n\r\n".encode())
    # Act
    result = single_sender(fields)
    # Assert
    assert result == address


def test_two_from_fields_have_no_sender():
    # Arrange
    raw = b"From: a@client.example.com\r\nFrom: b@attacker.example\r\n\r\n"
    # Act
    result = single_sender(read_fields(raw))
    # Assert
    assert result is None


@pytest.mark.parametrize(
    "subject",
    [
        "Re: NETWORK\r\n\ttest",
        "Ｎｅｔｗｏｒｋ　ｔｅｓｔ",
        "net\u200bwork  test",
        Header("【依頼】network test について", "iso-2022-jp").encode(),
        Header("【依頼】network test について", "utf-8", maxlinelen=30).encode(
            linesep="\r\n"
        ),
    ],
)
def test_a_subject_is_compared_decoded_and_without_spaces(subject):
    # Arrange
    fields = read_fields(f"Subject: {subject}\r\n\r\n".encode())
    # Act
    found = normalise_words(subject_of(fields))
    # Assert
    assert normalise_words("Network test") in found


def test_a_character_split_between_encoded_words_is_read():
    # Arrange
    raw = b"Subject: =?utf-8?B?6YCa?= =?utf-8?B?5L8=?=\r\n =?utf-8?B?oQ==?=\r\n\r\n"
    # Act
    subject = subject_of(read_fields(raw))
    # Assert
    assert subject == "通信"


def test_control_and_invisible_characters_are_removed():
    # Arrange
    text = "a\x1b[31mb\x07\u202ec\U000e0041\u200b\x9bd\r\ne"
    # Act
    result = clean(text)
    # Assert
    assert result == "a[31mbcd\ne"


@pytest.mark.parametrize("mark", "\u034f\ufe0f\U000e0101\u3164\u2800\u115f\uffa0")
def test_characters_that_show_nothing_are_removed(mark):
    # Arrange
    text = f"a{mark}b"
    # Act
    result = clean(text)
    # Assert
    assert result == "ab"


def test_a_from_line_with_a_space_before_the_colon_counts():
    # Arrange
    raw = b"From: a@client.example.com\r\nFrom : b@attacker.example\r\n\r\n"
    # Act
    result = single_sender(read_fields(raw))
    # Assert
    assert result is None


# EOF
