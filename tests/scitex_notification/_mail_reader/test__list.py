"""LIST / STATUS parsing and folder selection on the operator's real folder shapes."""

from __future__ import annotations

import pytest

from scitex_notification._mail_reader import (
    MailReadRefused,
    parse_list_response,
    parse_status_response,
    pick_folders,
)
from scitex_notification._mail_reader._folders import resolve_folder

from .samples import LIST_LINES


def test_list_decodes_modified_utf7_names_and_literals():
    # Arrange
    lines = LIST_LINES
    # Act
    displays = [f["display"] for f in parse_list_response(lines)]
    # Assert
    assert displays == [
        "Sent",
        "Trash",
        "Junk",
        "junk",
        "INBOX/KKJ",
        "INBOX/KKJ/理化学研究所 様",
        "Trash/削除済み",
        "INBOX/R&D",
        "INBOX",
    ]


def test_list_reports_special_use_and_noselect():
    # Arrange
    folders = {f["display"]: f for f in parse_list_response(LIST_LINES)}
    # Act
    sent, kkj = folders["Sent"], folders["INBOX/KKJ"]
    # Assert
    assert (sent["special_use"], sent["selectable"], kkj["selectable"]) == (
        ["\\Sent"],
        True,
        False,
    )


def test_status_counts_are_parsed():
    # Arrange
    data = [b'"INBOX/KKJ" (MESSAGES 29 UNSEEN 3)']
    # Act
    counts = parse_status_response(data)
    # Assert
    assert counts == {"messages": 29, "unseen": 3}


def test_default_selection_skips_junk_by_flag_and_by_name():
    # Arrange
    folders = parse_list_response(LIST_LINES)
    # Act
    chosen = [f["display"] for f in pick_folders(folders)]
    # Assert
    assert "Junk" not in chosen and "junk" not in chosen and "Trash/削除済み" in chosen


def test_exact_name_wins_over_case_insensitive_twin():
    # Arrange
    folders = parse_list_response(LIST_LINES + [b'(\\HasNoChildren) "/" "trash"'])
    selectable = [f for f in folders if f["selectable"]]
    # Act
    picked = (
        resolve_folder(selectable, "Trash")["display"],
        resolve_folder(selectable, "trash")["display"],
    )
    # Assert
    assert picked == ("Trash", "trash")


def test_role_name_resolves_to_special_use_folder():
    # Arrange
    selectable = [f for f in parse_list_response(LIST_LINES) if f["selectable"]]
    # Act
    sent = resolve_folder(selectable, "\\Sent")["display"]
    # Assert
    assert sent == "Sent"


def test_unknown_folder_is_refused():
    # Arrange
    selectable = [f for f in parse_list_response(LIST_LINES) if f["selectable"]]
    # Act
    call = lambda: resolve_folder(selectable, "Nope")  # noqa: E731
    # Assert
    with pytest.raises(MailReadRefused):
        call()
