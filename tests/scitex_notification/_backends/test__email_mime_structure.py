"""The MIME tree of a notice with attachments, parsed back from its bytes.

Thunderbird lists a file as an attachment only when it sits in the top-level
multipart/mixed with ``Content-Disposition: attachment`` and a filename; a
PDF nested in multipart/alternative or multipart/related is hidden there even
though iPhone Mail shows it. These tests pin the canonical structure:

    multipart/mixed
      multipart/alternative
        text/plain
        multipart/related   (only with inline images)
          text/html
          image/*
      application/pdf       (attachment; filename)
"""

from __future__ import annotations

import email
import email.policy

from scitex_notification._backends._email import _build_message

PDF = b"%PDF-1.7\n" + b"0" * 64
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
ARGS = ("ywatanabe@example.org", "S", "plain", "agent@example.org")


def build(tmp_path, names, html=True):
    files = []
    for name in names:
        path = tmp_path / name
        path.write_bytes(PNG if name.endswith(".png") else PDF)
        files.append(path)
    msg = _build_message(
        *ARGS, html_body="<p>html</p>" if html else None, attachments=files
    )
    return email.message_from_bytes(msg.as_bytes(), policy=email.policy.default)


def tree(part):
    if part.is_multipart():
        return (part.get_content_type(), [tree(p) for p in part.iter_parts()])
    return part.get_content_type()


def test_pdf_is_a_top_level_attachment_next_to_the_alternative(tmp_path):
    # Arrange
    names = ["watchlist.pdf"]
    # Act
    msg = build(tmp_path, names)
    # Assert
    assert tree(msg) == (
        "multipart/mixed",
        [("multipart/alternative", ["text/plain", "text/html"]), "application/pdf"],
    )


def test_pdf_part_is_an_attachment_with_a_filename(tmp_path):
    # Arrange
    msg = build(tmp_path, ["watchlist.pdf"])
    # Act
    pdf = list(msg.iter_parts())[1]
    # Assert
    assert (
        pdf.get_content_disposition(),
        pdf.get_filename(),
        pdf.get_param("name"),
    ) == ("attachment", "watchlist.pdf", "watchlist.pdf")


def test_images_are_related_to_the_html_only_and_files_stay_top_level(tmp_path):
    # Arrange
    names = ["fig.png", "drafts.pdf"]
    # Act
    msg = build(tmp_path, names)
    # Assert
    assert tree(msg) == (
        "multipart/mixed",
        [
            (
                "multipart/alternative",
                ["text/plain", ("multipart/related", ["text/html", "image/png"])],
            ),
            "application/pdf",
        ],
    )


def test_inline_image_is_referenced_by_the_html(tmp_path):
    # Arrange: images only, so the alternative is the top-level part
    msg = build(tmp_path, ["fig.png"])
    # Act
    related = list(msg.iter_parts())[1]
    html, image = list(related.iter_parts())
    # Assert
    assert (
        msg.get_content_type(),
        f"cid:{image['Content-ID'].strip('<>')}" in html.get_content(),
    ) == ("multipart/alternative", True)


def test_japanese_filename_survives_with_rfc2231_encoding(tmp_path):
    # Arrange
    names = ["研究資金ウォッチリスト.pdf"]
    files = []
    for name in names:
        (tmp_path / name).write_bytes(PDF)
        files.append(tmp_path / name)
    raw = _build_message(*ARGS, html_body="<p>h</p>", attachments=files).as_bytes()
    # Act
    pdf = list(email.message_from_bytes(raw, policy=email.policy.default).iter_parts())[
        1
    ]
    # Assert
    assert (pdf.get_filename(), b"filename*=utf-8''" in raw) == (
        "研究資金ウォッチリスト.pdf",
        True,
    )


def test_plain_text_notice_keeps_files_and_images_top_level(tmp_path):
    # Arrange
    names = ["fig.png", "a.pdf"]
    # Act
    msg = build(tmp_path, names, html=False)
    # Assert
    assert tree(msg) == (
        "multipart/mixed",
        ["text/plain", "image/png", "application/pdf"],
    )


def test_no_file_is_ever_nested_inside_alternative_or_related(tmp_path):
    # Arrange
    msg = build(tmp_path, ["fig.png", "a.pdf", "b.pdf"])
    # Act
    nested = [
        part.get_content_type()
        for container in msg.walk()
        if container.get_content_type()
        in ("multipart/alternative", "multipart/related")
        for part in container.walk()
        if part.get_content_disposition() == "attachment"
    ]
    # Assert
    assert nested == []


# EOF
