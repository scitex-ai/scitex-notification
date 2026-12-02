"""End to end against the loopback IMAP server: dry run, MOVE, UIDPLUS, refusals."""

from __future__ import annotations

import json
import stat

import pytest

from scitex_notification._imap_archiver import (
    ArchiveRefused,
    GuardedIMAP4,
    archive_processed,
    describe_plan,
)

from .conftest import Message, make_raw

VALIDITY = "1700000000"


def from_operator(header):
    return "operator@example.org" in str(header.get("From", ""))


def seed(state, capabilities=("IMAP4rev1", "MOVE", "UIDPLUS", "SPECIAL-USE")):
    """UID 1-2 read operator replies, 3 unread, 4 read stranger, 5 read but unreported."""
    state.capabilities = capabilities
    state.folders = {"INBOX": [], "Trash": []}
    state.attributes = {"Trash": "\\HasNoChildren \\Trash"}
    state.add("INBOX", Message(1, {"\\Seen"}, make_raw(1)))
    state.add("INBOX", Message(2, {"\\Seen", "\\Answered"}, make_raw(2)))
    state.add("INBOX", Message(3, set(), make_raw(3)))
    state.add(
        "INBOX", Message(4, {"\\Seen"}, make_raw(4, sender="stranger@example.org"))
    )
    state.add("INBOX", Message(5, {"\\Seen"}, make_raw(5)))
    state.next_uid["Trash"] = 100


def run(server, tmp_path, **overrides):
    host, port, _ = server
    client = GuardedIMAP4(host, port)
    client.login("agent@example.org", "pw")
    options = dict(
        cursor_uid=4,
        uidvalidity=VALIDITY,
        before_uid=1_000,
        include=from_operator,
        log_path=tmp_path / "logs" / "archive.jsonl",
    )
    options.update(overrides)
    try:
        return archive_processed(client, **options)
    finally:
        client.logout()


def test_dry_run_lists_only_reported_read_operator_mail(imap_server, tmp_path):
    # Arrange
    seed(imap_server[2])
    # Act
    plan = run(imap_server, tmp_path)
    # Assert
    assert [c.uid for c in plan.eligible] == [1, 2]


def test_dry_run_changes_nothing_on_the_server(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed(state)
    # Act
    run(imap_server, tmp_path)
    # Assert
    assert (state.uids("INBOX"), state.uids("Trash")) == ([1, 2, 3, 4, 5], [])


def test_dry_run_uses_examine_and_no_mutating_command(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed(state)
    # Act
    run(imap_server, tmp_path)
    # Assert
    verbs = {line.split()[1].upper() for line in state.commands} | {
        line.split()[2].upper() for line in state.commands if " UID " in line
    }
    assert verbs.isdisjoint({"SELECT", "STORE", "MOVE", "COPY", "EXPUNGE", "CLOSE"})


def test_dry_run_reports_skip_reasons(imap_server, tmp_path):
    # Arrange
    seed(imap_server[2])
    # Act
    plan = run(imap_server, tmp_path)
    # Assert
    assert plan.skipped == {"unread": [3], "not-a-reported-kind": [4]}


def test_apply_with_move_moves_only_eligible_messages(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed(state)
    # Act
    run(imap_server, tmp_path, apply=True)
    # Assert
    assert (state.uids("INBOX"), len(state.folders["Trash"])) == ([3, 4, 5], 2)


def test_apply_with_move_sends_uid_move(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed(state)
    # Act
    run(imap_server, tmp_path, apply=True)
    # Assert
    assert any(' UID MOVE 1,2 "Trash"' in line for line in state.commands)


def test_uidplus_fallback_expunges_only_the_moved_uids(imap_server, tmp_path):
    # Arrange: UID 3 is unread but already \Deleted by someone else
    state = imap_server[2]
    seed(state, capabilities=("IMAP4rev1", "UIDPLUS"))
    state.folders["INBOX"][2].flags.add("\\Deleted")
    # Act
    run(imap_server, tmp_path, apply=True)
    # Assert
    assert state.uids("INBOX") == [3, 4, 5]


def test_uidplus_fallback_keeps_copies_in_trash(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed(state, capabilities=("IMAP4rev1", "UIDPLUS"))
    # Act
    run(imap_server, tmp_path, apply=True)
    # Assert
    assert len(state.folders["Trash"]) == 2


def test_server_without_move_or_uidplus_is_refused(imap_server, tmp_path):
    # Arrange
    seed(imap_server[2], capabilities=("IMAP4rev1",))
    # Act
    call = lambda: run(imap_server, tmp_path, apply=True)  # noqa: E731
    # Assert
    with pytest.raises(ArchiveRefused):
        call()


def test_refused_server_keeps_every_message(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed(state, capabilities=("IMAP4rev1",))
    # Act
    try:
        run(imap_server, tmp_path, apply=True)
    except ArchiveRefused:
        pass
    # Assert
    assert state.uids("INBOX") == [1, 2, 3, 4, 5]


def test_changed_uidvalidity_is_refused(imap_server, tmp_path):
    # Arrange
    seed(imap_server[2])
    # Act
    call = lambda: run(imap_server, tmp_path, uidvalidity="42")  # noqa: E731
    # Assert
    with pytest.raises(ArchiveRefused):
        call()


def test_missing_before_bound_is_refused(imap_server, tmp_path):
    # Arrange
    seed(imap_server[2])
    # Act
    call = lambda: run(imap_server, tmp_path, before_uid=None)  # noqa: E731
    # Assert
    with pytest.raises(ArchiveRefused):
        call()


def test_before_uid_narrows_the_bound(imap_server, tmp_path):
    # Arrange
    seed(imap_server[2])
    # Act
    plan = run(imap_server, tmp_path, before_uid=2)
    # Assert
    assert [c.uid for c in plan.eligible] == [1]


def test_apply_writes_a_private_log(imap_server, tmp_path):
    # Arrange
    seed(imap_server[2])
    # Act
    plan = run(imap_server, tmp_path, apply=True)
    # Assert
    assert stat.S_IMODE((tmp_path / "logs" / "archive.jsonl").stat().st_mode) == 0o600


def test_log_records_uid_and_message_id_hash_only(imap_server, tmp_path):
    # Arrange
    seed(imap_server[2])
    # Act
    run(imap_server, tmp_path, apply=True)
    # Assert
    lines = (tmp_path / "logs" / "archive.jsonl").read_text().splitlines()
    moved = [json.loads(line) for line in lines if '"moved"' in line]
    assert [(r["uid"], len(r["message_id_sha256"]), "From" in r) for r in moved] == [
        (1, 64, False),
        (2, 64, False),
    ]


def test_describe_plan_names_the_trash_and_count(imap_server, tmp_path):
    # Arrange
    seed(imap_server[2])
    plan = run(imap_server, tmp_path)
    # Act
    lines = describe_plan(plan)
    # Assert
    assert lines[1].endswith("would move (dry run): 2")


# EOF
