"""The reader's client is read-only: no allowance can widen the guard."""

from __future__ import annotations

import pytest

from scitex_notification._imap_archiver._guard import check_imap_command
from scitex_notification._mail_reader import (
    MailReadRefused,
    ReadOnlyIMAP4,
    connect_mail_reader,
    is_read_only,
)
from scitex_notification._mail_reader._search import _HEADER_ITEMS


def test_archive_allowance_is_sealed():
    # Arrange
    client = ReadOnlyIMAP4.__new__(ReadOnlyIMAP4)
    # Act
    call = lambda: client.approve_archive([1], "Trash")  # noqa: E731
    # Assert
    with pytest.raises(PermissionError):
        call()


def test_append_allowance_is_sealed():
    # Arrange
    client = ReadOnlyIMAP4.__new__(ReadOnlyIMAP4)
    # Act
    call = lambda: client.approve_draft_append("Drafts")  # noqa: E731
    # Assert
    with pytest.raises(PermissionError):
        call()


def test_reader_client_is_recognised():
    # Arrange
    client = ReadOnlyIMAP4.__new__(ReadOnlyIMAP4)
    # Act
    verdict = is_read_only(client)
    # Assert
    assert verdict is True


@pytest.mark.parametrize(
    "command",
    [
        ("SELECT", '"INBOX"'),
        ("STORE", "1", "+FLAGS", "(\\Seen)"),
        ("COPY", "1", "Trash"),
        ("EXPUNGE",),
        ("APPEND", '"Drafts"', "(\\Draft)"),
        ("CLOSE",),
        ("UID", "FETCH", "1", "(BODY[])"),
        ("UID", "FETCH", "1", "(RFC822)"),
        ("UID", "STORE", "1", "+FLAGS", "(\\Deleted)"),
        ("UID", "MOVE", "1", "Trash"),
    ],
)
def test_writes_and_seen_setting_fetches_are_refused(command):
    # Arrange
    name, *args = command
    # Act
    call = lambda: check_imap_command(name, *args)  # noqa: E731
    # Assert
    with pytest.raises(PermissionError):
        call()


@pytest.mark.parametrize(
    "items",
    [_HEADER_ITEMS, "(UID BODY.PEEK[])", "(UID FLAGS)", "(UID RFC822.SIZE)"],
)
def test_reader_fetch_items_pass_the_guard(items):
    # Arrange
    args = ("FETCH", "1:5", items)
    # Act
    check_imap_command("UID", *args)
    passed = True
    # Assert
    assert passed is True


def test_plain_imap_to_a_remote_host_is_refused():
    # Arrange
    host = "mail.example.org"
    # Act
    call = lambda: connect_mail_reader(host, 143, "u", "p", tls=False)  # noqa: E731
    # Assert
    with pytest.raises(MailReadRefused):
        call()
