"""Eligibility: only reported, read, in-bound messages of the reported kind."""

from __future__ import annotations

import datetime as dt
import email
import email.policy

import pytest

from scitex_notification._imap_archiver import (
    ArchiveCandidate,
    parse_fetch_metadata,
    plan_archive,
)

DAY = dt.datetime(2026, 12, 1, tzinfo=dt.timezone.utc)


def item(uid, flags=("\\Seen",), when=DAY, sender="operator@example.org"):
    header = email.message_from_bytes(
        f"From: {sender}\r\nMessage-ID: <m{uid}@x>\r\n\r\n".encode(),
        policy=email.policy.default,
    )
    return ArchiveCandidate(uid, frozenset(flags), when, header)


def from_operator(header):
    return "operator@example.org" in str(header.get("From", ""))


@pytest.mark.parametrize(
    "candidate, reason",
    [
        (item(9), "unreported"),
        (item(3, flags=()), "unread"),
        (item(3, sender="stranger@example.org"), "not-a-reported-kind"),
        (item(3, flags=("\\Seen", "\\Deleted")), "already-deleted"),
        (item(6), "not-before-bound"),
    ],
)
def test_each_skip_reason_is_recorded(candidate, reason):
    # Arrange
    candidates = [candidate]
    # Act
    _, skipped = plan_archive(
        candidates, cursor_uid=8, before_uid=6, include=from_operator
    )
    # Assert
    assert skipped == {reason: [candidate.uid]}


def test_reported_read_message_is_eligible():
    # Arrange
    candidates = [item(2), item(3, flags=())]
    # Act
    eligible, _ = plan_archive(candidates, cursor_uid=8, before_uid=100)
    # Assert
    assert [c.uid for c in eligible] == [2]


def test_date_bound_uses_internaldate():
    # Arrange
    candidates = [
        item(1, when=DAY - dt.timedelta(days=2)),
        item(2, when=DAY),
        item(3, when=None),
    ]
    # Act
    eligible, _ = plan_archive(candidates, cursor_uid=8, before_date=DAY)
    # Assert
    assert [c.uid for c in eligible] == [1]


def test_fetch_metadata_parses_uid_flags_date_and_header():
    # Arrange
    data = [
        (
            b'4 (UID 17 FLAGS (\\Seen \\Answered) INTERNALDATE " 2-Dec-2026 20:30:00 +0000" '
            b"BODY[HEADER.FIELDS (MESSAGE-ID)] {24}",
            b"Message-ID: <a@b>\r\n\r\n",
        ),
        b")",
    ]
    # Act
    (parsed,) = parse_fetch_metadata(data)
    # Assert
    assert (
        parsed.uid,
        sorted(parsed.flags),
        parsed.internaldate.day,
        parsed.message_id,
    ) == (
        17,
        ["\\Answered", "\\Seen"],
        2,
        "<a@b>",
    )


def test_message_id_hash_is_sha256_hex():
    # Arrange
    candidate = item(5)
    # Act
    digest = candidate.message_id_sha256
    # Assert
    assert len(digest) == 64


# EOF


def test_cursor_alone_marks_read_when_seen_is_not_required():
    # Arrange: a PEEK-only reader never sets \Seen; its cursor records the read
    candidates = [item(2, flags=()), item(3)]
    # Act
    eligible, _ = plan_archive(
        candidates, cursor_uid=8, before_uid=100, require_seen=False
    )
    # Assert
    assert [c.uid for c in eligible] == [2, 3]
