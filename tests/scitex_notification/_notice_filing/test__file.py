"""End to end against the loopback IMAP server: dry run, UID MOVE, refusals."""

from __future__ import annotations

import dataclasses
import json
import stat

import pytest

from scitex_notification._imap_archiver import GuardedIMAP4
from scitex_notification._notice_filing import (
    FilingConfig,
    FilingRefused,
    describe_filing,
    file_notices,
    list_filing_folders,
)

from .conftest import (
    ARRIVED,
    CONFIG,
    OWNER,
    PARENT,
    SENDER,
    Message,
    connect,
    notice,
    run,
    seed,
)

MUTATING = ("STORE", "COPY", "EXPUNGE", "APPEND", "CREATE", "DELETE", "CLOSE", "RENAME")


def test_dry_run_plans_the_three_notices(imap_server, tmp_path):
    # Arrange
    seed(imap_server[2])
    # Act
    plan = run(imap_server, tmp_path)
    # Assert
    assert [(n.uid, n.folder) for n in plan.to_move] == [
        (1, "office"),
        (2, "affairs"),
        (3, "scitex ecosystem"),
    ]


def test_dry_run_moves_nothing(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed(state)
    # Act
    run(imap_server, tmp_path)
    # Assert
    assert state.uids("INBOX") == [1, 2, 3, 4, 5, 6]


def test_dry_run_never_selects_a_mailbox_for_writing(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed(state)
    # Act
    run(imap_server, tmp_path)
    # Assert
    assert not [line for line in state.commands if " SELECT " in line]


def test_apply_leaves_everything_else_in_inbox(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed(state)
    # Act
    run(imap_server, tmp_path, apply=True)
    # Assert
    assert state.uids("INBOX") == [4, 5, 6]


def test_apply_files_each_notice_in_its_folder(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed(state)
    # Act
    run(imap_server, tmp_path, apply=True)
    # Assert
    assert [len(state.folders[f"{PARENT}/{name}"]) for name in ("office", "affairs")] == [
        1,
        1,
    ]


def test_apply_keeps_the_message_bytes(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed(state)
    # Act
    run(imap_server, tmp_path, apply=True)
    # Assert
    assert state.folders[f"{PARENT}/office"][0].raw == notice(1, "office")


def test_apply_keeps_the_read_state(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed(state)
    # Act
    run(imap_server, tmp_path, apply=True)
    # Assert
    assert state.folders[f"{PARENT}/affairs"][0].flags == {"\\Seen"}


def test_apply_sends_no_mutating_command_but_uid_move(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed(state)
    # Act
    run(imap_server, tmp_path, apply=True)
    # Assert
    assert not [
        line
        for line in state.commands
        if any(f" {verb}" in line.upper() for verb in MUTATING)
    ]


def test_apply_touches_no_folder_outside_the_parent(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed(state)
    # Act
    run(imap_server, tmp_path, apply=True)
    # Assert
    assert (state.folders["Trash"], state.folders["Other"]) == ([], [])


def test_a_second_run_moves_nothing_more(imap_server, tmp_path):
    # Arrange
    seed(imap_server[2])
    run(imap_server, tmp_path, apply=True)
    # Act
    plan = run(imap_server, tmp_path, apply=True)
    # Assert
    assert plan.moved == []


def test_a_strangers_mail_with_the_agent_display_name_is_not_moved(
    imap_server, tmp_path
):
    # Arrange
    state = imap_server[2]
    seed(state)
    state.folders["INBOX"][3] = Message(
        4,
        set(),
        notice(4, "office", sender="stranger@example.org", extra=f"Cc: {SENDER}\r\n"),
        ARRIVED,
    )
    # Act
    plan = run(imap_server, tmp_path, apply=True)
    # Assert
    assert plan.skipped["not-from-the-notice-sender"] == [4]


def test_a_notice_naming_the_keeper_is_never_moved(imap_server, tmp_path):
    # Arrange
    seed(imap_server[2])
    # Act
    plan = run(imap_server, tmp_path, apply=True)
    # Assert
    assert plan.skipped["protected-address"] == [5]


def test_a_notice_to_someone_else_is_not_moved(imap_server, tmp_path):
    # Arrange
    seed(imap_server[2])
    # Act
    plan = run(imap_server, tmp_path, apply=True)
    # Assert
    assert plan.skipped["not-addressed-to-the-mailbox-owner"] == [6]


def test_a_folder_that_does_not_exist_keeps_the_notice_in_inbox(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed(state)
    config = dataclasses.replace(CONFIG, agents={"office": "no such folder"})
    # Act
    run(imap_server, tmp_path, config, apply=True)
    # Assert
    assert 1 in state.uids("INBOX")


def test_a_missing_folder_is_never_created(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed(state)
    config = dataclasses.replace(CONFIG, agents={"office": "no such folder"})
    # Act
    run(imap_server, tmp_path, config, apply=True)
    # Assert
    assert f"{PARENT}/no such folder" not in state.folders


@pytest.mark.parametrize("folder", ["Trash", "Other", "INBOX", PARENT])
def test_a_folder_outside_the_parent_cannot_be_a_destination(
    imap_server, tmp_path, folder
):
    # Arrange
    seed(imap_server[2])
    config = FilingConfig(enabled=True, agents={"office": folder})
    # Act
    plan = run(imap_server, tmp_path, config, apply=True)
    # Assert
    assert plan.moved == []


def test_no_default_folder_keeps_unnamed_agents_in_inbox(imap_server, tmp_path):
    # Arrange
    seed(imap_server[2])
    config = dataclasses.replace(CONFIG, default_folder="")
    # Act
    plan = run(imap_server, tmp_path, config, apply=True)
    # Assert
    assert plan.skipped["kept-in-inbox-by-config"] == [3]


def test_notices_older_than_backlog_days_stay(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed(state)
    state.folders["INBOX"][0].internaldate = "01-Dec-2026 09:00:00 +0000"
    # Act
    plan = run(imap_server, tmp_path, apply=True)
    # Assert
    assert plan.skipped["older-than-backlog-days"] == [1]


def test_backlog_days_zero_files_old_notices_too(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed(state)
    state.folders["INBOX"][0].internaldate = "01-Dec-2026 09:00:00 +0000"
    config = dataclasses.replace(CONFIG, backlog_days=0)
    # Act
    plan = run(imap_server, tmp_path, config, apply=True)
    # Assert
    assert [n.uid for n in plan.moved] == [1, 2, 3]


def test_max_messages_bounds_one_run(imap_server, tmp_path):
    # Arrange
    seed(imap_server[2])
    config = dataclasses.replace(CONFIG, max_messages=2)
    # Act
    plan = run(imap_server, tmp_path, config, apply=True)
    # Assert
    assert plan.skipped["over-max-messages"] == [3]


def test_disabled_config_contacts_no_server(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed(state)
    client = connect(imap_server)
    before = len(state.commands)
    # Act
    file_notices(
        client, FilingConfig(), parent=PARENT, sender=SENDER, owner=OWNER, apply=True
    )
    # Assert
    assert len(state.commands) == before


def test_a_server_without_move_is_refused(imap_server, tmp_path):
    # Arrange
    seed(imap_server[2], capabilities=("IMAP4rev1", "UIDPLUS"))
    # Act
    call = lambda: run(imap_server, tmp_path, apply=True)  # noqa: E731
    # Assert
    with pytest.raises(FilingRefused):
        call()


def test_without_move_nothing_is_copied_or_expunged(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed(state, capabilities=("IMAP4rev1", "UIDPLUS"))
    # Act
    try:
        run(imap_server, tmp_path, apply=True)
    except FilingRefused:
        pass
    # Assert
    assert state.uids("INBOX") == [1, 2, 3, 4, 5, 6]


def test_a_missing_parent_folder_is_refused(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed(state)
    # Act
    call = lambda: run(imap_server, tmp_path, apply=True, parent="Nowhere")  # noqa: E731
    # Assert
    with pytest.raises(FilingRefused):
        call()


def test_an_unguarded_client_is_refused(imap_server, tmp_path):
    # Arrange
    import imaplib

    host, port, state = imap_server
    seed(state)
    client = imaplib.IMAP4(host, port)
    client.login(OWNER, "pw")
    # Act
    call = lambda: file_notices(  # noqa: E731
        client, CONFIG, parent=PARENT, sender=SENDER, owner=OWNER
    )
    # Assert
    with pytest.raises(FilingRefused):
        call()


def test_a_sender_that_is_not_an_address_is_refused(imap_server, tmp_path):
    # Arrange
    seed(imap_server[2])
    # Act
    call = lambda: run(imap_server, tmp_path, sender='x" OR ALL "')  # noqa: E731
    # Assert
    with pytest.raises(FilingRefused):
        call()


def test_a_failed_move_leaves_the_notice_and_reports_it(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed(state)
    client = connect(imap_server)
    folders = list_filing_folders(client, PARENT)
    del state.folders[f"{PARENT}/office"]  # the folder vanishes after LIST
    client.logout()
    # Act
    plan = _run_with_stale_list(imap_server, tmp_path, folders)
    # Assert
    assert (plan.error is not None, 1 in state.uids("INBOX")) == (True, True)


def _run_with_stale_list(server, tmp_path, folders):
    """Apply a plan made from a LIST answer that named a folder now gone."""
    from scitex_notification._imap_archiver._select import parse_fetch_metadata
    from scitex_notification._notice_filing._file import (
        FETCH_ITEMS,
        FilingPlan,
        _apply,
        plan_filing,
    )

    from .conftest import NOW

    client = connect(server)
    client.approve_move((), folders.parent)
    client.select("INBOX")
    _, data = client.uid("FETCH", "1", FETCH_ITEMS)
    plan = FilingPlan(enabled=True, parent=PARENT)
    plan.to_move, plan.skipped = plan_filing(
        parse_fetch_metadata(data), CONFIG, folders, sender=SENDER, owner=OWNER, now=NOW
    )
    try:
        _apply(client, plan, tmp_path / "logs" / "filing.jsonl")
    finally:
        client.revoke_move()
        client.logout()
    return plan


def test_the_log_records_each_moved_uid(imap_server, tmp_path):
    # Arrange
    seed(imap_server[2])
    # Act
    plan = run(imap_server, tmp_path, apply=True)
    # Assert
    rows = [json.loads(line) for line in open(plan.log_path, encoding="utf-8")]
    assert sorted(r["uid"] for r in rows if r["status"] == "moved") == [1, 2, 3]


def test_the_log_holds_no_address_or_subject(imap_server, tmp_path):
    # Arrange
    seed(imap_server[2])
    # Act
    plan = run(imap_server, tmp_path, apply=True)
    # Assert
    text = open(plan.log_path, encoding="utf-8").read()
    assert (OWNER in text, "DONE" in text) == (False, False)


def test_the_log_is_owner_only(imap_server, tmp_path):
    # Arrange
    seed(imap_server[2])
    # Act
    plan = run(imap_server, tmp_path, apply=True)
    # Assert
    import os

    assert stat.S_IMODE(os.stat(plan.log_path).st_mode) == 0o600


def test_describe_shows_agent_and_folder(imap_server, tmp_path):
    # Arrange
    seed(imap_server[2])
    plan = run(imap_server, tmp_path)
    # Act
    lines = describe_filing(plan)
    # Assert
    assert any("office -> office" in line for line in lines)


def test_describe_never_shows_a_subject(imap_server, tmp_path):
    # Arrange
    seed(imap_server[2])
    plan = run(imap_server, tmp_path)
    # Act
    text = "\n".join(describe_filing(plan))
    # Assert
    assert "DONE" not in text


def test_plan_reports_the_message_ids_it_examined(imap_server, tmp_path):
    # Arrange
    import hashlib

    seed(imap_server[2])
    # Act
    plan = run(imap_server, tmp_path)
    # Assert
    assert hashlib.sha256(b"<notice-1@example.org>").hexdigest() in plan.seen


def test_list_filing_folders_opens_no_mailbox(imap_server):
    # Arrange
    state = imap_server[2]
    seed(state)
    client = connect(imap_server)
    # Act
    list_filing_folders(client, PARENT)
    client.logout()
    # Assert
    assert not [
        line for line in state.commands if " EXAMINE " in line or " SELECT " in line
    ]


def test_list_filing_folders_names_only_subfolders(imap_server):
    # Arrange
    seed(imap_server[2])
    client = connect(imap_server)
    # Act
    folders = list_filing_folders(client, PARENT)
    client.logout()
    # Assert
    assert sorted(folders.children) == ["affairs", "office", "scitex ecosystem"]


def test_guard_is_closed_again_after_a_run(imap_server, tmp_path):
    # Arrange
    host, port, state = imap_server
    seed(state)
    client = GuardedIMAP4(host, port)
    client.login(OWNER, "pw")
    file_notices(
        client,
        CONFIG,
        parent=PARENT,
        sender=SENDER,
        owner=OWNER,
        apply=True,
        log_path=tmp_path / "f.jsonl",
    )
    # Act
    call = lambda: client.uid("MOVE", "4", f'"{PARENT}/office"')  # noqa: E731
    # Assert
    with pytest.raises(PermissionError):
        call()


KEEPER_HEADERS = {
    "from-alone": 'From: "SciTeX Agent (office)" <keeper@scitex.ai>\r\nTo: {owner}\r\n',
    "from-second": (
        'From: "SciTeX Agent (office)" <{sender}>, keeper@scitex.ai\r\nTo: {owner}\r\n'
    ),
    "sender": 'From: "SciTeX Agent (office)" <{sender}>\r\nSender: keeper@scitex.ai\r\nTo: {owner}\r\n',
    "reply-to": (
        'From: "SciTeX Agent (office)" <{sender}>\r\nReply-To: Keeper <keeper@scitex.ai>\r\n'
        "To: {owner}\r\n"
    ),
    "to": 'From: "SciTeX Agent (office)" <{sender}>\r\nTo: {owner}, keeper@scitex.ai\r\n',
    "cc": 'From: "SciTeX Agent (office)" <{sender}>\r\nTo: {owner}\r\nCc: keeper@scitex.ai\r\n',
    "bcc": 'From: "SciTeX Agent (office)" <{sender}>\r\nTo: {owner}\r\nBcc: keeper@scitex.ai\r\n',
    "upper-case": 'From: "SciTeX Agent (office)" <{sender}>\r\nTo: {owner}\r\nCc: KEEPER@SciTeX.AI\r\n',
}


def _keeper_mail(headers: str) -> bytes:
    return (
        headers.format(sender=SENDER, owner=OWNER)
        + "Subject: [SciTeX-office] DONE: one-time code inside\r\n"
        "Message-ID: <keeper-7@example.org>\r\n"
        "Date: Sun, 06 Dec 2026 09:00:00 +0000\r\n\r\nbody 7\r\n"
    ).encode()


@pytest.mark.parametrize("headers", KEEPER_HEADERS.values(), ids=KEEPER_HEADERS.keys())
def test_mail_naming_the_keeper_in_any_address_header_stays_in_inbox(
    imap_server, tmp_path, headers
):
    # Arrange
    state = imap_server[2]
    seed(state)
    state.add("INBOX", Message(7, set(), _keeper_mail(headers), ARRIVED))
    # Act
    plan = run(imap_server, tmp_path, apply=True)
    # Assert
    assert (7 in state.uids("INBOX"), 7 in [n.uid for n in plan.moved]) == (True, False)


@pytest.mark.parametrize("headers", KEEPER_HEADERS.values(), ids=KEEPER_HEADERS.keys())
def test_no_move_command_ever_names_a_keeper_message(imap_server, tmp_path, headers):
    # Arrange
    state = imap_server[2]
    seed(state)
    state.add("INBOX", Message(7, set(), _keeper_mail(headers), ARRIVED))
    # Act
    run(imap_server, tmp_path, apply=True)
    # Assert
    moves = [line for line in state.commands if " MOVE " in line.upper()]
    named = [
        uid
        for line in moves
        for uid in line.upper().split(" MOVE ")[1].split()[0].split(",")
    ]
    assert named and "7" not in named


def test_a_keeper_message_is_reported_by_uid_only(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed(state)
    state.add("INBOX", Message(7, set(), _keeper_mail(KEEPER_HEADERS["cc"]), ARRIVED))
    log = tmp_path / "logs" / "filing.jsonl"
    # Act
    plan = run(imap_server, tmp_path, apply=True)
    # Assert
    shown = "\n".join(describe_filing(plan)) + repr(plan) + log.read_text()
    assert (
        "one-time code" in shown,
        "keeper-7" in shown,
        plan.skipped["protected-address"],
    ) == (
        False,
        False,
        [5, 7],
    )


def test_only_header_fields_are_ever_fetched(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed(state)
    # Act
    run(imap_server, tmp_path, apply=True)
    # Assert
    fetches = [line.upper() for line in state.commands if " FETCH " in line.upper()]
    assert fetches and all(
        "BODY.PEEK[HEADER.FIELDS" in line
        and "RFC822" not in line
        and "BODY[" not in line
        for line in fetches
    )


# Both notice subject forms: ``[SciTeX-<agent>]`` and the older ``[SciTeX][<agent>]``.

SUBJECT_FORMS = {
    "new": "[SciTeX-{agent}] DONE: x",
    "old": "[SciTeX][{agent}] DONE: x",
    "reply-new": "Re: [SciTeX-{agent}] DONE: x",
    "reply-old": "Re: [SciTeX][{agent}] DONE: x",
}


def _inbox_with(state, subjects):
    state.capabilities = ("IMAP4rev1", "MOVE", "UIDPLUS", "SPECIAL-USE")
    state.folders = {
        "INBOX": [],
        PARENT: [],
        f"{PARENT}/office": [],
        f"{PARENT}/affairs": [],
        f"{PARENT}/scitex ecosystem": [],
    }
    for uid, (agent, subject) in enumerate(subjects, start=1):
        raw = notice(uid, agent, subject=subject.format(agent=agent))
        state.add("INBOX", Message(uid, set(), raw, ARRIVED))


@pytest.mark.parametrize("form", list(SUBJECT_FORMS))
def test_a_notice_in_either_subject_form_is_filed_by_its_agent(
    imap_server, tmp_path, form
):
    # Arrange
    state = imap_server[2]
    _inbox_with(state, [("office", SUBJECT_FORMS[form]), ("affairs", SUBJECT_FORMS[form])])
    # Act
    run(imap_server, tmp_path, apply=True)
    # Assert
    assert [len(state.folders[f"{PARENT}/{n}"]) for n in ("office", "affairs")] == [1, 1]


def test_old_and_new_form_notices_of_one_agent_share_a_folder(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    _inbox_with(state, [("office", SUBJECT_FORMS["new"]), ("office", SUBJECT_FORMS["old"])])
    # Act
    run(imap_server, tmp_path, apply=True)
    # Assert
    assert (len(state.folders["INBOX"]), len(state.folders[f"{PARENT}/office"])) == (0, 2)


# Notices that were read, a day later: what moves, and what stays in INBOX.

CALM = dataclasses.replace(
    CONFIG,
    agents={},
    default_folder="/",
    backlog_days=0,
    only_seen=True,
    keep_open_questions=True,
)
PLUS = "agent+cc-office@example.org"


def inbox(server, *messages):
    seed(server[2])
    server[2].folders["INBOX"] = []
    for uid, raw, flags in messages:
        server[2].add("INBOX", Message(uid, set(flags), raw, ARRIVED))


def planned(plan):
    return [n.uid for n in plan.to_move]


def test_a_read_notice_goes_into_the_parent_itself(imap_server, tmp_path):
    # Arrange
    inbox(imap_server, (1, notice(1), ("\\Seen",)), (2, notice(2), ()))
    # Act
    run(imap_server, tmp_path, config=CALM, apply=True)
    # Assert
    state = imap_server[2]
    assert (state.uids("INBOX"), len(state.folders[PARENT])) == ([2], 1)


def test_the_plus_address_of_an_agent_is_a_notice_too(imap_server, tmp_path):
    # Arrange
    inbox(imap_server, (1, notice(1, "cc-office", sender=PLUS), ("\\Seen",)))
    # Act
    plan = run(imap_server, tmp_path, config=CALM)
    # Assert
    assert planned(plan) == [1]


@pytest.mark.parametrize(
    "sender",
    ["agent@evil.org", "agentx@example.org", "x+agent@example.org", "a@example.org"],
)
def test_other_addresses_are_never_notices(imap_server, tmp_path, sender):
    # Arrange
    inbox(imap_server, (1, notice(1, "cc-office", sender=sender), ("\\Seen",)))
    # Act
    plan = run(imap_server, tmp_path, config=CALM)
    # Assert
    assert planned(plan) == []


def test_a_new_notice_waits(imap_server, tmp_path):
    # Arrange: arrived one hour before NOW
    inbox(imap_server, (1, notice(1), ("\\Seen",)))
    config = dataclasses.replace(CALM, min_age_hours=20)
    # Act
    plan = run(imap_server, tmp_path, config=config)
    # Assert
    assert plan.skipped == {"too-new": [1]}


@pytest.mark.parametrize(
    ("subject", "flags", "moves"),
    [
        ("NEEDS-YOU: which one?", ("\\Seen",), []),
        ("AWAITING-OPERATOR: a photo", ("\\Seen",), []),
        ("NEEDS-YOU: which one?", ("\\Seen", "\\Answered"), [1]),
        ("DONE: finished", ("\\Seen",), [1]),
        ("DONE: finished", ("\\Seen", "\\Flagged"), []),
    ],
)
def test_open_questions_stay_in_inbox(imap_server, tmp_path, subject, flags, moves):
    # Arrange
    inbox(imap_server, (1, notice(1, subject=subject), flags))
    # Act
    plan = run(imap_server, tmp_path, config=CALM)
    # Assert
    assert planned(plan) == moves


# EOF
