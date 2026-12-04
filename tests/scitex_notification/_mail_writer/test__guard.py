"""The write guard: organise mail inside one approval; never expunge, never \\Deleted."""

from __future__ import annotations

import pytest

from scitex_notification._mail_writer import (
    Allowance,
    WriteGuardedIMAP4,
    check_flag,
    check_write_command,
    plan_move_method,
)

MOVE = Allowance(kind="move", folder="INBOX", uids=frozenset({7}), destination="Trash")
FLAG = Allowance(
    kind="flag", folder="INBOX", uids=frozenset({7}), flags=frozenset({"\\Flagged"})
)
APPEND = Allowance(kind="append", folder="Drafts")


@pytest.mark.parametrize(
    "command, allowance",
    [
        (("EXPUNGE",), MOVE),
        (("UID", "EXPUNGE", "7"), MOVE),
        (("CLOSE",), MOVE),
        (("DELETE", '"INBOX/KKJ"'), MOVE),
        (("UID", "STORE", "7", "+FLAGS.SILENT", "(\\Deleted)"), FLAG),
        (("UID", "STORE", "7", "+FLAGS", "(\\Deleted \\Seen)"), FLAG),
        (("STORE", "1", "+FLAGS", "(\\Flagged)"), FLAG),
        (("APPEND", '"Drafts"', "(\\Draft \\Deleted)"), APPEND),
    ],
    ids=[
        "expunge",
        "uid-expunge",
        "close",
        "delete-folder",
        "store-deleted",
        "store-deleted-mixed",
        "seq-store",
        "append-deleted",
    ],
)
def test_permanent_deletion_paths_are_refused_even_when_approved(command, allowance):
    # Arrange
    name, *args = command
    # Act
    call = lambda: check_write_command(name, *args, allowance=allowance)  # noqa: E731
    # Assert
    with pytest.raises(PermissionError):
        call()


@pytest.mark.parametrize(
    "command, allowance",
    [
        (("SELECT", '"INBOX"'), MOVE),
        (("UID", "MOVE", "7", '"Trash"'), MOVE),
        (("UID", "STORE", "7", "+FLAGS.SILENT", "(\\Flagged)"), FLAG),
        (("UID", "STORE", "7", "-FLAGS.SILENT", "(\\Flagged)"), FLAG),
        (("APPEND", '"Drafts"', "(\\Draft \\Seen)"), APPEND),
        (("UID", "FETCH", "7", "(UID BODY.PEEK[])"), None),
    ],
    ids=["select-source", "uid-move", "set-flag", "clear-flag", "append-draft", "peek"],
)
def test_approved_writes_pass(command, allowance):
    # Arrange
    name, *args = command
    # Act
    check_write_command(name, *args, allowance=allowance)
    passed = True
    # Assert
    assert passed is True


@pytest.mark.parametrize(
    "command, allowance",
    [
        (("SELECT", '"INBOX"'), None),
        (("SELECT", '"Sent"'), MOVE),
        (("UID", "MOVE", "8", '"Trash"'), MOVE),
        (("UID", "MOVE", "7", '"Junk"'), MOVE),
        (("UID", "COPY", "7", '"Trash"'), MOVE),
        (("UID", "STORE", "7", "+FLAGS.SILENT", "(\\Seen)"), FLAG),
        (("APPEND", '"INBOX"', "(\\Draft)"), APPEND),
        (("APPEND", '"Drafts"', "(\\Seen)"), APPEND),
        (("UID", "FETCH", "7", "(BODY[])"), MOVE),
    ],
    ids=[
        "select-unapproved",
        "select-other",
        "other-uid",
        "other-dest",
        "copy-not-approved",
        "unapproved-flag",
        "append-elsewhere",
        "append-no-draft",
        "seen-fetch",
    ],
)
def test_writes_outside_the_approval_are_refused(command, allowance):
    # Arrange
    name, *args = command
    # Act
    call = lambda: check_write_command(name, *args, allowance=allowance)  # noqa: E731
    # Assert
    with pytest.raises(PermissionError):
        call()


@pytest.mark.parametrize("flag", ["\\Deleted", "\\deleted", "\\Recent", "bad flag", ""])
def test_check_flag_refuses_deleted_and_invalid(flag):
    # Arrange
    value = flag
    # Act
    call = lambda: check_flag(value)  # noqa: E731
    # Assert
    with pytest.raises(PermissionError):
        call()


def test_check_flag_normalises_system_flag_case():
    # Arrange
    flags = ["\\seen", "\\FLAGGED", "$Label1"]
    # Act
    normalised = [check_flag(f) for f in flags]
    # Assert
    assert normalised == ["\\Seen", "\\Flagged", "$Label1"]


@pytest.mark.parametrize(
    "capabilities, expected",
    [
        (["IMAP4rev1", "UIDPLUS", "MOVE", "SPECIAL-USE"], "move"),
        (["IMAP4rev1", "UIDPLUS", "SPECIAL-USE"], "copy"),
        ((), "copy"),
    ],
    ids=["move-advertised", "no-move", "none"],
)
def test_move_falls_back_to_copy_only_without_move(capabilities, expected):
    # Arrange
    caps = capabilities
    # Act
    method = plan_move_method(caps)
    # Assert
    assert method == expected


def test_one_append_spends_the_approval():
    # Arrange
    client = WriteGuardedIMAP4.__new__(WriteGuardedIMAP4)
    client.literal = None
    client.approve(APPEND)
    # Act
    try:
        client._simple_command("APPEND", '"INBOX"', "(\\Draft)")
    except PermissionError:
        pass
    # Assert
    assert client._allowance is None
