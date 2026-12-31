"""set_draft_cc end to end: real imaplib + guard against a loopback server."""

from __future__ import annotations

import datetime as dt
import email
import json
from email.utils import getaddresses
from types import SimpleNamespace

import pytest

from scitex_notification._imap_archiver import check_imap_command
from scitex_notification._imap_drafts import (
    DraftRefused,
    connect_drafts_imap,
    set_draft_cc,
)
from scitex_notification._imap_drafts._splice import (
    field_name,
    header_fields,
    send_later_fields,
    split_message,
)
from tests.scitex_notification._imap_drafts.conftest import (
    PLAIN,
    QUEUED,
    QUEUED_DATE,
    keeper_draft,
)

READ_ONLY = {"CAPABILITY", "LOGIN", "LIST", "EXAMINE", "UID FETCH", "LOGOUT"}
READ_ONLY_APPLIED = READ_ONLY | {"UID SEARCH"}
WRITES = {"UID MOVE", "UID COPY", "UID STORE", "UID EXPUNGE", "EXPUNGE", "APPEND"}
SEND_LATER = "Drafts/Send Later"
OFFICE = "office@example.org"
# 12:00 JST on 6 Dec; QUEUED is sent at 08:30 JST on 7 Dec.
NOW = dt.datetime(2026, 12, 6, 3, 0, tzinfo=dt.timezone.utc)
SEND_AT = dt.datetime(2026, 12, 6, 23, 30, tzinfo=dt.timezone.utc)


def _client(host, port):
    return connect_drafts_imap(host, port, "owner@example.org", "pw", tls=False)


def _run(box, tmp_path, mailbox=SEND_LATER, uid=1, cc=OFFICE, **options):
    """One set_draft_cc call; returns the result or the refusal, and the state."""
    host, port, state = box
    client = _client(host, port)
    options.setdefault("now", NOW)
    result = error = None
    try:
        result = set_draft_cc(
            client,
            mailbox,
            uid,
            cc,
            log_path=tmp_path / "log" / "drafts.jsonl",
            **options,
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


def _others(raw: bytes) -> list[bytes]:
    header, _rest = split_message(raw)
    return [f for f in header_fields(header) if field_name(f) != b"cc"]


def _cc(raw: bytes) -> list[str]:
    values = email.message_from_bytes(raw).get_all("Cc", [])
    return [address for _name, address in getaddresses(values)]


@pytest.fixture
def dry(drafts_box, tmp_path):
    return _run(drafts_box, tmp_path)


@pytest.fixture
def applied(drafts_box, tmp_path):
    """Cc set on the scheduled message; ``copy`` is what the folder now holds."""
    run = _run(drafts_box, tmp_path, apply=True)
    (run.copy,) = run.state.folders[SEND_LATER]
    return run


def test_dry_run_shows_the_cc_before_and_after(dry):
    # Arrange
    result = dry.result
    # Act
    shown = (result["before"]["cc"], result["after"]["cc"])
    # Assert
    assert shown == ("", OFFICE)


def test_dry_run_shows_the_recipient_unchanged(dry):
    # Arrange
    result = dry.result
    # Act
    shown = (result["before"]["to"], result["after"]["to"])
    # Assert
    assert shown == ("山口 様 <bob@example.org>, carol@example.org",) * 2


def test_dry_run_shows_the_schedule_unchanged(dry):
    # Arrange
    result = dry.result
    # Act
    shown = (result["before"]["send_later"]["at"], result["after"]["send_later"])
    # Assert
    assert shown == ("2026-12-06T23:30:00+00:00", result["before"]["send_later"])


def test_dry_run_sends_only_read_commands(dry):
    # Arrange
    allowed = READ_ONLY
    # Act
    verbs = dry.verbs
    # Assert
    assert verbs <= allowed


def test_dry_run_changes_nothing_on_the_server(dry):
    # Arrange
    state = dry.state
    # Act
    stored = ([m.raw for m in state.folders[SEND_LATER]], state.uids("Trash"))
    # Assert
    assert stored == ([QUEUED], [])


def test_apply_reports_the_draft_replaced(applied):
    # Arrange
    result = applied.result
    # Act
    report = (result["replaced"], result["error"], result["new_uid"])
    # Assert
    assert report == (True, None, 2)


def test_apply_leaves_one_message_in_the_folder(applied):
    # Arrange
    state = applied.state
    # Act
    uids = state.uids(SEND_LATER)
    # Assert
    assert uids == [2]


def test_apply_sets_the_cc_address(applied):
    # Arrange
    copy = applied.copy
    # Act
    addresses = _cc(copy.raw)
    # Assert
    assert addresses == [OFFICE]


def test_apply_keeps_the_body_bytes(applied):
    # Arrange
    body = split_message(QUEUED)[1]
    # Act
    stored = split_message(applied.copy.raw)[1]
    # Assert
    assert stored == body


def test_apply_keeps_every_other_header_byte_for_byte(applied):
    # Arrange
    before = _others(QUEUED)
    # Act
    stored = _others(applied.copy.raw)
    # Assert
    assert stored == before


def test_apply_keeps_the_send_later_headers_byte_for_byte(applied):
    # Arrange
    before = send_later_fields(QUEUED)
    # Act
    stored = send_later_fields(applied.copy.raw)
    # Assert
    assert stored == before


def test_apply_differs_from_the_original_by_the_cc_line_only(applied):
    # Arrange
    expected = QUEUED.replace(
        b" carol@example.org\r\n", b" carol@example.org\r\nCc: office@example.org\r\n"
    )
    # Act
    stored = applied.copy.raw
    # Assert
    assert stored == expected


def test_apply_keeps_the_flags(applied):
    # Arrange
    copy = applied.copy
    # Act
    flags = copy.flags
    # Assert
    assert flags == {"\\Draft", "\\Seen"}


def test_apply_keeps_the_internal_date(applied):
    # Arrange
    copy = applied.copy
    # Act
    internaldate = copy.internaldate
    # Assert
    assert internaldate == QUEUED_DATE


def test_apply_moves_the_original_to_trash_unchanged(applied):
    # Arrange
    state = applied.state
    # Act
    in_trash = [m.raw for m in state.folders["Trash"]]
    # Assert
    assert in_trash == [QUEUED]


def test_apply_passes_every_check(applied):
    # Arrange
    checks = applied.result["checks"]
    # Act
    failed = [name for name, value in checks.items() if not value]
    # Assert
    assert (failed, len(checks)) == ([], 6)


def test_apply_writes_one_append_and_one_move(applied):
    # Arrange
    verbs = applied.state.verbs()
    # Act
    writes = sorted(v for v in verbs if v in WRITES)
    # Assert
    assert writes == ["APPEND", "UID MOVE"]


def test_apply_appends_before_it_moves(applied):
    # Arrange
    verbs = applied.state.verbs()
    # Act
    order = verbs.index("APPEND") < verbs.index("UID MOVE")
    # Assert
    assert order


def test_apply_appends_to_the_same_folder(applied):
    # Arrange
    commands = applied.state.commands
    # Act
    (append,) = [c for c in commands if c.split(" ")[1] == "APPEND"]
    # Assert
    assert append.split(" ", 2)[2].startswith('"Drafts/Send Later" (\\Draft \\Seen) ')


def test_apply_sends_nothing_but_reads_one_append_and_one_move(applied):
    # Arrange
    allowed = READ_ONLY_APPLIED | {"SELECT", "APPEND", "UID MOVE"}
    # Act
    verbs = applied.verbs
    # Assert
    assert verbs <= allowed


def test_apply_logs_the_copy_and_the_move(applied):
    # Arrange
    lines = applied.log.read_text().splitlines()
    # Act
    statuses = [json.loads(line)["status"] for line in lines]
    # Assert
    assert statuses == ["copy-verified", "moving", "moved"]


def test_apply_replaces_an_existing_cc(drafts_box, tmp_path):
    # Arrange
    box = drafts_box
    # Act
    run = _run(box, tmp_path, "Drafts", 1, f"{OFFICE}, Bob <b@example.org>", apply=True)
    # Assert
    assert _cc(run.state.folders["Drafts"][-1].raw) == [OFFICE, "b@example.org"]


def test_apply_keeps_keyword_flags(drafts_box, tmp_path):
    # Arrange
    drafts_box[2].folders[SEND_LATER][0].flags.add("$label1")
    # Act
    run = _run(drafts_box, tmp_path, apply=True)
    # Assert
    assert run.state.folders[SEND_LATER][0].flags == {"\\Draft", "\\Seen", "$label1"}


def test_apply_works_on_a_draft_without_the_draft_flag(drafts_box, tmp_path):
    # Arrange
    drafts_box[2].folders[SEND_LATER][0].flags = {"\\Seen"}
    # Act
    run = _run(drafts_box, tmp_path, apply=True)
    # Assert
    assert (run.result["replaced"], run.state.folders[SEND_LATER][0].flags) == (
        True,
        {"\\Seen"},
    )


def test_apply_finds_the_copy_on_a_server_without_uidplus(drafts_box, tmp_path):
    # Arrange
    drafts_box[2].capabilities = ("IMAP4rev1", "MOVE", "SPECIAL-USE")
    # Act
    run = _run(drafts_box, tmp_path, apply=True)
    # Assert
    assert (run.result["replaced"], run.result["new_uid"]) == (True, 2)


def test_apply_reads_metadata_written_after_the_literal(drafts_box, tmp_path):
    # Arrange
    drafts_box[2].metadata_after_literal = True
    # Act
    run = _run(drafts_box, tmp_path, apply=True)
    # Assert
    assert run.result["replaced"] is True


# --- this verb cannot schedule anything --------------------------------------


def test_an_unscheduled_draft_gains_no_send_later_header(drafts_box, tmp_path):
    # Arrange
    box = drafts_box
    # Act
    run = _run(box, tmp_path, "Drafts", 1, OFFICE, apply=True)
    # Assert
    assert send_later_fields(run.state.folders["Drafts"][-1].raw) == []


HOSTILE_CC = [
    "a@example.org\r\nX-Send-Later-At: Mon, 7 Dec 2026 08:30:00 +0900",
    "a@example.org\nX-Send-Later-At: Mon, 7 Dec 2026 08:30:00 +0900",
    "a@example.org\rX-Send-Later-At: Mon, 7 Dec 2026 08:30:00 +0900",
    '"x\r\nX-Send-Later-At: Mon, 7 Dec 2026 08:30:00 +0900" <a@example.org>',
    "X-Send-Later-At: Mon, 7 Dec 2026 08:30:00 +0900 <a@example.org>",
    '"X-Send-Later-At: Mon, 7 Dec 2026 08:30:00 +0900" <a@example.org>',
    "=?utf-8?q?x=0D=0AX-Send-Later-At=3A_now?= <a@example.org>",
    "山口 X-Send-Later-At: now <a@example.org>",
]


@pytest.mark.parametrize("cc", HOSTILE_CC)
def test_no_cc_text_can_give_a_draft_a_send_later_header(drafts_box, tmp_path, cc):
    # Arrange
    box = drafts_box
    # Act
    _run(box, tmp_path, "Drafts", 1, cc, apply=True)
    # Assert
    assert [
        m.uid
        for folder in box[2].folders.values()
        for m in folder
        if m.raw != QUEUED and email.message_from_bytes(m.raw)["X-Send-Later-At"]
    ] == []


@pytest.mark.parametrize("cc", HOSTILE_CC)
def test_no_cc_text_can_change_a_schedule(drafts_box, tmp_path, cc):
    # Arrange
    box = drafts_box
    # Act
    _run(box, tmp_path, SEND_LATER, 1, cc, apply=True)
    # Assert
    assert [send_later_fields(m.raw) for m in box[2].folders[SEND_LATER]] == [
        send_later_fields(QUEUED)
    ]


# --- refusals: nothing is written --------------------------------------------


@pytest.mark.parametrize(
    "cc",
    [
        "",
        "   ",
        "not-an-address",
        "a@nodot",
        "Name Only",
        "ok@example.org, bad",
        "ü@example.org",
        "keeper@scitex.ai",
        "ok@example.org, Keeper <KEEPER@scitex.ai>",
        ["ok@example.org", ""],
    ],
)
def test_an_invalid_or_protected_cc_is_refused_before_connecting(
    drafts_box, tmp_path, cc
):
    # Arrange
    box = drafts_box
    # Act
    run = _run(box, tmp_path, cc=cc, apply=True)
    # Assert
    assert run.error is not None and run.verbs <= {"LOGIN", "LOGOUT", "CAPABILITY"}


@pytest.mark.parametrize("folder", ["INBOX", "Trash", "Sent", "drafts", "Send Later"])
def test_any_other_folder_is_refused(drafts_box, tmp_path, folder):
    # Arrange
    box = drafts_box
    # Act
    run = _run(box, tmp_path, folder, 1, apply=True)
    # Assert
    assert "is not a drafts folder" in run.error and not run.verbs & WRITES


@pytest.mark.parametrize("header", ["To", "Cc", "Bcc", "From", "Reply-To"])
def test_a_draft_naming_the_keeper_is_refused(drafts_box, tmp_path, header):
    # Arrange
    uid = drafts_box[2].add("Drafts", keeper_draft(header), {"\\Draft"})
    # Act
    run = _run(drafts_box, tmp_path, "Drafts", uid, apply=True)
    # Assert
    assert "protected address" in run.error and not run.verbs & WRITES


def test_a_server_without_move_or_uidplus_is_refused_before_append(
    drafts_box, tmp_path
):
    # Arrange
    drafts_box[2].capabilities = ("IMAP4rev1", "SPECIAL-USE")
    # Act
    run = _run(drafts_box, tmp_path, apply=True)
    # Assert
    assert "neither MOVE nor UIDPLUS" in run.error and not run.verbs & WRITES


def test_an_ambiguous_trash_is_refused_before_append(drafts_box, tmp_path):
    # Arrange
    state = drafts_box[2]
    state.folders["Deleted Items"] = []
    state.attributes["Deleted Items"] = "\\HasNoChildren \\Trash"
    # Act
    run = _run(drafts_box, tmp_path, apply=True)
    # Assert
    assert "several folders are marked \\Trash" in run.error and not run.verbs & WRITES


def test_a_missing_uid_is_refused(drafts_box, tmp_path):
    # Arrange
    box = drafts_box
    # Act
    run = _run(box, tmp_path, SEND_LATER, 9, apply=True)
    # Assert
    assert run.error == "no message with UID 9 in 'Drafts/Send Later'"


def test_a_wrong_uidvalidity_is_refused(drafts_box, tmp_path):
    # Arrange
    box = drafts_box
    # Act
    run = _run(box, tmp_path, apply=True, uidvalidity=7)
    # Assert
    assert "UIDVALIDITY" in run.error and not run.verbs & WRITES


def test_a_draft_with_bare_lf_is_refused(drafts_box, tmp_path):
    # Arrange
    uid = drafts_box[2].add(
        "Drafts", PLAIN.replace(b"hello\r\n", b"hel\nlo\r\n"), {"\\Draft"}
    )
    # Act
    run = _run(drafts_box, tmp_path, "Drafts", uid, apply=True)
    # Assert
    assert "bare CR or LF" in run.error and not run.verbs & WRITES


def test_a_draft_flagged_deleted_is_refused(drafts_box, tmp_path):
    # Arrange
    drafts_box[2].folders[SEND_LATER][0].flags.add("\\Deleted")
    # Act
    run = _run(drafts_box, tmp_path, apply=True)
    # Assert
    assert "flagged \\Deleted" in run.error and not run.verbs & WRITES


@pytest.mark.parametrize("minutes", [9, 0, -60])
def test_a_draft_about_to_be_sent_is_refused(drafts_box, tmp_path, minutes):
    # Arrange
    now = SEND_AT - dt.timedelta(minutes=minutes)
    # Act
    run = _run(drafts_box, tmp_path, apply=True, now=now)
    # Assert
    assert "could be sent twice" in run.error and not run.verbs & WRITES


def test_a_draft_sent_later_than_the_margin_is_changed(drafts_box, tmp_path):
    # Arrange
    now = SEND_AT - dt.timedelta(minutes=11)
    # Act
    run = _run(drafts_box, tmp_path, apply=True, now=now)
    # Assert
    assert run.result["replaced"] is True


def test_dry_run_says_when_a_draft_is_about_to_be_sent(drafts_box, tmp_path):
    # Arrange
    now = SEND_AT - dt.timedelta(minutes=5)
    # Act
    run = _run(drafts_box, tmp_path, now=now)
    # Assert
    assert "could be sent twice" in run.result["send_time_note"]


def test_a_draft_with_an_unreadable_send_time_is_refused(drafts_box, tmp_path):
    # Arrange
    message = drafts_box[2].folders[SEND_LATER][0]
    message.raw = QUEUED.replace(b"Mon, 7 Dec 2026 08:30:00 +0900", b"sometime")
    # Act
    run = _run(drafts_box, tmp_path, apply=True)
    # Assert
    assert "cannot be read" in run.error and not run.verbs & WRITES


def test_a_refused_append_leaves_the_original(drafts_box, tmp_path):
    # Arrange
    drafts_box[2].refuse_append = True
    # Act
    run = _run(drafts_box, tmp_path, apply=True)
    # Assert
    assert ("refused APPEND" in run.error, run.state.uids(SEND_LATER)) == (True, [1])


# --- a copy that fails its checks: nothing is removed -------------------------


def _mangle_body(data: bytes) -> bytes:
    return data.replace(b"JVBERi0xLjQKJcfsj6IK", b"JVBERi0xLjQKJcfsj6IL")


def _drop_schedule(data: bytes) -> bytes:
    return data.replace(b"X-Send-Later-At: Mon, 7 Dec 2026 08:30:00 +0900\r\n", b"")


def _move_schedule(data: bytes) -> bytes:
    return data.replace(b"08:30:00 +0900", b"08:31:00 +0900")


def _drop_cc(data: bytes) -> bytes:
    return data.replace(b"Cc: office@example.org\r\n", b"")


@pytest.fixture(params=[_mangle_body, _drop_schedule, _move_schedule, _drop_cc])
def bad_copy(request, drafts_box, tmp_path):
    """The server stores something else than the copy it was sent."""
    drafts_box[2].append_transform = request.param
    return _run(drafts_box, tmp_path, apply=True)


def test_a_bad_copy_is_reported_not_replaced(bad_copy):
    # Arrange
    result = bad_copy.result
    # Act
    report = (result["replaced"], "nothing was removed" in result["error"])
    # Assert
    assert report == (False, True)


def test_a_bad_copy_leaves_the_original_in_place(bad_copy):
    # Arrange
    state = bad_copy.state
    # Act
    stored = (state.folders[SEND_LATER][0].raw, state.uids(SEND_LATER))
    # Assert
    assert stored == (QUEUED, [1, 2])


def test_a_bad_copy_moves_and_removes_nothing(bad_copy):
    # Arrange
    verbs = bad_copy.verbs
    # Act
    writes = verbs & (WRITES | {"SELECT"})
    # Assert
    assert (writes, bad_copy.state.uids("Trash")) == ({"APPEND"}, [])


def test_a_bad_copy_names_both_uids(bad_copy):
    # Arrange
    error = bad_copy.result["error"]
    # Act
    named = "original UID 1" in error and "copy UID 2" in error
    # Assert
    assert named


def test_a_bad_copy_is_logged_unverified(bad_copy):
    # Arrange
    lines = bad_copy.log.read_text().splitlines()
    # Act
    statuses = [json.loads(line)["status"] for line in lines]
    # Assert
    assert statuses == ["copy-unverified"]


@pytest.fixture
def move_refused(drafts_box, tmp_path):
    drafts_box[2].refuse_move = True
    return _run(drafts_box, tmp_path, apply=True)


def test_a_failed_move_after_the_copy_reports_both_copies(move_refused):
    # Arrange
    result = move_refused.result
    # Act
    report = (result["replaced"], "was not moved to Trash" in result["error"])
    # Assert
    assert report == (False, True)


def test_a_failed_move_after_the_copy_keeps_both_messages(move_refused):
    # Arrange
    state = move_refused.state
    # Act
    stored = (state.uids(SEND_LATER), state.uids("Trash"))
    # Assert
    assert stored == ([1, 2], [])


def test_an_original_changed_before_the_move_is_not_moved(drafts_box, tmp_path):
    # Arrange
    def swap(state):
        state.folders[SEND_LATER][0].raw = QUEUED.replace(b"queued-1", b"other-9")

    drafts_box[2].on_select = swap
    # Act
    run = _run(drafts_box, tmp_path, apply=True)
    # Assert
    assert ("changed since it was inspected" in run.result["error"]) and (
        run.state.uids("Trash") == []
    )


# --- the guard: the APPEND of the copy ---------------------------------------

COPY = dict(append_to="Drafts/Send Later", append_flags={"\\Seen", "$label1"})


@pytest.mark.parametrize(
    "flags", ["(\\Seen $label1)", "($label1 \\Seen)", "(\\seen $LABEL1)"]
)
def test_guard_allows_the_copy_with_exactly_the_approved_flags(flags):
    # Arrange
    args = ('"Drafts/Send Later"', flags, '"05-Dec-2026 21:14:03 +0900"')
    # Act
    result = check_imap_command("APPEND", *args, **COPY)
    # Assert
    assert result is None


@pytest.mark.parametrize(
    "args",
    [
        ('"Drafts/Send Later"', "(\\Seen)"),
        ('"Drafts/Send Later"', "(\\Seen $label1 \\Flagged)"),
        ('"Drafts/Send Later"', "(\\Seen $label1 \\Deleted)"),
        ('"Drafts/Send Later"', None),
        ('"Drafts"', "(\\Seen $label1)"),
        ('"INBOX"', "(\\Seen $label1)"),
        ('"Sent"', "(\\Seen $label1)"),
        ('"Trash"', "(\\Seen $label1)"),
    ],
)
def test_guard_refuses_any_other_copy(args):
    # Arrange
    options = COPY
    # Act
    call = lambda: check_imap_command("APPEND", *args, **options)  # noqa: E731
    # Assert
    with pytest.raises(PermissionError):
        call()


@pytest.mark.parametrize("flag", ["\\Deleted", "\\Recent", "\\Junk", "\\*"])
def test_guard_refuses_a_copy_approved_with_a_forbidden_flag(flag):
    # Arrange
    options = dict(append_to="Drafts", append_flags={"\\Draft", flag})
    args = ('"Drafts"', f"(\\Draft {flag})")
    # Act
    call = lambda: check_imap_command("APPEND", *args, **options)  # noqa: E731
    # Assert
    with pytest.raises(PermissionError, match="may not carry"):
        call()


def test_guard_allows_a_copy_without_flags_when_none_are_approved():
    # Arrange
    options = dict(append_to="Drafts", append_flags=set())
    # Act
    result = check_imap_command("APPEND", '"Drafts"', None, **options)
    # Assert
    assert result is None


def test_guarded_client_spends_the_copy_allowance_on_one_append(drafts_box):
    # Arrange
    host, port, state = drafts_box
    client = _client(host, port)
    client.approve_draft_append("Drafts", flags={"\\Draft"})
    client.append('"Drafts"', "(\\Draft)", None, PLAIN)
    # Act
    call = lambda: client.append('"Drafts"', "(\\Draft)", None, PLAIN)  # noqa: E731
    # Assert
    with pytest.raises(PermissionError):
        call()


# EOF
