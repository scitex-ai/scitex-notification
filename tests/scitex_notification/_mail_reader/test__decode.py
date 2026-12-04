"""Header and text decoding: ISO-2022-JP (incl. NEC extensions), UTF-8, Shift_JIS."""

from __future__ import annotations

from scitex_notification._mail_reader import (
    decode_bytes,
    decode_header_text,
    iso2022jp_to_text,
    parse_headers,
)

from .samples import ISO2022JP_PLAIN, MULTIPART_ATTACHMENTS


def test_rfc2047_iso2022jp_subject_is_decoded():
    # Arrange
    raw = "=?iso-2022-jp?b?GyRCIVpAYkxAPXE4cklVJE4kKjRqJCQhW0NPQ2ZHLhsoQg==?="
    # Act
    text = decode_header_text(raw)
    # Assert
    assert text == "【説明書交付のお願い】地中熱"


def test_nec_extension_characters_in_iso2022jp_survive():
    # Arrange
    raw = b"\x1b$B-!2q5D\x1b(B ok"  # (1) + 会議 in JIS
    # Act
    text = iso2022jp_to_text(raw)
    # Assert
    assert text == "①会議 ok"


def test_declared_iso2022jp_with_vendor_chars_is_not_left_as_escapes():
    # Arrange
    raw = b"\x1b$B$*@$OC\x1b(B\r\n\x1b$B-!\x1b(B"
    # Act
    text = decode_bytes(raw, "ISO-2022-JP")
    # Assert
    assert text == "お世話\r\n①"


def test_shift_jis_label_decodes_cp932_superset():
    # Arrange
    raw = "①㈱テスト".encode("cp932")
    # Act
    text = decode_bytes(raw, "Shift_JIS")
    # Assert
    assert text == "①㈱テスト"


def test_header_summary_fields():
    # Arrange
    header_block = MULTIPART_ATTACHMENTS.split(b"\r\n\r\n", 1)[0]
    # Act
    h = parse_headers(header_block)
    # Assert
    assert (
        h["subject"],
        [a["address"] for a in h["to"]],
        h["to"][1]["name"],
        h["cc"][0]["address"],
        h["in_reply_to"],
        h["date"],
    ) == (
        "Re: 【書類提出】",
        ["nyusatsu@example.go.jp", "tanaka@example.go.jp"],
        "田中",
        "agent@scitex.ai",
        "<orig-1@example.go.jp>",
        "2026-12-04T07:05:25+00:00",
    )


def test_encoded_display_name_in_from():
    # Arrange
    header_block = ISO2022JP_PLAIN.split(b"\r\n\r\n", 1)[0]
    # Act
    sender = parse_headers(header_block)["from"][0]
    # Assert
    assert sender == {"name": "渡辺", "address": "taro@example.go.jp"}
