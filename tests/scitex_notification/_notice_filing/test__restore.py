"""End to end against the loopback IMAP server: filed mail goes back to INBOX."""

from __future__ import annotations

import json
import stat

import pytest

from scitex_notification._imap_archiver import GuardedIMAP4
from scitex_notification._notice_filing import (
    FilingRefused,
    describe_restore,
    restore_notices,
)

from .conftest import ARRIVED, OWNER, PARENT, Message, connect, notice, seed

MUTATING = ("STORE", "COPY", "EXPUNGE", "APPEND", "CREATE", "DELETE", "CLOSE", "RENAME")
OFFICE, AFFAIRS = f"{PARENT}/office", f"{PARENT}/affairs"


def seed_filed(state, **options):
    """The filing fixture, plus mail already filed under the parent.

    office: UID 1 (unread), 2 (read), 3 naming the keeper. affairs: UID 1 (read).
    Other, outside the parent: UID 1. INBOX keeps its six messages (UIDs 1-6).
    """
    seed(state, **options)
    for folder, uid, raw, flags in (
        (OFFICE, 1, notice(11, "office"), ()),
        (OFFICE, 2, notice(12, "office"), ("\\Seen",)),
        (OFFICE, 3, notice(13, "office", extra="Cc: keeper@scitex.ai\r\n"), ()),
        (AFFAIRS, 1, notice(14, "affairs"), ("\\Seen",)),
        ("Other", 1, notice(15, "office"), ()),
    ):
        state.add(folder, Message(uid, set(flags), raw, ARRIVED))


def restore(server, tmp_path, **overrides):
    """One restore run against the loopback server; logs out afterwards."""
    client = connect(server)
    options = dict(parent=PARENT, log_path=tmp_path / "logs" / "filing.jsonl")
    options.update(overrides)
    try:
        return restore_notices(client, **options)
    finally:
        client.logout()


def refusal(server, tmp_path, **overrides) -> str:
    """The refusal's message, or "" when the run was not refused."""
    try:
        restore(server, tmp_path, **overrides)
    except FilingRefused as exc:
        return str(exc)
    return ""


def _raws(state, folder):
    return sorted(message.raw for message in state.folders[folder])


def test_dry_run_counts_each_subfolder(imap_server, tmp_path):
    # Arrange
    seed_filed(imap_server[2])
    # Act
    plan = restore(imap_server, tmp_path)
    # Assert
    assert [(f.folder, f.found, f.unread, len(f.to_move)) for f in plan.folders] == [
        ("affairs", 1, 0, 1),
        ("office", 3, 2, 2),
        ("scitex ecosystem", 0, 0, 0),
    ]


def test_dry_run_moves_nothing(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed_filed(state)
    # Act
    restore(imap_server, tmp_path)
    # Assert
    assert (state.uids(OFFICE), state.uids(AFFAIRS)) == ([1, 2, 3], [1])


def test_dry_run_never_selects_a_mailbox_for_writing(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed_filed(state)
    # Act
    restore(imap_server, tmp_path)
    # Assert
    assert not [line for line in state.commands if " SELECT " in line]


def test_dry_run_writes_no_log(imap_server, tmp_path):
    # Arrange
    seed_filed(imap_server[2])
    # Act
    restore(imap_server, tmp_path)
    # Assert
    assert not (tmp_path / "logs").exists()


def test_apply_brings_the_filed_mail_to_inbox(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed_filed(state)
    # Act
    restore(imap_server, tmp_path, apply=True)
    # Assert
    assert len(state.folders["INBOX"]) == 6 + 3


def test_apply_empties_the_subfolders_but_for_protected_mail(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed_filed(state)
    # Act
    restore(imap_server, tmp_path, apply=True)
    # Assert
    assert (state.uids(OFFICE), state.uids(AFFAIRS)) == ([3], [])


def test_apply_keeps_the_message_bytes(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed_filed(state)
    # Act
    restore(imap_server, tmp_path, apply=True)
    # Assert
    assert {notice(11, "office"), notice(12, "office"), notice(14, "affairs")} <= set(
        _raws(state, "INBOX")
    )


def test_apply_keeps_unread_mail_unread(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed_filed(state)
    # Act
    restore(imap_server, tmp_path, apply=True)
    # Assert
    assert [m.flags for m in state.folders["INBOX"] if m.raw == notice(11, "office")] == [
        set()
    ]


def test_apply_keeps_read_mail_read(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed_filed(state)
    # Act
    restore(imap_server, tmp_path, apply=True)
    # Assert
    assert [m.flags for m in state.folders["INBOX"] if m.raw == notice(12, "office")] == [
        {"\\Seen"}
    ]


def test_apply_sends_no_mutating_command_but_uid_move(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed_filed(state)
    # Act
    restore(imap_server, tmp_path, apply=True)
    # Assert
    assert not [
        line
        for line in state.commands
        if any(f" {verb}" in line.upper() for verb in MUTATING)
    ]


def test_every_move_goes_to_inbox(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed_filed(state)
    # Act
    restore(imap_server, tmp_path, apply=True)
    # Assert
    assert {
        line.split(" MOVE ", 1)[1].split(" ", 1)[1]
        for line in state.commands
        if " MOVE " in line
    } == {'"INBOX"'}


def test_only_subfolders_of_the_parent_are_opened(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed_filed(state)
    # Act
    restore(imap_server, tmp_path, apply=True)
    # Assert
    assert {
        line.split(" SELECT ", 1)[1].strip('"')
        for line in state.commands
        if " SELECT " in line
    } == {OFFICE, AFFAIRS, f"{PARENT}/scitex ecosystem"}


def test_mail_outside_the_parent_stays(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed_filed(state)
    # Act
    restore(imap_server, tmp_path, apply=True)
    # Assert
    assert (state.uids("Other"), state.folders["Trash"]) == ([1], [])


def test_mail_naming_the_keeper_is_never_moved(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed_filed(state)
    # Act
    plan = restore(imap_server, tmp_path, apply=True)
    # Assert
    assert [f.protected for f in plan.folders if f.folder == "office"] == [[3]]


def test_no_folder_is_created_or_removed(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed_filed(state)
    before = sorted(state.folders)
    # Act
    restore(imap_server, tmp_path, apply=True)
    # Assert
    assert sorted(state.folders) == before


def test_a_second_run_moves_nothing_more(imap_server, tmp_path):
    # Arrange
    seed_filed(imap_server[2])
    restore(imap_server, tmp_path, apply=True)
    # Act
    plan = restore(imap_server, tmp_path, apply=True)
    # Assert
    assert plan.as_dict()["moved"] == 0


def test_restore_does_not_need_the_filing_knob(imap_server, tmp_path):
    # Arrange
    seed_filed(imap_server[2])
    # Act
    plan = restore(imap_server, tmp_path, apply=True)
    # Assert
    assert plan.as_dict()["moved"] == 3


def test_a_server_without_move_is_refused(imap_server, tmp_path):
    # Arrange
    seed_filed(imap_server[2], capabilities=("IMAP4rev1", "UIDPLUS"))
    # Act
    message = refusal(imap_server, tmp_path, apply=True)
    # Assert
    assert "MOVE" in message


def test_without_move_nothing_is_copied_or_expunged(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed_filed(state, capabilities=("IMAP4rev1", "UIDPLUS"))
    # Act
    refusal(imap_server, tmp_path, apply=True)
    # Assert
    assert (state.uids(OFFICE), len(state.folders["INBOX"])) == ([1, 2, 3], 6)


def test_a_missing_parent_folder_is_refused(imap_server, tmp_path):
    # Arrange
    seed_filed(imap_server[2])
    # Act
    message = refusal(imap_server, tmp_path, parent="No such folder")
    # Assert
    assert "found 0" in message


def test_an_unguarded_client_is_refused(imap_server, tmp_path):
    # Arrange
    import imaplib

    host, port, state = imap_server
    seed_filed(state)
    client = imaplib.IMAP4(host, port)
    client.login(OWNER, "pw")
    # Act
    with pytest.raises(FilingRefused, match="guarded"):
        restore_notices(client, parent=PARENT)
    # Assert
    client.logout()


def test_an_applied_restore_needs_a_log_path(imap_server, tmp_path):
    # Arrange
    seed_filed(imap_server[2])
    # Act
    message = refusal(imap_server, tmp_path, apply=True, log_path=None)
    # Assert
    assert "log path" in message


def test_guard_is_closed_again_after_a_run(imap_server, tmp_path):
    # Arrange
    host, port, state = imap_server
    seed_filed(state)
    client = GuardedIMAP4(host, port)
    client.login(OWNER, "pw")
    # Act
    restore_notices(
        client, parent=PARENT, apply=True, log_path=tmp_path / "logs" / "f.jsonl"
    )
    approved = client.archive_approved
    client.logout()
    # Assert
    assert approved is False


def test_the_log_records_each_moved_uid(imap_server, tmp_path):
    # Arrange
    seed_filed(imap_server[2])
    # Act
    restore(imap_server, tmp_path, apply=True)
    # Assert
    records = [
        json.loads(line)
        for line in (tmp_path / "logs" / "filing.jsonl").read_text().splitlines()
    ]
    assert sorted(
        (r["mailbox"], r["uid"], r["folder"]) for r in records if r["status"] == "moved"
    ) == [(AFFAIRS, 1, "INBOX"), (OFFICE, 1, "INBOX"), (OFFICE, 2, "INBOX")]


def test_the_log_holds_no_address_or_subject(imap_server, tmp_path):
    # Arrange
    seed_filed(imap_server[2])
    # Act
    restore(imap_server, tmp_path, apply=True)
    # Assert
    text = (tmp_path / "logs" / "filing.jsonl").read_text()
    assert "@" not in text and "DONE" not in text


def test_the_log_is_owner_only(imap_server, tmp_path):
    # Arrange
    seed_filed(imap_server[2])
    # Act
    restore(imap_server, tmp_path, apply=True)
    # Assert
    mode = stat.S_IMODE((tmp_path / "logs" / "filing.jsonl").stat().st_mode)
    assert mode == 0o600


def test_describe_shows_counts_per_folder(imap_server, tmp_path):
    # Arrange
    seed_filed(imap_server[2])
    # Act
    lines = describe_restore(restore(imap_server, tmp_path))
    # Assert
    assert (
        "  office: 3 found (2 unread), would move (dry run): 2, protected address: 1"
        in lines
    )


def test_describe_never_shows_a_subject_or_address(imap_server, tmp_path):
    # Arrange
    seed_filed(imap_server[2])
    # Act
    text = "\n".join(describe_restore(restore(imap_server, tmp_path, apply=True)))
    # Assert
    assert "DONE" not in text and "@" not in text


# EOF
