"""put_draft / list_drafts end to end: real imaplib + guard against a loopback server."""

from __future__ import annotations

import email
import imaplib
import json
import os
import stat
from types import SimpleNamespace

import pytest

from scitex_notification._imap_archiver import check_imap_command
from scitex_notification._imap_drafts import (
    DRAFT_ID_HEADER,
    DraftRefused,
    build_draft,
    connect_drafts_imap,
    list_drafts,
    put_draft,
    scan_drafts,
    show_draft,
)

READ_AND_APPEND = {
    "CAPABILITY",
    "LOGIN",
    "LIST",
    "EXAMINE",
    "UID SEARCH",
    "APPEND",
    "LOGOUT",
}


def _draft(draft_id="d-1", **kw):
    args = dict(
        from_addr="owner@example.org",
        to="Alice <alice@example.org>",
        subject="Re: hello",
        body="Thank you.\n",
        draft_id=draft_id,
    )
    args.update(kw)
    return build_draft(**args)


def _client(host, port):
    return connect_drafts_imap(host, port, "owner@example.org", "pw", tls=False)


@pytest.fixture
def placed_one(mailbox, tmp_path):
    """One draft placed through the real client; returns what a test needs."""
    host, port, state = mailbox
    log = tmp_path / "private" / "drafts.jsonl"
    draft = _draft()
    client = _client(host, port)
    placed = put_draft(client, draft, log_path=log)
    client.logout()
    (message,) = state.folders["Drafts"]
    return SimpleNamespace(
        state=state,
        log=log,
        draft=draft,
        placed=placed,
        message=message,
        parsed=email.message_from_bytes(message.raw),
    )


def test_put_draft_sets_the_draft_flag(placed_one):
    # Arrange
    message = placed_one.message
    # Act
    flags = message.flags
    # Assert
    assert "\\Draft" in flags


def test_put_draft_reports_the_appended_uid(placed_one):
    # Arrange
    message = placed_one.message
    # Act
    uid = placed_one.placed.uid
    # Assert
    assert uid == message.uid


def test_put_draft_finds_drafts_by_special_use(placed_one):
    # Arrange
    placed = placed_one.placed
    # Act
    how = (placed.mailbox, placed.how, placed.uidvalidity)
    # Assert
    assert how == ("Drafts", "special-use", 1700000000)


def test_put_draft_writes_the_draft_id_header(placed_one):
    # Arrange
    parsed = placed_one.parsed
    # Act
    value = parsed[DRAFT_ID_HEADER]
    # Assert
    assert value == "d-1"


def test_put_draft_keeps_the_recipient(placed_one):
    # Arrange
    parsed = placed_one.parsed
    # Act
    value = parsed["To"]
    # Assert
    assert value == "Alice <alice@example.org>"


def test_put_draft_leaves_other_folders_untouched(placed_one):
    # Arrange
    state = placed_one.state
    # Act
    others = (state.folders["INBOX"][0].flags, state.folders["Trash"])
    # Assert
    assert others == ({"\\Seen"}, [])


def test_put_draft_sends_only_reads_and_append(placed_one):
    # Arrange
    state = placed_one.state
    # Act
    verbs = set(state.verbs())
    # Assert
    assert verbs <= READ_AND_APPEND


def test_put_draft_sends_exactly_one_append(placed_one):
    # Arrange
    state = placed_one.state
    # Act
    count = state.verbs().count("APPEND")
    # Assert
    assert count == 1


def test_put_draft_logs_one_record_with_the_uid(placed_one):
    # Arrange
    lines = placed_one.log.read_text().splitlines()
    # Act
    records = [(r["action"], r["uid"]) for r in map(json.loads, lines)]
    # Assert
    assert records == [("append", placed_one.placed.uid)]


def test_put_draft_logs_a_message_id_hash_not_the_id(placed_one):
    # Arrange
    text = placed_one.log.read_text()
    # Act
    leaked = [
        s for s in (placed_one.draft.message_id, "alice@example.org") if s in text
    ]
    # Assert
    assert leaked == []


def test_put_draft_log_is_private(placed_one):
    # Arrange
    log = placed_one.log
    # Act
    modes = (
        stat.S_IMODE(os.stat(log).st_mode),
        stat.S_IMODE(os.stat(log.parent).st_mode),
    )
    # Assert
    assert modes == (0o600, 0o700)


def test_put_draft_refuses_a_duplicate_draft_id(mailbox, tmp_path):
    # Arrange
    host, port, state = mailbox
    client = _client(host, port)
    put_draft(client, _draft("same"), log_path=tmp_path / "log.jsonl")
    # Act
    call = lambda: put_draft(client, _draft("same"), log_path=tmp_path / "log.jsonl")  # noqa: E731
    # Assert
    with pytest.raises(DraftRefused, match="already in Drafts"):
        call()


def test_put_draft_duplicate_sends_no_second_append(mailbox, tmp_path):
    # Arrange
    host, port, state = mailbox
    client = _client(host, port)
    put_draft(client, _draft("same"), log_path=tmp_path / "log.jsonl")
    # Act
    try:
        put_draft(client, _draft("same"), log_path=tmp_path / "log.jsonl")
    except DraftRefused:
        pass
    # Assert
    assert state.verbs().count("APPEND") == 1


def test_put_draft_without_uidplus_finds_uid_by_draft_id(mailbox, tmp_path):
    # Arrange
    host, port, state = mailbox
    state.capabilities = ("IMAP4rev1", "SPECIAL-USE")
    client = _client(host, port)
    # Act
    placed = put_draft(client, _draft("no-plus"), log_path=tmp_path / "log.jsonl")
    # Assert
    assert placed.uid == state.folders["Drafts"][0].uid


def test_put_draft_falls_back_to_a_unique_drafts_name(imap_server, tmp_path):
    # Arrange
    host, port, state = imap_server
    state.folders.update({"INBOX": [], "Drafts": [], "Sent": [], "Trash": []})
    client = _client(host, port)
    # Act
    placed = put_draft(client, _draft(), log_path=tmp_path / "log.jsonl")
    # Assert
    assert placed.how == "name"


def test_put_draft_refuses_when_there_is_no_drafts_folder(imap_server, tmp_path):
    # Arrange
    host, port, state = imap_server
    state.folders.update({"INBOX": [], "Archive": []})
    client = _client(host, port)
    # Act
    call = lambda: put_draft(client, _draft(), log_path=tmp_path / "log.jsonl")  # noqa: E731
    # Assert
    with pytest.raises(DraftRefused, match="no unique Drafts folder"):
        call()


def test_put_draft_never_creates_a_folder(imap_server, tmp_path):
    # Arrange
    host, port, state = imap_server
    state.folders.update({"INBOX": [], "Archive": []})
    client = _client(host, port)
    # Act
    try:
        put_draft(client, _draft(), log_path=tmp_path / "log.jsonl")
    except DraftRefused:
        pass
    # Assert
    assert not {"APPEND", "CREATE"} & set(state.verbs())


def test_put_draft_reports_a_server_refusal(mailbox, tmp_path):
    # Arrange
    host, port, state = mailbox
    state.refuse_append = True
    client = _client(host, port)
    # Act
    call = lambda: put_draft(client, _draft(), log_path=tmp_path / "log.jsonl")  # noqa: E731
    # Assert
    with pytest.raises(DraftRefused, match="refused APPEND"):
        call()


def test_put_draft_logs_nothing_when_the_server_refuses(mailbox, tmp_path):
    # Arrange
    host, port, state = mailbox
    state.refuse_append = True
    client = _client(host, port)
    # Act
    try:
        put_draft(client, _draft(), log_path=tmp_path / "log.jsonl")
    except DraftRefused:
        pass
    # Assert
    assert (tmp_path / "log.jsonl").read_text() == ""


def test_put_draft_refuses_a_symlinked_log_before_appending(mailbox, tmp_path):
    # Arrange
    host, port, state = mailbox
    (tmp_path / "elsewhere.jsonl").write_text("")
    link = tmp_path / "log.jsonl"
    link.symlink_to(tmp_path / "elsewhere.jsonl")
    client = _client(host, port)
    # Act
    try:
        put_draft(client, _draft(), log_path=link)
    except DraftRefused:
        pass
    # Assert
    assert "APPEND" not in state.verbs()


def test_put_draft_refuses_an_unguarded_client(mailbox, tmp_path):
    # Arrange
    host, port, state = mailbox
    client = imaplib.IMAP4(host, port)
    # Act
    call = lambda: put_draft(client, _draft(), log_path=tmp_path / "log.jsonl")  # noqa: E731
    # Assert
    with pytest.raises(DraftRefused, match="guarded"):
        call()


@pytest.fixture
def listed(mailbox, tmp_path):
    host, port, state = mailbox
    state.add(
        "Drafts", b"From: o@example.org\r\nSubject: manual\r\n\r\nx\r\n", {"\\Draft"}
    )
    client = _client(host, port)
    put_draft(client, _draft("a"), log_path=tmp_path / "log.jsonl")
    second = _draft("b", to="bob@example.org", subject="Second")
    put_draft(client, second, log_path=tmp_path / "log.jsonl")
    before = len(state.commands)
    drafts = list_drafts(client)
    client.logout()
    return SimpleNamespace(drafts=drafts, commands=state.commands[before:], state=state)


def test_list_drafts_leaves_out_an_unscheduled_manual_draft(listed):
    # Arrange
    drafts = listed.drafts
    # Act
    ids = [(d["draft_id"], d["subject"]) for d in drafts]
    # Assert
    assert ids == [("a", "Re: hello"), ("b", "Second")]


SCHEDULED = (
    b"From: o@example.org\r\nTo: bob@example.org\r\nSubject: queued\r\n"
    b"X-Send-Later-Uuid: 5a4b3c2d-0000-4000-8000-000000000001\r\n"
    b"X-Send-Later-At: Mon, 7 Dec 2026 08:30:00 +0900\r\n"
    b"X-Send-Later-Recur: daily / 3\r\n\r\nx\r\n"
)


@pytest.fixture
def listed_with_scheduled(mailbox, tmp_path):
    """Drafts: one manual, one scheduled by Send Later, one placed by this tool."""
    host, port, state = mailbox
    state.add(
        "Drafts", b"From: o@example.org\r\nSubject: manual\r\n\r\nx\r\n", {"\\Draft"}
    )
    state.add("Drafts", SCHEDULED, {"\\Draft", "\\Seen"})
    client = _client(host, port)
    put_draft(client, _draft("a"), log_path=tmp_path / "log.jsonl")
    before = len(state.commands)
    drafts = list_drafts(client)
    client.logout()
    return SimpleNamespace(drafts=drafts, commands=state.commands[before:], state=state)


def test_list_drafts_includes_a_draft_scheduled_with_send_later(listed_with_scheduled):
    # Arrange
    drafts = listed_with_scheduled.drafts
    # Act
    subjects = [d["subject"] for d in drafts]
    # Assert
    assert subjects == ["queued", "Re: hello"]


def test_list_drafts_reports_the_send_later_schedule(listed_with_scheduled):
    # Arrange
    queued = listed_with_scheduled.drafts[0]
    # Act
    schedule = queued["send_later"]
    # Assert
    assert schedule == {
        "at": "2026-12-06T23:30:00+00:00",
        "recur": "daily / 3",
        "raw": "Mon, 7 Dec 2026 08:30:00 +0900",
    }


def test_list_drafts_marks_an_unscheduled_draft_with_none(listed_with_scheduled):
    # Arrange
    placed = listed_with_scheduled.drafts[1]
    # Act
    schedule = placed["send_later"]
    # Assert
    assert schedule is None


def test_list_drafts_with_scheduled_drafts_sends_only_read_commands(
    listed_with_scheduled,
):
    # Arrange
    verbs = {
        " ".join(c.split(" ")[1:3]).upper() for c in listed_with_scheduled.commands
    }
    # Act
    first_words = {v if v.startswith("UID ") else v.split(" ")[0] for v in verbs}
    # Assert
    assert first_words <= {"LIST", "EXAMINE", "UID SEARCH", "UID FETCH", "LOGOUT"}


@pytest.fixture
def subfolder(mailbox, tmp_path):
    """Send Later keeps its scheduled message in the subfolder of Drafts."""
    host, port, state = mailbox
    state.folders["Drafts/Send Later"] = []
    state.add("Drafts/Send Later", SCHEDULED, {"\\Draft", "\\Seen"})
    client = _client(host, port)
    put_draft(client, _draft("a"), log_path=tmp_path / "log.jsonl")
    return SimpleNamespace(client=client, state=state)


def test_list_drafts_reads_the_send_later_subfolder(subfolder):
    # Arrange
    client = subfolder.client
    # Act
    found = [(d["mailbox"], d["subject"]) for d in list_drafts(client)]
    # Assert
    assert found == [("Drafts", "Re: hello"), ("Drafts/Send Later", "queued")]


def test_scan_drafts_names_the_folders_it_examined(subfolder):
    # Arrange
    client = subfolder.client
    # Act
    scan = scan_drafts(client)
    # Assert
    assert scan["mailboxes"] == ["Drafts", "Drafts/Send Later"]


def test_scan_drafts_reads_the_subfolder_read_only(subfolder):
    # Arrange
    before = len(subfolder.state.commands)
    # Act
    scan_drafts(subfolder.client)
    # Assert
    assert set(subfolder.state.verbs()[before:]) == {
        "LIST",
        "LSUB",
        "EXAMINE",
        "UID SEARCH",
        "UID FETCH",
    }


def test_scan_drafts_finds_the_subfolder_under_another_delimiter(mailbox):
    # Arrange
    host, port, state = mailbox
    state.delimiter = "."
    state.folders["Drafts.Send Later"] = []
    state.add("Drafts.Send Later", SCHEDULED, {"\\Draft"})
    # Act
    scan = scan_drafts(_client(host, port))
    # Assert
    assert scan["send_later_mailbox"] == "Drafts.Send Later"


def test_scan_drafts_reads_a_subfolder_of_another_name(mailbox):
    # Arrange
    host, port, state = mailbox
    state.folders["Drafts/Queue"] = []
    state.add("Drafts/Queue", SCHEDULED, {"\\Draft"})
    # Act
    scan = scan_drafts(_client(host, port), "Queue")
    # Assert
    assert [d["mailbox"] for d in scan["drafts"]] == ["Drafts/Queue"]


def test_scan_drafts_says_when_the_server_has_no_subfolder(mailbox):
    # Arrange
    host, port, state = mailbox
    # Act
    scan = scan_drafts(_client(host, port))
    # Assert
    assert (scan["mailboxes"], scan["send_later_mailbox"]) == (["Drafts"], None)


def test_scan_drafts_refuses_a_subfolder_it_cannot_open(subfolder):
    # Arrange
    subfolder.state.refuse_examine.add("Drafts/Send Later")
    # Act
    call = lambda: scan_drafts(subfolder.client)  # noqa: E731
    # Assert
    with pytest.raises(DraftRefused, match="Drafts/Send Later"):
        call()


def test_scan_drafts_reports_a_subscribed_subfolder(subfolder):
    # Arrange
    client = subfolder.client
    # Act
    scan = scan_drafts(client)
    # Assert
    assert scan["send_later_subscribed"] is True


def test_scan_drafts_reports_an_unsubscribed_subfolder(subfolder):
    # Arrange
    subfolder.state.unsubscribed.add("Drafts/Send Later")
    # Act
    scan = scan_drafts(subfolder.client)
    # Assert
    assert scan["send_later_subscribed"] is False


def test_scan_drafts_counts_the_messages_of_the_subfolder(subfolder):
    # Arrange
    subfolder.state.add("Drafts/Send Later", b"Subject: stray\r\n\r\nx\r\n")
    # Act
    scan = scan_drafts(subfolder.client)
    # Assert
    assert scan["send_later_messages"] == 2


def test_scan_drafts_names_a_folder_of_that_name_elsewhere(mailbox):
    # Arrange
    host, port, state = mailbox
    state.folders["INBOX/send later"] = []
    # Act
    scan = scan_drafts(_client(host, port))
    # Assert
    assert (scan["send_later_mailbox"], scan["send_later_elsewhere"]) == (
        None,
        ["INBOX/send later"],
    )


def test_scan_drafts_skips_the_subfolder_when_asked(subfolder):
    # Arrange
    client = subfolder.client
    # Act
    scan = scan_drafts(client, "")
    # Assert
    assert scan["mailboxes"] == ["Drafts"]


def test_list_drafts_sends_only_read_commands(listed):
    # Arrange
    verbs = {" ".join(c.split(" ")[1:3]).upper() for c in listed.commands}
    # Act
    first_words = {v if v.startswith("UID ") else v.split(" ")[0] for v in verbs}
    # Assert
    assert first_words <= {"LIST", "EXAMINE", "UID SEARCH", "UID FETCH", "LOGOUT"}


def test_list_drafts_fetches_with_body_peek(listed):
    # Arrange
    fetches = [c for c in listed.commands if " UID FETCH " in c.upper()]
    # Act
    peeks = [c for c in fetches if "BODY.PEEK[" in c]
    # Assert
    assert fetches and peeks == fetches


def test_plain_imap_is_refused_to_a_non_loopback_host():
    # Arrange
    host = "imap.example.org"
    # Act
    call = lambda: connect_drafts_imap(host, 143, "u", "p", tls=False)  # noqa: E731
    # Assert
    with pytest.raises(DraftRefused, match="loopback"):
        call()


# --- The guard's draft allowance: one APPEND into Drafts with \\Draft, nothing else.
# Every case runs the real imaplib client against the loopback server, so
# "refused" means the command never reached the wire.

RAW = b"From: o@example.org\r\nSubject: x\r\n\r\nbody\r\n"

# (label, call, verb the server would have seen)
WRITE_OPS = [
    ("store", lambda c: c.store("1", "+FLAGS", "(\\Deleted)"), "STORE"),
    ("copy", lambda c: c.copy("1", '"Trash"'), "COPY"),
    ("move", lambda c: c._simple_command("MOVE", "1", '"Trash"'), "MOVE"),
    ("expunge", lambda c: c.expunge(), "EXPUNGE"),
    ("select", lambda c: c.select('"INBOX"'), "SELECT"),
    ("close", lambda c: c.close(), "CLOSE"),
    ("create", lambda c: c.create('"New"'), "CREATE"),
    ("delete", lambda c: c.delete('"Drafts"'), "DELETE"),
    ("rename", lambda c: c.rename('"Drafts"', '"Old"'), "RENAME"),
    ("subscribe", lambda c: c.subscribe('"Drafts"'), "SUBSCRIBE"),
    ("uid-store", lambda c: c.uid("STORE", "1", "+FLAGS", "(\\Deleted)"), "UID STORE"),
    ("uid-copy", lambda c: c.uid("COPY", "1", '"Trash"'), "UID COPY"),
    ("uid-move", lambda c: c.uid("MOVE", "1", '"Trash"'), "UID MOVE"),
    ("uid-expunge", lambda c: c.uid("EXPUNGE", "1"), "UID EXPUNGE"),
    ("fetch-seen", lambda c: c.uid("FETCH", "1", "(BODY[])"), "UID FETCH"),
    (
        "append-inbox",
        lambda c: c.append('"INBOX"', "(\\Draft)", None, RAW),
        "APPEND",
    ),
    (
        "append-trash",
        lambda c: c.append('"Trash"', "(\\Draft)", None, RAW),
        "APPEND",
    ),
    (
        "append-no-draft-flag",
        lambda c: c.append('"Drafts"', "(\\Seen)", None, RAW),
        "APPEND",
    ),
    (
        "append-extra-flag",
        lambda c: c.append('"Drafts"', "(\\Draft \\Deleted)", None, RAW),
        "APPEND",
    ),
    ("append-no-flags", lambda c: c.append('"Drafts"', None, None, RAW), "APPEND"),
]


@pytest.fixture
def approved(mailbox):
    """A logged-in guarded client with the draft allowance open for Drafts."""
    host, port, state = mailbox
    client = connect_drafts_imap(host, port, "owner@example.org", "pw", tls=False)
    client.select('"Drafts"', readonly=True)
    client.approve_draft_append("Drafts")
    yield client, state
    client.revoke_draft_append()
    client.logout()


@pytest.mark.parametrize("label,call,verb", WRITE_OPS, ids=[w[0] for w in WRITE_OPS])
def test_write_ops_are_refused_while_a_draft_append_is_approved(
    approved, label, call, verb
):
    # Arrange
    client, _state = approved
    # Act
    attempt = lambda: call(client)  # noqa: E731
    # Assert
    with pytest.raises(PermissionError):
        attempt()


@pytest.mark.parametrize("label,call,verb", WRITE_OPS, ids=[w[0] for w in WRITE_OPS])
def test_refused_write_ops_never_reach_the_server(approved, label, call, verb):
    # Arrange
    client, state = approved
    # Act
    try:
        call(client)
    except PermissionError:
        pass
    # Assert
    assert verb not in state.verbs()


@pytest.mark.parametrize("label,call,verb", WRITE_OPS, ids=[w[0] for w in WRITE_OPS])
def test_write_ops_are_refused_without_approval(mailbox, label, call, verb):
    # Arrange
    host, port, state = mailbox
    client = connect_drafts_imap(host, port, "owner@example.org", "pw", tls=False)
    client.select('"Drafts"', readonly=True)
    # Act
    attempt = lambda: call(client)  # noqa: E731
    # Assert
    with pytest.raises(PermissionError):
        attempt()


def test_append_to_drafts_is_refused_without_approval(mailbox):
    # Arrange
    host, port, state = mailbox
    client = connect_drafts_imap(host, port, "owner@example.org", "pw", tls=False)
    # Act
    attempt = lambda: client.append('"Drafts"', "(\\Draft)", None, RAW)  # noqa: E731
    # Assert
    with pytest.raises(PermissionError):
        attempt()


def test_approved_append_into_drafts_reaches_the_server(approved):
    # Arrange
    client, state = approved
    # Act
    status, _ = client.append('"Drafts"', "(\\Draft \\Seen)", None, RAW)
    # Assert
    assert (status, len(state.folders["Drafts"])) == ("OK", 1)


def test_approval_allows_only_one_append(approved):
    # Arrange
    client, state = approved
    client.append('"Drafts"', "(\\Draft)", None, RAW)
    # Act
    attempt = lambda: client.append('"Drafts"', "(\\Draft)", None, RAW)  # noqa: E731
    # Assert
    with pytest.raises(PermissionError):
        attempt()


def test_a_refused_append_spends_the_approval(approved):
    # Arrange
    client, state = approved
    try:
        client.append('"INBOX"', "(\\Draft)", None, RAW)
    except PermissionError:
        pass
    # Act
    attempt = lambda: client.append('"Drafts"', "(\\Draft)", None, RAW)  # noqa: E731
    # Assert
    with pytest.raises(PermissionError):
        attempt()


def test_a_refused_append_leaves_no_pending_literal(approved):
    # Arrange
    client, state = approved
    try:
        client.append('"INBOX"', "(\\Draft)", None, RAW)
    except PermissionError:
        pass
    # Act
    status, _ = client.noop()
    # Assert
    assert (status, any("{" in c for c in state.commands)) == ("OK", False)


def test_archive_approval_does_not_open_append():
    # Arrange
    args = ('"Trash"', "(\\Draft)", None)
    # Act
    attempt = lambda: check_imap_command(  # noqa: E731
        "APPEND", *args, approved_uids={1}, destination="Trash"
    )
    # Assert
    with pytest.raises(PermissionError):
        attempt()


def test_draft_approval_does_not_open_archive_commands():
    # Arrange
    args = ("MOVE", "1", '"Drafts"')
    # Act
    attempt = lambda: check_imap_command("UID", *args, append_to="Drafts")  # noqa: E731
    # Assert
    with pytest.raises(PermissionError):
        attempt()


def test_check_accepts_quoted_mailbox_bytes():
    # Arrange
    args = (b'"Drafts"', b"(\\Draft \\Seen)", None)
    # Act
    result = check_imap_command("APPEND", *args, append_to="Drafts")
    # Assert
    assert result is None


@pytest.fixture
def shown(subfolder):
    """What show_draft returns for the scheduled message, and what it sent."""
    before = len(subfolder.state.commands)
    result = show_draft(subfolder.client, "Drafts/Send Later", 1)
    return SimpleNamespace(
        result=result,
        commands=subfolder.state.commands[before:],
        verbs=subfolder.state.verbs()[before:],
        state=subfolder.state,
    )


def test_show_draft_returns_the_text_body(shown):
    # Arrange
    result = shown.result
    # Act
    text = result["text"]
    # Assert
    assert text == "x\n"


def test_show_draft_returns_the_schedule(shown):
    # Arrange
    result = shown.result
    # Act
    at = result["send_later"]["at"]
    # Assert
    assert at == "2026-12-06T23:30:00+00:00"


def test_show_draft_returns_the_recipient_and_subject(shown):
    # Arrange
    result = shown.result
    # Act
    seen = (result["to"], result["subject"])
    # Assert
    assert seen == ("bob@example.org", "queued")


def test_show_draft_sends_only_read_commands(shown):
    # Arrange
    verbs = shown.verbs
    # Act
    sent = set(verbs)
    # Assert
    assert sent == {"LIST", "EXAMINE", "UID FETCH"}


def test_show_draft_fetches_with_body_peek(shown):
    # Arrange
    fetches = [c for c in shown.commands if " UID FETCH " in c.upper()]
    # Act
    peeks = [c for c in fetches if "BODY.PEEK[]" in c and "BODY[" not in c]
    # Assert
    assert fetches and peeks == fetches


def test_show_draft_leaves_the_flags_as_they_were(shown):
    # Arrange
    (message,) = shown.state.folders["Drafts/Send Later"]
    # Act
    flags = message.flags
    # Assert
    assert flags == {"\\Draft", "\\Seen"}


def test_show_draft_reads_a_draft_this_tool_placed(subfolder):
    # Arrange
    client = subfolder.client
    # Act
    result = show_draft(client, "Drafts", 1)
    # Assert
    assert (result["draft_id"], result["text"]) == ("a", "Thank you.\n")


@pytest.mark.parametrize("folder", ["INBOX", "Trash", "Drafts/Other", "drafts"])
def test_show_draft_refuses_a_folder_outside_the_drafts_tree(subfolder, folder):
    # Arrange
    subfolder.state.folders.setdefault("Drafts/Other", [])
    # Act
    call = lambda: show_draft(subfolder.client, folder, 1)  # noqa: E731
    # Assert
    with pytest.raises(DraftRefused, match="not readable here"):
        call()


def test_show_draft_refused_folder_is_never_examined(subfolder):
    # Arrange
    before = len(subfolder.state.commands)
    # Act
    try:
        show_draft(subfolder.client, "INBOX", 1)
    except DraftRefused:
        pass
    # Assert
    assert "EXAMINE" not in subfolder.state.verbs()[before:]


@pytest.mark.parametrize(
    "header",
    ["To: Keeper <KEEPER@scitex.ai>", "Cc: a@example.org, keeper@scitex.ai"],
    ids=["to", "cc"],
)
def test_show_draft_refuses_a_draft_addressed_to_the_keeper(subfolder, header):
    # Arrange
    raw = f"Subject: OK\r\n{header}\r\n\r\nOK abc 123456\r\n".encode()
    uid = subfolder.state.add("Drafts", raw, {"\\Draft"})
    # Act
    call = lambda: show_draft(subfolder.client, "Drafts", uid)  # noqa: E731
    # Assert
    with pytest.raises(DraftRefused, match="protected recipient; not shown$"):
        call()


def test_show_draft_says_when_the_uid_does_not_exist(subfolder):
    # Arrange
    client = subfolder.client
    # Act
    call = lambda: show_draft(client, "Drafts/Send Later", 99)  # noqa: E731
    # Assert
    with pytest.raises(DraftRefused, match="no message with UID 99"):
        call()


def test_show_draft_marks_a_message_longer_than_the_limit(subfolder):
    # Arrange
    client = subfolder.client
    # Act
    result = show_draft(client, "Drafts/Send Later", 1, max_bytes=40)
    # Assert
    assert result["truncated"] is True


def test_show_draft_names_attachments_without_their_content(subfolder, tmp_path):
    # Arrange
    pdf = tmp_path / "quote.pdf"
    pdf.write_bytes(b"%PDF-1.4\n%%EOF\n")
    draft = _draft("with-pdf", to="carol@example.org", attachments=[str(pdf)])
    placed = put_draft(subfolder.client, draft, log_path=tmp_path / "log.jsonl")
    # Act
    result = show_draft(subfolder.client, "Drafts", placed.uid)
    # Assert
    assert result["attachments"] == [
        {"filename": "quote.pdf", "type": "application/pdf"}
    ]


# EOF
