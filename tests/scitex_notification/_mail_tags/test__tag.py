"""End to end against the loopback IMAP server: one keyword on one folder, nothing else."""

from __future__ import annotations

import json
import threading

import pytest

from scitex_notification._imap_archiver import GuardedIMAP4, check_imap_command
from scitex_notification._mail_tags import TagRefused, describe_tagging, tag_folder
from tests.scitex_notification._imap_archiver.conftest import (
    MailState,
    Message,
    _Handler,
    _Server,
    make_raw,
)

CASE, TAG = "INBOX/OFFICE/Acme", "office_acme"


class _TagHandler(_Handler):
    """The archive tests' server, with PERMANENTFLAGS and removal of keywords."""

    def _open(self, tag, args, state, readonly):
        self.send(f"* OK [PERMANENTFLAGS ({state.permanent})] flags")
        super()._open(tag, args, state, readonly)

    def do_UID(self, tag, args, state):
        words = args.split(" ", 3)
        if words[0].upper() == "STORE" and state.deaf:
            return self.send(f"{tag} OK done")  # answers OK, keeps nothing
        if words[0].upper() == "STORE" and words[2].upper().startswith("-FLAGS"):
            for message in state.folders[self.selected]:
                if str(message.uid) in words[1].split(","):
                    message.flags -= set(words[3].strip("()").split())
            return self.send(f"{tag} OK done")
        return super().do_UID(tag, args, state)


@pytest.fixture
def server():
    state = MailState()
    state.permanent, state.deaf = "\\Seen \\Deleted \\*", False
    state.add(CASE, Message(1, set(), make_raw(1)))
    state.add(CASE, Message(2, {"\\Seen", "$label1"}, make_raw(2)))
    state.add(CASE, Message(3, {TAG}, make_raw(3)))
    keeper = make_raw(4).replace(b"To: agent@example.org", b"To: keeper@scitex.ai")
    state.add(CASE, Message(4, set(), keeper))
    state.add("INBOX", Message(1, set(), make_raw(9)))
    tcp = _Server(("127.0.0.1", 0), _TagHandler)
    tcp.state = state
    threading.Thread(target=tcp.serve_forever, daemon=True).start()
    try:
        yield tcp.server_address, state
    finally:
        tcp.shutdown()
        tcp.server_close()


def run(server, tmp_path, **options):
    client = GuardedIMAP4(*server[0])
    client.login("me", "pw")
    options = {
        "folder": CASE,
        "keyword": TAG,
        "log_path": tmp_path / "logs" / "tags.jsonl",
        **options,
    }
    try:
        return tag_folder(client, **options)
    finally:
        client.logout()


def flags(state, folder=CASE):
    return {m.uid: set(m.flags) for m in state.folders[folder]}


def test_dry_run_changes_nothing_and_writes_no_log(server, tmp_path):
    # Arrange
    before = flags(server[1])
    # Act
    plan = run(server, tmp_path)
    # Assert
    assert (plan.to_change, flags(server[1]), list(tmp_path.iterdir())) == (
        [1, 2],
        before,
        [],
    )


def test_dry_run_never_opens_a_folder_for_writing(server, tmp_path):
    # Arrange
    # Act
    run(server, tmp_path)
    # Assert
    assert not [c for c in server[1].commands if " SELECT " in c or " STORE " in c]


def test_apply_adds_the_keyword_and_keeps_every_other_flag(server, tmp_path):
    # Arrange
    # Act
    run(server, tmp_path, apply=True)
    # Assert
    assert flags(server[1]) == {
        1: {TAG},
        2: {"\\Seen", "$label1", TAG},
        3: {TAG},
        4: set(),  # names the approval keeper: never touched
    }


def test_apply_issues_no_command_that_could_lose_mail(server, tmp_path):
    # Arrange
    # Act
    run(server, tmp_path, apply=True)
    # Assert
    words = " ".join(server[1].commands).upper()
    assert not [w for w in ("MOVE", "COPY", "EXPUNGE", "APPEND", "CLOSE") if w in words]


def test_limit_is_a_trial_with_one_mail(server, tmp_path):
    # Arrange
    # Act
    plan = run(server, tmp_path, apply=True, limit=1)
    # Assert
    assert (plan.changed, flags(server[1])[2]) == ([1], {"\\Seen", "$label1"})


def test_only_the_mails_named_are_tagged(server, tmp_path):
    # Arrange
    # Act
    plan = run(server, tmp_path, apply=True, uids=[2, 99], uidvalidity="1700000000")
    # Assert
    assert (plan.changed, flags(server[1])[1]) == ([2], set())


def test_a_renumbered_folder_is_refused_before_any_change(server, tmp_path):
    # Arrange
    # Act
    plan = run(server, tmp_path, apply=True, uids=[2], uidvalidity="1600000000")
    # Assert
    assert ("renumbered" in plan.error, TAG in flags(server[1])[2]) == (True, False)


def test_remove_is_the_way_back(server, tmp_path):
    # Arrange
    run(server, tmp_path, apply=True)
    # Act
    run(server, tmp_path, apply=True, remove=True)
    # Assert
    assert flags(server[1])[2] == {"\\Seen", "$label1"}


def test_log_names_each_mail_before_and_after(server, tmp_path):
    # Arrange
    # Act
    run(server, tmp_path, apply=True)
    # Assert
    lines = (tmp_path / "logs" / "tags.jsonl").read_text().splitlines()
    assert [(r["uid"], r["status"]) for r in map(json.loads, lines)] == [
        (1, "tagging"),
        (2, "tagging"),
        (1, "done"),
        (2, "done"),
    ]


def test_server_that_keeps_no_new_keywords_is_refused_before_any_change(
    server, tmp_path
):
    # Arrange
    server[1].permanent = "\\Seen \\Deleted $label1"
    # Act
    plan = run(server, tmp_path, apply=True)
    # Assert
    assert ("does not keep" in plan.error, flags(server[1])[1]) == (True, set())


def test_an_ok_without_effect_is_reported_as_an_error(server, tmp_path):
    # Arrange
    server[1].deaf = True
    # Act
    plan = run(server, tmp_path, apply=True)
    # Assert
    assert (plan.changed, "2 mails did not take" in plan.error) == ([], True)


@pytest.mark.parametrize("word", ["\\Deleted", "\\Seen", "Junk", "$label1", "office", "A_B", ""])
def test_only_keywords_of_ours(server, tmp_path, word):
    # Arrange
    call = lambda: run(server, tmp_path, keyword=word)  # noqa: E731
    # Act
    # Assert
    with pytest.raises(TagRefused):
        call()


GUARD = {
    "approved_uids": {1, 2},
    "select_only": CASE,
    "selected": CASE,
    "keywords": {TAG},
}


@pytest.mark.parametrize(
    "command",
    [
        ("UID", "STORE", "1", "+FLAGS.SILENT", "(\\Deleted)"),
        ("UID", "STORE", "1", "+FLAGS.SILENT", f"({TAG} \\Deleted)"),
        ("UID", "STORE", "1", "FLAGS.SILENT", f"({TAG})"),
        ("UID", "STORE", "1", "+FLAGS.SILENT", "(office_beta)"),
        ("UID", "STORE", "3", "+FLAGS.SILENT", f"({TAG})"),
        ("UID", "STORE", "1:*", "+FLAGS.SILENT", f"({TAG})"),
        ("UID", "MOVE", "1", "Trash"),
        ("UID", "COPY", "1", "Trash"),
        ("UID", "EXPUNGE", "1"),
        ("STORE", "1", "+FLAGS", f"({TAG})"),
        ("SELECT", "INBOX"),
        ("EXPUNGE",),
        ("CLOSE",),
    ],
)
def test_guard_refuses_everything_else_while_tagging(command):
    # Arrange
    call = lambda: check_imap_command(*command, **GUARD)  # noqa: E731
    # Act
    # Assert
    with pytest.raises(PermissionError):
        call()


def test_description_holds_counts_only(server, tmp_path):
    # Arrange
    plan = run(server, tmp_path)
    # Act
    line = describe_tagging(plan)
    # Assert
    assert line == (
        f"{CASE}: 4 found, add {TAG}, would change (dry run): 2, protected: 1"
    )


# EOF
