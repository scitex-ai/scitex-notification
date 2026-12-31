"""trash_drafts end to end: real imaplib + guard against a loopback server."""

from __future__ import annotations

import imaplib
import json
import stat
from types import SimpleNamespace

import pytest

from scitex_notification._imap_archiver import check_imap_command
from scitex_notification._imap_drafts import (
    DraftRefused,
    connect_drafts_imap,
    trash_drafts,
)
from tests.scitex_notification._imap_drafts.conftest import (
    PLAIN,
    QUEUED,
    keeper_draft,
)

READ_ONLY = {"CAPABILITY", "LOGIN", "LIST", "EXAMINE", "UID FETCH", "LOGOUT"}
WRITES = {"UID MOVE", "UID COPY", "UID STORE", "UID EXPUNGE", "EXPUNGE", "APPEND"}
SEND_LATER = "Drafts/Send Later"


def _client(host, port):
    return connect_drafts_imap(host, port, "owner@example.org", "pw", tls=False)


def _run(box, tmp_path, mailbox, uids, **options):
    """One trash_drafts call; returns the result or the refusal, and the state."""
    host, port, state = box
    client = _client(host, port)
    result = error = None
    try:
        result = trash_drafts(
            client, mailbox, uids, log_path=tmp_path / "log" / "drafts.jsonl", **options
        )
    except DraftRefused as exc:
        error = str(exc)
    finally:
        client.logout()
    return SimpleNamespace(
        result=result,
        error=error,
        state=state,
        verbs=set(state.verbs()),
        log=tmp_path / "log" / "drafts.jsonl",
    )


@pytest.fixture
def dry(drafts_box, tmp_path):
    return _run(drafts_box, tmp_path, SEND_LATER, [1])


@pytest.fixture
def moved(drafts_box, tmp_path):
    return _run(drafts_box, tmp_path, SEND_LATER, [1], apply=True)


def test_dry_run_reports_the_recipients_subject_and_schedule(dry):
    # Arrange
    (message,) = dry.result["messages"]
    # Act
    shown = (message["uid"], message["to"], message["cc"], message["subject"])
    # Assert
    assert shown == (1, "山口 様 <bob@example.org>, carol@example.org", "", "見積")


def test_dry_run_reports_the_send_later_time(dry):
    # Arrange
    (message,) = dry.result["messages"]
    # Act
    at = message["send_later"]["at"]
    # Assert
    assert at == "2026-12-06T23:30:00+00:00"


def test_dry_run_sends_only_read_commands(dry):
    # Arrange
    allowed = READ_ONLY
    # Act
    verbs = dry.verbs
    # Assert
    assert verbs <= allowed


def test_dry_run_leaves_the_message_where_it_is(dry):
    # Arrange
    state = dry.state
    # Act
    where = (state.uids(SEND_LATER), state.uids("Trash"))
    # Assert
    assert where == ([1], [])


def test_dry_run_is_marked_not_applied(dry):
    # Arrange
    result = dry.result
    # Act
    applied = result["applied"]
    # Assert
    assert applied is False


def test_move_empties_the_source_of_that_uid(moved):
    # Arrange
    state = moved.state
    # Act
    left = state.uids(SEND_LATER)
    # Assert
    assert left == []


def test_move_puts_the_same_bytes_in_trash(moved):
    # Arrange
    state = moved.state
    # Act
    in_trash = [m.raw for m in state.folders["Trash"]]
    # Assert
    assert in_trash == [QUEUED]


def test_move_does_not_flag_the_trashed_message_deleted(moved):
    # Arrange
    (message,) = moved.state.folders["Trash"]
    # Act
    flags = message.flags
    # Assert
    assert flags == {"\\Draft", "\\Seen"}


def test_move_reports_it_verified(moved):
    # Arrange
    (message,) = moved.result["messages"]
    # Act
    report = (
        moved.result["verified"],
        message["absent_from_source"],
        message["trash_uids"],
    )
    # Assert
    assert report == (True, True, [1])


def test_move_uses_uid_move_and_no_other_write(moved):
    # Arrange
    verbs = moved.verbs
    # Act
    writes = verbs & WRITES
    # Assert
    assert writes == {"UID MOVE"}


def test_move_selects_only_the_source_folder(moved):
    # Arrange
    commands = moved.state.commands
    # Act
    selected = [c.split(" ", 2)[2] for c in commands if c.split(" ")[1] == "SELECT"]
    # Assert
    assert selected == ['"Drafts/Send Later"']


def test_move_moves_into_trash_only(moved):
    # Arrange
    commands = moved.state.commands
    # Act
    moves = [c.split(" ", 3)[3] for c in commands if " UID MOVE " in c]
    # Assert
    assert moves == ['1 "Trash"']


def test_move_writes_a_private_log(moved):
    # Arrange
    log = moved.log
    # Act
    mode = stat.S_IMODE(log.stat().st_mode)
    # Assert
    assert mode == 0o600


def test_move_log_records_moving_then_moved(moved):
    # Arrange
    lines = moved.log.read_text().splitlines()
    # Act
    statuses = [json.loads(line)["status"] for line in lines]
    # Assert
    assert statuses == ["moving", "moved"]


def test_move_log_holds_no_address_or_subject(moved):
    # Arrange
    text = moved.log.read_text()
    # Act
    leaked = [word for word in ("bob@example.org", "見積", "queued-1") if word in text]
    # Assert
    assert leaked == []


def test_move_takes_several_uids_of_the_drafts_folder(drafts_box, tmp_path):
    # Arrange
    drafts_box[2].add("Drafts", PLAIN.replace(b"plain-1", b"plain-3"), {"\\Draft"})
    # Act
    run = _run(drafts_box, tmp_path, "Drafts", [1, 3], apply=True)
    # Assert
    assert (run.state.uids("Drafts"), run.state.uids("Trash")) == ([2], [1, 2])


def test_move_of_two_drafts_with_one_message_id_is_verified(drafts_box, tmp_path):
    # Arrange
    drafts_box[2].add("Drafts", PLAIN, {"\\Draft"})
    # Act
    run = _run(drafts_box, tmp_path, "Drafts", [1, 3], apply=True)
    # Assert
    assert run.result["verified"] is True


def test_move_takes_a_draft_whose_recipient_cannot_be_parsed(drafts_box, tmp_path):
    # Arrange
    raw = PLAIN.replace(
        b"To: alice@example.org", b"To: =?utf-8?q?x=0D=0Ay?= <alice@example.org>"
    )
    uid = drafts_box[2].add("Drafts", raw.replace(b"plain-1", b"odd-1"), {"\\Draft"})
    # Act
    run = _run(drafts_box, tmp_path, "Drafts", [uid], apply=True)
    # Assert
    assert run.result["verified"] is True


def test_move_reads_metadata_written_after_the_literal(drafts_box, tmp_path):
    # Arrange
    drafts_box[2].metadata_after_literal = True
    # Act
    run = _run(drafts_box, tmp_path, SEND_LATER, [1], apply=True)
    # Assert
    assert run.result["verified"] is True


@pytest.fixture
def fallback(drafts_box, tmp_path):
    """A server with UIDPLUS but no MOVE; another draft is already \\Deleted."""
    state = drafts_box[2]
    state.capabilities = ("IMAP4rev1", "UIDPLUS", "SPECIAL-USE")
    state.add("Drafts", PLAIN.replace(b"plain-1", b"plain-3"), {"\\Deleted"})
    return _run(drafts_box, tmp_path, "Drafts", [1], apply=True)


def test_fallback_copies_flags_and_expunges_by_uid(fallback):
    # Arrange
    verbs = fallback.verbs
    # Act
    writes = verbs & WRITES
    # Assert
    assert writes == {"UID COPY", "UID STORE", "UID EXPUNGE"}


def test_fallback_expunges_that_uid_only(fallback):
    # Arrange
    commands = fallback.state.commands
    # Act
    expunges = [c.split(" ", 1)[1] for c in commands if "EXPUNGE" in c]
    # Assert
    assert expunges == ["UID EXPUNGE 1"]


def test_fallback_keeps_another_deleted_message_of_the_folder(fallback):
    # Arrange
    state = fallback.state
    # Act
    left = state.uids("Drafts")
    # Assert
    assert left == [2, 3]


def test_fallback_puts_the_message_in_trash(fallback):
    # Arrange
    state = fallback.state
    # Act
    in_trash = [m.raw for m in state.folders["Trash"]]
    # Assert
    assert in_trash == [PLAIN]


@pytest.fixture
def unsupported(drafts_box, tmp_path):
    drafts_box[2].capabilities = ("IMAP4rev1", "SPECIAL-USE")
    return _run(drafts_box, tmp_path, "Drafts", [1], apply=True)


def test_server_without_move_or_uidplus_is_refused(unsupported):
    # Arrange
    error = unsupported.error
    # Act
    named = "neither MOVE nor UIDPLUS" in error
    # Assert
    assert named


def test_server_without_move_or_uidplus_gets_no_write(unsupported):
    # Arrange
    verbs = unsupported.verbs
    # Act
    sent = verbs & (WRITES | {"SELECT"})
    # Assert
    assert sent == set()


@pytest.mark.parametrize(
    "folder", ["INBOX", "Trash", "Sent", "drafts", "Drafts/Other", "Send Later", ""]
)
def test_any_other_source_folder_is_refused(drafts_box, tmp_path, folder):
    # Arrange
    box = drafts_box
    # Act
    run = _run(box, tmp_path, folder, [1], apply=True)
    # Assert
    assert "is not a drafts folder" in run.error


def test_a_refused_folder_is_never_opened(drafts_box, tmp_path):
    # Arrange
    box = drafts_box
    # Act
    run = _run(box, tmp_path, "INBOX", [1], apply=True)
    # Assert
    assert run.verbs & {"SELECT", "EXAMINE"} == set()


def test_the_send_later_folder_can_be_excluded(drafts_box, tmp_path):
    # Arrange
    box = drafts_box
    # Act
    run = _run(box, tmp_path, SEND_LATER, [1], apply=True, send_later_folder="")
    # Assert
    assert "is not a drafts folder" in run.error


@pytest.mark.parametrize("header", ["To", "Cc", "Bcc", "From", "Reply-To", "Sender"])
def test_a_draft_naming_the_keeper_is_refused(drafts_box, tmp_path, header):
    # Arrange
    uid = drafts_box[2].add("Drafts", keeper_draft(header), {"\\Draft"})
    # Act
    run = _run(drafts_box, tmp_path, "Drafts", [uid], apply=True)
    # Assert
    assert "protected address" in run.error


def test_a_keeper_draft_among_others_stops_the_whole_run(drafts_box, tmp_path):
    # Arrange
    box = drafts_box
    # Act
    run = _run(box, tmp_path, "Drafts", [1, 2], apply=True)
    # Assert
    assert (run.state.uids("Drafts"), run.verbs & WRITES) == ([1, 2], set())


def test_a_keeper_draft_is_not_described_in_the_refusal(drafts_box, tmp_path):
    # Arrange
    box = drafts_box
    # Act
    run = _run(box, tmp_path, "Drafts", [2])
    # Assert
    assert "123456" not in run.error and "code" not in run.error


def test_two_trash_folders_are_refused(drafts_box, tmp_path):
    # Arrange
    state = drafts_box[2]
    state.folders["Deleted Items"] = []
    state.attributes["Deleted Items"] = "\\HasNoChildren \\Trash"
    # Act
    run = _run(drafts_box, tmp_path, "Drafts", [1], apply=True)
    # Assert
    assert "several folders are marked \\Trash" in run.error


def test_two_trash_names_without_the_attribute_are_refused(drafts_box, tmp_path):
    # Arrange
    state = drafts_box[2]
    state.folders["Deleted Items"] = []
    state.attributes["Trash"] = "\\HasNoChildren"
    # Act
    run = _run(drafts_box, tmp_path, "Drafts", [1], apply=True)
    # Assert
    assert "no unique Trash folder" in run.error


def test_no_trash_folder_is_refused(drafts_box, tmp_path):
    # Arrange
    del drafts_box[2].folders["Trash"]
    # Act
    run = _run(drafts_box, tmp_path, "Drafts", [1], apply=True)
    # Assert
    assert "no unique Trash folder" in run.error


def test_a_missing_uid_is_refused(drafts_box, tmp_path):
    # Arrange
    box = drafts_box
    # Act
    run = _run(box, tmp_path, "Drafts", [99], apply=True)
    # Assert
    assert run.error == "no message with UID 99 in 'Drafts'"


PHONE = b"Subject: Re: bare\r\nDate: Mon, 28 Dec 2026 02:51:00 +0900\r\n\r\nx\r\n"


@pytest.fixture
def phone(drafts_box, tmp_path):
    """Two versions of one reply, saved by a phone without a Message-ID.

    Trash already holds a message with the same bytes as the first one.
    """
    state = drafts_box[2]
    state.add("Trash", PHONE, set())
    uids = [state.add("Drafts", PHONE, {"\\Draft"})]
    uids.append(state.add("Drafts", PHONE.replace(b":51:", b":52:"), {"\\Draft"}))
    return _run(drafts_box, tmp_path, "Drafts", uids, apply=True)


def test_drafts_without_message_id_are_moved(phone):
    # Arrange
    state = phone.state
    # Act
    where = (state.uids("Drafts"), state.uids("Trash"))
    # Assert
    assert where == ([1, 2], [1, 2, 3])


def test_drafts_without_message_id_are_verified_by_their_new_uid(phone):
    # Arrange
    messages = phone.result["messages"]
    # Act
    seen = [(m["verified"], m["trash_uids"]) for m in messages]
    # Assert
    assert seen == [(True, [2]), (True, [3])]


def test_the_log_of_a_draft_without_message_id_holds_its_header_hash(phone):
    # Arrange
    lines = [json.loads(line) for line in phone.log.read_text().splitlines()]
    # Act
    kinds = {(r["message_id_sha256"], len(r["header_sha256"])) for r in lines}
    # Assert
    assert kinds == {("", 64)}


def test_an_altered_draft_without_message_id_is_not_verified(drafts_box, tmp_path):
    # Arrange
    uid = drafts_box[2].add("Drafts", PHONE, {"\\Draft"})
    drafts_box[2].move_transform = lambda raw: raw.replace(b"bare", b"else")
    # Act
    run = _run(drafts_box, tmp_path, "Drafts", [uid], apply=True)
    # Assert
    assert run.result["verified"] is False


def test_a_draft_without_message_id_changed_meanwhile_is_refused(drafts_box, tmp_path):
    # Arrange
    state = drafts_box[2]
    uid = state.add("Drafts", PHONE, {"\\Draft"})

    def swap(box):
        box.folders["Drafts"][-1].raw = PHONE.replace(b"bare", b"else")

    state.on_select = swap
    # Act
    run = _run(drafts_box, tmp_path, "Drafts", [uid], apply=True)
    # Assert
    assert "changed since it was inspected" in run.error


@pytest.mark.parametrize("uids", [[], [0], [-3], list(range(1, 60))])
def test_unusable_uid_lists_are_refused(drafts_box, tmp_path, uids):
    # Arrange
    box = drafts_box
    # Act
    run = _run(box, tmp_path, "Drafts", uids, apply=True)
    # Assert
    assert run.error is not None and run.verbs <= {"CAPABILITY", "LOGIN", "LOGOUT"}


def test_a_wrong_uidvalidity_is_refused(drafts_box, tmp_path):
    # Arrange
    box = drafts_box
    # Act
    run = _run(box, tmp_path, "Drafts", [1], apply=True, uidvalidity=42)
    # Assert
    assert "UIDVALIDITY of 'Drafts' is 1700000000, not 42" in run.error


@pytest.fixture
def swapped(drafts_box, tmp_path):
    """The message at the UID is another one by the time the folder is selected."""

    def swap(state):
        state.folders["Drafts"][0].raw = PLAIN.replace(b"plain-1", b"other-9")

    drafts_box[2].on_select = swap
    return _run(drafts_box, tmp_path, "Drafts", [1], apply=True)


def test_a_message_changed_since_inspection_is_refused(swapped):
    # Arrange
    error = swapped.error
    # Act
    named = "UID 1 changed since it was inspected" in error
    # Assert
    assert named


def test_a_message_changed_since_inspection_is_not_moved(swapped):
    # Arrange
    state = swapped.state
    # Act
    where = (state.uids("Drafts"), state.uids("Trash"), swapped.verbs & WRITES)
    # Assert
    assert where == ([1, 2], [], set())


def test_a_refused_move_leaves_the_message_in_place(drafts_box, tmp_path):
    # Arrange
    drafts_box[2].refuse_move = True
    # Act
    run = _run(drafts_box, tmp_path, "Drafts", [1], apply=True)
    # Assert
    assert ("UID MOVE failed" in run.error, run.state.uids("Drafts")) == (True, [1, 2])


def test_an_applied_move_needs_a_log_path(drafts_box):
    # Arrange
    client = _client(*drafts_box[:2])
    # Act
    call = lambda: trash_drafts(client, "Drafts", [1], apply=True)  # noqa: E731
    # Assert
    with pytest.raises(DraftRefused, match="needs a log path"):
        call()


def test_an_unguarded_client_is_refused(drafts_box):
    # Arrange
    client = imaplib.IMAP4(*drafts_box[:2])
    # Act
    call = lambda: trash_drafts(client, "Drafts", [1])  # noqa: E731
    # Assert
    with pytest.raises(DraftRefused, match="guarded IMAP client"):
        call()


def test_the_allowance_is_closed_after_the_move(drafts_box, tmp_path):
    # Arrange
    host, port, state = drafts_box
    client = _client(host, port)
    trash_drafts(client, SEND_LATER, [1], apply=True, log_path=tmp_path / "l.jsonl")
    # Act
    call = lambda: client.uid("MOVE", "1", '"Trash"')  # noqa: E731
    # Assert
    with pytest.raises(PermissionError):
        call()


# --- the guard, command by command -------------------------------------------

APPROVED = dict(
    approved_uids={1}, destination="Trash", select_only="Drafts", selected="Drafts"
)


@pytest.mark.parametrize(
    "command",
    [
        ("SELECT", '"Drafts"'),
        ("UID", "MOVE", "1", '"Trash"'),
        ("UID", "COPY", "1", '"Trash"'),
        ("UID", "STORE", "1", "+FLAGS.SILENT", "(\\Deleted)"),
        ("UID", "EXPUNGE", "1"),
    ],
)
def test_guard_allows_the_move_commands_from_the_source(command):
    # Arrange
    options = APPROVED
    # Act
    result = check_imap_command(*command, **options)
    # Assert
    assert result is None


@pytest.mark.parametrize(
    "command",
    [
        ("SELECT", '"INBOX"'),
        ("SELECT", '"Trash"'),
        ("SELECT", '"Drafts/Send Later"'),
        ("UID", "MOVE", "2", '"Trash"'),
        ("UID", "MOVE", "1:*", '"Trash"'),
        ("UID", "MOVE", "1", '"INBOX"'),
        ("UID", "MOVE", "1", '"Sent"'),
        ("UID", "COPY", "1", '"Archive"'),
        ("UID", "STORE", "1", "+FLAGS", "(\\Seen)"),
        ("UID", "STORE", "1", "-FLAGS.SILENT", "(\\Draft)"),
        ("UID", "STORE", "2", "+FLAGS.SILENT", "(\\Deleted)"),
        ("UID", "EXPUNGE", "2"),
        ("UID", "EXPUNGE", "1:*"),
        ("EXPUNGE",),
        ("CLOSE",),
        ("DELETE", '"Drafts"'),
        ("RENAME", '"Drafts"', '"X"'),
        ("CREATE", '"X"'),
        ("STORE", "1", "+FLAGS", "(\\Deleted)"),
        ("COPY", "1", '"Trash"'),
        ("MOVE", "1", '"Trash"'),
        ("APPEND", '"Drafts"', "(\\Draft)"),
        ("APPEND", '"Trash"', "(\\Draft)"),
    ],
)
def test_guard_refuses_everything_else_during_the_move(command):
    # Arrange
    options = APPROVED
    # Act
    call = lambda: check_imap_command(*command, **options)  # noqa: E731
    # Assert
    with pytest.raises(PermissionError):
        call()


@pytest.mark.parametrize("selected", [None, "INBOX", "Trash", "Drafts/Send Later"])
def test_guard_refuses_a_move_when_another_folder_is_selected(selected):
    # Arrange
    options = dict(APPROVED, selected=selected)
    # Act
    call = lambda: check_imap_command(  # noqa: E731
        "UID", "MOVE", "1", '"Trash"', **options
    )
    # Assert
    with pytest.raises(PermissionError, match="outside the approved source folder"):
        call()


def _refused(call) -> bool:
    try:
        call()
    except PermissionError:
        return True
    return False


@pytest.fixture
def approved(drafts_box):
    """A logged-in client allowed to move UID 1 from Drafts to Trash."""
    host, port, state = drafts_box
    client = _client(host, port)
    client.approve_draft_trash([1], "Drafts", "Trash")
    return SimpleNamespace(client=client, state=state)


def test_guarded_client_does_not_put_a_refused_select_on_the_wire(approved):
    # Arrange
    client = approved.client
    # Act
    refused = _refused(lambda: client.select('"INBOX"'))
    # Assert
    assert (refused, "SELECT" in approved.state.verbs()) == (True, False)


def test_guarded_client_refuses_a_move_after_examining_the_source(approved):
    # Arrange
    client = approved.client
    client.select('"Drafts"', readonly=True)
    # Act
    refused = _refused(lambda: client.uid("MOVE", "1", '"Trash"'))
    # Assert
    assert (refused, "UID MOVE" in approved.state.verbs()) == (True, False)


def test_guarded_client_refuses_a_move_after_selecting_then_examining(approved):
    # Arrange
    client = approved.client
    client.select('"Drafts"')
    client.select('"INBOX"', readonly=True)
    # Act
    refused = _refused(lambda: client.uid("MOVE", "1", '"Trash"'))
    # Assert
    assert (refused, "UID MOVE" in approved.state.verbs()) == (True, False)


def test_guarded_client_moves_after_selecting_the_source(approved):
    # Arrange
    client = approved.client
    client.select('"Drafts"')
    # Act
    status, _ = client.uid("MOVE", "1", '"Trash"')
    # Assert
    assert (status, approved.state.uids("Trash")) == ("OK", [1])


# EOF
