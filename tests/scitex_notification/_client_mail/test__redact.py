"""Passwords in a mail are never printed."""

from __future__ import annotations

import time

import pytest

from scitex_notification._client_mail import HIDDEN, hide_passwords

SECRET = "Xy7-example"


@pytest.mark.parametrize(
    "text",
    [
        f"Password: {SECRET}",
        f"パスワード：{SECRET}",
        f"パスワ－ド： {SECRET}",
        f"Ｐａｓｓｗｏｒｄ：{SECRET}",
        f"解凍パスワード {SECRET}",
        f"パスワードは「{SECRET}」です。ご確認ください。",
        f"ZIPのパスワードは {SECRET} です",
        f"The password is {SECRET}, please keep it.",
        f"{SECRET} is the password",
        f"PW:{SECRET}",
        f"ID: guest / PW: {SECRET} / valid until Friday",
        f"> > Passcode = {SECRET}",
        f"Password:\n{SECRET}",
        f"パスワード\n\n{SECRET}",
        f"> 【パスワード】\n>\n> {SECRET}",
        f"パスワードは以下のとおりです。\n\n「{SECRET}」",
        f"Your password for the archive\nfile.zip follows here\n{SECRET}",
        f"Password {SECRET}",
    ],
)
def test_a_line_with_a_password_is_hidden(text):
    # Arrange
    # Act
    result = hide_passwords(text)
    # Assert
    assert SECRET not in result


def test_the_hidden_line_says_so():
    # Arrange
    text = f"before\nPassword: {SECRET}\nafter that"
    # Act
    result = hide_passwords(text)
    # Assert
    assert result == f"before\n{HIDDEN}\nafter that"


def test_a_very_long_line_is_done_in_time():
    # Arrange
    text = "password " + "!)" * 500_000 + "\n" + "!)" * 500_000
    start = time.monotonic()
    # Act
    hide_passwords(text)
    # Assert
    assert time.monotonic() - start < 5


@pytest.mark.parametrize(
    "text",
    [
        "The meeting is on Friday.\nPlease send the report.",
        "パスワードは別途お送りします。\nよろしくお願いいたします。",
        "A bypass: open the second valve.",
        "Please pass the report on to the next team.",
    ],
)
def test_other_text_stays(text):
    # Arrange
    # Act
    result = hide_passwords(text)
    # Assert
    assert result == text


# EOF
