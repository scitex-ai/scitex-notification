"""The one sender, and subjects compared after decoding."""

from __future__ import annotations

from email.header import Header

import pytest

from scitex_notification._client_mail._headers import (
    clean,
    names_a_word,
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


@pytest.mark.parametrize(
    "subject",
    [
        "R-0001の2",
        "R-0001 の 2",
        "R-0001の２",
        "R-0001(2)",
        "R-0001（2）",
        "R-0001（２）",
        "R-0001 (2)",
        "R-0001［2］",
        "R-0001【2-1】",
        "R-0001②",
        "R-0001/2",
        "R-0001／２",
        "R-0001_2",
        "R-0001＿２",
        "R-0001.2",
        "R-0001．２",
        "R-0001２",
        "R-0001-2",
        "R-0001－２",
        "R-0001‐2",
        "R-0001‑2",
        "R-0001–2",
        "R-0001—2",
        "R-0001−2",
        "R-0001ー2",
        "R-0001ｰ2",
        "Ｒ－０００１－２",
        "R‐0001‐2",
        "R-0001-の件",
        "R-0001その2",
        "R-0001 その ２",
        "R-0001 No.2",
        "R-0001 no 2",
        "R-0001 Nr. 2",
        "R-0001・2",
        "R-0001･2",
        "R-0001~2",
        "R-0001〜2",
        "R-0001～２",
        "R-0001:2",
        "R-0001：２",
        "R-0001#2",
        "R-0001＃２",
        "R-0001+2",
        "R-0001＋２",
        "R-0001, 2",
        "R-0001 2",
        "R-0001 → 2",
        "R-0001            2",
        "[R-0001](2)",
        "[R-0001]-2",
        "[R-0001]の2",
        "【R-0001】No.2",
        "(R-0001)/2",
        "[R-0001-2] 12/10",
        "[R-0001) 2",
        "[AB-R-0001] 12/10",
        "R-0001（2026年度）",
    ],
)
def test_a_number_with_a_branch_is_another_case(subject):
    # Arrange
    # Act
    result = names_a_word(subject, ["r-0001"])
    # Assert
    assert not result


@pytest.mark.parametrize(
    "subject",
    [
        "R-0001の件",
        "R-0001（株式会社サンプル）",
        "R-0001 について",
        "R-0001：見積",
        "R-0001：",
        "R-0001",
        "R-0001 - question",
        "Ｒ－０００１の件",
        "R‐0001の件",
        "R‑0001の件",
        "R‒0001の件",
        "R–0001の件",
        "R-0001 Notes",
        "[R-0001] 12/10 meeting",
        "[R-0001] No.2",
        "[R-0001] (2)",
        "[ R-0001 ] 12/10 meeting",
        "【R-0001】　12/10の打合せ",
        "（R-0001） 2 questions",
        "［Ｒ－０００１］ 2",
        "Re: [R-0001] 2",
        "[R-0001]見積",
        "R-0001 について 2026年12月",
        "R—0001の件",
        "R−0001の件",
        "Rー0001の件",
    ],
)
def test_the_number_itself_is_the_case(subject):
    # Arrange
    # Act
    result = names_a_word(subject, ["r-0001"])
    # Assert
    assert result


# EOF
