"""Body selection, HTML-to-text and attachment discovery on real MIME bytes."""

from __future__ import annotations

from scitex_notification._mail_reader import walk_message
from scitex_notification._mail_reader._body import attachment_bytes, parse_message

from .samples import (
    FORWARD_AS_ATTACHMENT,
    HTML_SJIS,
    ISO2022JP_PLAIN,
    MULTIPART_ATTACHMENTS,
)


def test_iso2022jp_plain_body_is_decoded():
    # Arrange
    msg = parse_message(ISO2022JP_PLAIN)
    # Act
    text, source, _ = walk_message(msg)
    # Assert
    assert (source, text) == ("text/plain", "お世話になっております。\n① test\n")


def test_quoted_printable_utf8_body_is_decoded():
    # Arrange
    msg = parse_message(MULTIPART_ATTACHMENTS)
    # Act
    text, _, _ = walk_message(msg)
    # Assert
    assert text.strip() == "開札の立会いは辞退いたします。"


def test_rfc2231_and_rfc2047_attachment_names_are_decoded():
    # Arrange
    msg = parse_message(MULTIPART_ATTACHMENTS)
    # Act
    _, _, attachments = walk_message(msg)
    # Assert
    assert [m["filename"] for m, _ in attachments] == ["説明書.pdf", "仕様書.docx"]


def test_base64_attachment_bytes_are_decoded():
    # Arrange
    _, _, attachments = walk_message(parse_message(MULTIPART_ATTACHMENTS))
    # Act
    data = attachment_bytes(attachments[0][1])
    # Assert
    assert data == b"%PDF-1.4\n%%EOF\n"


def test_html_only_shift_jis_body_becomes_text_without_style():
    # Arrange
    msg = parse_message(HTML_SJIS)
    # Act
    text, source, _ = walk_message(msg)
    # Assert
    assert (source, text) == ("text/html", "入札説明書&仕様書\n\n以上")


def test_attached_message_is_one_eml_attachment():
    # Arrange
    msg = parse_message(FORWARD_AS_ATTACHMENT)
    # Act
    text, _, attachments = walk_message(msg)
    # Assert
    assert (
        text.strip(),
        [(m["filename"], m["content_type"]) for m, _ in attachments],
    ) == (
        "see attached",
        [("message.eml", "message/rfc822")],
    )
