"""End to end against the loopback IMAP server: our notices leave junk for INBOX."""

from __future__ import annotations

import json
import stat

import pytest

from scitex_notification._imap_archiver import GuardedIMAP4
from scitex_notification._notice_filing import (
    FilingRefused,
    describe_rescue,
    find_junk_folder,
    rescue_notices,
    rescue_wanted,
)

from .conftest import ARRIVED, OWNER, PARENT, SENDER, Message, connect, notice, seed

MUTATING = ("STORE", "COPY", "EXPUNGE", "APPEND", "CREATE", "DELETE", "CLOSE", "RENAME")
JUNK = "junk"
SPAM = (
    b"From: Prize Office <win@spam.example>\r\nTo: owner@example.org\r\n"
    b"Subject: You won\r\nMessage-ID: <spam-1@spam.example>\r\n\r\nclick\r\n"
)
FILTERED = notice(24, "kkj").replace(
    b"Subject:", b"X-Spam-Status: Yes, score=7.1\r\nX-Other: private\r\nSubject:"
)


def seed_junk(state, **options):
    """The filing fixture, plus a junk folder.

    junk: UID 1 our kkj notice (unread), 2 our affairs notice (read), 3 real
    spam, 4 a notice naming the keeper, 5 our display name from a stranger's
    address, 6 a notice to someone else, 7 our notice with filter headers.
    """
    seed(state, **options)
    state.folders[JUNK] = []
    state.folders["Archive/junk"] = []
    for uid, raw, flags in (
        (1, notice(21, "kkj"), ()),
        (2, notice(22, "affairs"), ("\\Seen",)),
        (3, SPAM, ()),
        (4, notice(23, "kkj", extra="Cc: keeper@scitex.ai\r\n"), ()),
        (5, notice(25, "kkj", sender="stranger@example.org"), ()),
        (6, notice(26, "kkj", to="someone@example.org"), ()),
        (7, FILTERED, ()),
    ):
        state.add(JUNK, Message(uid, set(flags), raw, ARRIVED))


def rescue(server, tmp_path, **overrides):
    """One rescue run against the loopback server; logs out afterwards."""
    client = connect(server)
    options = dict(
        junk=JUNK,
        sender=SENDER,
        owner=OWNER,
        log_path=tmp_path / "logs" / "filing.jsonl",
    )
    options.update(overrides)
    try:
        return rescue_notices(client, **options)
    finally:
        client.logout()


def refusal(server, tmp_path, **overrides) -> str:
    """The refusal's message, or "" when the run was not refused."""
    try:
        rescue(server, tmp_path, **overrides)
    except FilingRefused as exc:
        return str(exc)
    return ""


def test_dry_run_plans_only_our_own_notices(imap_server, tmp_path):
    # Arrange
    seed_junk(imap_server[2])
    # Act
    plan = rescue(imap_server, tmp_path)
    # Assert
    assert plan.to_move == [1, 2, 7]


def test_dry_run_counts_the_rest(imap_server, tmp_path):
    # Arrange
    seed_junk(imap_server[2])
    # Act
    plan = rescue(imap_server, tmp_path)
    # Assert
    assert (plan.found, plan.other_count, plan.protected) == (7, 3, 1)


def test_dry_run_moves_nothing(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed_junk(state)
    # Act
    rescue(imap_server, tmp_path)
    # Assert
    assert state.uids(JUNK) == [1, 2, 3, 4, 5, 6, 7]


def test_dry_run_never_selects_a_mailbox_for_writing(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed_junk(state)
    # Act
    rescue(imap_server, tmp_path)
    # Assert
    assert not [line for line in state.commands if " SELECT " in line]


def test_our_notices_are_listed_with_date_from_and_subject(imap_server, tmp_path):
    # Arrange
    seed_junk(imap_server[2])
    # Act
    plan = rescue(imap_server, tmp_path)
    # Assert
    assert plan.ours[0].as_dict() == {
        "uid": 1,
        "date": "2026-12-06T09:00:00+00:00",
        "from": f'"SciTeX Agent (kkj)" <{SENDER}>',
        "subject": "[SciTeX][kkj] DONE: item 21",
        "unread": True,
        "ours": True,
    }


def test_other_mail_is_not_listed_by_default(imap_server, tmp_path):
    # Arrange
    seed_junk(imap_server[2])
    # Act
    plan = rescue(imap_server, tmp_path)
    # Assert
    assert plan.others == []


def test_list_all_names_the_other_mail(imap_server, tmp_path):
    # Arrange
    seed_junk(imap_server[2])
    # Act
    plan = rescue(imap_server, tmp_path, list_all=True)
    # Assert
    assert [m.uid for m in plan.others] == [3, 5, 6]


def test_list_all_never_lists_mail_naming_the_keeper(imap_server, tmp_path):
    # Arrange
    seed_junk(imap_server[2])
    # Act
    plan = rescue(imap_server, tmp_path, list_all=True)
    # Assert
    assert 4 not in [m.uid for m in plan.ours + plan.others]


def test_apply_brings_our_notices_to_inbox(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed_junk(state)
    # Act
    rescue(imap_server, tmp_path, apply=True)
    # Assert
    assert len(state.folders["INBOX"]) == 6 + 3


def test_apply_leaves_everything_else_in_junk(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed_junk(state)
    # Act
    rescue(imap_server, tmp_path, apply=True)
    # Assert
    assert state.uids(JUNK) == [3, 4, 5, 6]


def test_apply_with_list_all_still_moves_only_ours(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed_junk(state)
    # Act
    rescue(imap_server, tmp_path, apply=True, list_all=True)
    # Assert
    assert state.uids(JUNK) == [3, 4, 5, 6]


def test_apply_keeps_unread_mail_unread(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed_junk(state)
    # Act
    rescue(imap_server, tmp_path, apply=True)
    # Assert
    assert [m.flags for m in state.folders["INBOX"] if m.raw == notice(21, "kkj")] == [
        set()
    ]


def test_apply_keeps_read_mail_read(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed_junk(state)
    # Act
    rescue(imap_server, tmp_path, apply=True)
    # Assert
    assert [
        m.flags for m in state.folders["INBOX"] if m.raw == notice(22, "affairs")
    ] == [{"\\Seen"}]


def test_apply_sends_no_mutating_command_but_uid_move(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed_junk(state)
    # Act
    rescue(imap_server, tmp_path, apply=True)
    # Assert
    assert not [
        line
        for line in state.commands
        if any(f" {verb}" in line.upper() for verb in MUTATING)
    ]


def test_every_move_goes_to_inbox(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed_junk(state)
    # Act
    rescue(imap_server, tmp_path, apply=True)
    # Assert
    assert {
        line.split(" MOVE ", 1)[1].split(" ", 1)[1]
        for line in state.commands
        if " MOVE " in line
    } == {'"INBOX"'}


def test_only_the_junk_folder_is_opened(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed_junk(state)
    # Act
    rescue(imap_server, tmp_path, apply=True)
    # Assert
    assert {
        line.split(" SELECT ", 1)[1].strip('"')
        for line in state.commands
        if " SELECT " in line
    } == {JUNK}


def test_no_fetch_reads_a_body(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed_junk(state)
    # Act
    rescue(imap_server, tmp_path, apply=True, list_all=True, why=True)
    # Assert
    assert not [
        line
        for line in state.commands
        if " FETCH " in line and ("BODY[" in line or "RFC822" in line)
    ]


def test_no_folder_is_created_or_removed(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed_junk(state)
    before = sorted(state.folders)
    # Act
    rescue(imap_server, tmp_path, apply=True)
    # Assert
    assert sorted(state.folders) == before


def test_a_second_run_moves_nothing_more(imap_server, tmp_path):
    # Arrange
    seed_junk(imap_server[2])
    rescue(imap_server, tmp_path, apply=True)
    # Act
    plan = rescue(imap_server, tmp_path, apply=True)
    # Assert
    assert plan.moved == []


def test_why_reports_the_filter_headers_of_our_notice(imap_server, tmp_path):
    # Arrange
    seed_junk(imap_server[2])
    # Act
    plan = rescue(imap_server, tmp_path, why=True)
    # Assert
    assert [e["filter_headers"] for e in plan.why if e["uid"] == 7] == [
        [{"name": "X-Spam-Status", "value": "Yes, score=7.1"}]
    ]


def test_why_gives_other_headers_by_name_only(imap_server, tmp_path):
    # Arrange
    seed_junk(imap_server[2])
    # Act
    plan = rescue(imap_server, tmp_path, why=True)
    # Assert
    assert "private" not in json.dumps(plan.why)


def test_why_never_fetches_mail_that_is_not_ours(imap_server, tmp_path):
    # Arrange
    seed_junk(imap_server[2])
    # Act
    plan = rescue(imap_server, tmp_path, why=True, list_all=True)
    # Assert
    assert {e["uid"] for e in plan.why} <= {1, 2, 7}


def test_rescue_wanted_sees_a_notice_that_was_in_junk(imap_server, tmp_path):
    # Arrange
    seed_junk(imap_server[2])
    # Act
    plan = rescue(imap_server, tmp_path)
    # Assert
    assert rescue_wanted(plan, "<notice-21@example.org>") is True


def test_rescue_wanted_misses_a_notice_that_was_not_in_junk(imap_server, tmp_path):
    # Arrange
    seed_junk(imap_server[2])
    # Act
    plan = rescue(imap_server, tmp_path)
    # Assert
    assert rescue_wanted(plan, "<absent@example.org>") is False


def test_a_server_without_move_is_refused(imap_server, tmp_path):
    # Arrange
    seed_junk(imap_server[2], capabilities=("IMAP4rev1", "UIDPLUS"))
    # Act
    message = refusal(imap_server, tmp_path, apply=True)
    # Assert
    assert "MOVE" in message


def test_without_move_nothing_is_copied_or_expunged(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed_junk(state, capabilities=("IMAP4rev1", "UIDPLUS"))
    # Act
    refusal(imap_server, tmp_path, apply=True)
    # Assert
    assert (state.uids(JUNK), len(state.folders["INBOX"])) == (
        [1, 2, 3, 4, 5, 6, 7],
        6,
    )


@pytest.mark.parametrize(
    "name", ["", "INBOX", "inbox", "No such folder", PARENT + "/kkj/x", "jun"]
)
def test_a_junk_name_that_matches_no_folder_is_refused(imap_server, tmp_path, name):
    # Arrange
    seed_junk(imap_server[2])
    # Act
    message = refusal(imap_server, tmp_path, junk=name)
    # Assert
    assert "junk folder" in message or "found 0" in message


def test_a_folder_merely_ending_in_the_name_is_not_taken(imap_server):
    # Arrange
    lines = [
        b'(\\HasNoChildren) "/" "junk"',
        b'(\\HasNoChildren) "/" "Archive/junk"',
    ]
    # Act
    found = find_junk_folder(lines, "Junk")
    # Assert
    assert found == "junk"


def test_an_unguarded_client_is_refused(imap_server, tmp_path):
    # Arrange
    import imaplib

    host, port, state = imap_server
    seed_junk(state)
    client = imaplib.IMAP4(host, port)
    client.login(OWNER, "pw")
    # Act
    with pytest.raises(FilingRefused, match="guarded"):
        rescue_notices(client, junk=JUNK, sender=SENDER, owner=OWNER)
    # Assert
    client.logout()


def test_an_applied_rescue_needs_a_log_path(imap_server, tmp_path):
    # Arrange
    seed_junk(imap_server[2])
    # Act
    message = refusal(imap_server, tmp_path, apply=True, log_path=None)
    # Assert
    assert "log path" in message


def test_guard_is_closed_again_after_a_run(imap_server, tmp_path):
    # Arrange
    host, port, state = imap_server
    seed_junk(state)
    client = GuardedIMAP4(host, port)
    client.login(OWNER, "pw")
    # Act
    rescue_notices(
        client,
        junk=JUNK,
        sender=SENDER,
        owner=OWNER,
        apply=True,
        log_path=tmp_path / "logs" / "f.jsonl",
    )
    approved = client.archive_approved
    client.logout()
    # Assert
    assert approved is False


def test_the_log_records_each_moved_uid(imap_server, tmp_path):
    # Arrange
    seed_junk(imap_server[2])
    # Act
    rescue(imap_server, tmp_path, apply=True)
    # Assert
    records = [
        json.loads(line)
        for line in (tmp_path / "logs" / "filing.jsonl").read_text().splitlines()
    ]
    assert sorted(
        (r["action"], r["mailbox"], r["uid"], r["folder"])
        for r in records
        if r["status"] == "moved"
    ) == [("rescue-notice", JUNK, uid, "INBOX") for uid in (1, 2, 7)]


def test_the_log_holds_no_address_or_subject(imap_server, tmp_path):
    # Arrange
    seed_junk(imap_server[2])
    # Act
    rescue(imap_server, tmp_path, apply=True, list_all=True)
    # Assert
    text = (tmp_path / "logs" / "filing.jsonl").read_text()
    assert "@" not in text and "DONE" not in text


def test_the_log_is_owner_only(imap_server, tmp_path):
    # Arrange
    seed_junk(imap_server[2])
    # Act
    rescue(imap_server, tmp_path, apply=True)
    # Assert
    mode = stat.S_IMODE((tmp_path / "logs" / "filing.jsonl").stat().st_mode)
    assert mode == 0o600


def test_describe_summarises_the_run(imap_server, tmp_path):
    # Arrange
    seed_junk(imap_server[2])
    # Act
    lines = describe_rescue(rescue(imap_server, tmp_path))
    # Assert
    assert lines[1] == (
        "found: 7 | ours: 3 | others: 3 | protected address: 1 "
        "| would move (dry run): 3"
    )


# EOF
