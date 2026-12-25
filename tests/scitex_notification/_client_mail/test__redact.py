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


@pytest.mark.parametrize(
    "line",
    [
        "日時：2026/12/10",
        "時間：10:00-12:00",
        "時間：１０：００～１２：００",
        "場所：本社 3号館",
        "金額：120,000円",
        "金額：120000円",
        "納期は2026/12/25です。",
        "電話：03-1234-5678",
        "TEL:03-1234-5678",
        "+81-3-1234-5678",
        "2026-12-25",
        "案件番号：R-0001",
        "2026年度の計画",
        "contact1@client.example.com",
        "見積書2026.pdf",
        "The price is US$1,200 per unit.",
        "The band is 10GHz at 200kPa and 25%.",
        "帯域：10GHz",
        "10kHz-20kHz",
        "See No.123 for Windows11 and iPhone15.",
        "I gave the report to Kenji on the way to Kenya.",
        "The secretary will call.",
        "東キャンパスで会いましょう。",
        "パースペクティブを変える",
        "スーパーストアとオリンパスとバイパス",
        "200キロパスカル",
        "ご確認キャンセルの件",
        "確認キットを送ります。",
        "アクセス情報は地図をご覧ください。",
        "商品コード：A-100",
        "A 24pin connector and a low-pass filter",
        "The key is to answer early.",
        "Postal code: 100-0001",
        "Did it pass inspection",
        "Private keynote and access keyboard",
        "型番：RTX4090 と GTX1080Ti を比較",
        "周波数：2.4GHz/5GHz",
        "14:00-15:30(JST)",
        "IPv6/IPv4 are both used.",
        "GitHub",
        "請求書番号：INV-20261201-01",
        "参加者：1200名",
        "Total: $1,234.56",
    ],
)
def test_an_ordinary_line_is_shown(line):
    # Arrange
    text = f"first\n{line}\nlast"
    # Act
    result = hide_passwords(text)
    # Assert
    assert result == text


@pytest.mark.parametrize("line", ["482913", "コードです：482913", SECRET, "aB3dE9fG"])
def test_a_lone_value_stays_hidden(line):
    # Arrange
    # Act
    result = hide_passwords(f"first\n{line}\nlast")
    # Assert
    assert result == f"first\n{HIDDEN}\nlast"


@pytest.mark.parametrize(
    "text",
    [
        "pass sunflower",
        "資料(pass sunflower).zip",
        "鍵は sunflower です",
        "解凍用：sunflower",
        "The passwrod is sunflower",
        "token sunflower",
        "access_token=sunflower",
        "client secret: sunflower",
        "access\ncode sunflower",
        "解凍パス sunflower",
        "ゲストパス：sunflower",
        "パ ス：sunflower",
        "解凍キーワードは sunflower",
        "t o k e n sunflower",
        "PIN code sunflower",
        "暗号化zip：sunflower",
    ],
)
def test_an_ordinary_word_after_a_telling_one_is_hidden(text):
    # Arrange
    # Act
    result = hide_passwords(text)
    # Assert
    assert (HIDDEN in result, "sunflower" in result) == (True, False)


# EOF
