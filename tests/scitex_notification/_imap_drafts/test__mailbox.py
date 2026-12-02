"""find_drafts_mailbox: SPECIAL-USE \\Drafts first, one well-known name otherwise."""

from __future__ import annotations

import pytest

from scitex_notification._imap_drafts import DraftRefused, find_drafts_mailbox


def test_special_use_drafts_wins_over_names():
    # Arrange
    lines = [b'(\\HasNoChildren) "/" "Drafts"', b'(\\Drafts) "/" "Entw&APw-rfe"']
    # Act
    found = find_drafts_mailbox(lines)
    # Assert
    assert found == ("Entw&APw-rfe", "special-use")


def test_unique_well_known_name_is_used_without_special_use():
    # Arrange
    lines = [b'(\\HasNoChildren) "." "INBOX"', b'(\\HasNoChildren) "." "INBOX.Drafts"']
    # Act
    found = find_drafts_mailbox(lines)
    # Assert
    assert found == ("INBOX.Drafts", "name")


def test_japanese_drafts_name_is_recognised():
    # Arrange
    lines = [b'(\\HasNoChildren) "/" "&Tgtm+DBN-"']  # 下書き in modified UTF-7
    # Act
    found = find_drafts_mailbox(lines)
    # Assert
    assert found == ("&Tgtm+DBN-", "name")


@pytest.mark.parametrize(
    "lines",
    [
        [b'(\\HasNoChildren) "/" "INBOX"'],
        [b'(\\Drafts) "/" "A"', b'(\\Drafts) "/" "B"'],
        [b'() "/" "Drafts"', b'() "/" "INBOX.Drafts"'],
    ],
    ids=["none", "two-special-use", "two-names"],
)
def test_ambiguous_or_missing_drafts_folder_is_refused(lines):
    # Arrange
    call = lambda: find_drafts_mailbox(lines)  # noqa: E731
    # Act
    expected = DraftRefused
    # Assert
    with pytest.raises(expected):
        call()


# EOF
