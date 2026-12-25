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


def test_the_hidden_paragraph_says_so():
    # Arrange
    text = f"before\n\nPassword: {SECRET}\nafter it"
    # Act
    result = hide_passwords(text)
    # Assert
    assert result == f"before\n\n{HIDDEN}"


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
        "資料は別途お送りします。\nよろしくお願いいたします。",
        "See R-0001 and Offer2026.pdf by contact1@Client.example.com.",
        "Tel: 03-0000-0000\nhttps://client.example.com/a?b=1",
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


@pytest.mark.parametrize(
    "text",
    [
        f"The password for the archive we sent you yesterday is {SECRET}.",
        f"Use the password {SECRET} to open it.",
        f"Please use {SECRET} as the password.",
        f"Password (case sensitive, valid for 7 days): {SECRET}",
        f"パスワードですが、{SECRET} になります。",
        f"パスワードにつきましては {SECRET} でございます。",
        f"Password | ID\n{SECRET} | guest",
        f"ログインパス：{SECRET}",
        f"認証コード：{SECRET}",
        f"API key: {SECRET}",
        f"access token {SECRET}",
        f"暗証番号は {SECRET}",
        f"パスフレーズ {SECRET}",
        f"PINは{SECRET}です",
        f"One-time code: {SECRET}",
        f"P\u034fassword: {SECRET}",
        f"p a s s w o r d : {SECRET}",
        f"開封用のパ\nスワードは次です {SECRET}",
        f"Password\nID\nURL\nName\nTeam\n{SECRET}",
        f"Password\n\nfor the file\n\n{SECRET}",
        f"{SECRET}\nis the password",
        f"Here it is.\n\n{SECRET}\n\nRegards",
        f"\ufffd\ufffd\ufffd: {SECRET}",
        f"pass は {SECRET}",
        "Your code is abcdefgh",
        "P/W: abcdefgh",
        # no known word at all, but a value that looks made up
        f"login guest / {SECRET}",
        f"P\u0430ssword: {SECRET}",  # a Cyrillic letter
        "guest と ab3$kq9z でお願いします",
    ],
)
def test_what_may_carry_a_password_is_hidden(text):
    # Arrange
    # Act
    result = hide_passwords(text)
    # Assert
    assert (SECRET in result, HIDDEN in result) == (False, True)


def test_a_value_without_any_word_is_hidden_with_its_line_only():
    # Arrange
    text = f"first\nguest / {SECRET}\nlast"
    # Act
    result = hide_passwords(text)
    # Assert
    assert result == f"first\n{HIDDEN}\nlast"


def test_text_after_the_hidden_paragraph_is_shown_again():
    # Arrange
    text = f"Password: {SECRET}\na\nb\nc\n\nThe meeting is on Friday."
    # Act
    result = hide_passwords(text)
    # Assert
    assert result.endswith("\n\nThe meeting is on Friday.")


# EOF
