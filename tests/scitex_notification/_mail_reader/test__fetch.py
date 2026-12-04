"""FETCH response grouping, metadata and BODYSTRUCTURE attachment parsing."""

from __future__ import annotations

from scitex_notification._mail_reader._decode import parse_headers
from scitex_notification._mail_reader._fetch import (
    bodystructure_attachments,
    bodystructure_of,
    fetch_value,
    flatten_fetch_group,
    group_fetch_response,
)

from .samples import FETCH_DATA


def test_fetch_data_is_grouped_per_message():
    # Arrange
    data = FETCH_DATA
    # Act
    groups = group_fetch_response(data)
    # Assert
    assert [len(g) for g in groups] == [3, 2]


def test_metadata_values_are_read():
    # Arrange
    meta, _ = flatten_fetch_group(group_fetch_response(FETCH_DATA)[0])
    # Act
    values = [
        fetch_value(meta, k) for k in ("UID", "FLAGS", "RFC822.SIZE", "INTERNALDATE")
    ]
    # Assert
    assert values == [15832, ["\\Seen"], 2500000, "04-Dec-2026 17:50:09 +0900"]


def test_header_literal_is_split_out():
    # Arrange
    _, sections = flatten_fetch_group(group_fetch_response(FETCH_DATA)[0])
    # Act
    headers = parse_headers(sections["HEADER.FIELDS (DATE FROM SUBJECT)"])
    # Assert
    assert headers["subject"] == "工事"


def test_bodystructure_attachment_with_rfc2231_name_and_literal():
    # Arrange
    meta, _ = flatten_fetch_group(group_fetch_response(FETCH_DATA)[0])
    # Act
    found = bodystructure_attachments(bodystructure_of(meta))
    # Assert
    assert found == [
        {
            "filename": "説明書.pdf",
            "content_type": "application/pdf",
            "size_encoded": 1841664,
        }
    ]


def test_plain_single_part_has_no_attachments():
    # Arrange
    meta, _ = flatten_fetch_group(group_fetch_response(FETCH_DATA)[1])
    # Act
    found = bodystructure_attachments(bodystructure_of(meta))
    # Assert
    assert found == []
