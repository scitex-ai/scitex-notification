"""find_drafts_mailbox: SPECIAL-USE \\Drafts first, one well-known name otherwise."""

from __future__ import annotations

import pytest

from scitex_notification._imap_drafts import (
    DraftRefused,
    find_drafts_mailbox,
    find_drafts_subfolder,
)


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


SUBFOLDER_LINES = [
    b'(\\HasChildren \\Drafts) "/" "Drafts"',
    b'(\\HasNoChildren) "/" "Drafts/Send Later"',
    b'(\\HasNoChildren) "/" "Drafts2/Send Later"',
    b'(\\HasNoChildren) "/" "Send Later"',
]


def test_the_send_later_child_of_drafts_is_found():
    # Arrange
    lines = SUBFOLDER_LINES
    # Act
    name = find_drafts_subfolder(lines, "Drafts", "Send Later")
    # Assert
    assert name == "Drafts/Send Later"


def test_the_subfolder_is_found_with_the_delimiter_the_server_reports():
    # Arrange
    lines = [
        b'(\\HasChildren \\Drafts) "." "INBOX.Drafts"',
        b'(\\HasNoChildren) "." "INBOX.Drafts.Send Later"',
    ]
    # Act
    name = find_drafts_subfolder(lines, "INBOX.Drafts", "Send Later")
    # Assert
    assert name == "INBOX.Drafts.Send Later"


def test_a_subfolder_with_a_non_ascii_name_is_found():
    # Arrange
    lines = [b'(\\HasNoChildren) "/" "Drafts/&MEIwaDBnkAFP4Q-"']
    # Act
    name = find_drafts_subfolder(lines, "Drafts", "あとで送信")
    # Assert
    assert name == "Drafts/&MEIwaDBnkAFP4Q-"


def test_a_folder_of_that_name_outside_drafts_is_not_the_subfolder():
    # Arrange
    lines = SUBFOLDER_LINES[2:]
    # Act
    name = find_drafts_subfolder(lines, "Drafts", "Send Later")
    # Assert
    assert name is None


def test_a_noselect_subfolder_is_refused():
    # Arrange
    lines = [b'(\\Noselect) "/" "Drafts/Send Later"']
    # Act
    call = lambda: find_drafts_subfolder(lines, "Drafts", "Send Later")  # noqa: E731
    # Assert
    with pytest.raises(DraftRefused, match="cannot be opened"):
        call()


# EOF
