"""Finding the filing parent and its subfolders in a LIST response."""

from __future__ import annotations

import pytest

from scitex_notification._notice_filing import FilingRefused, find_filing_folders

LINES = [
    b'(\\HasNoChildren) "/" "INBOX"',
    b'(\\HasNoChildren \\Trash) "/" "Trash"',
    b'(\\HasChildren) "/" "Agents inbox"',
    b'(\\HasNoChildren) "/" "Agents inbox/office"',
    b'(\\HasNoChildren) "/" "Agents inbox/scitex ecosystem"',
    b'(\\HasChildren) "/" "Agents inbox/affairs"',
    b'(\\HasNoChildren) "/" "Agents inbox/affairs/bank"',
    b'(\\Noselect) "/" "Agents inbox/hidden"',
    b'(\\HasNoChildren \\Junk) "/" "Agents inbox/spam"',
    b'(\\HasNoChildren) "/" "Agents inbox extra"',
    b'(\\HasNoChildren) "/" "Other/office"',
]


def test_children_are_keyed_by_their_relative_name():
    # Arrange
    # Act
    folders = find_filing_folders(LINES, "Agents inbox")
    # Assert
    assert sorted(folders.children) == [
        "affairs",
        "affairs/bank",
        "office",
        "scitex ecosystem",
    ]


def test_parent_name_ignores_case_and_separators():
    # Arrange
    # Act
    folders = find_filing_folders(LINES, "agents-INBOX")
    # Assert
    assert folders.parent == "Agents inbox"


def test_parent_under_inbox_with_a_dot_delimiter_is_found():
    # Arrange
    lines = [
        b'(\\HasChildren) "." "INBOX"',
        b'(\\HasChildren) "." "INBOX.Agents inbox"',
        b'(\\HasNoChildren) "." "INBOX.Agents inbox.office"',
    ]
    # Act
    folders = find_filing_folders(lines, "Agents inbox")
    # Assert
    assert folders.children == {"office": "INBOX.Agents inbox.office"}


def test_a_japanese_subfolder_name_is_decoded():
    # Arrange
    lines = [
        b'(\\HasChildren) "/" "Agents inbox"',
        b'(\\HasNoChildren) "/" "Agents inbox/&W5hRbJcA-"',
    ]
    # Act
    folders = find_filing_folders(lines, "Agents inbox")
    # Assert
    assert folders.find("官公需") == "Agents inbox/&W5hRbJcA-"


def test_find_ignores_case():
    # Arrange
    folders = find_filing_folders(LINES, "Agents inbox")
    # Act
    raw = folders.find("SciTeX Ecosystem")
    # Assert
    assert raw == "Agents inbox/scitex ecosystem"


@pytest.mark.parametrize(
    "name", ["Trash", "Other/office", "../Trash", "hidden", "spam", "Agents inbox", ""]
)
def test_find_refuses_anything_that_is_not_a_usable_subfolder(name):
    # Arrange
    folders = find_filing_folders(LINES, "Agents inbox")
    # Act
    raw = folders.find(name)
    # Assert
    assert raw is None


def test_a_missing_parent_is_refused():
    # Arrange
    lines = [b'(\\HasNoChildren) "/" "INBOX"', b'(\\HasNoChildren) "/" "Secret"']
    # Act
    call = lambda: find_filing_folders(lines, "Agents inbox")  # noqa: E731
    # Assert
    with pytest.raises(FilingRefused):
        call()


def test_the_refusal_names_no_other_folder():
    # Arrange
    lines = [b'(\\HasNoChildren) "/" "INBOX"', b'(\\HasNoChildren) "/" "Secret"']
    # Act
    try:
        find_filing_folders(lines, "Agents inbox")
        message = ""
    except FilingRefused as exc:
        message = str(exc)
    # Assert
    assert "Secret" not in message


def test_two_parents_of_that_name_are_refused():
    # Arrange
    lines = [
        b'(\\HasChildren) "/" "Agents inbox"',
        b'(\\HasChildren) "/" "Archive/Agents inbox"',
    ]
    # Act
    call = lambda: find_filing_folders(lines, "Agents inbox")  # noqa: E731
    # Assert
    with pytest.raises(FilingRefused):
        call()


def test_an_empty_parent_name_is_refused():
    # Arrange
    # Act
    call = lambda: find_filing_folders(LINES, " ")  # noqa: E731
    # Assert
    with pytest.raises(FilingRefused):
        call()


# EOF
