"""Move strategy selection and the private archive log."""

from __future__ import annotations

import os
import stat

import pytest

from scitex_notification._imap_archiver import (
    ArchiveRefused,
    append_archive_log,
    move_method,
    move_to_trash,
)


@pytest.mark.parametrize(
    "capabilities, method",
    [
        (("IMAP4rev1", "MOVE", "UIDPLUS"), "move"),
        (("IMAP4rev1", "UIDPLUS"), "copy-delete-uid-expunge"),
        (("IMAP4rev1",), "unsupported"),
    ],
)
def test_move_method_prefers_move_then_uidplus(capabilities, method):
    # Arrange
    caps = list(capabilities)
    # Act
    chosen = move_method(caps)
    # Assert
    assert chosen == method


def test_unsupported_server_is_refused_before_any_command():
    # Arrange
    client = object()  # any command on it would raise AttributeError
    # Act
    call = lambda: move_to_trash(client, [1], "Trash", "unsupported")  # noqa: E731
    # Assert
    with pytest.raises(ArchiveRefused):
        call()


def test_log_file_is_0600_in_a_0700_directory(tmp_path):
    # Arrange
    path = tmp_path / "state" / "archive.jsonl"
    # Act
    append_archive_log(path, [{"uid": 1}])
    # Assert
    modes = (
        stat.S_IMODE(path.stat().st_mode),
        stat.S_IMODE(path.parent.stat().st_mode),
    )
    assert modes == (0o600, 0o700)


def test_log_appends_one_line_per_record(tmp_path):
    # Arrange
    path = tmp_path / "archive.jsonl"
    append_archive_log(path, [{"uid": 1}])
    # Act
    append_archive_log(path, [{"uid": 2}, {"uid": 3}])
    # Assert
    assert len(path.read_text().splitlines()) == 3


def test_symlinked_log_is_refused(tmp_path):
    # Arrange
    target = tmp_path / "elsewhere.jsonl"
    target.write_text("")
    link = tmp_path / "archive.jsonl"
    os.symlink(target, link)
    # Act
    call = lambda: append_archive_log(link, [{"uid": 1}])  # noqa: E731
    # Assert
    with pytest.raises(ArchiveRefused):
        call()


# EOF
