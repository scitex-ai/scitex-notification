"""Finding the Trash folder from real LIST response bytes."""

from __future__ import annotations

import pytest

from scitex_notification._imap_archiver import (
    ArchiveRefused,
    decode_mailbox_name,
    find_trash_mailbox,
)

# "削除済みアイテム" in modified UTF-7, as a server lists it.
JA_DELETED_ITEMS = "&UkqWZG4IMH8wojCkMMYw4A-"


def test_special_use_trash_wins_over_names():
    # Arrange
    lines = [
        b'(\\HasNoChildren) "/" "INBOX"',
        b'(\\HasNoChildren) "/" "Deleted Items"',
        b'(\\HasNoChildren \\Trash) "/" "Trash"',
    ]
    # Act
    found = find_trash_mailbox(lines)
    # Assert
    assert found == ("Trash", "special-use")


def test_special_use_on_a_japanese_folder_returns_the_raw_name():
    # Arrange
    lines = [f'(\\HasNoChildren \\Trash) "." "{JA_DELETED_ITEMS}"'.encode()]
    # Act
    found = find_trash_mailbox(lines)
    # Assert
    assert found == (JA_DELETED_ITEMS, "special-use")


def test_modified_utf7_name_decodes_for_display():
    # Arrange
    raw = JA_DELETED_ITEMS
    # Act
    name = decode_mailbox_name(raw)
    # Assert
    assert name == "削除済みアイテム"


def test_single_well_known_name_is_used_without_special_use():
    # Arrange
    lines = [b'(\\HasNoChildren) "/" INBOX', b'(\\HasNoChildren) "/" "Deleted Items"']
    # Act
    found = find_trash_mailbox(lines)
    # Assert
    assert found == ("Deleted Items", "name")


def test_literal_mailbox_names_are_parsed():
    # Arrange
    lines = [(b'(\\HasNoChildren \\Trash) "/" {5}', b"Trash")]
    # Act
    found = find_trash_mailbox(lines)
    # Assert
    assert found == ("Trash", "special-use")


@pytest.mark.parametrize(
    "lines",
    [
        [b'(\\HasNoChildren) "/" "INBOX"', b'(\\HasNoChildren) "/" "Archive"'],
        [b'(\\HasNoChildren) "/" "Trash"', b'(\\HasNoChildren) "/" "Deleted Items"'],
        [b'(\\Trash) "/" "Trash"', b'(\\Trash) "/" "Bin"'],
    ],
    ids=["none", "two-names", "two-special-use"],
)
def test_missing_or_ambiguous_trash_is_refused(lines):
    # Arrange
    listed = list(lines)
    # Act
    call = lambda: find_trash_mailbox(listed)  # noqa: E731
    # Assert
    with pytest.raises(ArchiveRefused):
        call()


# EOF
