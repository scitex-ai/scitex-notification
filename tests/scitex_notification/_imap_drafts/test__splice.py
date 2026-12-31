"""splice_cc: only the Cc header of the raw message changes."""

from __future__ import annotations

import email
from email.utils import getaddresses

import pytest

from scitex_notification._imap_drafts import DraftRefused, parse_recipients, splice_cc
from scitex_notification._imap_drafts._splice import (
    field_name,
    header_fields,
    send_later_fields,
    split_message,
)
from tests.scitex_notification._imap_drafts.conftest import PLAIN, QUEUED

OFFICE = [("", "office@example.org")]
MANY = parse_recipients(
    ", ".join(f"Person Number {n} <person-{n}@example.org>" for n in range(12)), "cc"
)


def _others(raw: bytes) -> list[bytes]:
    """Every raw header field except Cc, in order."""
    header, _rest = split_message(raw)
    return [f for f in header_fields(header) if field_name(f) != b"cc"]


def _cc(raw: bytes) -> list[str]:
    values = email.message_from_bytes(raw).get_all("Cc", [])
    return [address for _name, address in getaddresses(values)]


def test_splice_cc_keeps_the_body_bytes():
    # Arrange
    body = split_message(QUEUED)[1]
    # Act
    result = splice_cc(QUEUED, OFFICE)
    # Assert
    assert split_message(result)[1] == body


def test_splice_cc_keeps_every_other_header_field_byte_for_byte():
    # Arrange
    before = _others(QUEUED)
    # Act
    result = splice_cc(QUEUED, OFFICE)
    # Assert
    assert _others(result) == before


def test_splice_cc_keeps_the_send_later_fields_byte_for_byte():
    # Arrange
    before = send_later_fields(QUEUED)
    # Act
    result = splice_cc(QUEUED, OFFICE)
    # Assert
    assert (send_later_fields(result), len(before)) == (before, 3)


def test_splice_cc_adds_exactly_one_line_to_a_message_without_cc():
    # Arrange
    expected = QUEUED.replace(
        b" carol@example.org\r\n", b" carol@example.org\r\nCc: office@example.org\r\n"
    )
    # Act
    result = splice_cc(QUEUED, OFFICE)
    # Assert
    assert result == expected


def test_splice_cc_replaces_a_folded_cc_where_it_stood():
    # Arrange
    expected = PLAIN.replace(
        b"CC: old-one@example.org,\r\n Old Two <old-two@example.org>\r\n",
        b"Cc: office@example.org\r\n",
    )
    # Act
    result = splice_cc(PLAIN, OFFICE)
    # Assert
    assert result == expected


def test_splice_cc_collapses_several_cc_fields_into_one():
    # Arrange
    raw = PLAIN.replace(
        b"Subject: plain\r\n", b"Subject: plain\r\ncc: z@example.org\r\n"
    )
    # Act
    result = splice_cc(raw, OFFICE)
    # Assert
    assert _cc(result) == ["office@example.org"]


def test_splice_cc_does_not_touch_a_cc_line_in_the_body():
    # Arrange
    line = b"Cc: this line is body text, not a header\r\n"
    # Act
    result = splice_cc(QUEUED, OFFICE)
    # Assert
    assert result.count(line) == 1


def test_splice_cc_folds_a_long_list_into_short_lines():
    # Arrange
    limit = 78
    # Act
    result = splice_cc(QUEUED, MANY)
    # Assert
    assert max(len(line) for line in result.split(b"\r\n")) <= limit


def test_splice_cc_long_list_reads_back_as_the_same_addresses():
    # Arrange
    expected = [address for _name, address in MANY]
    # Act
    result = splice_cc(QUEUED, MANY)
    # Assert
    assert _cc(result) == expected


def test_splice_cc_encodes_a_non_ascii_name_and_keeps_the_address():
    # Arrange
    pairs = parse_recipients("山口 様 <y@example.org>", "cc")
    # Act
    result = splice_cc(QUEUED, pairs)
    # Assert
    assert _cc(result) == ["y@example.org"]


def test_splice_cc_keeps_lf_line_ends_of_an_lf_message():
    # Arrange
    raw = PLAIN.replace(b"\r\n", b"\n")
    # Act
    result = splice_cc(raw, OFFICE)
    # Assert
    assert b"\r" not in result


def test_splice_cc_goes_last_in_a_header_without_to():
    # Arrange
    raw = b"Subject: s\r\nX-Other: 1\r\n\r\nbody\r\n"
    # Act
    result = splice_cc(raw, OFFICE)
    # Assert
    assert result == b"Subject: s\r\nX-Other: 1\r\nCc: office@example.org\r\n\r\nbody\r\n"


def test_splice_cc_refuses_a_message_without_a_blank_line():
    # Arrange
    raw = b"Subject: s\r\nTo: a@example.org\r\n"
    # Act
    call = lambda: splice_cc(raw, OFFICE)  # noqa: E731
    # Assert
    with pytest.raises(DraftRefused, match="no blank line"):
        call()


def test_splice_cc_refuses_a_header_line_that_is_not_a_field():
    # Arrange
    raw = b"From owner Sun Dec  6 10:00:00 2026\r\nTo: a@example.org\r\n\r\nx\r\n"
    # Act
    call = lambda: splice_cc(raw, OFFICE)  # noqa: E731
    # Assert
    with pytest.raises(DraftRefused, match="not a header field"):
        call()


def test_splice_cc_refuses_an_empty_recipient_list():
    # Arrange
    pairs = []
    # Act
    call = lambda: splice_cc(QUEUED, pairs)  # noqa: E731
    # Assert
    with pytest.raises(DraftRefused, match="no recipient"):
        call()


# EOF
