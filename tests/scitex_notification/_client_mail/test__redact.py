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


@pytest.mark.parametrize(
    "text, value",
    [
        ("Click to log in:\nhttps://app.example.com/m/Xy7kP2qR9sLmN4", "Xy7kP2qR9s"),
        ("Click to log in:\n\nhttps://app.example.com/m/Xy7kP2qR9sLmN4", "Xy7kP2qR9s"),
        (
            "https://app.example.com/m/Xy7kP2qR9sLmN4\n\n上のリンクからログインしてください。",
            "Xy7kP2qR9s",
        ),
        (
            "Reset it here: https://app.example.com/r?t=3f2a9c1e-77ab-4c1d-9e2f-a1b2c3d4e5f6",
            "3f2a9c1e",
        ),
        ("Verify: https://app.example.com/v/482913", "482913"),
        ("The file: https://guest:Xy7kP2@files.example.com/a", "Xy7kP2"),
        ("The file: ftp://guest:sunflower@files.example.com/a", "sunflower"),
        (
            "下記URLよりアクセスしてください（有効期限24時間）\nhttps://app.example.com/m/Xy7kP2qR9sLmN4",
            "Xy7kP2qR9s",
        ),
        (
            "一度だけ使えます（1回限り）\nhttps://app.example.com/m/Xy7kP2qR9sLmN4",
            "Xy7kP2qR9s",
        ),
        (
            "一度だけ使えます（１回限り）\nhttps://app.example.com/m/Xy7kP2qR9sLmN4",
            "Xy7kP2qR9s",
        ),
        ("一回限りのリンク\n\nhttps://app.example.com/m/Xy7kP2qR9sLmN4", "Xy7kP2qR9s"),
        (
            "This link is valid for 24 hours:\nhttps://app.example.com/m/Xy7kP2qR9sLmN4",
            "Xy7kP2qR9s",
        ),
        (
            "こちらから入室できます\nhttps://app.example.com/m/Xy7kP2qR9sLmN4",
            "Xy7kP2qR9s",
        ),
        ("マイページはこちら\nhttps://app.example.com/m/Xy7kP2qR9sLmN4", "Xy7kP2qR9s"),
        ("Enter 482913 on the page.", "482913"),
        ("検証番号 482913 を入力してください。", "482913"),
        ("画面で次を入力:\n482913 です", "482913"),
        ("G-482913 is your Example code", "482913"),
        ("482913 is your code", "482913"),
        ("Use 482913 to sign in.", "482913"),
        ("Use 482 913 to log in.", "482 913"),
        ("Your sign-in number\nis 4829 today", "4829"),
        ("ログインには 482913 をお使いください。", "482913"),
        ("guest / Sunflower26", "Sunflower26"),
        ("guest / sunflower26", "sunflower26"),
        ("次の値です：Sunflower26", "Sunflower26"),
        ("次の値です：SunFlower", "SunFlower"),
        ("次の値です：ABCD-1234", "ABCD-1234"),
        ("次の値です：ABCD1234", "ABCD1234"),
        ("次の値です：4829-1300", "4829-1300"),
        ("SunFlower", "SunFlower"),
        ("4829-1300", "4829-1300"),
        ("482-913", "482-913"),
        ("4829/1300", "4829/1300"),
        ("482913m", "482913m"),
        ("Sent: Xy7kP2@qR9s.txt", "Xy7kP2"),
    ],
)
def test_links_and_codes_that_open_something_are_hidden(text, value):
    # Arrange
    # Act
    result = hide_passwords(f"first\n\n{text}\n\n\nlast")
    # Assert
    assert (value in result, HIDDEN in result) == (False, True)


@pytest.mark.parametrize(
    "line",
    [
        "The offer: https://client.example.com/files/2026/offer-12.pdf",
        "How to log in: https://client.example.com/help/how-to-log-in-to-the-2026-portal",
        "The file is at https://client.example.com/s/Xy7kP2qR9sLmN4",
        "OS：Windows11",
        "用紙に120,000円と2026/12/10を入力してください。",
        "金額 120000円、数量 2000個 を入力してください。",
        "入力電圧は1200V、入力期限は20261225です。",
        "Enter the building by 10:00 on 2026-12-25, fee $1200.",
        "見積の有効期限：2027/1/31",
        "型式 AB-12345 の入力電圧は200Vです。",
        "型番 G-12345 の認証試験",
        "Office2021 と Excel2019",
        "Dec.10 と Fig.12 と Vol.3",
        "JIS規格：ISO9001",
        "株式会社GitHub",
        "郵便番号：100-0001",
        "期間：2026-2027",
        "1-2-3",
        "555-123-4567",
        "192.0.2.10",
        "幅：2-4mm",
        "2026/10~12",
        "TEL.03-1234-5678",
    ],
)
def test_what_only_resembles_them_is_shown(line):
    # Arrange
    text = f"first\n{line}\nlast"
    # Act
    result = hide_passwords(text)
    # Assert
    assert result == text


@pytest.mark.parametrize(
    "piece", ["10-", "1:23-", "1,234", "x@", "a.txt", "1-1-", "482913 ", "code "]
)
def test_repeated_pieces_are_done_in_time(piece):
    # Arrange
    text = "\n".join([piece * (75 // len(piece)) + "!"] * 200)
    start = time.monotonic()
    # Act
    hide_passwords(text)
    # Assert
    assert time.monotonic() - start < 2


# EOF
